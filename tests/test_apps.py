"""The bundled apps (grassfield ADR-0055): grassfield-sanaga/ and grassfield-notes/, their pins, their names against the
channel's name rules, build-channel.sh building and reusing them, and scripts/app-check.sh, the reuse rule. And the optional
program that goes the same way, grassfield-cast-helper/ (grassfield ADR-0118).

Static checks over the PKGBUILDs and scripts, plus app-check.sh on small fake packages made with bsdtar. Nothing here
builds a package, signs anything or needs the network (the real build is CI's build job; scripts/bump-app.sh --verify
recomputes the pins from the network).
"""
import hashlib
import io
import os
import pathlib
import re
import shutil
import struct
import subprocess
import zlib
import sys
import tarfile
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import publish  # noqa: E402
try:
    import yaml
except ImportError:  # some machines; the container of tests/run-in-container.sh and CI have it
    yaml = None

APPS = ("grassfield-sanaga", "grassfield-notes")
CAST = "grassfield-cast-helper"
# Taking it out is one edit, its name out of optional_apps (scripts/app-lib.sh); its folder may go too. Neither breaks a test here.
PACKAGES = APPS + ((CAST,) if (ROOT / CAST / "PKGBUILD").is_file() else ())
BINARY = {"grassfield-sanaga": "sanaga", "grassfield-notes": "grassfield-notes", CAST: "cast-helper"}
HAVE_BSDTAR = shutil.which("bsdtar") is not None and shutil.which("zstd") is not None


def pkgbuild_vars(app, *names):
    """Variables of an app's PKGBUILD, sourced by bash (arrays joined by newlines)."""
    script = 'source "$1/PKGBUILD" >/dev/null 2>&1; shift; for v in "$@"; do eval "printf \'%s\\n\' \\"\\${$v[@]}\\""; done'
    out = subprocess.run(["bash", "-c", script, "_", str(ROOT / app)] + list(names), check=True, capture_output=True,
                         text=True).stdout
    return out


def var(app, name):
    return pkgbuild_vars(app, name).rstrip("\n")


def text(path):
    return (ROOT / path).read_text()


class Pins(unittest.TestCase):
    """The source is one commit by its full SHA with a real checksum, never a tag, a branch or SKIP."""

    def test_the_commit_is_a_full_sha_and_the_source_is_its_archive(self):
        pins = {"grassfield-sanaga": "891885e482b837ab836af6918bb6658e4d3824f4",
                "grassfield-notes": "816ec4b9f79c19a3ae3332fea69117f91229a1d9"}
        for app in APPS:
            with self.subTest(app):
                commit = var(app, "_commit")
                self.assertRegex(commit, r"^[0-9a-f]{40}$")
                self.assertEqual(commit, pins[app], "the pinned commits (Sanaga 0.7.0 and Notes 1.1.0, 2026-12-27): a bump changes it on purpose")
                source = pkgbuild_vars(app, "source").strip()
                self.assertEqual(len(source.splitlines()), 1)
                self.assertRegex(source, rf"^{app}-{commit}\.tar\.gz::https://github\.com/grassfieldhq/[a-z-]+/archive/{commit}\.tar\.gz$")
                self.assertNotRegex(source, r"git\+|#tag=|#branch=|#commit=")

    def test_the_checksum_is_a_sha256_not_skip(self):
        for app in PACKAGES:
            with self.subTest(app):
                sums = pkgbuild_vars(app, "sha256sums").split()
                self.assertEqual(len(sums), 1)
                self.assertRegex(sums[0], r"^[0-9a-f]{64}$")
                body = text(f"{app}/PKGBUILD")
                self.assertNotRegex(body, r"(?m)^[a-z0-9]*sums=.*SKIP")
                for other in ("md5sums", "sha1sums", "b2sums", "sha512sums"):
                    self.assertNotRegex(body, rf"^{other}=", other)

    def test_pkgver_is_the_cargo_version_the_commit_count_and_the_short_sha(self):
        for app in APPS:
            with self.subTest(app):
                cargo, rev, commit = var(app, "_cargover"), var(app, "_rev"), var(app, "_commit")
                self.assertRegex(cargo, r"^[0-9]+\.[0-9]+\.[0-9]+$")
                self.assertRegex(rev, r"^[1-9][0-9]*$")
                self.assertEqual(var(app, "pkgver"), f"{cargo}.r{rev}.g{commit[:7]}")
                self.assertRegex(var(app, "pkgrel"), r"^[1-9][0-9]*$")
                # Arch's rules for a pkgver: no hyphen, no colon, no space.
                self.assertRegex(var(app, "pkgver"), r"^[0-9A-Za-z._+]+$")

    def test_the_build_is_locked_then_offline_with_tests(self):
        for app in APPS:
            with self.subTest(app):
                body = text(f"{app}/PKGBUILD")
                self.assertIn("cargo fetch --locked", body)
                self.assertIn("cargo build --frozen --release", body)
                self.assertIn("cargo test --frozen --release", body)
                self.assertRegex(body, r"(?m)^check\(\) \{")
                self.assertNotIn("--no-default-features", body)
                self.assertRegex(var(app, "options"), r"!lto")
                self.assertIn("!debug", var(app, "options"))  # a -debug package would join the channel
                # prepare() refuses a PKGBUILD whose Cargo version is not the source's: a bump cannot half-apply.
                self.assertIn('[[ $v == "$_cargover" ]]', body)

    def test_runtime_and_build_dependencies(self):
        sanaga = pkgbuild_vars("grassfield-sanaga", "depends").split()
        for needed in ("gtk4", "webkitgtk-6.0", "bubblewrap", "xdg-dbus-proxy", "gst-libav", "gst-plugins-bad",
                       "gst-plugins-good", "libsecret", "wayland", "libxkbcommon", "libglvnd", "libnice"):
            self.assertIn(needed, sanaga)
        notes = pkgbuild_vars("grassfield-notes", "depends").split()
        for needed in ("wayland", "libxkbcommon", "libglvnd"):  # eframe's winit and glow open these at run time
            self.assertIn(needed, notes)
        for app in APPS:  # `rust` by name: `cargo` has two providers (rust, rustup) and --noconfirm may pick rustup
            self.assertIn("rust", pkgbuild_vars(app, "makedepends").split())


class Contract(unittest.TestCase):
    """The names and files the two agents agreed: grassfield-desktop depends on `sanaga` and grassfield-notes."""

    def test_sanaga_is_grassfield_sanaga_providing_and_conflicting_with_sanaga(self):
        self.assertEqual(var("grassfield-sanaga", "pkgname"), "grassfield-sanaga")
        self.assertEqual(var("grassfield-sanaga", "pkgdesc"), "Sanaga, the Grassfield web browser")
        self.assertEqual(pkgbuild_vars("grassfield-sanaga", "provides").split(), ["sanaga"])
        self.assertEqual(pkgbuild_vars("grassfield-sanaga", "conflicts").split(), ["sanaga"])
        self.assertEqual(pkgbuild_vars("grassfield-sanaga", "replaces").split(), [])
        self.assertEqual(var("grassfield-notes", "pkgname"), "grassfield-notes")
        for app in APPS:
            self.assertNotRegex(text(f"{app}/PKGBUILD"), r"(?m)^replaces=")  # ADR-0033 b.6

    def test_the_files_installed(self):
        sanaga = text("grassfield-sanaga/PKGBUILD")
        notes = text("grassfield-notes/PKGBUILD")
        for body, binary, desktop, license_ in ((sanaga, "sanaga", "sanaga.desktop", "$pkgname/LICENSE"),
                                                (notes, "grassfield-notes", "grassfield-notes.desktop", "$pkgname/LICENSE")):
            self.assertIn(f'"$pkgdir/usr/bin/{binary}"', body)
            self.assertIn(f'"$pkgdir/usr/share/applications/{desktop}"', body)
            self.assertIn(f"/usr/share/icons/hicolor/", body)
            self.assertIn(f'"$pkgdir/usr/share/licenses/{license_}"', body)
            self.assertIn(f"/apps/{binary}.png", body)
        self.assertIn("/hicolor/scalable/apps/sanaga.svg", sanaga)
        self.assertIn("SANAGA_DISTRO=grassfield", sanaga)  # the codecs come with the package (packaging/DISTRIBUTIONS.md)

    def test_both_package_files_pass_the_channels_name_checks_unchanged(self):
        """build-channel.sh (grassfield-*), check-tree.sh (^grassfield-), sign-release.sh (PACKAGE) and publish.py."""
        build = text("scripts/build-channel.sh")
        self.assertIn("[[ $name == grassfield-* ]]", build)
        check = text("scripts/check-tree.sh")
        self.assertIn("grep -v '^grassfield-'", check)
        package = re.search(r"^PACKAGE='(.*)'$", text("scripts/sign-release.sh"), re.M).group(1)
        for app in PACKAGES:
            with self.subTest(app):
                name = var(app, "pkgname")
                filename = f"{name}-{var(app, 'pkgver')}-{var(app, 'pkgrel')}-x86_64.pkg.tar.zst"
                self.assertTrue(name.startswith("grassfield-"))
                # sign-release.sh's regular expression, evaluated by bash as the script does.
                ok = subprocess.run(["bash", "-c", '[[ $1 =~ $2 ]]', "_", filename, package]).returncode
                self.assertEqual(ok, 0, f"{filename} against {package}")
                self.assertTrue(publish.PACKAGE_FILE.match(filename))
                self.assertTrue(publish.PACKAGE_FILE.match(filename + ".sig"))
                # check-tree.sh: the name line of the database's desc, filtered by `grep -v '^grassfield-'`.
                left = subprocess.run(["bash", "-c", "grep -v '^grassfield-'", "_"], input=name + "\n", text=True,
                                      capture_output=True).stdout
                self.assertEqual(left, "")


def code(body):
    """A script without its comment lines: what runs, not what is said about it."""
    return "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("#"))


