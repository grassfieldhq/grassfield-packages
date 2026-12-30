#!/usr/bin/env bash
# The release build's pieces with small fake packages (grassfield ADR-0033 b.7, g; ADR-0037 g): notes.py's earlier
# releases from the tags, sign-release.sh, tools/publish.py on a signed release build (its own tests are
# tests/test_publish.py) and check-tree.sh (--keyring, and --trusted as a client checks it). The real packages are
# build-channel.sh's, tested by e2e.sh. Runs itself in a throwaway archlinux:base container (git, vercmp, repo-add,
# throwaway keys made there and gone with it). Exit 0 all PASS (or SKIP without docker, outside CI), 1 a FAIL.
set -u
IMAGE=archlinux:base@sha256:52dfbd5afb23a220d5ee92dafcb4c788d96c026ed04179890c23adef4c897fa0
if [[ ${1:-} != --inside ]]; then
  here=$(cd "$(dirname "$0")/.." && pwd)
  if ! { command -v docker >/dev/null && docker info >/dev/null 2>&1; }; then
    [[ -z ${CI:-} ]] || { echo "FAIL: no docker daemon in CI: the test did not run"; exit 1; }
    echo "SKIP: no docker daemon"; exit 0
  fi
  args=(--rm --network host -v "$here:/p:ro")
  [[ -n ${GRASSFIELD_TEST_CA:-} ]] && args+=(-v "$(realpath "$GRASSFIELD_TEST_CA"):/etc/ssl/certs/ca-certificates.crt:ro")
  for v in HTTPS_PROXY https_proxy HTTP_PROXY http_proxy NO_PROXY no_proxy; do [[ -n ${!v:-} ]] && args+=(-e "$v"); done
  exec docker run "${args[@]}" "$IMAGE" bash /p/tests/release-build.sh --inside
fi
[[ -f /.dockerenv && $EUID == 0 ]] || { echo "refused: runs only inside a throwaway container"; exit 2; }
fails=0 checks=0
expect() { local d=$1; shift; checks=$((checks + 1)); if "$@"; then echo "PASS: $d"; else echo "FAIL: $d"; fails=$((fails + 1)); fi; }
install -m644 /p/build/pacman.conf /etc/pacman.conf
{ pacman-key --init && pacman-key --populate archlinux && /p/scripts/omarchy-trust.sh &&
  pacman -Syu --noconfirm --needed git python diffutils; } >/tmp/setup.log 2>&1 ||
  { tail -n 20 /tmp/setup.log; exit 1; }

echo "== notes.py: the channel's earlier releases from the tags"
g=/w/gf
mkdir -p "$g/packaging/arch" "$g/packaging/release-notes" && cd "$g" && git init -q && git config user.name t && git config user.email t@grassfield.invalid
printf 'pkgver=x\npkgrel=${GRASSFIELD_PKGREL:-3}\n' >packaging/arch/PKGBUILD
rel() { # VERSION [no-notes]
  if [[ -z ${2:-} ]]; then
    printf '%s: what changed.\n' "$1" >"packaging/release-notes/$1.en.txt"
    printf '%s : ce qui a changé.\n' "$1" >"packaging/release-notes/$1.fr.txt"
  fi
  echo "$1" >VERSION && git add -A && git commit -qm "$1" && git tag "v$1"
}
rel 1.0.0 && rel 1.0.1-rc1 && rel 1.0.1 && rel 1.0.2 no-notes && rel 1.1.0-beta1 && git tag not-a-release
notes() { # channel version args... -> the versions it lists
  python3 -I /p/scripts/notes.py --channel "$1" --version "$2" --date 2026-10-27 "${@:3}" --history "$g" |
    python3 -I -c 'import json, sys; d = json.load(sys.stdin); print(" ".join(r["version"] for r in d["releases"]), d["releases"][-1]["date"], d["releases"][-1]["notes"].get("fr", ""))'
}
out=$(notes stable 1.0.1-3 --en packaging/release-notes/1.0.1.en.txt)
expect "stable 1.0.1-3: itself and 1.0.0, not the rc, the beta or later tags ($out)" test "${out%% 20*}" == "1.0.1-3 1.0.0-3"
expect "... an earlier release keeps its date and its French text" grep -Eq ' 20[0-9]{2}-[0-9]{2}-[0-9]{2} 1\.0\.0 : ce qui a changé\.$' <<<"$out"
out=$(notes beta 1.1.0beta1-3 --en packaging/release-notes/1.1.0-beta1.en.txt)
expect "beta 1.1.0beta1-3: every earlier release, newest first, 1.0.2 without notes left out ($out)" \
  test "${out%% 20*}" == "1.1.0beta1-3 1.0.1-3 1.0.1rc1-3 1.0.0-3"