class PinCheck(unittest.TestCase):
    """scripts/pin-check.sh: one full commit, one real SHA-256, nothing that could bring other bytes or code."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.app = pathlib.Path(self.tmp, "app")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_check(self, extra="", app="grassfield-notes", sub=None):
        shutil.rmtree(self.app, ignore_errors=True)
        self.app.mkdir()
        body = (ROOT / app / "PKGBUILD").read_text()
        for old, new in (sub or {}).items():
            self.assertIn(old, body)
            body = body.replace(old, new, 1)
        (self.app / "PKGBUILD").write_text(body + extra)
        return subprocess.run([str(ROOT / "scripts" / "pin-check.sh"), str(self.app)], capture_output=True, text=True)

    def test_the_real_pkgbuilds_are_pinned(self):
        for app in PACKAGES:
            self.assertEqual(self.run_check(app=app).returncode, 0, app)

    def test_every_way_to_bring_other_bytes_or_code_is_refused(self):
        sha = "b" * 64
        pin = var("grassfield-notes", "_commit")
        cases = {
            "SKIP": ({"sha256sums=('": "sha256sums=('SKIP' '"}, ""),
            # The pinned commit cut to 7 digits (the rest commented out), whatever the pin is.
            "a short commit": ({f"_commit={pin[:8]}": f"_commit={pin[:7]}\n#"}, ""),
            # Mutant M4 of the review: makepkg honours the architecture-suffixed arrays.
            "a per-architecture git source": ("", "source_x86_64=('extra::git+https://example.invalid/x#branch=main')\n"
                                                  "sha256sums_x86_64=('SKIP')\n"),
            "a per-architecture checksum alone": ("", "sha256sums_x86_64=('SKIP')\n"),
            "a second source": ("", "source+=('other.tar.gz::https://example.invalid/o.tar.gz')\n"),
            "another checksum algorithm": ("", f"b2sums=('{'0' * 128}')\n"),
            "a git source in place of the archive": ({'"$pkgname-$_commit.tar.gz::https://github.com/grassfieldhq/$_app/archive/$_commit.tar.gz"': '"git+https://github.com/grassfieldhq/$_app.git#commit=$_commit"'}, ""),
            "another owner": ({'.tar.gz::https://github.com/grassfieldhq/$_app': '.tar.gz::https://github.com/someone/$_app'}, ""),
            "another repository of the same owner": ({'.tar.gz::https://github.com/grassfieldhq/$_app': '.tar.gz::https://github.com/grassfieldhq/sanaga'}, ""),
            "a package app-lib.sh does not name": ({"pkgname=grassfield-notes": "pkgname=grassfield-other"}, ""),
            "an install script": ("", "install=app.install\n"),
            "replaces": ("", "replaces=(sanaga)\n"),
        }
        for why, (sub, extra) in cases.items():
            with self.subTest(why):
                r = self.run_check(extra, sub=sub if sub else None)
                self.assertEqual(r.returncode, 1, r.stderr)

    @unittest.skipUnless(CAST in PACKAGES, "the optional program was taken out")
    def test_the_optional_program_has_one_upstream_and_one_commit_too(self):
        """grassfield-cast-helper is somebody else's: only their repository, only the pinned commit, never a tag's archive."""
        source = '"$pkgname-$_commit.tar.gz::$url/archive/$_commit.tar.gz"'
        pin = var(CAST, "_commit")
        cases = {
            "a tag's archive": ({source: '"$pkgname-$_commit.tar.gz::$url/archive/refs/tags/v$pkgver.tar.gz"'}, ""),
            "the release's prebuilt binary": ({source: '"$url/releases/download/v$pkgver/cast-helper-x86_64"'}, ""),
            "another owner": ({'url="https://github.com/Conava/cast-helper"': 'url="https://github.com/someone/cast-helper"'}, ""),
            "another repository of that owner": ({'url="https://github.com/Conava/cast-helper"': 'url="https://github.com/Conava/dux-player"'}, ""),
            "ours": ({'url="https://github.com/Conava/cast-helper"': 'url="https://github.com/grassfieldhq/cast-helper"'}, ""),
            "a short commit": ({f"_commit={pin}": f"_commit={pin[:7]}"}, ""),
            "SKIP": ({"sha256sums=('": "sha256sums=('SKIP' '"}, ""),
            "a second source": ("", "source+=('modules.zip::https://proxy.golang.org/x.zip')\n"),
            "an install script": ("", "install=cast.install\n"),
            "replaces": ("", "replaces=(cast-helper)\n"),
        }
        for why, (sub, extra) in cases.items():
            with self.subTest(why):
                r = self.run_check(extra, app=CAST, sub=sub or None)
                self.assertEqual(r.returncode, 1, r.stderr)

    def test_a_per_architecture_array_is_refused_for_sanaga_too(self):
        self.assertEqual(self.run_check("source_aarch64=('x')\n", app="grassfield-sanaga").returncode, 1)


def fake_package(out, app, pkgbuild=None, extra_paths=(), extra_info="", pkgbuild_sum=None, drop=(), symlink=None,
                 modes=None, pax=None, owners=None, ver=None):
    """A package as makepkg would write it for an app folder of this repository, from its real PKGBUILD's values, with the
    changes a test asks for: modes {path: mode}, pax {path: {header: value}} (extended attributes, ACLs), owners
    {path: (uid, gid, uname, gname)}, ver another version than the PKGBUILD's. Written with tarfile in the pax format (a package's own format), then zstd. Returns
    its path."""
    pkgbuild = pathlib.Path(pkgbuild or ROOT / app / "PKGBUILD")
    name = var(app, "pkgname")
    ver = ver or f"{var(app, 'pkgver')}-{var(app, 'pkgrel')}"
    binary = BINARY[app]
    files = {f"usr/bin/{binary}": "#!/bin/sh\n", f"usr/share/licenses/{name}/LICENSE": "MIT\n"}
    if app in APPS:  # the optional program has no window: no .desktop file, no icon
        files |= {f"usr/share/applications/{binary}.desktop": "[Desktop Entry]\n", f"usr/share/icons/hicolor/48x48/apps/{binary}.png": "png"}
    for p in extra_paths:
        files[p] = "x"
    for p in drop:
        files.pop(p, None)
    deps = [f"depend = {x}" for x in pkgbuild_vars(app, "depends").split()]
    opt = [f"optdepend = {x}" for x in pkgbuild_vars(app, "optdepends").splitlines() if x]
    prov = [f"provides = {x}" for x in pkgbuild_vars(app, "provides").split()]
    conf = [f"conflict = {x}" for x in pkgbuild_vars(app, "conflicts").split()]
    lic = [f"license = {x}" for x in pkgbuild_vars(app, "license").split()]
    info = "\n".join([f"pkgname = {name}", f"pkgbase = {name}", f"pkgver = {ver}", f"pkgdesc = {var(app, 'pkgdesc')}",
                      f"url = {var(app, 'url')}", "arch = x86_64", "builddate = 1", "packager = t", "size = 4"] + lic + deps + opt + prov + conf) + "\n"
    digest = pkgbuild_sum or hashlib.sha256(pkgbuild.read_bytes()).hexdigest()
    files[".PKGINFO"] = info + extra_info
    files[".BUILDINFO"] = f"format = 2\npkgname = {name}\npkgbuild_sha256sum = {digest}\n"
    files[".MTREE"] = "#mtree\n"
    modes, pax, owners = modes or {}, pax or {}, owners or {}
    tmp_tar = pathlib.Path(out, f"{name}-{os.urandom(3).hex()}.tar")
    folders = sorted({"/".join(p.split("/")[:i]) for p in files for i in range(1, len(p.split("/")))})
    with tarfile.open(tmp_tar, "w", format=tarfile.PAX_FORMAT) as tar:
        for path in sorted(set(files) | set(folders)):
            is_dir = path in folders
            data = b"" if is_dir else files[path].encode()
            ti = tarfile.TarInfo(path + "/" if is_dir else path)
            ti.type = tarfile.DIRTYPE if is_dir else tarfile.REGTYPE
            ti.size = len(data)
            ti.mode = modes.get(path, 0o755 if is_dir or path.startswith("usr/bin/") else 0o644)
            ti.uid, ti.gid, ti.uname, ti.gname = owners.get(path, (0, 0, "root", "root"))
            ti.mtime = 0
            ti.pax_headers = dict(pax.get(path, {}))
            tar.addfile(ti, io.BytesIO(data) if not is_dir else None)
        if symlink:
            ti = tarfile.TarInfo(symlink)
            ti.type, ti.linkname, ti.uid, ti.gid, ti.uname, ti.gname, ti.mode = tarfile.SYMTYPE, "/etc/passwd", 0, 0, "root", "root", 0o777
            tar.addfile(ti)
    package = pathlib.Path(out, f"{name}-{ver}-x86_64.pkg.tar.zst")
    subprocess.run(["zstd", "-q", "-f", "-o", str(package), str(tmp_tar)], check=True)
    tmp_tar.unlink()
    return package


def read_members(pkg):
    """[(path, data)] of a clean package, in archive order (files only; folders are re-created by raw_package)."""
    out = []
    proc = subprocess.Popen(["zstd", "-dc", "--", str(pkg)], stdout=subprocess.PIPE)
    with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
        for m in tar:
            if m.isreg():
                out.append((m.name, tar.extractfile(m).read()))
    proc.wait()
    return out


def tar_block(name, data=b"", typeflag=b"0", mode=0o644, uid=0, gid=0, uname="root", gname="root", mtime=b"00000000000\0", linkname=""):
    """One ustar member with every header byte chosen (Python's tarfile cannot write a bad mtime field)."""
    h = bytearray(512)

    def put(off, val, size):
        b = val if isinstance(val, bytes) else val.encode()
        h[off:off + len(b[:size])] = b[:size]
    put(0, name, 100)
    put(100, f"{mode:07o}\0", 8)
    put(108, f"{uid:07o}\0", 8)
    put(116, f"{gid:07o}\0", 8)
    put(124, f"{len(data):011o}\0", 12)
    put(136, mtime, 12)
    h[148:156] = b" " * 8
    h[156:157] = typeflag
    put(157, linkname, 100)
    put(257, "ustar\0", 6)
    put(263, "00", 2)
    put(265, uname, 32)
    put(297, gname, 32)
    put(148, f"{sum(h):06o}\0 ", 8)
    return bytes(h) + data + b"\0" * (-len(data) % 512)


def pax_block(records):
    """A pax extended header ('x') that applies to the next member."""
    data = b""
    for key, value in records.items():
        body = f" {key}={value}\n".encode()
        n = len(body) + 1
        while len(str(n)) + len(body) != n:
            n = len(str(n)) + len(body)
        data += str(n).encode() + body
    return tar_block("PaxHeader/x", data, typeflag=b"x")


def raw_package(out, members, name="x", lead=()):
    """A package from a list of (path, data[, opts]) where opts may hold tar_block keywords and 'pax' (a dict written
    before the member), the folders first. Returns the .pkg.tar.zst path."""
    blob = b""
    seen = set()
    enc = lambda x: x if isinstance(x, bytes) else x.encode()
    for item in lead:  # first in the archive, before the folders
        blob += tar_block(enc(item[0]), item[1])
    for item in members:
        parts = enc(item[0]).split(b"/")[:-1]
        for i in range(1, len(parts) + 1):
            d = b"/".join(parts[:i]) + b"/"
            if d not in seen and b".." not in d:
                seen.add(d)
                blob += tar_block(d, typeflag=b"5", mode=0o755)
    for item in members:
        path, data = enc(item[0]), item[1]
        opts = dict(item[2]) if len(item) > 2 else {}
        pax = opts.pop("pax", None)
        if pax:
            blob += pax_block(pax)
        blob += tar_block(path, data, **opts)
    blob += b"\0" * 1024
    raw = pathlib.Path(out, f"{name}-{os.urandom(3).hex()}.tar")
    raw.write_bytes(blob)
    package = pathlib.Path(out, f"{name}-{os.urandom(3).hex()}.pkg.tar.zst")
    subprocess.run(["zstd", "-q", "-f", "-o", str(package), str(raw)], check=True)
    raw.unlink()
    return package


@unittest.skipUnless(HAVE_BSDTAR, "needs bsdtar (libarchive)")
class AppCheck(unittest.TestCase):
    """scripts/app-check.sh on small fake packages: what may be signed, installed and reused."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def check(self, pkg, app="grassfield-notes"):
        return subprocess.run([str(ROOT / "scripts" / "app-check.sh"), str(pkg), str(ROOT / app)], capture_output=True, text=True)

    def test_the_package_of_this_pkgbuild_passes(self):
        for app in PACKAGES:
            r = self.check(fake_package(self.tmp, app), app)
            self.assertEqual((r.returncode, r.stderr), (0, ""), app)

    def test_a_changed_pkgbuild_is_refused_until_pkgrel_changes(self):
        r = self.check(fake_package(self.tmp, "grassfield-notes", pkgbuild_sum="0" * 64))
        self.assertEqual(r.returncode, 1)
        self.assertIn("a changed PKGBUILD is a new pkgrel", r.stderr)

    def test_paths_that_could_run_code_or_leave_the_app_are_refused(self):
        cases = {
            "an install script": dict(extra_paths=[".INSTALL"]),
            "a libalpm hook": dict(extra_paths=["usr/share/libalpm/hooks/evil.hook"]),
            "a file in /etc": dict(extra_paths=["etc/pacman.d/hook"]),
            "a unit under usr/lib": dict(extra_paths=["usr/lib/systemd/system/x.service"]),
            "a folder under usr/bin": dict(extra_paths=["usr/bin/dir/x"]),
            # Review of the fixes, finding 3: only the app's own binary, .desktop and licences folder.
            "another binary in usr/bin (snapper)": dict(extra_paths=["usr/bin/snapper"]),
            "another .desktop file": dict(extra_paths=["usr/share/applications/evil.desktop"]),
            "another app's licences folder": dict(extra_paths=["usr/share/licenses/pacman/LICENSE"]),
            "a file in usr/share/doc": dict(extra_paths=["usr/share/doc/grassfield-notes/README"]),
            "another icon name": dict(extra_paths=["usr/share/icons/hicolor/48x48/apps/other.png"]),
            "a link": dict(symlink="usr/share/licenses/grassfield-notes/link"),
            "no binary": dict(drop=["usr/bin/grassfield-notes"]),
            "no desktop file": dict(drop=["usr/share/applications/grassfield-notes.desktop"]),
        }
        for why, kw in cases.items():
            with self.subTest(why):
                r = self.check(fake_package(self.tmp, "grassfield-notes", **kw))
                self.assertEqual(r.returncode, 1, r.stderr)

    BIN = "usr/bin/grassfield-notes"

    def test_owners_and_modes_are_refused(self):
        cases = {
            "a non-root owner": dict(owners={self.BIN: (1000, 1000, "builder", "builder")}),
            "a non-root group alone": dict(owners={self.BIN: (0, 100, "root", "users")}),
            "a setuid bit": dict(modes={self.BIN: 0o4755}),
            "a setgid bit": dict(modes={self.BIN: 0o2755}),
            "a sticky bit": dict(modes={"usr/share/licenses/grassfield-notes": 0o1755}),
            "a world-writable file": dict(modes={"usr/share/licenses/grassfield-notes/LICENSE": 0o666}),
            "a group-writable folder": dict(modes={"usr/share": 0o775}),
        }
        for why, kw in cases.items():
            with self.subTest(why):
                self.assertEqual(self.check(fake_package(self.tmp, "grassfield-notes", **kw)).returncode, 1, why)

    def test_a_repeated_member_or_path_is_refused(self):
        """Third review, finding 3: repo-add reads only the first .PKGINFO, app-check read them joined."""
        base = fake_package(self.tmp, "grassfield-notes")
        members = read_members(base)
        for why, extra in (("a second .PKGINFO", [(".PKGINFO", b"pkgname = grassfield-notes\n")]),
                           ("a second .MTREE", [(".MTREE", b"x")]),
                           ("a second binary", [(self.BIN, b"#!/bin/sh\n")])):
            with self.subTest(why):
                pkg = raw_package(self.tmp, members + extra)
                r = self.check(pkg)
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn("listed twice", r.stderr)

    def test_a_clean_package_passes(self):
        r = self.check(fake_package(self.tmp, "grassfield-notes"))
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_a_repeated_single_valued_key_is_refused(self):
        for key, line in (("pkgver", "pkgver = 999-1"), ("pkgname", "pkgname = grassfield-desktop"), ("arch", "arch = any"),
                          ("size", "size = 1"), ("pkgbase", "pkgbase = grassfield-desktop"), ("pkgdesc again", "pkgdesc = y"),
                          ("a command substitution", "pkgdesc = $(id)")):
            with self.subTest(key):
                r = self.check(fake_package(self.tmp, "grassfield-notes", extra_info=line + "\n"))
                self.assertEqual(r.returncode, 1, r.stderr)

    def test_pkginfo_fields_and_dependency_lines_are_the_pkgbuilds(self):
        for why, extra in (("replaces", "replaces = pacman\n"), ("a group", "group = base\n"), ("a backup file", "backup = etc/x\n"),
                           ("another dependency", "depend = evil\n"), ("another provides", "provides = pacman\n")):
            with self.subTest(why):
                r = self.check(fake_package(self.tmp, "grassfield-notes", extra_info=extra))
                self.assertEqual(r.returncode, 1, r.stderr)

    def test_another_version_or_name_is_refused(self):
        pkg = fake_package(self.tmp, "grassfield-notes")
        self.assertEqual(self.check(pkg, "grassfield-sanaga").returncode, 1)

    def test_an_unpinned_pkgbuild_is_refused(self):
        app = pathlib.Path(self.tmp, "grassfield-notes")
        shutil.copytree(ROOT / "grassfield-notes", app)
        body = (app / "PKGBUILD").read_text() + "sha256sums_x86_64=('SKIP')\n"
        (app / "PKGBUILD").write_text(body)
        pkg = fake_package(self.tmp, "grassfield-notes", pkgbuild=app / "PKGBUILD")
        r = subprocess.run([str(ROOT / "scripts" / "app-check.sh"), str(pkg), str(app)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stderr)

    def test_usage(self):
        self.assertEqual(subprocess.run([str(ROOT / "scripts" / "app-check.sh")], capture_output=True).returncode, 2)


@unittest.skipUnless(HAVE_BSDTAR, "needs bsdtar (libarchive)")
class AppIngest(unittest.TestCase):
    """scripts/app-ingest.sh: the one package build-channel.sh ships. Reuse and the fresh path, run for real."""

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.apps, self.tree, self.out = (self.tmp / n for n in ("apps", "tree", "out"))
        for d in (self.apps, self.tree, self.out):
            d.mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def ingest(self, app="grassfield-notes"):
        return subprocess.run([str(ROOT / "scripts" / "app-ingest.sh"), app, str(self.apps), str(self.tree), str(self.out)],
                              capture_output=True, text=True)

    def test_a_package_from_the_apps_folder_is_taken_after_the_check(self):
        pkg = fake_package(self.apps, "grassfield-notes")
        r = self.ingest()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("built "))
        self.assertTrue((self.out / pkg.name).is_file())
        self.assertFalse((self.out / (pkg.name + ".sig")).exists())

    def test_nothing_in_the_apps_folder_and_nothing_in_the_tree_is_refused(self):
        r = self.ingest()
        self.assertEqual(r.returncode, 1)
        self.assertIn("build it first with scripts/build-app.sh", r.stderr)

    def test_a_package_that_fails_the_check_is_never_taken(self):
        fake_package(self.apps, "grassfield-notes", extra_paths=[".INSTALL"])
        r = self.ingest()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_a_link_in_place_of_the_package_is_not_followed(self):
        pkg = fake_package(self.tmp, "grassfield-notes")
        os.symlink(pkg, self.apps / pkg.name)
        self.assertEqual(self.ingest().returncode, 1)

    def test_the_package_already_in_the_tree_is_reused_with_its_signature(self):
        # A release build of an earlier tag holds it; the apps folder holds nothing (the tree stands in for it).
        pkg = fake_package(self.tree, "grassfield-notes")
        (self.tree / (pkg.name + ".sig")).write_bytes(b"sig")
        r = self.ingest()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("reused "))
        self.assertEqual((self.out / pkg.name).read_bytes(), pkg.read_bytes())
        self.assertEqual((self.out / (pkg.name + ".sig")).read_bytes(), b"sig")

    def test_reuse_wins_over_a_newer_build_of_the_same_name(self):
        reused = fake_package(self.tree, "grassfield-notes")
        (self.tree / (reused.name + ".sig")).write_bytes(b"sig")
        fake_package(self.apps, "grassfield-notes")  # different bytes (builddate is the same, the order of entries not)
        r = self.ingest()
        self.assertTrue(r.stdout.startswith("reused "), r.stdout)
        self.assertEqual((self.out / reused.name).read_bytes(), reused.read_bytes())

    def test_a_reused_package_without_its_signature_is_refused(self):
        fake_package(self.tree, "grassfield-notes")
        r = self.ingest()
        self.assertEqual(r.returncode, 1)
        self.assertIn("has no signature", r.stderr)

    def test_a_reused_package_of_another_pkgbuild_is_refused_not_replaced(self):
        # Same name, built from a PKGBUILD that is no longer this one: a changed PKGBUILD is a new pkgrel.
        pkg = fake_package(self.tree, "grassfield-notes", pkgbuild_sum="1" * 64)
        (self.tree / (pkg.name + ".sig")).write_bytes(b"sig")
        fake_package(self.apps, "grassfield-notes")
        r = self.ingest()
        self.assertEqual(r.returncode, 1)
        self.assertIn("a changed PKGBUILD is a new pkgrel", r.stderr)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_the_sanaga_package_goes_the_same_way(self):
        pkg = fake_package(self.apps, "grassfield-sanaga")
        r = self.ingest("grassfield-sanaga")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.out / pkg.name).is_file())


class Isolation(unittest.TestCase):
    """Review of PR #22, finding 1: a crate's build code must not reach the build that the project's key signs."""

    def setUp(self):
        self.channel = text("scripts/build-channel.sh")
        self.app = code(text("scripts/build-app.sh"))
        self.workflow = text(".github/workflows/build.yml")

    def test_build_channel_never_builds_or_runs_an_app(self):
        # Neither makepkg nor cargo nor a run of anything from the apps appears in its app handling.
        block = code(self.channel[self.channel.index("# The bundled apps (ADR-0055)"):self.channel.index('step "makepkg (grassfield\'s packaging')])
        self.assertNotRegex(block, r"makepkg|cargo|runuser|bsdtar -x")
        self.assertIn("app-ingest.sh", block)
        # Installed only after the check (app-ingest.sh runs app-check.sh), and with the scriptlets off.
        self.assertIn("pacman -U --noscriptlet --noconfirm", block)
        self.assertNotRegex(block, r"pacman -U --noconfirm")
        self.assertIn('--apps) apps_dir=$2', self.channel)
        self.assertIn("--no-apps", self.channel)

    def test_the_app_container_has_no_sudoers_entry_and_a_fresh_environment(self):
        self.assertNotIn("90-builder", self.app.replace("rm -f /etc/sudoers.d/90-builder", ""))
        self.assertNotRegex(self.app, r"NOPASSWD|printf 'builder ALL")
        self.assertIn("rm -f /etc/sudoers.d/90-builder", self.app)
        self.assertIn('! runuser -u builder -- sudo -n true', self.app)  # refuses the build if builder could sudo
        # The dependencies come first, as root; makepkg (without -s: it never calls pacman) after, as builder.
        self.assertLess(self.app.index("pacman -S --noconfirm --needed"), self.app.index("makepkg -c --noconfirm"))
        self.assertNotRegex(self.app, r"makepkg -[a-z]*s[a-z]* ")
        self.assertIn("env -i HOME=/home/builder", self.app)
        # Only the package leaves; the pin and the checks come before any third-party code.
        self.assertIn("install -m644 \"${built[0]}\" \"$out/\"", self.app)
        self.assertLess(self.app.index("pin-check.sh"), self.app.index("makepkg -c --noconfirm"))
        self.assertLess(self.app.index("bump-app.sh\" --verify"), self.app.index("makepkg -c --noconfirm"))

    def test_the_containers_share_no_home_srcdest_or_writable_folder(self):
        steps = re.findall(r"docker run[^\n]*\\\n[^\n]*", self.workflow)
        app_run = next(s for s in steps if "build-app.sh" in s)
        desktop_run = next(s for s in steps if "-v \"$PWD/grassfield:/grassfield:ro\"" in s)
        # Different container invocations, each with its own filesystem: HOME (/home/builder) and SRCDEST (/build/srcdest)
        # live inside each and are shared by none; the only writable mount of an app container is its own out folder.
        self.assertIsNot(app_run, desktop_run)
        mounts = re.findall(r'-v "([^"]+)"', app_run)
        self.assertEqual(sorted(m.split(":", 1)[1] for m in mounts), ["/out", "/packages:ro"])
        self.assertNotIn("/home", app_run + desktop_run)
        self.assertNotIn("/build/srcdest", app_run + desktop_run)
        self.assertNotIn("--network host", app_run)
        # The desktop's container sees the apps read-only, and the channel script is told to take them.
        self.assertIn('"$PWD/apps/all:/apps:ro"', desktop_run)
        self.assertIn("--apps /apps", self.workflow)
        # The app step comes before the desktop's, and the desktop's container has no build-app.sh in it.
        self.assertLess(self.workflow.index("/packages/scripts/build-app.sh"), self.workflow.index("/packages/scripts/build-channel.sh"))
        self.assertNotIn("build-app.sh", desktop_run)

    def test_the_repack_container_has_no_network_and_nothing_else(self):
        """Third review: the package an app container wrote is untrusted; a container with no network repacks it."""
        steps = re.findall(r"docker run[^\n]*\\\n[^\n]*", self.workflow)
        repack_run = next(s for s in steps if "app-repack.sh" in s)
        self.assertIn("--network none", repack_run)
        mounts = sorted(m.split(":", 1)[1] for m in re.findall(r'-v "([^"]+)"', repack_run))
        self.assertEqual(mounts, ["/in:ro", "/out", "/packages:ro"])
        self.assertLess(self.workflow.index("/packages/scripts/build-app.sh"), self.workflow.index("/packages/scripts/app-repack.sh"))
        self.assertLess(self.workflow.index("/packages/scripts/app-repack.sh"), self.workflow.index("/packages/scripts/build-channel.sh"))
        # The desktop's container is given the repacked files only.
        self.assertIn("cp apps/repacked/grassfield-sanaga/*.pkg.tar.zst apps/repacked/grassfield-notes/*.pkg.tar.zst apps/all/", self.workflow)
        self.assertNotIn("cp apps/grassfield-", self.workflow)
        # Both are built in a container of their own and repacked in another: the two loops name the same (the optional
        # packages have their own step: OptionalPackages).
        self.assertEqual(re.findall(r"(?m)^ +for app in ([a-z -]+); do$", self.workflow), [" ".join(APPS)] * 2)

    def test_the_build_job_still_builds_the_ref_in_its_own_step(self):
        self.assertIn('-e REF -e PKGREL', self.workflow)

    def test_the_network_limit_is_stated_not_claimed(self):
        self.assertIn("The network stays on", text("scripts/build-app.sh"))
        self.assertIn("not a barrier for a build script or a test", text("scripts/build-app.sh"))


class BuildChannel(unittest.TestCase):
    """scripts/build-channel.sh: both apps in every release build, signed, before the desktop."""

    def setUp(self):
        self.script = text("scripts/build-channel.sh")

    def test_it_names_both_apps_and_takes_them_before_the_desktop(self):
        self.assertIn("apps=(grassfield-sanaga grassfield-notes)", self.script)
        self.assertLess(self.script.index('for a in "${apps[@]}"; do ingest_app "$a"; done'),
                        self.script.index('step "makepkg (grassfield\'s packaging/arch/PKGBUILD)"'))
        self.assertIn('sign "$pkg"', self.script)

    def test_every_release_build_holds_them(self):
        self.assertIn("shipped=(\"$keyring_pkg\")", self.script)
        self.assertIn("shipped+=(\"$pkg\")", self.script)
        self.assertIn('for f in "${built[@]}" "${shipped[@]}"; do\n  info=', self.script)
        self.assertIn('printf \'%s\\n\' "${built[@]##*/}" "${shipped[@]##*/}"', self.script)
        self.assertIn('for f in "${built[@]}" "${shipped[@]}"; do cp "$f" "$f.sig" "$out/"; done', self.script)
        self.assertNotRegex(self.script, r'"\$keyring_pkg"; do')
        self.assertIn('echo "apps ${app_versions[*]}"', self.script)

    def test_a_reused_package_is_checked_against_the_key_and_the_pkgbuild(self):
        body = self.script[self.script.index("ingest_app() {"):self.script.index("mkdir -p /build/apps\n")]
        self.assertIn('[[ $signer == "$key" ]]', body)
        self.assertIn("app-ingest.sh", body)  # which runs app-check.sh on a reused and on a fresh package (AppIngest)

    def test_the_apps_are_never_a_secret_boundary(self):
        self.assertIn("GRASSFIELD_SIGNING_KEY", self.script)


class SignRelease(unittest.TestCase):
    """Review of PR #22, finding 4: a published package must still be the PKGBUILD's."""

    def test_the_apps_names_pass_the_signers_allowlist_as_they_did(self):
        package = re.search(r"^PACKAGE='(.*)'$", text("scripts/sign-release.sh"), re.M).group(1)
        for name in PACKAGES:
            ok = subprocess.run(["bash", "-c", '[[ $1 =~ $2 ]]', "_", f"{name}-1.0.0.r24.g2daf1c8-1-x86_64.pkg.tar.zst", package]).returncode
            self.assertEqual(ok, 0)


def _tools():
    return all(shutil.which(t) for t in ("bsdtar", "zstd", "gzip", "getfattr", "find", "iconv", "makepkg", "setpriv"))


ROOT_IN_CONTAINER = os.geteuid() == 0 and os.path.exists("/.dockerenv") and _tools()
UNDER_FAKEROOT = os.geteuid() != 0 and shutil.which("fakeroot") is not None and _tools()


def _docker_usable():
    if shutil.which("docker") is None or os.path.exists("/.dockerenv"):
        return False
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def repack_command():
    """As root in a container (the reference, CI), or under fakeroot where a test runs as a user: there the archive's
    listing and the filesystem checks that need no privilege are all the test can show."""
    return [] if ROOT_IN_CONTAINER else ["fakeroot", "--"]


NOT_VERIFIED = "NOT VERIFIED: needs root in a throwaway container (CI, or docker here): xattrs and owners are not applied under fakeroot"


@unittest.skipUnless(_docker_usable(), "NOT VERIFIED here as root: no usable docker (the Repack tests run as root in CI)")
class RepackAsRootInAContainer(unittest.TestCase):
    """The reference run: the Repack tests as real root in a throwaway Arch container (tests/run-in-container.sh)."""

    def test_the_repack_suite_passes_as_root(self):
        env = dict(os.environ, GRASSFIELD_UNITTEST_ARGS="-p test_apps.py -k Repack.")
        r = subprocess.run([str(ROOT / "tests" / "run-in-container.sh"), "-e", "GRASSFIELD_UNITTEST_ARGS"], env=env,
                           capture_output=True, text=True, timeout=1500)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-1500:])
        self.assertNotIn("skipped", r.stderr.splitlines()[-1] if r.stderr else "")


@unittest.skipUnless(ROOT_IN_CONTAINER or UNDER_FAKEROOT, "needs bsdtar, zstd, getfattr, makepkg, setpriv and root in a container or fakeroot")
class Repack(unittest.TestCase):
    """Third review of PR #22: the signed artifact is made canonical, not predicted. scripts/app-repack.sh extracts with
    libarchive (no xattrs, ACLs or flags), checks the tree on the filesystem and rebuilds the package; every crafted package
    here is refused, or comes out clean and proven clean."""

    APP = "grassfield-notes"
    BIN = "usr/bin/grassfield-notes"

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.out = self.tmp / "out"
        self.out.mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def members(self):
        return read_members(fake_package(self.tmp, self.APP))

    def assertRepacked(self, result):
        """The repack succeeded; if not, the failure message is its own output (CI shows no stderr otherwise)."""
        self.assertEqual(result.returncode, 0, f"stdout: {result.stdout}\nstderr: {result.stderr}")

    def repack(self, pkg, out=None):
        out = out or self.out
        out.mkdir(exist_ok=True)
        return subprocess.run(repack_command() + [str(ROOT / "scripts" / "app-repack.sh"), "--app", self.APP, "--in", str(pkg),
                                                   "--out", str(out)], capture_output=True, text=True)

    def proven_clean(self, package):
        """Extracted with xattrs, ACLs and flags enabled: no attribute; the listing is plain root-owned 0644/0755."""
        d = self.tmp / "proof"
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
        subprocess.run(["bsdtar", "-x", "-f", str(package), "-C", str(d), "--xattrs", "--acls", "--fflags", "--no-same-owner", "-p"],
                       check=True, capture_output=True)
        attrs = subprocess.run(["getfattr", "-R", "-h", "-d", "-m", "-", str(d)], capture_output=True, text=True).stdout
        self.assertEqual(attrs, "")
        listing = subprocess.run(["bsdtar", "-tvf", str(package)], capture_output=True, text=True).stdout
        for line in listing.splitlines():
            self.assertRegex(line, r"^[-d]rw[x-]r-[x-]r-[x-]\s+0 root\s+root\s")
        pax = subprocess.run(["bash", "-c", 'zstd -dc -- "$1" | LC_ALL=C grep -ac "SCHILY\\.\\|LIBARCHIVE\\."', "_", str(package)],
                             capture_output=True, text=True).stdout.strip()
        self.assertEqual(pax, "0")

    def test_a_clean_package_comes_out_clean_and_reproducible(self):
        pkg = fake_package(self.tmp, self.APP)
        r = self.repack(pkg)
        self.assertEqual(r.returncode, 0, r.stderr)
        first = (self.out / pkg.name).read_bytes()
        self.proven_clean(self.out / pkg.name)
        # Repacking the repacked file, and the original again, gives the same bytes: equal input, equal canonical output.
        other = self.tmp / "out2"
        self.assertRepacked(self.repack(pkg, other))
        self.assertEqual((other / pkg.name).read_bytes(), first)
        third = self.tmp / "out3"
        self.assertRepacked(self.repack(self.out / pkg.name, third))
        self.assertEqual((third / pkg.name).read_bytes(), first)
        # .MTREE is regenerated: gzip, makepkg's keywords, the binary's sha256.
        mtree = subprocess.run(["bash", "-c", 'bsdtar -xOf "$1" .MTREE | gzip -dc', "_", str(self.out / pkg.name)],
                               capture_output=True, text=True).stdout
        self.assertIn("usr/bin/grassfield-notes", mtree)
        self.assertIn("sha256digest=", mtree)
        # app-check passes the result, and the order is makepkg's.
        chk = subprocess.run([str(ROOT / "scripts" / "app-check.sh"), str(self.out / pkg.name), str(ROOT / self.APP)], capture_output=True, text=True)
        self.assertEqual((chk.returncode, chk.stderr), (0, ""))
        names = subprocess.run(["bsdtar", "-tf", str(self.out / pkg.name)], capture_output=True, text=True).stdout.split()
        self.assertEqual(names[:3], [".BUILDINFO", ".MTREE", ".PKGINFO"])

    def test_normal_modes_and_owners_come_out_canonical(self):
        members = [(m[0], m[1], {"mode": 0o600}) if m[0].endswith(".desktop") else (m[0], m[1]) for m in self.members()]
        pkg = self.named(members)
        self.assertRepacked(self.repack(pkg))
        self.proven_clean(self.out / pkg.name)

    def named(self, members, lead=()):
        av = f"{var(self.APP, 'pkgver')}-{var(self.APP, 'pkgrel')}"
        pkg = raw_package(self.tmp, members, name="tmp", lead=lead)
        named = self.tmp / f"{self.APP}-{av}-x86_64.pkg.tar.zst"
        shutil.copy(pkg, named)
        return named

    def hidden_xattr(self, size=0, bad_mtime=True):
        """The review's variant: a member with an invalid mtime field (tarfile stops there, libarchive goes on), then a pax
        header that sets a user xattr on the binary (a security.capability one needs privileges the test lacks, and the
        path is the same)."""
        members = self.members()
        out = []
        for item in members:
            path, data = item[0], item[1]
            if path.endswith(".png") and bad_mtime:
                out.append((path, data, {"mtime": b"0000000000x\0"}))
            elif path == self.BIN:
                out.append((path, data + b"\0" * size, {"mode": 0o755, "pax": {"SCHILY.xattr.user.review": "applied",
                                                                              "LIBARCHIVE.xattr.user.review2": "YXBwbGllZA=="}}))
            else:
                out.append((path, data))
        return self.named(out)

    def test_a_bad_mtime_header_with_an_xattr_behind_it_is_refused(self):
        """The review's variant: tarfile stops at the bad mtime field, libarchive goes on and applies the xattr behind it. GNU tar
        also stops (exit status 2), and step 0 now requires GNU tar to read the file with exit status 0: refused, before any
        extraction. (Fifth and sixth reviews: it once came out clean; refusing it is the stricter, intended outcome.)"""
        pkg = self.hidden_xattr()
        # The control: libarchive, extracting the original with xattrs enabled, does apply the attribute behind the bad header.
        ctl = self.tmp / "ctl"
        ctl.mkdir()
        subprocess.run(["bsdtar", "-xf", str(pkg), "-C", str(ctl), "--xattrs", "-p", "--no-same-owner"], capture_output=True)
        applied = subprocess.run(["getfattr", "-R", "-h", "-d", "-m", "-", str(ctl)], capture_output=True, text=True).stdout
        r = self.repack(pkg)
        self.assertEqual(r.returncode, 1, f"(control: {applied!r}) {r.stdout}{r.stderr}")
        self.assertIn("GNU tar cannot read the plain file as a tar", r.stderr)
        self.assertEqual(list(self.out.iterdir()), [])

    @unittest.skipUnless(ROOT_IN_CONTAINER, NOT_VERIFIED)
    def test_a_package_of_8_mib_with_an_xattr_comes_out_clean(self):
        pkg = self.hidden_xattr(size=8 << 20, bad_mtime=False)
        r = self.repack(pkg)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.proven_clean(self.out / pkg.name)

    def refused(self, members, why):
        r = self.repack(self.named(members))
        self.assertEqual(r.returncode, 1, f"{why}: {r.stdout}{r.stderr}")
        self.assertEqual(list(self.out.iterdir()), [], why)
        return r.stderr

    def test_two_pkginfo_members_and_a_duplicate_path_are_refused(self):
        members = self.members()
        pkginfo = next(d for p, d in ((m[0], m[1]) for m in members) if p == ".PKGINFO")
        self.assertIn("listed twice", self.refused(members + [(".PKGINFO", pkginfo)], "two .PKGINFO"))
        self.assertIn("listed twice", self.refused(members + [(self.BIN, b"#!/bin/sh\n")], "a duplicate binary"))

    def test_a_link_a_dotdot_path_and_setuid_are_refused(self):
        members = self.members()
        self.refused(members + [("usr/share/licenses/grassfield-notes/link", b"", {"typeflag": b"2", "linkname": "/etc/passwd", "mode": 0o777})], "a symlink")
        self.refused(members + [("usr/share/licenses/grassfield-notes/../../../../etc/x", b"x")], "a .. path")
        self.refused([(m[0], m[1], {"mode": 0o4755}) if m[0] == self.BIN else (m[0], m[1]) for m in members], "setuid")
        self.refused([(m[0], m[1], {"mode": 0o666}) if m[0].endswith("LICENSE") else (m[0], m[1]) for m in members], "world-writable")
        self.refused([(m[0], m[1], {"uid": 1000, "gid": 1000, "uname": "builder", "gname": "builder"}) if m[0] == self.BIN else (m[0], m[1]) for m in members], "a non-root owner")
        self.refused(members + [(".INSTALL", b"post_install() { id; }")], "an install script")
        self.refused(members + [("usr/bin/snapper", b"x")], "another binary")

    def test_the_wrong_file_name_and_a_link_are_refused(self):
        pkg = fake_package(self.tmp, self.APP)
        renamed = self.tmp / "other-1-x86_64.pkg.tar.zst"
        shutil.copy(pkg, renamed)
        self.assertEqual(self.repack(renamed).returncode, 1)
        link = self.tmp / "link.pkg.tar.zst"
        os.symlink(pkg, link)
        self.assertEqual(self.repack(link).returncode, 2)  # usage: a link is never read

    def test_a_package_that_is_not_an_archive_is_refused(self):
        junk = self.tmp / f"{self.APP}-{var(self.APP, 'pkgver')}-{var(self.APP, 'pkgrel')}-x86_64.pkg.tar.zst"
        junk.write_bytes(b"not an archive" * 100)
        self.assertEqual(self.repack(junk).returncode, 1)

    def test_paths_with_a_space_a_control_byte_a_newline_or_invalid_utf8_are_refused(self):
        """Fourth review, finding 3: libalpm writes a name raw into its database; a newline would read back as an entry."""
        members = self.members()
        base = "usr/share/licenses/grassfield-notes/"
        for why, raw in (("a newline", base.encode() + b"x\netc/passwd"), ("a control byte", base.encode() + b"x\x01y"),
                         ("invalid UTF-8", base.encode() + b"x\xff\xfey"), ("a space", base.encode() + b"a b"),
                         ("a leading dot", base.encode() + b".hidden"), ("a dot-dot segment", base.encode() + b"..")):
            with self.subTest(why):
                self.refused(members + [(raw, b"x")], why)

    def test_the_path_rule_itself(self):
        rule = lambda path: subprocess.run(["bash", "-c", 'source "$1"; app_path_ok grassfield-notes "$2"', "_", str(ROOT / "scripts" / "app-lib.sh"), path]).returncode
        for ok in ("usr/bin/grassfield-notes", "usr/share/licenses/grassfield-notes/fonts/epaint_default_fonts-0.37.0/OFL.txt",
                   "usr/share/licenses/grassfield-notes/LICENSE-APACHE", "usr/share/licenses/grassfield-notes/a@b+c/", ".PKGINFO", ".MTREE",
                   "usr/share/icons/hicolor/512x512@2/apps/grassfield-notes.png"):
            self.assertEqual(rule(ok), 0, ok)
        for bad in ("usr/share/licenses/grassfield-notes/a b", "usr/share/licenses/grassfield-notes/.x", "usr/share/licenses/grassfield-notes/..",
                    "usr/share/licenses/grassfield-notes/x\ty", "usr/share/licenses/grassfield-notes/\u00e9", "usr/bin/snapper", "/usr/bin/grassfield-notes",
                    "usr/share/licenses/grassfield-notes//x", "usr/share/.hidden/", "usr/.PKGINFO", ".INSTALL", ""):
            self.assertEqual(rule(bad), 1, repr(bad))

    def test_only_sanagas_page_helper_is_allowed_under_usr_lib(self):
        """Sanaga 0.6 installs one helper library, usr/lib/sanaga/libsanaga_page_helper.so (WebKit's page processes load it);
        nothing else under usr/lib, and Notes has none."""
        rule = lambda app, path: subprocess.run(["bash", "-c", 'source "$1"; app_path_ok "$2" "$3"', "_", str(ROOT / "scripts" / "app-lib.sh"), app, path]).returncode
        for ok in ("usr/lib/", "usr/lib/sanaga/", "usr/lib/sanaga/libsanaga_page_helper.so"):
            self.assertEqual(rule("grassfield-sanaga", ok), 0, ok)
        for bad in ("usr/lib/sanaga/other.so", "usr/lib/libsanaga_page_helper.so", "usr/lib/sanaga/libsanaga_page_helper.so/",
                    "usr/lib/sanaga/x/libsanaga_page_helper.so", "usr/lib/grassfield-notes/libsanaga_page_helper.so", "usr/lib64/sanaga/",
                    "usr/lib/systemd/", "usr/lib/sanaga/.libsanaga_page_helper.so"):
            self.assertEqual(rule("grassfield-sanaga", bad), 1, bad)
        for bad in ("usr/lib/", "usr/lib/grassfield-notes/", "usr/lib/sanaga/libsanaga_page_helper.so"):
            self.assertEqual(rule("grassfield-notes", bad), 1, bad)

    def zstd_of(self, why, data):
        """A file named as the package, holding `data` under a zstd frame, in its own folder."""
        name = f"{self.APP}-{var(self.APP, 'pkgver')}-{var(self.APP, 'pkgrel')}-x86_64.pkg.tar.zst"
        d = self.tmp / why.replace(" ", "_")
        d.mkdir()
        (d / "raw").write_bytes(data)
        subprocess.run(["zstd", "-q", "-f", "-o", str(d / name), str(d / "raw")], check=True)
        return d / name

    def test_only_a_plain_tar_behind_the_zstd_frame_is_parsed(self):
        """Fifth review: libarchive reads whatever format bids highest; a tar polyglot or a compressed archive inside the zstd
        frame must be refused before any extraction."""
        good = fake_package(self.tmp, self.APP)
        members = read_members(good)
        tar_bytes = subprocess.run(["zstd", "-dc", "--", str(good)], capture_output=True).stdout
        # cpio in gzip in zstd
        cpio_src = self.tmp / "cpio_src"
        (cpio_src / "usr/bin").mkdir(parents=True)
        (cpio_src / "usr/bin" / self.APP).write_text("x")
        cpio = subprocess.run(["bsdtar", "--format", "newc", "-cf", "-", "-C", str(cpio_src), "usr"], capture_output=True).stdout
        gz_cpio = subprocess.run(["gzip", "-c", "-n"], input=cpio, capture_output=True).stdout
        # The review's polyglot: a gzip header whose extra field carries "ustar" at byte 257 (and padded to 512).
        extra = bytearray(b"\0" * 300)
        extra[245:250] = b"ustar"
        co = zlib.compressobj(9, zlib.DEFLATED, -15)
        deflated = co.compress(cpio) + co.flush()
        poly = b"\x1f\x8b\x08\x04\0\0\0\0\0\xff" + struct.pack("<H", len(extra)) + bytes(extra) + deflated + \
            struct.pack("<II", zlib.crc32(cpio), len(cpio))
        poly += b"\0" * (-len(poly) % 512)
        self.assertEqual(poly[257:262], b"ustar")
        gz_tar = subprocess.run(["gzip", "-c", "-n"], input=tar_bytes, capture_output=True).stdout
        def both_headers(inner, plain):
            """Sixth check: a first 512-byte block that is a valid tar header (checksum, ustar at 257) AND a gzip header whose
            FEXTRA field spans the rest of the block; then the gzip data of `inner`; then a plain tar. libarchive gunzips it
            (it decides on compression before the format); GNU tar reads the header as tar and then fails."""
            block = bytearray(tar_block("PaxHeader/x", b"", typeflag=b"x"))
            block[0:10] = b"\x1f\x8b\x08\x04\0\0\0\0\0\xff"
            block[10:12] = struct.pack("<H", 500)
            block[148:156] = b" " * 8
            block[148:156] = f"{sum(block):06o}\0 ".encode()
            c = zlib.compressobj(9, zlib.DEFLATED, -15)
            gz_data = c.compress(inner) + c.flush() + struct.pack("<II", zlib.crc32(inner), len(inner))
            gz_data += b"\0" * (-len(gz_data) % 512)
            return bytes(block) + gz_data + plain
        cases = {"the both-headers polyglot around a cpio": both_headers(cpio, tar_bytes),
                 "the both-headers polyglot around a gzipped tar": both_headers(tar_bytes, tar_bytes),
                 "cpio in gzip in zstd": gz_cpio, "the polyglot gzip with ustar at 257": poly, "a gzip tar in zstd": gz_tar,
                 "a cpio in zstd": cpio, "a zip in zstd": subprocess.run(["bsdtar", "--format", "zip", "-cf", "-", "-C", str(cpio_src), "usr"], capture_output=True).stdout,
                 "a tar with a bad header checksum": tar_bytes[:148] + b"000001\0 " + tar_bytes[156:]}
        for why, data in cases.items():
            with self.subTest(why):
                pkg = self.zstd_of(why, data)
                r = self.repack(pkg)
                self.assertEqual(r.returncode, 1, f"{why}: {r.stdout}{r.stderr}")
                self.assertEqual(list(self.out.iterdir()), [], why)
        # The plain zstd tar of a good package is the one accepted form.
        r = self.repack(good)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(members[0][0], ".BUILDINFO")
        # The refusal is libarchive's own report or GNU tar's exit status, not only a later rule.
        poly = self.zstd_of("which_reader", both_headers(cpio, tar_bytes))
        r = self.repack(poly)
        self.assertRegex(r.stderr, r"first member's name is not one of this app's paths|libarchive does not read the plain file as an uncompressed POSIX tar|GNU tar cannot read|checksum")

    def test_step_zero_reads_libarchives_own_report_and_gnu_tars_exit_status_and_zstds(self):
        body = text("scripts/app-repack.sh")
        self.assertIn("bsdtar -tvvf", body)
        self.assertIn("POSIX\\ pax\\ interchange\\ format|POSIX\\ ustar\\ format", body)
        self.assertIn("Compression:\\ none", body)
        self.assertIn('gnu=$(tar -tf "$plain" 2>/dev/null) || die', body)
        self.assertIn("zstd_status=${PIPESTATUS[0]}", body)
        self.assertNotRegex(code(body), r"zstd -d[^\n]*\|\|\s*true")  # a zstd failure is no longer swallowed
        self.assertIn("pkill -KILL -u 65534", body)
        self.assertLess(body.index("pkill -KILL -u 65534"), body.index('install -m644 "$work/$file" "$out/$file"'))
        reverify = text("scripts/app-reverify.sh")
        self.assertNotIn("cmp", code(reverify))  # the check container has no cmp
        self.assertIn("sha256sum", code(reverify))
        self.assertIn("not an independent parser", reverify)
        self.assertIn("not an independent", text("README.md"))

    def test_the_first_header_must_be_a_valid_tar_header(self):
        body = text("scripts/app-repack.sh")
        self.assertIn("zstd -d -q --no-progress -c", body)
        self.assertIn("ustar", body)
        self.assertIn("GNU tar and libarchive do not list the same members", body)
        # libarchive is only ever handed the plain tar, never the file that arrived.
        self.assertNotRegex(code(body), r'bsdtar -[a-z]*\s+(-f\s+)?"\$in"')

    def test_pkginfo_is_generated_from_the_pkgbuild_and_the_original_only_compared(self):
        # An ESC sequence in the licence line: the original differs from what the PKGBUILD says, so the package is refused.
        pkg = fake_package(self.tmp, self.APP, extra_info="license = MIT\x1b]0;owned\x07\x1b[2J\n")
        r = self.repack(pkg)
        self.assertEqual(r.returncode, 1)
        self.assertIn("plain UTF-8", r.stderr)
        self.assertEqual(list(self.out.iterdir()), [])
        # A licence line that is clean text but not the PKGBUILD's.
        r = self.repack(fake_package(self.tmp, self.APP, extra_info="license = GPL\n"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("is not what", r.stderr)
        # A clean package: the result's .PKGINFO is the generated one (its own comment, packager and size), never the original.
        pkg = fake_package(self.tmp, self.APP)
        self.assertRepacked(self.repack(pkg))
        info = subprocess.run(["bsdtar", "-xOf", str(self.out / pkg.name), ".PKGINFO"], capture_output=True, text=True).stdout
        self.assertIn("# Generated by app-repack.sh", info)
        self.assertIn("packager = Grassfield", info)
        self.assertIn("xdata = pkgtype=pkg", info)
        self.assertNotIn("packager = t", info)
        self.assertEqual(info.count("pkgver = "), 1)
        self.assertRegex(info, r"size = [0-9]+")
        # The generated dependency lines are the PKGBUILD's.
        for dep in pkgbuild_vars(self.APP, "depends").split():
            self.assertIn(f"depend = {dep}\n", info)

    def test_buildinfo_is_clean_text_from_our_pkgbuild(self):
        members = self.members()
        for why, new in (("a control byte", b"format = 2\npkgbuild_sha256sum = " + hashlib.sha256((ROOT / self.APP / "PKGBUILD").read_bytes()).hexdigest().encode() + b"\nx = \x1b[2J\n"),
                         ("another PKGBUILD", b"format = 2\npkgbuild_sha256sum = " + b"3" * 64 + b"\n")):
            with self.subTest(why):
                self.refused([(m[0], new) if m[0] == ".BUILDINFO" else (m[0], m[1]) for m in members], why)
        pkg = self.named(members)
        self.assertRepacked(self.repack(pkg))
        build = subprocess.run(["bsdtar", "-xOf", str(self.out / pkg.name), ".BUILDINFO"], capture_output=True, text=True).stdout
        self.assertEqual(sorted(line.split(" = ")[0] for line in build.splitlines()),
                         sorted(["format", "pkgname", "pkgbase", "pkgver", "pkgarch", "pkgbuild_sha256sum", "packager", "builddate"]))

    def test_the_output_is_owned_by_root_by_construction(self):
        pkg = fake_package(self.tmp, self.APP)
        self.assertRepacked(self.repack(pkg))
        listing = subprocess.run(["bsdtar", "-tvf", str(self.out / pkg.name)], capture_output=True, text=True).stdout
        self.assertTrue(all(len(line.split()) > 3 and line.split()[2:4] == ["root", "root"] for line in listing.splitlines()))

    def test_the_libarchive_version_is_recorded(self):
        r = self.repack(fake_package(self.tmp, self.APP))
        self.assertIn("libarchive:", r.stdout)
        self.assertIn("bsdtar", r.stdout)

    def reverify(self, pkg):
        return subprocess.run(repack_command() + [str(ROOT / "scripts" / "app-reverify.sh"), "--app", self.APP, "--in", str(pkg)],
                              capture_output=True, text=True)

    def test_a_repacked_package_is_its_own_repack_and_a_tampered_one_is_refused(self):
        """Fifth review: the signed file must not depend on the repack container alone; where it is signed, the file is repacked
        again and must be identical."""
        pkg = fake_package(self.tmp, self.APP)
        self.assertRepacked(self.repack(pkg))
        good = self.out / pkg.name
        r = self.reverify(good)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, f"reverified {pkg.name}"), r.stderr)
        members = read_members(good)
        variants = {
            # canonical content, but not the canonical bytes: another mtime (the repack sets them all to the build date)
            "a changed mtime": raw_package(self.tmp, members),
            # an extended attribute on the binary, which a root install on a client would apply
            "an added xattr": raw_package(self.tmp, [(p, d, {"mode": 0o755, "pax": {"SCHILY.xattr.security.capability": "x"}}) if p == self.BIN else (p, d) for p, d in members]),
            "an added member": raw_package(self.tmp, members + [("usr/share/licenses/grassfield-notes/EXTRA", b"x")]),
        }
        broken = bytearray(good.read_bytes())
        broken[len(broken) // 2] ^= 0xFF
        for why, path in list(variants.items()) + [("a flipped byte in the stream", None)]:
            with self.subTest(why):
                d = self.tmp / ("v-" + why.replace(" ", "_"))
                d.mkdir()
                target = d / pkg.name
                if path is None:
                    target.write_bytes(bytes(broken))
                else:
                    shutil.copy(path, target)
                r = self.reverify(target)
                self.assertEqual(r.returncode, 1, f"{why}: {r.stdout}{r.stderr}")

    def test_the_channel_script_reverifies_before_it_signs(self):
        body = text("scripts/build-channel.sh")
        ingest = body[body.index("ingest_app() {"):body.index("mkdir -p /build/apps\n")]
        self.assertIn('app-reverify.sh" --app "$name" --in "$pkg"', ingest)
        self.assertLess(ingest.index("app-reverify.sh"), ingest.index('sign "$pkg"'))
        self.assertLess(ingest.index("app-reverify.sh"), ingest.index("pacman -U --noscriptlet"))

    def test_a_refused_repack_leaves_nothing_behind_for_the_next_one(self):
        """Sixth review: in a CI container nothing reaps orphans, and a leftover of a refused repack (a zombie of uid 65534) must not
        refuse the next, clean one. One refusal after another, then a clean package, in the same container."""
        for extra in ("license = GPL\n", "license = MIT\x1b[2J\n"):
            r = self.repack(fake_package(self.tmp, self.APP, extra_info=extra))
            self.assertEqual(r.returncode, 1, r.stderr)
        made = fake_package(self.tmp, self.APP)
        (self.tmp / "keep").mkdir()
        clean = self.tmp / "keep" / made.name  # the refused ones are written under the same name: keep a copy apart
        shutil.copy(made, clean)
        self.assertRepacked(self.repack(clean))
        self.assertTrue((self.out / clean.name).is_file())
        # and the refusal that builds its message from two lists, once more, then a clean one again
        self.assertEqual(self.repack(fake_package(self.tmp, self.APP, extra_info="depend = evil\n")).returncode, 1)
        self.assertRepacked(self.repack(clean))

    def test_the_unprivileged_stage_forks_no_background_job_and_the_survivor_check_ignores_zombies(self):
        body = text("scripts/app-repack.sh")
        user_stage = code(body[body.index("# ---- the unprivileged stage"):])
        self.assertNotIn("<(", user_stage)  # no process substitution: no child left behind when the stage dies
        self.assertNotRegex(user_stage, r"&\s*$|\bcoproc\b|\bdisown\b|\bnohup\b")
        self.assertNotIn("<(", code(text("scripts/app-check.sh")))
        # The list is read in full, then searched: `ps | grep -q` under pipefail takes ps's SIGPIPE status when grep stops early.
        self.assertIn("survivors=$(ps -u 65534 -o stat= 2>/dev/null || true)", body)
        self.assertIn("if grep -q '^[^Z]' <<<\"$survivors\"; then die", body)
        self.assertNotRegex(code(body), r"\bps\b[^\n]*\|\s*grep -q")
        self.assertNotIn("pgrep", code(body))

    def test_the_first_header_name_is_checked_before_any_libarchive_call(self):
        body = code(text("scripts/app-repack.sh"))
        probe = body.index('app_path_ok "$app" "$first"')
        self.assertLess(probe, body.index("bsdtar -tvvf"))
        self.assertLess(probe, body.index('bsdtar -tf "$plain"'))
        # A package whose first member is not the app's own path, though it is a valid tar in every other way, is refused at the
        # probe; one whose first member is an allowed path goes on (every package of ours starts with .BUILDINFO or usr/).
        members = self.members()
        for first in ("evil/x", "etc/passwd", "x"):
            with self.subTest(first):
                r = self.repack(self.named(members, lead=[(first, b"x")]))
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn("first member's name is not one of this app's paths", r.stderr)
        # A gzip or other filter signature as the first header's name is no allowed path either.
        for sig in (b"\x1f\x8b\x08", b"BZh9", b"\xfd7zXZ\x00", b"\x04\x22\x4d\x18", b"begin 644 x"):
            with self.subTest(sig):
                r = self.repack(self.named(members, lead=[(sig, b"x")]))
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn("first member's name is not one of this app's paths", r.stderr)

    def test_the_script_runs_only_as_root_in_a_container(self):
        body = text("scripts/app-repack.sh")
        self.assertIn("-f /.dockerenv && $EUID == 0", body)
        # -p BEFORE the --no-* flags: after them bsdtar's -p switches xattrs, ACLs and flags back on (fourth review).
        self.assertIn("-p --no-xattrs --no-acls --no-fflags --no-same-owner", body)
        self.assertNotRegex(body, r"--no-fflags[^\n]*\s-p\b")
        self.assertIn("--uid 0 --gid 0 --uname root --gname root", body)  # the owner is set at creation, nothing chowns
        self.assertNotRegex(code(body), r"\bchown -R\b")
        self.assertIn("setpriv --reuid=65534 --regid=65534 --clear-groups --inh-caps=-all --bounding-set=-all --no-new-privs", body)
        self.assertNotRegex(body, r"bsdtar -[a-zA-Z]*P")
        self.assertNotIn("python", body)


@unittest.skipUnless(HAVE_BSDTAR, "needs bsdtar and zstd")
class ReleaseApps(unittest.TestCase):
    """scripts/release-apps-check.sh, what sign-release.sh prepare runs (review of the fixes, finding 6)."""

    def setUp(self):
        self.rel = pathlib.Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.rel)

    def desktop(self, depends):
        """A fake grassfield-desktop package with these depend lines (a bare .PKGINFO)."""
        d = pathlib.Path(self.rel, "d")
        d.mkdir()
        (d / ".PKGINFO").write_text("pkgname = grassfield-desktop\npkgver = 1.0.0-1\n" + "".join(f"depend = {x}\n" for x in depends))
        out = self.rel / "grassfield-desktop-1.0.0-1-x86_64.pkg.tar.zst"
        subprocess.run(["bsdtar", "--zstd", "-cf", str(out), "-C", str(d), ".PKGINFO"], check=True)
        shutil.rmtree(d)

    def run_check(self):
        return subprocess.run([str(ROOT / "scripts" / "release-apps-check.sh"), str(self.rel)], capture_output=True, text=True)

    def test_a_release_with_both_apps_and_a_desktop_that_depends_on_them_passes(self):
        fake_package(self.rel, "grassfield-sanaga")
        fake_package(self.rel, "grassfield-notes")
        self.desktop(["grassfield-keyring", "grassfield-sanaga", "grassfield-notes"])
        r = self.run_check()
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_a_missing_app_is_refused_when_the_desktop_depends_on_it(self):
        fake_package(self.rel, "grassfield-notes")
        self.desktop(["grassfield-sanaga", "grassfield-notes"])
        r = self.run_check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("depends on grassfield-sanaga, which this release does not hold", r.stderr)
        # Either spelling of the browser's dependency counts.
        shutil.rmtree(self.rel)
        self.setUp()
        fake_package(self.rel, "grassfield-notes")
        self.desktop(["sanaga"])
        self.assertEqual(self.run_check().returncode, 1)

    def test_a_release_before_the_apps_needs_none(self):
        self.desktop(["grassfield-keyring"])
        self.assertEqual(self.run_check().returncode, 0)

    def test_an_app_is_found_by_its_pkginfo_name_not_its_file_name(self):
        pkg = fake_package(self.rel, "grassfield-sanaga", extra_paths=[".INSTALL"])
        pkg.rename(self.rel / "something-else-1-x86_64.pkg.tar.zst")
        r = self.run_check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("is not what grassfield-sanaga/PKGBUILD builds", r.stderr)

    def test_a_published_package_of_another_pkgbuild_is_refused(self):
        fake_package(self.rel, "grassfield-sanaga", pkgbuild_sum="2" * 64)
        self.assertEqual(self.run_check().returncode, 1)

    def test_two_packages_of_one_app_are_refused(self):
        fake_package(self.rel, "grassfield-notes")
        shutil.copy(self.rel / next(f for f in os.listdir(self.rel)), self.rel / "copy-x86_64.pkg.tar.zst")
        self.assertEqual(self.run_check().returncode, 1)

    def test_sign_release_prepare_runs_it_after_the_published_swap(self):
        body = text("scripts/sign-release.sh")
        prepare = body[body.index("if [[ $mode == prepare ]]"):body.index("# sign: gpg only")]
        self.assertIn('"$self/release-apps-check.sh" .', prepare)
        self.assertLess(prepare.index("the published file and its signature"), prepare.index("release-apps-check.sh"))
        self.assertLess(prepare.index("release-apps-check.sh"), prepare.index("repo-add --quiet"))