out=$(notes stable 1.0.1-4 --rebuilt-for 0.56.3)
expect "a pkgrel rebuild 1.0.1-4: its 'Rebuilt for' note, then 1.0.1-3's own ($out)" test "${out%% 20*}" == "1.0.1-4 1.0.1-3 1.0.0-3"
printf 'pkgver=x\n' >packaging/arch/PKGBUILD && printf '1.2.0\n' >packaging/release-notes/1.2.0.en.txt
git add -A && git commit -qm 'no pkgrel' && git tag v1.2.0
python3 -I /p/scripts/notes.py --channel stable --version 1.3.0-1 --date 2026-10-27 --en packaging/release-notes/1.0.0.en.txt \
  --history "$g" >/dev/null 2>/tmp/err; rc=$?
expect "a tag whose pkgrel cannot be read is an error, not a silent gap" test "$rc:$(cat /tmp/err)" == "1:notes.py: cannot read the pkgrel of v1.2.0's packaging/arch/PKGBUILD" ||
  cat /tmp/err

echo "== sign-release.sh and check-tree.sh on a release build"
mkkey() {
  mkdir -p -m 700 "/root/keys/$1"
  gpg --homedir "/root/keys/$1" --batch --pinentry-mode loopback --passphrase '' --quick-gen-key "t $1 <$1@grassfield.invalid>" ed25519 sign 1d 2>/dev/null
  gpg --homedir "/root/keys/$1" --with-colons --list-keys 2>/dev/null | awk -F: '$1=="fpr"{print $10; exit}'
}
K1=$(mkkey k1) K2=$(mkkey k2)
gpg --homedir /root/keys/k2 --export "$K2" >/w/k2.gpg
sig() { gpg --homedir "/root/keys/$1" --batch --detach-sign --no-armor --yes -o "$2.sig" "$2" 2>/dev/null; }
mkpkg() { # dir name version [keyring folder: a grassfield-keyring of it, as makepkg builds one] [an extra .PKGINFO line]
  # A grassfield-desktop depends on grassfield-keyring (grassfield ADR-0033 O22), unless the extra line is "no-depends".
  local d meta=(.PKGINFO) extra=${5:-}; d=$(mktemp -d)
  if [[ $2 == grassfield-desktop && $extra != no-depends ]]; then extra="depend = grassfield-keyring${extra:+$'\n'$extra}"; fi
  [[ $extra != no-depends ]] || extra=
  if [[ -n ${4:-} ]]; then
    mkdir -p "$d/usr/share/grassfield/pacman-keyring"
    cp "$4"/grassfield.gpg "$4"/grassfield-trusted "$4"/grassfield-revoked "$d/usr/share/grassfield/pacman-keyring/"
    cp "$4/grassfield-keyring.install" "$d/.INSTALL" && : >"$d/.BUILDINFO" && : >"$d/.MTREE"
    meta+=(.INSTALL .BUILDINFO .MTREE)
  else
    mkdir -p "$d/usr/share/$2" && echo "$2 $3" >"$d/usr/share/$2/v"
  fi
  printf 'pkgname = %s\npkgbase = %s\npkgver = %s\npkgdesc = test\nbuilddate = %s\npackager = test\nsize = 4\narch = any\nlicense = MIT\n%s' \
    "$2" "$2" "$3" "$RANDOM" "${extra:+$extra$'\n'}" >"$d/.PKGINFO"
  (cd "$d" && bsdtar --zstd -cf "$1/$2-$3-any.pkg.tar.zst" "${meta[@]}" usr)
}
mkkr() { # dir: a keyring/ folder (this repository's PKGBUILD and install script) for the files written in it
  mkdir -p "$1" && cp /p/keyring/PKGBUILD /p/keyring/grassfield-keyring.install "$1/"
}
KV=$(sed -n 's/^pkgver=//p' /p/keyring/PKGBUILD)-$(sed -n 's/^pkgrel=//p' /p/keyring/PKGBUILD)   # keyring/'s version
r=/w/tree/releases/stable/1.0.1-3 pub=/w/published
mkdir -p "$r" "$pub"
mkkr /w/kr-k2 && gpg --homedir /root/keys/k2 --export "$K2" >/w/kr-k2/grassfield.gpg && echo "$K2:4:" >/w/kr-k2/grassfield-trusted && : >/w/kr-k2/grassfield-revoked
mkpkg "$r" grassfield-desktop 1.0.1-3 && mkpkg "$r" grassfield-keyring "$KV" /w/kr-k2 && mkpkg "$pub" grassfield-keyring "$KV" /w/kr-k2
for f in "$r"/*.pkg.tar.zst; do sig k1 "$f"; done
sig k2 "$pub/grassfield-keyring-$KV-any.pkg.tar.zst"
mkdir -p /tmp/db && (cd "$r" && repo-add -q /tmp/db/grassfield.db.tar.gz ./*.pkg.tar.zst >/dev/null)
cp -L /tmp/db/grassfield.db.tar.gz "$r/grassfield.db" && cp -L /tmp/db/grassfield.files.tar.gz "$r/grassfield.files"
python3 -I /p/scripts/notes.py --channel stable --version 1.0.1-3 --date 2026-10-27 --en "$g/packaging/release-notes/1.0.1.en.txt" >"$r/grassfield-notes.json"
for f in grassfield.db grassfield.files grassfield-notes.json; do sig k1 "$r/$f"; done
cp -r /w/tree /w/tree.k1
/p/scripts/sign-release.sh prepare --release "$r" --keyring /w/kr-k2 --published "$pub" >/tmp/sign.log 2>&1; rc=$?
expect "sign-release.sh prepare (no key: published packages, keyring/ compared, repo-add) -> exit 0" test "$rc" == 0 || cat /tmp/sign.log
expect "... grassfield-keyring is the published file, with its signature" \
  cmp -s "$r/grassfield-keyring-$KV-any.pkg.tar.zst" "$pub/grassfield-keyring-$KV-any.pkg.tar.zst"
expect "... the signatures sign must make removed, the published one kept" \
  test "$(cd "$r" && ls ./*.sig | tr '\n' ' ')" == "./grassfield-keyring-$KV-any.pkg.tar.zst.sig "
/p/scripts/sign-release.sh sign --release "$r" --gnupghome /root/keys/k2 --key "$K2" >/tmp/sign.log 2>&1; rc=$?
expect "sign-release.sh sign (gpg only) -> exit 0, 4 files signed (the desktop package, the database, its files, the notes)" \
  test "$rc:$(grep -c ': signed$' /tmp/sign.log)" == "0:4" || cat /tmp/sign.log
expect "... the release build passes check-tree.sh with K2 alone (every signature, the database's SHA-256)" \
  /p/scripts/check-tree.sh --tree /w/tree --keyring /w/k2.gpg
expect "... and check-tree.sh --trusted --keyring-src: K2 trusted by the keyring it ships, that keyring keyring/'s, nothing else in the folder" \
  /p/scripts/check-tree.sh --tree /w/tree --trusted --keyring-src /w/kr-k2

echo "== tools/publish.py publishes the signed release build"
store=/w/store
out=$(python3 -I /p/tools/publish.py --store "$store" --channel stable --releases /w/tree/releases/stable --keyring-dir /w/kr-k2 2>&1); rc=$?
expect "tools/publish.py --releases -> exit 0 ($out)" test "$rc" == 0
id=$(python3 -I /p/scripts/snapshot.py current "$store/stable/x86_64")
expect "its pointer {\"snapshot\": \"$id\"} and manifest (release 1.0.1-3, 6 files)" \
  test "$(python3 -I -c 'import json, sys; m = json.load(open(sys.argv[1])); print(m["release"], len(m["files"]))' "$store/stable/x86_64/snap/$id/manifest.json")" == "1.0.1-3 6"
expect "check-tree.sh --trusted on the published channel (manifest, signatures, SHA-256)" /p/scripts/check-tree.sh --tree "$store" --trusted
echo tampered >>"$store/stable/x86_64/snap/$id/grassfield-notes.json"
/p/scripts/check-tree.sh --tree "$store" --trusted >/tmp/check.log 2>&1; rc=$?
expect "a snapshot file that is not the one its manifest records -> exit 1 ($(grep -m1 FAIL /tmp/check.log))" test "$rc" == 1

echo "== an optional package the next release could not build stays in the channel (scripts/app-lib.sh, optional_apps)"
# The scripts as they are, with one name in the list whatever it holds today.
mkdir -p /w/p && cp -r /p/scripts /p/tools /p/keyring /w/p/
sed -i 's/^optional_apps=(.*)$/optional_apps=(grassfield-cast-helper)/' /w/p/scripts/app-lib.sh
mkdir -p /w/p/grassfield-cast-helper && c0=$(printf '%040d' 0)
cat >/w/p/grassfield-cast-helper/PKGBUILD <<EOF
_commit=$c0
pkgname=grassfield-cast-helper pkgver=9.9.9 pkgrel=1 arch=(x86_64)
source=("grassfield-cast-helper-$c0.tar.gz::https://github.com/Conava/cast-helper/archive/$c0.tar.gz")
sha256sums=('$(printf '%064d' 0)')
EOF
mkcast() { # dir version [pkgname]: a grassfield-cast-helper of an earlier PKGBUILD than the one above
  local d; d=$(mktemp -d); chmod 755 "$d"
  mkdir -p "$d/usr/bin" && echo "$2" >"$d/usr/bin/cast-helper" && chmod 755 "$d/usr/bin/cast-helper" && : >"$d/.BUILDINFO" && : >"$d/.MTREE"
  printf 'pkgname = %s\npkgver = %s\npkgdesc = test\nbuilddate = 1\npackager = test\nsize = 4\narch = x86_64\nlicense = MIT\nprovides = cast-helper\n' \
    "${3:-grassfield-cast-helper}" "$2" >"$d/.PKGINFO"
  (cd "$d" && bsdtar --uid 0 --gid 0 --uname root --gname root --zstd -cf "$1/grassfield-cast-helper-$2-x86_64.pkg.tar.zst" .PKGINFO .BUILDINFO .MTREE usr)
}
mkrel() { # version: a release build of it without the optional package, in /w/opt
  local d=/w/opt/releases/stable/$1; mkdir -p "$d"
  mkpkg "$d" grassfield-desktop "$1" && cp /w/published/grassfield-keyring-* "$d/" && : >"$d/grassfield.db" && : >"$d/grassfield.files"
  python3 -I /p/scripts/notes.py --channel stable --version "$1" --date 2026-10-27 --en "$g/packaging/release-notes/1.0.1.en.txt" >"$d/grassfield-notes.json"
}
prep() { /w/p/scripts/sign-release.sh prepare --release "/w/opt/releases/stable/$1" --keyring /w/kr-k2 --published "$2" >/tmp/prep.log 2>&1; }
finish() { # version: signed, checked as a client would, published
  /w/p/scripts/sign-release.sh sign --release "/w/opt/releases/stable/$1" --gnupghome /root/keys/k2 --key "$K2" >/tmp/sign.log 2>&1 &&
    /w/p/scripts/check-tree.sh --tree /w/opt --trusted --keyring-src /w/kr-k2 >/tmp/check.log 2>&1 &&
    python3 -I /w/p/tools/publish.py --store /w/opt-store --channel stable --releases /w/opt/releases/stable --keyring-dir /w/kr-k2 >/tmp/pub.log 2>&1
}
holds() { # the optional package's version in the published channel's database, or nothing
  bsdtar -xOf "/w/opt-store/stable/x86_64/snap/$(python3 -I /p/scripts/snapshot.py current /w/opt-store/stable/x86_64)/grassfield.db" 2>/dev/null |
    awk '/^%NAME%$/ { getline n } /^%VERSION%$/ { getline; if (n == "grassfield-cast-helper") print }'
}
mkrel 1.0.1-3 && mkdir -p /w/pub-opt && cp /w/published/* /w/pub-opt/ && mkcast /w/pub-opt 0.4.0-2 && sig k2 /w/pub-opt/grassfield-cast-helper-0.4.0-2-x86_64.pkg.tar.zst
prep 1.0.1-3 /w/pub-opt && finish 1.0.1-3; rc=$?
expect "a release that has it (0.4.0-2) is published ($(holds))" test "$rc:$(holds)" == 0:0.4.0-2 || cat /tmp/sign.log /tmp/check.log /tmp/pub.log
mkrel 1.0.2-1 && prep 1.0.2-1 /w/pub-opt && finish 1.0.2-1; rc=$?
expect "the next release has none: prepare puts the published one in it, the same file and signature; it is published and still offers 0.4.0-2" \
  bash -c "test $rc:$(holds) == 0:0.4.0-2 && cmp /w/pub-opt/grassfield-cast-helper-0.4.0-2-x86_64.pkg.tar.zst /w/opt/releases/stable/1.0.2-1/grassfield-cast-helper-0.4.0-2-x86_64.pkg.tar.zst &&
    cmp /w/pub-opt/grassfield-cast-helper-0.4.0-2-x86_64.pkg.tar.zst.sig /w/opt/releases/stable/1.0.2-1/grassfield-cast-helper-0.4.0-2-x86_64.pkg.tar.zst.sig" ||
  cat /tmp/sign.log /tmp/check.log /tmp/pub.log
# A bump published, then undone in git: the build's own is older (its own published file, never replaced, is there too, as build.yml fetches it).
mkdir -p /w/pub-back && cp /w/pub-opt/* /w/pub-back/ && mkcast /w/pub-back 0.3.0-1 && sig k2 /w/pub-back/grassfield-cast-helper-0.3.0-1-x86_64.pkg.tar.zst
mkrel 1.0.2-2 && mkcast /w/opt/releases/stable/1.0.2-2 0.3.0-1 && : >/w/opt/releases/stable/1.0.2-2/grassfield-cast-helper-0.3.0-1-x86_64.pkg.tar.zst.sig
prep 1.0.2-2 /w/pub-back && finish 1.0.2-2; rc=$?
expect "a release whose own is older (0.3.0-1): it is taken out with a warning, the channel keeps 0.4.0-2 ($(holds))" \
  bash -c "test $rc:$(holds) == 0:0.4.0-2 && ! ls /w/opt/releases/stable/1.0.2-2/grassfield-cast-helper-0.3.0-1-* 2>/dev/null &&
    grep -q '^::warning title=grassfield-cast-helper goes back in this build::' /tmp/prep.log" || cat /tmp/prep.log /tmp/sign.log /tmp/check.log /tmp/pub.log
# A bump: the build's own is newer and stays. (Only that choice is looked at: this small fake is not what the PKGBUILD above builds.)
mkrel 1.0.2-3 && mkcast /w/opt/releases/stable/1.0.2-3 9.9.9-1
prep 1.0.2-3 /w/pub-opt; rc=$?
expect "a release whose own is newer (9.9.9-1): prepare does not put 0.4.0-2 back" bash -c "! ls /w/opt/releases/stable/1.0.2-3/grassfield-cast-helper-0.4.0-2-* 2>/dev/null &&
  ls /w/opt/releases/stable/1.0.2-3/grassfield-cast-helper-9.9.9-1-x86_64.pkg.tar.zst >/dev/null && ! grep -q '::warning' /tmp/prep.log"
rm -r /w/opt/releases/stable/1.0.2-3
refuse() { # why, the --published folder: prepare refuses, and the reason
  mkrel 1.0.3-1; prep 1.0.3-1 "$2"; rc=$?
  expect "prepare refuses $1 -> exit 1 ($(tail -n 1 /tmp/prep.log))" test "$rc" == 1; rm -r /w/opt/releases/stable/1.0.3-1
}
for w in unsigned k1 other setuid; do mkdir -p "/w/pub-$w" && cp /w/published/* "/w/pub-$w/"; done
mkcast /w/pub-unsigned 0.4.0-2 && refuse "one without its signature" /w/pub-unsigned
mkcast /w/pub-k1 0.4.0-2 && sig k1 /w/pub-k1/grassfield-cast-helper-0.4.0-2-x86_64.pkg.tar.zst && refuse "one signed by a key keyring/ does not trust" /w/pub-k1
mkcast /w/pub-other 0.4.0-2 grassfield-desktop && sig k2 /w/pub-other/grassfield-cast-helper-0.4.0-2-x86_64.pkg.tar.zst && refuse "another signed package under its name" /w/pub-other
mkcast /w/pub-setuid 0.4.0-2 && (cd /w/pub-setuid && mkdir x && bsdtar -xpf grassfield-cast-helper-*.zst -C x && chmod 4755 x/usr/bin/cast-helper &&
  bsdtar --zstd -cf grassfield-cast-helper-0.4.0-2-x86_64.pkg.tar.zst -C x .PKGINFO .BUILDINFO .MTREE usr && rm -r x)
sig k2 /w/pub-setuid/grassfield-cast-helper-0.4.0-2-x86_64.pkg.tar.zst && refuse "a signed one with a setuid binary" /w/pub-setuid
sed -i 's/^optional_apps=(.*)$/optional_apps=()/' /w/p/scripts/app-lib.sh
mkrel 1.0.4-1 && prep 1.0.4-1 /w/pub-opt && finish 1.0.4-1; rc=$?
expect "its name out of the list: the next release is published without it" test "$rc:$(holds)" == 0: || cat /tmp/sign.log /tmp/check.log /tmp/pub.log

echo "== check-tree.sh --trusted refuses a key its grassfield-keyring does not trust"
trusted_case() { # trusted-list revoked-list [no-depends] -> check-tree --trusted's exit code on a release build signed by K2
  local t=/w/t-$RANDOM k=/w/kr-$RANDOM
  mkdir -p "$t/releases/beta/1.0.1-3" && mkkr "$k"
  gpg --homedir /root/keys/k2 --export "$K2" >"$k/grassfield.gpg" && gpg --homedir /root/keys/k1 --export "$K1" >>"$k/grassfield.gpg"
  printf '%s' "$1" >"$k/grassfield-trusted" && printf '%s' "$2" >"$k/grassfield-revoked"
  mkpkg "$t/releases/beta/1.0.1-3" grassfield-desktop 1.0.1-3 "" "${3:-}" && mkpkg "$t/releases/beta/1.0.1-3" grassfield-keyring "$KV" "$k"
  (cd "$t/releases/beta/1.0.1-3" && for f in ./*.pkg.tar.zst; do sig k2 "$f"; done && rm -f /tmp/db/* &&
    repo-add -q /tmp/db/grassfield.db.tar.gz ./*.pkg.tar.zst >/dev/null && cp -L /tmp/db/grassfield.db.tar.gz grassfield.db &&
    cp -L /tmp/db/grassfield.files.tar.gz grassfield.files &&
    python3 -I /p/scripts/notes.py --channel beta --version 1.0.1-3 --date 2026-10-27 --en "$g/packaging/release-notes/1.0.1.en.txt" >grassfield-notes.json &&
    for f in grassfield.db grassfield.files grassfield-notes.json; do sig k2 "$f"; done)
  /p/scripts/check-tree.sh --tree "$t" --trusted >/tmp/check.log 2>&1
}
trusted_case "$K1:4:"$'\n' ""; rc=$?
expect "signed by K2, its keyring trusts K1 only -> exit 1 ($(grep -m1 FAIL /tmp/check.log))" test "$rc" == 1
trusted_case "$K2:4:"$'\n' "$K2"$'\n'; rc=$?
expect "signed by K2, trusted but also revoked -> exit 1" test "$rc" == 1
trusted_case "$K2:4:"$'\n' ""; rc=$?
expect "signed by K2, trusted -> exit 0" test "$rc" == 0
trusted_case "$K2:4:"$'\n' "" no-depends; rc=$?
expect "signed by K2, trusted, but its grassfield-desktop does not depend on grassfield-keyring (O22) -> exit 1 ($(grep -m1 FAIL /tmp/check.log))" \
  test "$rc:$(grep -c 'does not depend on grassfield-keyring' /tmp/check.log)" == 1:1

echo "== keyring/grassfield-keyring.install: pre_remove deletes every key of its trusted list"
ir=/w/install-root && mkdir -p "$ir/usr/bin" "$ir/usr/share/grassfield/pacman-keyring"
printf '#!/bin/sh\necho "$*" >>/w/pacman-key.log\n' >"$ir/usr/bin/pacman-key" && chmod 755 "$ir/usr/bin/pacman-key"
# Two keys, the last line without its newline (as an editor or `printf` may leave it); pacman runs scriptlets from /.
printf '%s:4:\n%s:4:' "$K1" "$K2" >"$ir/usr/share/grassfield/pacman-keyring/grassfield-trusted"
(cd "$ir" && bash -c '. /p/keyring/grassfield-keyring.install && pre_remove'); rc=$?
expect "pre_remove -> exit $rc, both keys deleted, the last line without its newline too ($(grep -c '^--delete' /w/pacman-key.log) deletes)" \
  test "$rc:$(grep '^--delete' /w/pacman-key.log | tr '\n' ' ')" == "0:--delete $K1 --delete $K2 "
mkdir -p /w/pub.k1 && cp "$r"/grassfield-keyring-*.pkg.tar.zst /w/pub.k1/ && sig k1 /w/pub.k1/grassfield-keyring-$KV-any.pkg.tar.zst
cp -r /w/tree.k1 /w/tree.k1b
/p/scripts/sign-release.sh prepare --release /w/tree.k1/releases/stable/1.0.1-3 --keyring /w/kr-k2 --published /w/pub.k1 >/tmp/sign.log 2>&1; rc=$?
expect "prepare: a published package not signed by a key keyring/ trusts -> exit 1 ($(tail -n 1 /tmp/sign.log))" test "$rc" == 1

echo "== review minor 2: the keyring a release ships is keyring/'s, byte for byte"
mkdir -p /w/kr-more && cp /w/kr-k2/* /w/kr-more/ && gpg --homedir /root/keys/k1 --export "$K1" >>/w/kr-more/grassfield.gpg &&
  echo "$K1:4:" >>/w/kr-more/grassfield-trusted
kc() { /p/scripts/keyring-check.sh "$@" 2>&1; }
kpkg=/w/tree/releases/stable/1.0.1-3/grassfield-keyring-$KV-any.pkg.tar.zst
expect "keyring-check.sh: the release's keyring is keyring/'s, the whole package -> exit 0" kc "$kpkg" /w/kr-k2
odd() { # what to change -> a keyring package of /w/kr-k2 changed that way, in /w/odd-$1
  local o=/w/odd-$1 x=/w/kx-$1; mkdir -p "$o" && cp -r /w/kr-k2 "$x"
  case $1 in
    install) echo 'post_install() { pacman-key --lsign-key EVIL; }' >"$x/grassfield-keyring.install" ;;
    field) mkpkg "$o" grassfield-keyring "$KV" /w/kr-k2 "provides = pacman-keyring"; return ;;
    link) mkpkg "$o" grassfield-keyring "$KV" /w/kr-k2 && (cd /w && mkdir -p odd-l && bsdtar -xf "$o"/grassfield-keyring-*.pkg.tar.zst -C odd-l &&
            ln -sf /tmp/attacker-controlled odd-l/usr/share/grassfield/pacman-keyring/grassfield-revoked && cd odd-l &&
            bsdtar --zstd -cf "$o"/grassfield-keyring-$KV-any.pkg.tar.zst .PKGINFO .INSTALL .BUILDINFO .MTREE usr); return ;;
    path) mkpkg "$o" grassfield-keyring "$KV" /w/kr-k2 && (cd /w && mkdir -p odd-x/etc/pacman.d && : >odd-x/etc/pacman.d/hook &&
            bsdtar -xf "$o"/grassfield-keyring-*.pkg.tar.zst -C odd-x && cd odd-x && bsdtar --zstd -cf "$o"/grassfield-keyring-$KV-any.pkg.tar.zst .PKGINFO .INSTALL .BUILDINFO .MTREE usr etc); return ;;
  esac
  mkpkg "$o" grassfield-keyring "$KV" "$x"
}
for why in install field path link; do
  odd "$why"
  out=$(kc /w/odd-$why/grassfield-keyring-$KV-any.pkg.tar.zst /w/kr-k2); rc=$?
  expect "keyring-check.sh refuses a keyring package with another $why -> exit 1 ($out)" test "$rc" == 1
done
/p/scripts/sign-release.sh prepare --release /w/tree.k1b/releases/stable/1.0.1-3 --keyring /w/kr-more >/tmp/sign.log 2>&1; rc=$?
expect "prepare: the release's grassfield-keyring is not keyring/'s -> exit 1 ($(tail -n 1 /tmp/sign.log))" test "$rc" == 1
/p/scripts/check-tree.sh --tree /w/tree --trusted --keyring-src /w/kr-more >/tmp/check.log 2>&1; rc=$?
expect "check-tree.sh --keyring-src: a keyring that is not keyring/'s -> exit 1 ($(grep -m1 FAIL /tmp/check.log))" test "$rc" == 1

echo "== the allowlist: nothing but a release build's names is signed or uploaded"
cp -r /w/tree /w/tree.extra && echo x >/w/tree.extra/releases/stable/1.0.1-3/extra.txt
/p/scripts/check-tree.sh --tree /w/tree.extra --trusted --keyring-src /w/kr-k2 >/tmp/check.log 2>&1; rc=$?
expect "check-tree.sh: a file the release build does not name -> exit 1 ($(grep -m1 FAIL /tmp/check.log))" test "$rc" == 1
rm /w/tree.extra/releases/stable/1.0.1-3/grassfield.db.sig
/p/scripts/sign-release.sh sign --release /w/tree.extra/releases/stable/1.0.1-3 --gnupghome /root/keys/k2 --key "$K2" >/tmp/sign.log 2>&1; rc=$?
expect "sign: a name a release build does not hold -> exit 1, nothing signed ($(tail -n 1 /tmp/sign.log))" \
  test "$rc:$(ls /w/tree.extra/releases/stable/1.0.1-3/grassfield.db.sig 2>/dev/null | wc -l)" == "1:0"

echo "== review M1: a crafted .PKGINFO runs code in repo-add, never where the key is"
c=/w/crafted && mkdir -p "$c"
# repo-add splits the line on spaces and '=' and runs `declare "$var=..."`: a name with an array subscript and no space
# runs its command substitution (${IFS} stands for the spaces).
payload="x[\$(env>$c/leaked-env;touch\${IFS}/w/payload-ran)0] = 1"
mkpkg "$c" grassfield-desktop 1.0.1-3 "" "$payload" && mkpkg "$c" grassfield-keyring "$KV" /w/kr-k2
for f in "$c"/*.pkg.tar.zst; do sig k1 "$f"; done
(cd "$c" && repo-add -q /tmp/db/grassfield.db.tar.gz ./*.pkg.tar.zst >/dev/null 2>&1; cp -L /tmp/db/grassfield.db.tar.gz grassfield.db &&
  cp -L /tmp/db/grassfield.files.tar.gz grassfield.files && rm -f /tmp/db/* &&
  python3 -I /p/scripts/notes.py --channel stable --version 1.0.1-3 --date 2026-10-27 --en "$g/packaging/release-notes/1.0.1.en.txt" >grassfield-notes.json)
rm -f "$c/leaked-env" /w/payload-ran
mkdir -p /w/old && (cd "$c" && GRASSFIELD_SIGNING_KEY=FAKE-SECRET-MARKER repo-add -q /w/old/x.db.tar.gz ./grassfield-desktop-*.pkg.tar.zst >/dev/null 2>&1)
expect "the crafted package runs code in repo-add: where the key is, it leaks (the design before this fix)" \
  grep -q FAKE-SECRET-MARKER "$c/leaked-env"
rm -f "$c/leaked-env" /w/payload-ran
GRASSFIELD_SIGNING_KEY=FAKE-SECRET-MARKER /p/scripts/sign-release.sh prepare --release "$c" --keyring /w/kr-k2 >/tmp/prep.log 2>&1; rc=$?
expect "prepare refuses to run where the key is (exit 1)" test "$rc" == 1
/p/scripts/sign-release.sh prepare --release "$c" --keyring /w/kr-k2 >/tmp/prep.log 2>&1; rc=$?
expect "prepare, without the key: the payload ran there (exit $rc), and the environment it saw holds no key" \
  test "$(ls /w/payload-ran 2>/dev/null | wc -l):$(grep -c FAKE-SECRET-MARKER "$c/leaked-env" 2>/dev/null || true)" == "1:0"
GRASSFIELD_SIGNING_KEY=FAKE-SECRET-MARKER /p/scripts/sign-release.sh sign --release "$c" --gnupghome /root/keys/k2 --key "$K2" >/tmp/sign.log 2>&1; rc=$?
expect "sign, where the key is: refuses the file the payload dropped, exit 1 ($(tail -n 1 /tmp/sign.log)), the key in none of its output" \
  test "$rc:$(grep -c FAKE-SECRET-MARKER /tmp/sign.log)" == "1:0"
expect "... and the key in no file of the release folder" test "$(grep -rl FAKE-SECRET-MARKER "$c" | wc -l)" == 0
mkpkg /tmp grassfield-desktop 1.0.1-3 && cp /tmp/grassfield-desktop-1.0.1-3-any.pkg.tar.zst "$r/" && sig k2 "$r/grassfield-desktop-1.0.1-3-any.pkg.tar.zst"
/p/scripts/check-tree.sh --tree /w/tree --keyring /w/k2.gpg >/tmp/check.log 2>&1; rc=$?
expect "a package whose bytes are not the ones its database records -> check-tree.sh exit 1 ($(grep -m1 FAIL /tmp/check.log))" test "$rc" == 1

echo "done: $checks checks, $fails failure(s)"
((fails == 0))