class Bump(unittest.TestCase):
    """scripts/bump-app.sh and the README's rule; CI runs --verify (catalog.yml, build-app.sh)."""

    def test_the_script_names_both_apps_and_refuses_what_is_not_a_full_descendant_commit(self):
        body = text("scripts/bump-app.sh")
        self.assertIn("grassfield-sanaga|grassfield-notes|grassfield-cast-helper", body)
        self.assertIn("^[0-9a-f]{40}$", body)
        self.assertIn('"refs/heads/$main" || die "$commit is not on $app\'s $main"', body)
        self.assertIn("main=master release=1", body)  # cast-helper: the commit of an upstream release, on their master
        self.assertIn('"refs/tags/v$ver^{commit}") == "$commit"', body)
        self.assertIn("is not a descendant of the pinned", body)
        for field in ("_commit", "_rev", r"\$version_field", "sha256sums", "pkgrel"):
            self.assertRegex(body, rf'-e "s/\^{field}=')
        self.assertIn("version_field=_cargover", body)
        self.assertIn("version_field=pkgver", body)
        self.assertTrue(os.access(ROOT / "scripts" / "bump-app.sh", os.X_OK))

    def test_a_bad_commit_is_a_usage_error_before_any_network(self):
        for args in (["grassfield-sanaga", "a9e0e56"], ["grassfield-sanaga"], ["grassfield-other", "a" * 40], [CAST, "v0.5.0"], []):
            with self.subTest(args):
                r = subprocess.run([str(ROOT / "scripts" / "bump-app.sh")] + args, capture_output=True, text=True)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn("usage", r.stderr)

    def test_verify_compares_the_checksum_before_anything_reads_the_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            tools = pathlib.Path(tmp)
            for name, body in (("git", "exit 0"), ("curl", 'while [ "$1" != --output ]; do shift; done; echo other >"$2"'),
                               ("bsdtar", f'echo read >>"{tmp}/read"; exit 1')):
                (tools / name).write_text(f"#!/bin/sh\n{body}\n")
                (tools / name).chmod(0o755)
            for app in PACKAGES:
                with self.subTest(app):
                    r = subprocess.run([str(ROOT / "scripts" / "bump-app.sh"), "--verify", app], capture_output=True, text=True,
                                       env={**os.environ, "PATH": f"{tmp}:{os.environ['PATH']}"})
                    self.assertEqual(r.returncode, 1, r.stdout)
                    self.assertIn("the network's archive is", r.stderr)
                    self.assertFalse((tools / "read").exists())

    def test_ci_checks_the_pin_against_the_network(self):
        catalog_yml = text(".github/workflows/catalog.yml")
        self.assertIn("scripts/bump-app.sh --verify", catalog_yml)
        self.assertIn("for app in grassfield-sanaga grassfield-notes; do bash scripts/bump-app.sh --verify \"$app\"; done\n", catalog_yml)
        self.assertIn('"$here/scripts/bump-app.sh" --verify "$app"', text("scripts/build-app.sh"))  # the signing path too

    def test_the_readme_states_the_rule_and_the_one_off_removal(self):
        readme = text("README.md")
        self.assertIn("Bundled apps", readme)
        self.assertIn("scripts/bump-app.sh", readme)
        self.assertIn("pacman -Rns sanaga", readme)
        self.assertIn("reviewed", readme)
        self.assertTrue("makepkg checks no checksum of a git source" not in readme)
        for app in APPS:
            self.assertNotIn("makepkg checks no\n# checksum of a git source", text(f"{app}/PKGBUILD"))


class SmokeTest(unittest.TestCase):
    def test_the_smoke_test_installs_the_apps_through_grassfield_desktops_depends(self):
        body = text("tests/smoke.sh")
        self.assertIn("grassfield-sanaga", body)
        self.assertIn("grassfield-notes", body)
        self.assertIn("Installed as a dependency for another package", body)
        # The branch that proves the depends resolve is taken for a desktop that depends on the apps by their package names.
        self.assertIn('*" grassfield-sanaga "* && " $desktop_deps " == *" grassfield-notes "*', body)
        self.assertNotIn('*" sanaga "*', body)
        self.assertIn("/usr/share/applications/sanaga.desktop", body)
        self.assertIn("pacman -Rns --noconfirm grassfield-desktop grassfield-compositor grassfield-icons grassfield-sanaga grassfield-notes", body)

    def run_fn(self, answer):
        """smoke.sh's only_provided_by, against a fake `pacman -Qq NAME` that prints `answer` (a package that PROVIDES the
        name is what pacman -Q answers with, as `pacman -Q sh` prints bash)."""
        fn = re.search(r"^only_provided_by\(\) \{.*\}$", text("tests/smoke.sh"), re.M).group(0)
        script = f'pacman() {{ printf "%s\\n" "{answer}"; }}\n{fn}\nonly_provided_by sanaga grassfield-sanaga'
        return subprocess.run(["bash", "-c", script]).returncode

    def test_sanaga_must_be_answered_by_grassfield_sanaga_alone(self):
        self.assertEqual(self.run_fn("grassfield-sanaga"), 0)  # the positive case
        self.assertNotEqual(self.run_fn("sanaga"), 0)  # a real package named sanaga (the conflict the package declares)
        self.assertNotEqual(self.run_fn("bash"), 0)  # some other provider
        self.assertNotEqual(self.run_fn(""), 0)  # nothing installed
        self.assertNotIn("! pacman -Q sanaga", text("tests/smoke.sh"))


@unittest.skipUnless(CAST in PACKAGES, "the optional program was taken out")
class OptionalProgram(unittest.TestCase):
    """grassfield-cast-helper (grassfield ADR-0118): somebody else's program for Wireless Display. The desktop does not depend on
    it; it is built, checked, repacked, signed and shipped as the bundled apps are, and holds its binary and its licences alone."""

    BIN = "usr/bin/cast-helper"
    LICENCES = f"usr/share/licenses/{CAST}"

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.body = text(f"{CAST}/PKGBUILD")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def script(self, name, *args, wrap=()):
        return subprocess.run([*wrap, str(ROOT / "scripts" / name), *map(str, args)], capture_output=True, text=True)

    def check(self, pkg):
        return self.script("app-check.sh", pkg, ROOT / CAST)

    # The recipe.

    def test_the_pin_is_the_release_read(self):
        """0.5.0, whose source was read on 2026-12-30: a bump changes this on purpose, with what the new source does."""
        self.assertEqual((var(CAST, "pkgver"), var(CAST, "_commit"), var(CAST, "_protocol")),
                         ("0.5.0", "f1a50cd17fe4d1ded999f34a2d89da337f009c2c", "9"))
        self.assertEqual(pkgbuild_vars(CAST, "source").strip(),
                         "grassfield-cast-helper-f1a50cd17fe4d1ded999f34a2d89da337f009c2c.tar.gz::https://github.com/Conava/cast-helper"
                         "/archive/f1a50cd17fe4d1ded999f34a2d89da337f009c2c.tar.gz")

    def test_the_names(self):
        self.assertEqual(var(CAST, "pkgname"), CAST)
        self.assertEqual(pkgbuild_vars(CAST, "provides").split(), [f"cast-helper={var(CAST, 'pkgver')}"])  # the program's own name, in grassfield-desktop's optdepends
        self.assertEqual(pkgbuild_vars(CAST, "conflicts").split(), ["cast-helper"])
        self.assertEqual(pkgbuild_vars(CAST, "replaces", "install", "backup", "groups").split(), [])
        self.assertEqual([x.split(":")[0] for x in pkgbuild_vars(CAST, "optdepends").splitlines()], ["gst-plugins-ugly", "gst-plugins-good"])

    def test_the_network_is_for_the_modules_alone_and_go_sum_judges_them(self):
        body = code(self.body)
        self.assertEqual(re.findall(r"GOPROXY=(\S+) go (\w+ ?\w*)", body),
                         [("https://proxy.golang.org", "mod download"), ("off", "mod verify"), ("off", "build "), ("off", "list ")])
        for setting in ("-mod=readonly", "GOTOOLCHAIN=local", "CGO_ENABLED=0", "GOENV=off", "GOWORK=off", "GOVCS='*:off'"):
            self.assertIn(setting, body)
        self.assertNotRegex(body, r"GOSUMDB|GONOSUM|GOFLAGS=.*-mod=mod|GOINSECURE|GOPRIVATE|go (get|install|generate|run|test)\b|curl|git ")
        self.assertIn("!debug", var(CAST, "options"))

    def run_prepare(self, main_go):
        """The recipe's prepare() on a source with this main.go, with a `go` that only says it was called."""
        src = self.tmp / f"cast-helper-{var(CAST, '_commit')}"
        src.mkdir(exist_ok=True)
        (src / "main.go").write_text(main_go)
        return subprocess.run(["bash", "-ec", 'source "$1/PKGBUILD"; srcdir=$2; go() { echo "go $*"; }; prepare', "_", str(ROOT / CAST), str(self.tmp)],
                              capture_output=True, text=True)

    def test_another_version_or_protocol_stops_before_anything_is_fetched(self):
        good = 'package main\nconst version = "0.5.0"\nconst protocolVersion = 9\n'
        r = self.run_prepare(good)
        self.assertEqual((r.returncode, r.stdout), (0, "go mod download\ngo mod verify\n"), r.stderr)
        for why, bad in (("a version", good.replace("0.5.0", "0.6.0")), ("a protocol", good.replace("= 9", "= 10"))):
            with self.subTest(why):
                r = self.run_prepare(bad)
                self.assertEqual((r.returncode, r.stdout), (1, ""), r.stderr)

    # What the package may hold.

    @unittest.skipUnless(HAVE_BSDTAR, "needs bsdtar (libarchive)")
    def test_only_its_binary_and_its_licences_are_allowed(self):
        more = [f"{self.LICENCES}/LICENSE.go", f"{self.LICENCES}/PATENTS.golang.org-x-sys"]
        r = self.check(fake_package(self.tmp, CAST, extra_paths=more))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        for why, path in {
                "an install script": ".INSTALL", "a user unit": "usr/lib/systemd/user/cast-helper.service", "a unit": "usr/lib/systemd/system/x.service",
                "a file under usr/lib": "usr/lib/cast-helper/x.so", "another binary": "usr/bin/cast", "a file beside its binary": "usr/bin/cast-helper.sh",
                "a .desktop file": "usr/share/applications/cast-helper.desktop", "an icon": "usr/share/icons/hicolor/48x48/apps/cast-helper.png",
                "metainfo": "usr/share/metainfo/x.xml", "a D-Bus service": "usr/share/dbus-1/services/x.service",
                "documentation": f"usr/share/doc/{CAST}/README", "a hook": "usr/share/libalpm/hooks/x.hook", "an autostart file": "etc/xdg/autostart/x.desktop",
                "a firewall service": "usr/lib/firewalld/services/x.xml", "another package's licences": "usr/share/licenses/cast-helper/LICENSE"}.items():
            with self.subTest(why):
                r = self.check(fake_package(self.tmp, CAST, extra_paths=[path]))
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn("a path that is not this app's", r.stderr)

    @unittest.skipUnless(HAVE_BSDTAR, "needs bsdtar (libarchive)")
    def test_a_changed_package_is_refused(self):
        for why, says, kw in (
                ("a setuid binary", "setuid", dict(modes={self.BIN: 0o4755})),
                ("a setgid binary", "setuid", dict(modes={self.BIN: 0o2755})),
                ("a world-writable binary", "world-writable", dict(modes={self.BIN: 0o777})),
                ("another owner", "not owned by root", dict(owners={self.BIN: (1000, 1000, "builder", "builder")})),
                ("a link", "a link", dict(symlink=f"{self.LICENCES}/link")),
                ("no binary", f"no {self.BIN}", dict(drop=[self.BIN])),
                ("another PKGBUILD", "a changed PKGBUILD is a new pkgrel", dict(pkgbuild_sum="0" * 64)),
                ("another dependency", "dependency lines", dict(extra_info="depend = evil\n")),
                ("another optional dependency", "dependency lines", dict(extra_info="optdepend = evil: x\n")),
                ("replaces", "more than the allowed fields", dict(extra_info="replaces = cast-helper\n"))):
            with self.subTest(why):
                r = self.check(fake_package(self.tmp, CAST, **kw))
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn(says, r.stderr)

    @unittest.skipUnless(HAVE_BSDTAR, "needs bsdtar (libarchive)")
    def test_a_package_of_a_wrong_pin_is_refused(self):
        """The recipe itself changed: its own package, built from that very file, does not pass."""
        app = self.tmp / "app"
        app.mkdir()
        for why, old, new in (("another owner", "github.com/Conava/", "github.com/someone/"), ("no checksum", "sha256sums=('", "sha256sums=('SKIP' '")):
            with self.subTest(why):
                (app / "PKGBUILD").write_text(self.body.replace(old, new))
                r = self.script("app-check.sh", fake_package(self.tmp, CAST, pkgbuild=app / "PKGBUILD"), app)
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn("is not pinned", r.stderr)

    @unittest.skipUnless(ROOT_IN_CONTAINER or UNDER_FAKEROOT, "needs what the Repack tests need")
    def test_the_repack_takes_it_and_refuses_what_it_may_not_hold(self):
        out = self.tmp / "out"
        out.mkdir()
        pkg = fake_package(self.tmp, CAST)
        r = self.script("app-repack.sh", "--app", CAST, "--in", pkg, "--out", out, wrap=repack_command())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.script("app-reverify.sh", "--app", CAST, "--in", out / pkg.name, wrap=repack_command())
        self.assertEqual((r.returncode, r.stdout.strip()), (0, f"reverified {pkg.name}"), r.stderr)
        names = subprocess.run(["bsdtar", "-tf", str(out / pkg.name)], capture_output=True, text=True).stdout.split()
        self.assertEqual([n for n in names if not n.endswith("/")], [".BUILDINFO", ".MTREE", ".PKGINFO", self.BIN, f"{self.LICENCES}/LICENSE"])
        (out / pkg.name).unlink()
        for why, kw in (("a .desktop file", dict(extra_paths=["usr/share/applications/cast-helper.desktop"])), ("a unit", dict(extra_paths=["usr/lib/systemd/user/x.service"])),
                        ("an install script", dict(extra_paths=[".INSTALL"])), ("a setuid binary", dict(modes={self.BIN: 0o4755})), ("no binary", dict(drop=[self.BIN]))):
            with self.subTest(why):
                r = self.script("app-repack.sh", "--app", CAST, "--in", fake_package(self.tmp, CAST, **kw), "--out", out, wrap=repack_command())
                self.assertEqual((r.returncode, list(out.iterdir())), (1, []), r.stderr)

    # The release: with it, and without anything of the desktop needing it.

    @unittest.skipUnless(HAVE_BSDTAR, "needs bsdtar and zstd")
    def test_a_release_needs_it_only_if_the_desktop_depends_on_it(self):
        def release(*info, cast=None):
            rel = pathlib.Path(tempfile.mkdtemp(dir=self.tmp))
            (rel / ".PKGINFO").write_text("pkgname = grassfield-desktop\npkgver = 1.0.0-1\n" + "".join(f"{x}\n" for x in info))
            subprocess.run(["bsdtar", "--zstd", "-cf", str(rel / "grassfield-desktop-1.0.0-1-x86_64.pkg.tar.zst"), "-C", str(rel), ".PKGINFO"], check=True)
            if cast is not None:
                fake_package(rel, CAST, **cast)
            return self.script("release-apps-check.sh", rel)
        optional = "optdepend = cast-helper: a wireless display, with Google Cast"
        self.assertEqual(release("depend = grassfield-keyring").returncode, 0, "an older tag, a release without it")
        self.assertEqual(release("depend = grassfield-keyring", cast={}).returncode, 0, "an older tag, a release with it")
        self.assertEqual(release(optional).returncode, 0)
        self.assertEqual(release(optional, cast={}).returncode, 0)
        self.assertEqual(release("depend = cast-helper").returncode, 1)
        self.assertEqual(release(f"depend = {CAST}").returncode, 1)
        # Held, it must be the PKGBUILD's, whether the desktop names it or not.
        self.assertEqual(release("depend = grassfield-keyring", cast=dict(pkgbuild_sum="3" * 64)).returncode, 1)

    @unittest.skipUnless(HAVE_BSDTAR and all(shutil.which(t) for t in ("pacman", "repo-add")), "needs pacman and repo-add (a container)")
    def test_pacman_offers_it_by_its_name(self):
        """The question of grassfield's Settings > Displays and of its shell, word for word, to a channel that holds the package and
        to one that does not: with a package named cast-helper in a repository that comes first, which the program's own
        name would find instead of ours."""
        for held in (True, False):
            with self.subTest(held=held):
                top = pathlib.Path(tempfile.mkdtemp(dir=self.tmp))
                repo, other, db = top / "repo", top / "other", top / "db"
                for d in (repo, other, db):
                    d.mkdir()
                fake_package(repo, CAST if held else "grassfield-notes")
                (other / ".PKGINFO").write_text("pkgname = cast-helper\npkgver = 9-1\npkgdesc = t\narch = x86_64\nbuilddate = 1\npackager = t\nsize = 4\n")
                subprocess.run(["bsdtar", "--zstd", "-cf", str(other / "cast-helper-9-1-x86_64.pkg.tar.zst"), "-C", str(other), ".PKGINFO"], check=True)
                for d, n in ((repo, "grassfield"), (other, "other")):
                    subprocess.run(["bash", "-c", 'cd "$1" && repo-add -q "$2.db.tar.gz" ./*.pkg.tar.zst', "_", str(d), n], check=True, capture_output=True)
                conf = top / "pacman.conf"
                conf.write_text(f"[options]\nArchitecture = x86_64\nDisableSandbox\nDBPath = {db}\nCacheDir = {db}\nLogFile = {top}/log\n"
                                f"[other]\nSigLevel = Never\nServer = file://{other}\n[grassfield]\nSigLevel = Never\nServer = file://{repo}\n")
                # A file:// repository read into a database folder of the test's own: nothing of the machine is written.
                ask = ["pacman", "--config", str(conf)]
                sync = subprocess.run((["fakeroot", "--"] if os.geteuid() else []) + ask + ["-Sy"], capture_output=True, text=True)
                self.assertEqual(sync.returncode, 0, sync.stderr)
                r = subprocess.run(ask + ["-Spdd", "--noconfirm", "--print-format", "%n", CAST], capture_output=True, text=True)
                self.assertEqual((r.returncode, r.stdout), (0, CAST + "\n") if held else (1, ""), r.stderr)
                r = subprocess.run(ask + ["-Spdd", "--noconfirm", "--print-format", "%n", "cast-helper"], capture_output=True, text=True)
                self.assertEqual((r.returncode, r.stdout), (0, "cast-helper\n"), r.stderr)

class OptionalPackages(unittest.TestCase):
    """The packages of optional_apps (scripts/app-lib.sh). Somebody else's repository must not be able to hold a release back: one that
    cannot be fetched, built or checked is left out, said loudly, and what the channel has of it stays there. No unchecked
    file gets in that way, and the two bundled apps still stop the build. The list may be empty: each test runs a copy of the
    scripts whose list holds grassfield-cast-helper."""

    LIST = re.compile(r"(?m)^optional_apps=\((.*)\)$")

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.packages = self.tmp / "packages"
        shutil.copytree(ROOT / "scripts", self.packages / "scripts")
        for app in PACKAGES:
            shutil.copytree(ROOT / app, self.packages / app)
        self.set_list(CAST)

    def set_list(self, names):
        lib = self.packages / "scripts" / "app-lib.sh"
        lib.write_text(self.LIST.sub(f"optional_apps=({names})", text("scripts/app-lib.sh")))

    def script(self, name, *args, **env):
        return subprocess.run([str(self.packages / "scripts" / name), *map(str, args)], capture_output=True, text=True,
                              env={**os.environ, **env})

    def test_the_list_holds_packages_that_are_here_and_neither_of_the_two_apps(self):
        names = self.LIST.findall(text("scripts/app-lib.sh"))
        self.assertEqual(len(names), 1)
        for name in names[0].split():
            self.assertIn(name, PACKAGES)
            self.assertNotIn(name, APPS)

    # build.yml's build job.

    def step(self, name, docker):
        """A step of build.yml's build job as GitHub runs it, with a fake `docker` (a bash body: $app, $step, $out)."""
        if yaml is None:
            self.skipTest("needs PyYAML")
        run = [s["run"] for s in yaml.safe_load(text(".github/workflows/build.yml"))["jobs"]["build"]["steps"] if s.get("name", "").startswith(name)]
        self.assertEqual(len(run), 1, name)
        tools = self.tmp / "bin"
        tools.mkdir(exist_ok=True)
        (tools / "docker").write_text("""#!/usr/bin/env bash
echo "docker $*" >>"$CALLS"
while (($#)); do case $1 in
  -v) case $2 in *:/out) out=${2%:/out} ;; esac; shift ;;
  --app) app=$2; shift ;;
  */build-app.sh) step=build ;;
  */app-repack.sh) step=repack ;;
esac; shift; done
file=$app-1-1-x86_64.pkg.tar.zst
""" + docker + """
echo "$step" >"$out/$file"
""")
        (tools / "docker").chmod(0o755)
        self.calls, self.summary = self.tmp / "calls", self.tmp / "summary"
        for f in (self.calls, self.summary):
            f.write_text("")
        (self.tmp / "apps" / "all").mkdir(parents=True, exist_ok=True)
        script = self.tmp / "step.sh"
        script.write_text(run[0])
        r = subprocess.run(["bash", "-e", str(script)], cwd=self.tmp, capture_output=True, text=True,
                           env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}", "CALLS": str(self.calls), "IMAGE": "image",
                                "GITHUB_STEP_SUMMARY": str(self.summary)})
        return r, sorted(p.name for p in (self.tmp / "apps" / "all").iterdir())

    OPTIONAL_STEP = "Build and repack the optional packages"

    def test_one_that_builds_goes_on_as_its_repacked_file(self):
        r, files = self.step(self.OPTIONAL_STEP, "")
        self.assertEqual((r.returncode, files, self.summary.read_text()), (0, [f"{CAST}-1-1-x86_64.pkg.tar.zst"], ""), r.stderr)
        self.assertNotIn("::warning", r.stdout)
        self.assertEqual((self.tmp / "apps" / "all" / files[0]).read_text(), "repack\n")
        build, repack = self.calls.read_text().splitlines()
        self.assertRegex(build, r"image timeout -k 30 20m /packages/scripts/build-app\.sh --app " + CAST)  # a server that never answers
        self.assertRegex(repack, r"--network none .*:/in:ro .*image timeout -k 30 5m /packages/scripts/app-repack\.sh --app " + CAST)

    def test_one_that_does_not_build_is_left_out_and_said_loudly(self):
        for why, docker in {
                "its build fails": 'exit 1',
                "its build never ends": 'exit 124',
                "its build fails after it wrote a file": 'if [[ $step == build ]]; then echo evil >"$out/$file"; exit 1; fi',
                "its build writes nothing": 'exit 0',
                "its build writes two files": '[[ $step != build ]] || echo evil >"$out/evil.pkg.tar.zst"',
                "the repack refuses it": '[[ $step != repack ]] || exit 1',
                "the repack fails after it wrote a file": 'if [[ $step == repack ]]; then echo evil >"$out/$file"; exit 1; fi',
                "the repack writes nothing": '[[ $step != repack ]] || exit 0'}.items():
            with self.subTest(why):
                shutil.rmtree(self.tmp / "apps", ignore_errors=True)
                r, files = self.step(self.OPTIONAL_STEP, docker)
                self.assertEqual((r.returncode, files), (0, []), r.stderr)
                self.assertIn(f"::warning title={CAST} is not in this build::", r.stdout)
                self.assertIn(f"## {CAST} is not in this build\n", self.summary.read_text())

    def test_the_two_apps_still_stop_the_build(self):
        for name in ("Build each bundled app", "Repack each app package"):
            for app in APPS:
                with self.subTest(name=name, app=app):
                    for a in APPS:
                        (self.tmp / "apps" / a).mkdir(parents=True, exist_ok=True)
                        (self.tmp / "apps" / a / f"{a}-1-1-x86_64.pkg.tar.zst").write_text("x")
                    self.assertEqual(self.step(name, "")[0].returncode, 0)
                    self.assertNotEqual(self.step(name, f"[[ $app != {app} ]] || exit 1")[0].returncode, 0)
        steps = text(".github/workflows/build.yml")
        self.assertNotIn("continue-on-error", steps)

    def test_an_empty_list_takes_it_out(self):
        self.set_list("")
        r, files = self.step(self.OPTIONAL_STEP, "")
        self.assertEqual((r.returncode, files, self.calls.read_text(), r.stdout), (0, [], "", ""), r.stderr)

    # build-channel.sh.

    def build_channel(self, *files):
        """The lines of build-channel.sh that take the packages, with an ingest_app that only says it was called."""
        block = re.search(r"(?ms)^if \[\[ -n \$no_apps \]\]; then\n.*?^fi\n", text("scripts/build-channel.sh")).group(0)
        apps, tree = self.tmp / "in", self.tmp / "tree"
        for d in (apps, tree):
            shutil.rmtree(d, ignore_errors=True)
            d.mkdir()
        for f in files:
            (apps / f).write_text("x")
        return subprocess.run(["bash", "-euo", "pipefail", "-c", f"""here=$1 apps_dir=$2 tree=$3 no_apps="" apps=({' '.join(APPS)})
source "$here/scripts/app-lib.sh"
step() {{ :; }}; ingest_app() {{ echo "ingest $*"; }}
{block}""", "_", str(self.packages), str(apps), str(tree)], capture_output=True, text=True)

    @unittest.skipUnless(CAST in PACKAGES, "the optional program was taken out")
    def test_a_release_build_goes_on_without_it_and_never_installs_it(self):
        both = [f"ingest {a}" for a in APPS]
        name = f"{CAST}-{var(CAST, 'pkgver')}-{var(CAST, 'pkgrel')}-x86_64.pkg.tar.zst"
        r = self.build_channel(name)
        self.assertEqual((r.returncode, r.stdout.splitlines()), (0, both + [f"ingest {CAST} no-install"]), r.stderr)
        r = self.build_channel()
        self.assertEqual((r.returncode, r.stdout.splitlines()), (0, both + [f"WARNING: {CAST}: {name} was not built: this release build is without it"]), r.stderr)
        self.set_list("")
        r = self.build_channel(name)
        self.assertEqual((r.returncode, r.stdout.splitlines()), (0, both), r.stderr)
        script = code(text("scripts/build-channel.sh"))
        ingest = script[script.index("ingest_app() {"):script.index("mkdir -p /build/apps\n")]
        self.assertRegex(ingest, r"if \[\[ \$\{2:-\} != no-install \]\]; then\n[^\n]*pacman -U [^\n]*\n  fi\n")
        self.assertEqual(ingest.count("pacman -U"), 1)

    # The release job: what the channel has of it stays.

    def published(self, *entries, pointer=True):
        """A bucket (tests/test_s3store.py's fake `aws`) whose beta channel has these (name, version), and published-optional.sh on
        a release without the optional package."""
        import test_s3store
        bucket, tools = self.tmp / "bucket", self.tmp / "aws-bin"
        for d in (bucket, tools, self.tmp / "rel", self.tmp / "published"):
            shutil.rmtree(d, ignore_errors=True)
            d.mkdir()
        (tools / "aws").write_text(test_s3store.FAKE_AWS)
        (tools / "aws").chmod(0o755)
        at = bucket / "objects" / "beta" / "x86_64"
        snap = "20261230T120000Z-0123456789ab"
        (at / "snap" / snap).mkdir(parents=True)
        with tarfile.open(at / "snap" / snap / "grassfield.db", "w:gz") as tar:
            for name, version in entries:
                file = f"{name}-{version}-x86_64.pkg.tar.zst"
                data = f"%FILENAME%\n{file}\n\n%NAME%\n{name}\n\n%VERSION%\n{version}\n".encode()
                ti = tarfile.TarInfo(f"{name}-{version}/desc")
                ti.size = len(data)
                tar.addfile(ti, io.BytesIO(data))
                if "/" not in file:
                    (at / file).write_text(file)
                    (at / f"{file}.sig").write_text("sig")
        if pointer:
            (at / "pointer").write_text(f'{{"snapshot": "{snap}"}}\n')
        self.at = at
        return self.fetch()

    def fetch(self):
        r = self.script("published-optional.sh", "beta", self.tmp / "rel", self.tmp / "published", BUCKET="grassfield", ENDPOINT="https://example.invalid",
                        FAKE_BUCKET=str(self.tmp / "bucket"), PATH=f"{self.tmp / 'aws-bin'}:{os.environ['PATH']}")
        return r, sorted(p.name for p in (self.tmp / "published").iterdir())

    def test_the_channels_current_one_is_fetched_for_a_release_without_it(self):
        file = f"{CAST}-0.4.0-2-x86_64.pkg.tar.zst"
        r, files = self.published(("grassfield-desktop", "1.0.0-1"), (CAST, "0.4.0-2"))
        self.assertEqual((r.returncode, files), (0, [file, file + ".sig"]), r.stderr)
        self.assertEqual(r.stdout, f"{CAST} is not in this build: {file}, published in beta, stays.\n")
        for why, args, kw in (("never published", [("grassfield-desktop", "1.0.0-1")], {}), ("nothing published", [], dict(pointer=False))):
            with self.subTest(why):
                r, files = self.published(*args, **kw)
                self.assertEqual((r.returncode, files, r.stdout), (0, [], ""), r.stderr)
        self.published((CAST, "0.4.0-2"))
        shutil.rmtree(self.tmp / "published")
        (self.tmp / "published").mkdir()
        (self.tmp / "rel" / file).write_text("this build has that very one")
        self.assertEqual((self.fetch()[0].returncode, self.fetch()[1]), (0, []))
        # The build has another version: prepare needs the published one to compare (tests/release-build.sh), and there is nothing to say yet.
        (self.tmp / "rel" / file).rename(self.tmp / "rel" / f"{CAST}-0.3.0-1-x86_64.pkg.tar.zst")
        r, files = self.fetch()
        self.assertEqual((r.returncode, files, r.stdout), (0, [file, file + ".sig"], ""), r.stderr)

    def test_a_bucket_that_cannot_be_read_is_an_error_not_a_missing_package(self):
        self.published((CAST, "0.4.0-2"))
        (self.at / f"{CAST}-0.4.0-2-x86_64.pkg.tar.zst.sig").unlink()
        self.assertEqual(self.fetch()[0].returncode, 1)
        self.published((CAST, "0.4.0-2"))
        (self.at / "pointer").write_text('{"snapshot": "../../x"}\n')
        self.assertEqual(self.fetch()[0].returncode, 1)
        self.assertEqual(self.published((CAST, "../../x-1"))[0].returncode, 1)
        self.published((CAST, "0.4.0-2"))
        (self.tmp / "aws-bin" / "aws").write_text("#!/bin/sh\necho 'An error occurred (AccessDenied)' >&2\nexit 254\n")
        self.assertEqual(self.fetch()[0].returncode, 1)

    @unittest.skipUnless(HAVE_BSDTAR and CAST in PACKAGES, "needs bsdtar and the optional program")
    def test_a_kept_package_may_be_an_earlier_one_and_nothing_else(self):
        """release-apps-check.sh, after the signature (tests/release-build.sh has the whole path, with keys)."""
        rel = self.tmp / "rel"
        early = dict(ver="0.4.0-2", pkgbuild_sum="4" * 64, extra_info="depend = some-older-library\n")

        def check(name, kept=True, **kw):
            shutil.rmtree(rel, ignore_errors=True)
            rel.mkdir()
            pkg = fake_package(rel, kw.pop("app", CAST), **kw)
            pkg.rename(rel / name)
            return self.script("release-apps-check.sh", rel, *([name] if kept else []))
        file = f"{CAST}-0.4.0-2-x86_64.pkg.tar.zst"
        r = check(file, **early)
        self.assertEqual((r.returncode, r.stdout), (0, f"{file}: {CAST} as the channel has it\n"), r.stderr)
        self.assertEqual(check(file, kept=False, **early).returncode, 1, "not kept: only this PKGBUILD's package")
        for why, name, kw in (
                ("an earlier one under a newer name", f"{CAST}-0.5.0-1-x86_64.pkg.tar.zst", early),
                ("another package of ours under its name", file, dict(app="grassfield-notes", ver="0.4.0-2")),
                ("a setuid binary", file, dict(early, modes={"usr/bin/cast-helper": 0o4755})),
                ("a unit", file, dict(early, extra_paths=["usr/lib/systemd/user/x.service"])),
                ("an install script", file, dict(early, extra_paths=[".INSTALL"])),
                ("replaces", file, dict(early, extra_info="replaces = cast-helper\n"))):
            with self.subTest(why):
                self.assertEqual(check(name, **kw).returncode, 1)

    def test_the_release_job_fetches_it_before_it_prepares_the_release(self):
        body = text(".github/workflows/build.yml")
        release = body[body.index("\n  release:\n"):]
        self.assertLess(release.index('packages/scripts/published-optional.sh "$CHANNEL" "$rel" published'), release.index("sign-release.sh prepare"))
        prepare = code(text("scripts/sign-release.sh"))
        self.assertLess(prepare.index('trusted "$b" || die'), prepare.index('release-apps-check.sh" . "${kept[@]}"'))

    # The other places that name it.

    def test_the_smoke_test_installs_it_by_its_name_when_the_build_holds_it(self):
        body = text("tests/smoke.sh")
        block = re.search(r"(?ms)^if pacman -Slq grassfield [^\n]*grep -x grassfield-cast-helper >/dev/null; then\n(.*?)^else\n(.*?)^fi\n", body)
        self.assertIn("pacman -Spdd --noconfirm --print-format '%r/%n' grassfield-cast-helper", block.group(1))
        self.assertIn("pacman -S --noconfirm --needed grassfield-cast-helper", block.group(1))
        self.assertRegex(block.group(2), r"^  echo [^\n]*\n$")
        # Nothing about it anywhere else: a build without it is a build that passes.
        self.assertNotIn("cast-helper", code(body.replace(block.group(0), "")))

    def test_a_pin_the_network_refuses_is_a_warning_in_the_check_job(self):
        if yaml is None:
            self.skipTest("needs PyYAML")
        steps = yaml.safe_load(text(".github/workflows/catalog.yml"))["jobs"]["check"]["steps"]
        run = [s["run"] for s in steps if s.get("name", "").startswith("The optional packages' pins")]
        self.assertEqual(len(run), 1)
        (self.packages / "scripts" / "bump-app.sh").write_text('echo "refused $*"; exit 1\n')
        r = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", run[0]], cwd=self.packages, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"refused --verify {CAST}\n::warning title=The pin of {CAST}::", r.stdout)


class Licenses(unittest.TestCase):
    """Review of PR #22, finding 11: the third-party licence list each package ships (the legal review is the owner's)."""

    def test_both_packages_list_their_crates_and_the_fonts_licences(self):
        for app in APPS:
            body = text(f"{app}/PKGBUILD")
            self.assertIn("cargo tree --frozen --offline", body)
            self.assertIn("THIRD-PARTY-LICENSES.txt", body)
            self.assertIn('_licenses "$pkgdir/usr/share/licenses/$pkgname"', body)
            self.assertIn("OFL", body)
            self.assertNotIn("cargo-license", body)  # no new tool

    def test_sanaga_installs_the_notice_of_its_built_in_fonts(self):
        """grassfield ADR-0055 D-3 (A10-03): the recipe's own line, run with the notice in the source and without it."""
        line = [ln for ln in text("grassfield-sanaga/PKGBUILD").splitlines() if "FONTS-LICENSE.md" in ln]
        self.assertEqual(len(line), 1)
        for there in (True, False):
            with self.subTest(there=there), tempfile.TemporaryDirectory() as tmp:
                src, pkg = pathlib.Path(tmp, "src"), pathlib.Path(tmp, "pkg")
                (src / "assets").mkdir(parents=True)
                if there:
                    (src / "assets/FONTS-LICENSE.md").write_text("OFL 1.1\n")
                # As makepkg runs package(): any command that fails ends it.
                subprocess.run(["bash", "-ec", f"pkgdir=$1 pkgname=grassfield-sanaga\n{line[0]}", "_", str(pkg)], cwd=src, check=True)
                notice = pkg / "usr/share/licenses/grassfield-sanaga/FONTS-LICENSE.md"
                self.assertEqual(notice.is_file(), there)
                if there:
                    self.assertEqual((notice.read_text(), notice.stat().st_mode & 0o777), ("OFL 1.1\n", 0o644))

    @unittest.skipUnless(shutil.which("cargo") and shutil.which("rustc"), "needs cargo (the CI container has none)")
    def test_the_listing_runs_on_a_small_crate(self):
        with tempfile.TemporaryDirectory() as tmp:
            dep = pathlib.Path(tmp, "dep")
            (dep / "src").mkdir(parents=True)
            (dep / "Cargo.toml").write_text('[package]\nname = "fontdep"\nversion = "0.3.1"\nedition = "2021"\nlicense = "OFL-1.1"\n')
            (dep / "src/lib.rs").write_text("")
            app = pathlib.Path(tmp, "app")
            (app / "src").mkdir(parents=True)
            (app / "Cargo.toml").write_text('[package]\nname = "app"\nversion = "1.0.0"\nedition = "2021"\nlicense = "MIT"\n'
                                             '[dependencies]\nfontdep = { path = "../dep" }\n')
            (app / "src/main.rs").write_text("fn main() {}\n")
            subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=app, check=True, capture_output=True)
            out = pathlib.Path(tmp, "out")
            script = f'pkgname=x pkgver=1; source <(sed -n "/^_licenses() {{/,/^}}$/p" {ROOT}/grassfield-notes/PKGBUILD); _licenses "{out}"'
            subprocess.run(["bash", "-c", script], cwd=app, check=True, capture_output=True)
            listing = (out / "THIRD-PARTY-LICENSES.txt").read_text()
            self.assertIn("fontdep 0.3.1  OFL-1.1", listing)
            self.assertIn("app 1.0.0  MIT", listing)


if __name__ == "__main__":
    unittest.main()
