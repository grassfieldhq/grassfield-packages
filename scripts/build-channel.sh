#!/usr/bin/env bash
# Build one Grassfield release: its release build for each channel it goes to, and a channel tree of the [grassfield]
# repository made from them (grassfield ADR-0033 e, f, g, h.2; ADR-0037 g).
#
#   build-channel.sh --source DIR --ref REF --tree DIR --gnupghome DIR --key FPR [--keyring DIR] [--pkgrel N]
#
#   --source DIR   a grassfield checkout with its history; it is cloned, nothing in it changes
#   --ref REF      the tag (or, for tests, the commit) to build; its VERSION decides the channels
#   --tree DIR     written in place (layout below); read for the current snapshots and for a grassfield-keyring built
#                  before
#   --gnupghome DIR, --key FPR
#                  a throwaway signing key, without a passphrase: builds and tests only. The project's key never meets a
#                  build (ADR-0033 b.7, review M1): the release job signs the tested release build in a container that
#                  runs no build (sign-release.sh). This script refuses to start while GRASSFIELD_SIGNING_KEY or
#                  GRASSFIELD_SIGNING_PASSPHRASE is set.
#   --keyring DIR  grassfield-keyring's sources (default: keyring/ here, keyless until O11; the tests pass their own)
#   --apps DIR     the packages scripts/build-app.sh built, one container per app (grassfield-sanaga, grassfield-notes,
#                  grassfield-cast-helper): taken only after scripts/app-check.sh, never built or run here. Not needed for an
#                  app already in --tree.
#   --no-apps      tests of older refs (tests/e2e.sh) only: no bundled app in the release build
#   --pkgrel N     GRASSFIELD_PKGREL: a rebuild of the same VERSION (O7), whose notes say "Rebuilt for Hyprland X.Y.Z"
#
# Runs only as root inside a throwaway Arch container (it refuses elsewhere): it replaces pacman.conf with Omarchy
# stable's package set (build/pacman.conf, ADR-0033 f), installs the build dependencies, creates the user `builder` and
# runs makepkg of grassfield's own packaging/arch/PKGBUILD (ADR-0023, the one build definition), after building and
# installing grassfield-keyring, which grassfield-desktop depends on, and after taking and installing (--noscriptlet) the
# bundled apps grassfield-sanaga and grassfield-notes (grassfield-sanaga/, grassfield-notes/ here: Rust apps pinned to one
# commit each, ADR-0055 in grassfield), which it depends on too. The apps are never built or run in this container:
# scripts/build-app.sh built each in a container of its own and scripts/app-repack.sh rebuilt each package canonically in
# another, with no network; only that repacked package comes in (--apps), and app-check.sh looks at it once more.
# grassfield-cast-helper (ADR-0118 in grassfield) comes the same way and is signed and shipped with them, but it is optional:
# nothing of the desktop depends on it, whatever the ref, so it is never installed here, and a release build goes on without it.
#
# The tree:
#   releases/<channel>/<packages version>/   the release build, what the channel's one serialized publisher reads
#                                            (ADR-0037 g: each tag is built once, its packages, databases and notes kept
#                                            where the publisher reads them, never under the pointer): the packages and
#                                            their .sig, and grassfield.db, grassfield.files and grassfield-notes.json with
#                                            their .sig, a database of this release alone (the publisher takes it as is)
#   <channel>/x86_64/                        the channel as the hosting serves it (ADR-0033 g, h.2), for CI's artifacts
#                                            and the tests, made from the release builds by the channel's one publisher
#                                            (tools/publish.py, ADR-0037 g) in its local store:
#     <package>.pkg.tar.zst and .sig           immutable names: a file name never changes content
#     snap/<id>/grassfield.db, .files,         never a package older than the current snapshot's; the current
#       grassfield-notes.json, each with .sig, snapshot's other files kept (the catalog)
#       manifest.json
#     pointer                                  {"snapshot": "<id>"}, written last, only if it has not moved
#   build-<id>.txt                           the ref, commit, versions, Hyprland, the plugin's ABI stamp, pacman -Q
# A suffixed VERSION (-betaN, -rcN) goes to beta only (O15); a plain one to stable and beta, whose snapshot keeps a
# grassfield-desktop that is not older (macOS model, P4). Only packages named grassfield-* without replaces= enter (b.6).
# The release notes come from the ref's packaging/release-notes/<VERSION>.{en,fr}.txt (O9; en required), followed by the
# channel's earlier releases from the ref's own tags (notes.py --history). grassfield-keyring is built once per version:
# every release's database names it and a package file name never changes content, so one already in the tree is used
# again with its signature (the published one, once publishing is enabled). The bundled apps follow the same rule: one
# already in the tree is used again if it is signed by this key and scripts/app-check.sh finds it built from the very
# PKGBUILD in git (a changed PKGBUILD is a new pkgrel, never new bytes under an old name); otherwise the one
# from --apps is taken, after the same check, and signed. Every release build holds them (build-<id>.txt: apps).
#
# Optional speed-ups, all off unless the caller mounts and names a folder (docs/build-caches.md has the security reasoning):
#   GRASSFIELD_CCACHE_DIR   ccache for every C/C++ compile of makepkg (the compiler wrappers first in makepkg's PATH); its
#                           statistics go to the build statistics. The hash of the preprocessed source, the compiler and the
#                           flags names an entry: an entry is only as trustworthy as whoever could write the folder.
#   GRASSFIELD_DATA_CACHE   a folder the PKGBUILD may keep expensive pure products in (composed icons, shrunk photographs),
#                           each under the hash of all its inputs; a PKGBUILD that does not know it ignores it.
#   GRASSFIELD_PACMAN_CACHE_PRUNE
#                           non-empty: after the build, `pacman -Sc` drops the cached packages that are not installed, so the
#                           cache folder the caller saves is this build's package set. pacman verifies every cached package
#                           (database checksum, signature) at each install: the cache is not trusted.
# Always: the build statistics in /build/stats (step times, a process sample every 5 s, ccache, and the makepkg log is
# time-stamped) for the CI job summary (scripts/build-summary.sh). They hold no secret: names, times and counters.
set -euo pipefail

here=$(cd "$(dirname "$0")/.." && pwd)
source_dir="" ref="" tree="" gnupghome="" key="" keyring=$here/keyring pkgrel="" apps_dir="" no_apps=""
usage() {
  echo "usage: build-channel.sh --source DIR --ref REF --tree DIR --gnupghome DIR --key FPR [--keyring DIR] [--pkgrel N] --apps DIR|--no-apps" >&2
  exit 2
}
die() {
  echo "build-channel.sh: $*" >&2
  exit 1
}
step() { printf '\n== %s\n' "$*"; printf '%s\t%s\n' "$SECONDS" "$*" >>/build/stats/steps.tsv; }
stamp() { local l; while IFS= read -r l; do printf '[+%ss] %s\n' "$SECONDS" "$l"; done; }
# A process sample every 5 s (the names of what runs): where the wall clock goes, tool by tool (scripts/build-summary.sh).
sample() { while :; do printf '%s %s\n' "$SECONDS" "$(ps -e -o comm= | sort -u | tr '\n' ' ')"; sleep 5; done; }

while (($#)); do
  if [[ $1 == --no-apps ]]; then no_apps=1; shift; continue; fi
  [[ $# -ge 2 ]] || usage
  case $1 in
    --apps) apps_dir=$2 ;;
    --source) source_dir=$2 ;;
    --ref) ref=$2 ;;
    --tree) tree=$2 ;;
    --gnupghome) gnupghome=$2 ;;
    --key) key=$2 ;;
    --keyring) keyring=$2 ;;
    --pkgrel) pkgrel=$2 ;;
    *) usage ;;
  esac
  shift 2
done
[[ -n $source_dir && -n $ref && -n $tree && -n $gnupghome && -n $key ]] || usage
[[ -f /.dockerenv && $EUID == 0 ]] || { echo "build-channel.sh: refused: runs only as root inside a throwaway container" >&2; exit 2; }
[[ -z ${GRASSFIELD_SIGNING_KEY+x}${GRASSFIELD_SIGNING_PASSPHRASE+x} ]] ||
  { echo "build-channel.sh: refused: the project's key never meets a build; sign the tested release build with sign-release.sh" >&2; exit 2; }
[[ -z $pkgrel || $pkgrel =~ ^[1-9][0-9]*$ ]] || die "--pkgrel must be a positive integer"
[[ $key =~ ^[0-9A-F]{40}$ ]] || die "--key must be a full fingerprint (40 upper-case hex digits)"
mkdir -p /build "$tree" /build/stats
log=/build/build.log
: >"$log"
: >/build/stats/steps.tsv
ccache_dir=${GRASSFIELD_CCACHE_DIR:-} data_cache=${GRASSFIELD_DATA_CACHE:-}
sample >/build/stats/profile.txt 2>/dev/null &
sampler=$!
trap 'kill "$sampler" 2>/dev/null || true; printf "%s\tend\n" "$SECONDS" >>/build/stats/steps.tsv' EXIT

sign() { # file -> file.sig, detached and binary, by the throwaway key
  gpg --homedir "$gnupghome" --batch --no-tty --pinentry-mode loopback --passphrase '' --local-user "$key!" --detach-sign \
    --no-armor --yes --output "$1.sig" "$1" 2>>"$log" </dev/null || die "cannot sign $1 (see $log)"
}

step "the package set of an Omarchy stable machine (build/pacman.conf)"
install -m644 "$here/build/pacman.conf" /etc/pacman.conf
{ pacman-key --init && pacman-key --populate archlinux; } >>"$log" 2>&1 || die "pacman-key (see $log)"
# [omarchy]'s signer, trusted as an Omarchy machine trusts it, by the fingerprint Omarchy pins: scripts/omarchy-trust.sh,
# the step tests/smoke.sh takes too. It prints the line naming the fingerprint.
"$here/scripts/omarchy-trust.sh" 2>>"$log" || die "cannot trust [omarchy]'s signer (see $log)"
# [omarchy] comes first, so it also wins a virtual dependency it can provide (pacman takes the first provider in repository
# order under --noconfirm): qt6-webengine's ttf-font would be [omarchy]'s 152 MB maplemono-nf-cn. A font of [extra] is
# installed first; mesa is opengl-driver's provider because every depends array names it first. Which packages came from
# [omarchy] is printed after makepkg.
base_set=(base-devel git diffutils ttf-dejavu)
[[ -z $ccache_dir ]] || base_set+=(ccache)
pacman -Syu --noconfirm --needed "${base_set[@]}" >>"$log" 2>&1 ||
  die "pacman -Syu ${base_set[*]} (see $log)"
# Compression: makepkg's own default, written down so a change of Arch's default is a change here. All cores (-T0), level 3:
# the images and archives in the data packages are compressed already, level 19 saved 0.2% on the wallpapers for 100x the
# time (docs/build-caches.md). An explicit level never changes a package's meaning, only its bytes.
mkdir -p /etc/makepkg.conf.d
printf 'COMPRESSZST=(zstd -c -T0 -3 -)\n' >/etc/makepkg.conf.d/grassfield.conf
id -u builder >/dev/null 2>&1 || useradd -m builder
printf 'builder ALL=(root) NOPASSWD: /usr/bin/pacman\n' >/etc/sudoers.d/90-builder
chmod 440 /etc/sudoers.d/90-builder
gpg --homedir "$gnupghome" --batch --no-tty --list-secret-keys "$key" >/dev/null 2>&1 || die "no secret key $key in $gnupghome"

step "grassfield at $ref"
rm -rf /build/src /build/pkgs /build/keyring /build/unsigned
git config --global --add safe.directory '*'   # the source is another user's checkout, mounted read-only
git clone --quiet --no-local --no-checkout "$source_dir" /build/src
git -C /build/src -c advice.detachedHead=false checkout --quiet --detach "$ref" || die "cannot check $ref out"
commit=$(git -C /build/src rev-parse HEAD)
version=$(tr -d '[:space:]' </build/src/VERSION)
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+(-(beta|rc)[1-9][0-9]*)?$ ]] || die "VERSION '$version' is not X.Y.Z, X.Y.Z-betaN or X.Y.Z-rcN (ADR-0033 e)"
# A tag names its VERSION: vX.Y.Z[-betaN|-rcN].
[[ ! $ref =~ ^v[0-9] || $ref == "v$version" ]] || die "tag $ref does not match VERSION $version"
if [[ $version == *-* ]]; then channels=(beta); else channels=(stable beta); fi
committed_rel=$(cd /build/src/packaging/arch && env -u GRASSFIELD_PKGREL bash -c 'source ./PKGBUILD >/dev/null 2>&1; printf %s "$pkgrel"')
full=${version//-/}-${pkgrel:-$committed_rel}
echo "commit $commit, VERSION $version, packages $full, channels ${channels[*]}"
notes=()
if [[ -z $pkgrel ]]; then
  n=/build/src/packaging/release-notes/$version
  [[ -f $n.en.txt ]] || die "$n.en.txt is missing: every release has notes (ADR-0033 g, O9)"
  notes=(--en "$n.en.txt")
  [[ -f $n.fr.txt ]] && notes+=(--fr "$n.fr.txt")
fi

step "grassfield-keyring"
cp -a "$keyring" /build/keyring
chown -R builder: /build/keyring
kv=$(cd /build/keyring && bash -c 'source ./PKGBUILD >/dev/null 2>&1; printf %s-%s "$pkgver" "$pkgrel"')
keyring_pkg=/build/keyring/grassfield-keyring-$kv-any.pkg.tar.zst
reused=$(find "$tree" -type f -name "${keyring_pkg##*/}" -print -quit)
if [[ -n $reused ]]; then
  [[ -f $reused.sig ]] || die "$reused has no signature"
  cp "$reused" "$reused.sig" /build/keyring/
  signer=$(gpg --homedir "$gnupghome" --batch --no-tty --status-fd 1 --verify "$keyring_pkg.sig" "$keyring_pkg" 2>>"$log" |
    awk '$2 == "VALIDSIG" { print $12 }' || true)
  [[ $signer == "$key" ]] || die "$reused is not signed by $key"
  "$here/scripts/keyring-check.sh" "$keyring_pkg" /build/keyring >>"$log" 2>&1 ||
    die "keyring/ is not what grassfield-keyring $kv holds (see $log): a changed keyring is a new pkgver or pkgrel (keyring/PKGBUILD)"
  echo "grassfield-keyring $kv: the one built before, used again ($reused)"
else
  (cd /build/keyring && runuser -u builder -- makepkg -f --noconfirm >>"$log" 2>&1) || die "makepkg grassfield-keyring (see $log)"
  [[ -f $keyring_pkg ]] || die "makepkg did not write ${keyring_pkg##*/}"
  sign "$keyring_pkg"
fi
# makepkg -s below must find grassfield-desktop's dependency; this keyring's install trusts nothing here (no grassfield.conf).
# Installed from a copy without its .sig: pacman checks a signature found beside a file, and the build machine does not
# trust the signing key.
mkdir -p /build/unsigned && cp "$keyring_pkg" /build/unsigned/
pacman -U --noconfirm "/build/unsigned/${keyring_pkg##*/}" >>"$log" 2>&1 || die "pacman -U grassfield-keyring (see $log)"
# The trust anchor (ADR-0033 g): the key this ref pins is in the keyring it ships with.
pinned=$(sed -n 's/^GRASSFIELD_SIGNING_FINGERPRINT=//p' /build/src/packaging/pacman/repository.conf 2>/dev/null || true)
if [[ -n $pinned ]]; then
  grep -q "^$pinned:" /build/keyring/grassfield-trusted || die "the pinned key $pinned is not in grassfield-keyring's trusted list"
  kh=$(mktemp -d)
  gpg --homedir "$kh" --batch --no-tty --with-colons --show-keys /build/keyring/grassfield.gpg 2>/dev/null |
    awk -F: '$1=="pub"{p=1;next} $1=="fpr"&&p{print $10} {p=0}' | grep -qx "$pinned" || die "the pinned key $pinned is not in grassfield.gpg"
  rm -rf "$kh"
  echo "trust anchor: $pinned is in grassfield-keyring"
else
  echo "trust anchor: this ref pins no key yet (owner decision O11): nothing to check"
fi

# The bundled apps (ADR-0055): each folder here is a PKGBUILD pinned to one commit by a full SHA and a SHA-256 of GitHub's
# archive of it. They are NOT built here: their build runs third-party code (800+ crates, their tests and binaries), so
# scripts/build-app.sh builds each in a container of its own, with no sudoers entry, and leaves only the package in --apps.
# This container, whose makepkg builds the desktop that the key signs, takes that one file, after scripts/app-check.sh passed
# it (pinned PKGBUILD, allowed paths only, no .INSTALL, no hook, its dependency lines, built from the very PKGBUILD in git),
# and runs nothing from it: grassfield-desktop's makepkg -s needs the apps installed to satisfy its depends, so the package
# is installed with --noscriptlet after that check. One already in the tree is reused like the keyring (same name, signed by
# this key, the same check); a changed PKGBUILD is a new pkgrel.
apps=(grassfield-sanaga grassfield-notes)
# The optional ones (optional_apps, scripts/app-lib.sh) are shipped beside them, after the same checks and signed the same way, and never
# installed here: grassfield-desktop does not depend on them, so its build has no use for them, nor for what they depend on.
# One that build.yml could not build is not there: this release build goes on without it. One that is there and does not
# pass a check stops the build like an app: that is never upstream's doing.
# shellcheck source=app-lib.sh
source "$here/scripts/app-lib.sh"
shipped=("$keyring_pkg")
app_versions=()
ingest_app() { # package folder name [no-install] -> its package in /build/apps/<name>/, signed, appended to shipped
  local name=$1 work=/build/apps/$1 av pkg how signer
  mkdir -p "$work"
  how=$("$here/scripts/app-ingest.sh" "$name" "${apps_dir:-/nonexistent}" "$tree" "$work" 2>>"$log") || { tail -n 5 "$log"; die "$name (see $log)"; }
  av=$(bash -c 'source "$1/PKGBUILD" >/dev/null 2>&1; printf %s-%s "$pkgver" "$pkgrel"' _ "$here/$name")
  pkg=$work/$name-$av-x86_64.pkg.tar.zst
  # The second pass: the file is repacked again HERE, where it will be signed, and must equal its own repack byte for byte, so
  # the signed file does not depend on the repack container alone (scripts/app-reverify.sh).
  "$here/scripts/app-reverify.sh" --app "$name" --in "$pkg" >>"$log" 2>&1 || { tail -n 5 "$log"; die "$name is not its own canonical repack (see $log)"; }
  if [[ $how == reused* ]]; then
    signer=$(gpg --homedir "$gnupghome" --batch --no-tty --status-fd 1 --verify "$pkg.sig" "$pkg" 2>>"$log" |
      awk '$2 == "VALIDSIG" { print $12 }' || true)
    [[ $signer == "$key" ]] || die "${how#reused } is not signed by $key"
    echo "$name $av: the one built before, used again (${how#reused })"
  else
    echo "$name $av: built in its own container ($how)"
    sign "$pkg"
  fi
  # Installed for grassfield-desktop's makepkg -s, from a copy without its .sig (pacman checks a signature found beside a
  # file, and this machine does not trust the key), with --noscriptlet: no scriptlet of the package runs here (stock libalpm hooks over its icons and .desktop file still do: README).
  if [[ ${2:-} != no-install ]]; then
    cp "$pkg" /build/unsigned/ && pacman -U --noscriptlet --noconfirm "/build/unsigned/${pkg##*/}" >>"$log" 2>&1 || die "install of $name (see $log)"
  fi
  shipped+=("$pkg")
  app_versions+=("$name-$av")
}
mkdir -p /build/apps
find /build/apps -mindepth 1 -maxdepth 1 -exec rm -rf {} +
if [[ -n $no_apps ]]; then
  echo "bundled apps: none (--no-apps: tests of older refs only)"
else
  step "bundled apps (${apps[*]}; optional: ${optional_apps[*]})"
  for a in "${apps[@]}"; do ingest_app "$a"; done
  for a in "${optional_apps[@]}"; do
    f=$a-$(bash -c 'source "$1/PKGBUILD" >/dev/null 2>&1; printf %s-%s "$pkgver" "$pkgrel"' _ "$here/$a")-x86_64.pkg.tar.zst
    if [[ -n $(find "$tree" "${apps_dir:-$tree}" -type f -name "$f" -print -quit) ]]; then
      ingest_app "$a" no-install
    else
      echo "WARNING: $a: $f was not built: this release build is without it"
    fi
  done
fi

step "makepkg (grassfield's packaging/arch/PKGBUILD)"
mkdir -p /build/srcdest /build/pkgs
chown -R builder: /build/src /build/srcdest /build/pkgs
env_args=(SRCDEST=/build/srcdest PKGDEST=/build/pkgs)
[[ -n $pkgrel ]] && env_args+=(GRASSFIELD_PKGREL="$pkgrel")
if [[ -n $ccache_dir ]]; then
  # The wrappers first in PATH, as makepkg's own `ccache` BUILDENV does; cmake finds c++ and cc there. Content hash of the
  # compiler, not its mtime; the base directory makes the entries independent of where the tree sits.
  mkdir -p "$ccache_dir" && chmod -R a+rwX "$ccache_dir"
  env_args+=(PATH="/usr/lib/ccache/bin:$PATH" CCACHE_DIR="$ccache_dir" CCACHE_MAXSIZE=2G CCACHE_COMPILERCHECK=content CCACHE_BASEDIR=/build)
  runuser -u builder -- env "${env_args[@]}" ccache -z >>"$log" 2>&1 || die "ccache -z (see $log)"
  echo "ccache: on, folder $ccache_dir"
else
  echo "ccache: off"
fi
if [[ -n $data_cache ]]; then
  mkdir -p "$data_cache" && chmod -R a+rwX "$data_cache"
  env_args+=(GRASSFIELD_DATA_CACHE="$data_cache")
fi
(cd /build/src/packaging/arch && runuser -u builder -- env "${env_args[@]}" makepkg -s --noconfirm --needed 2>&1 | stamp >>"$log") ||
  { tail -n 30 "$log"; die "makepkg failed (see $log)"; }
if [[ -n $ccache_dir ]]; then
  # hits = direct + preprocessed; the rate is over the cacheable calls that were answered or compiled.
  runuser -u builder -- env "${env_args[@]}" ccache --print-stats >/build/stats/ccache.raw 2>/dev/null || true
  runuser -u builder -- env "${env_args[@]}" ccache -s >/build/stats/ccache.txt 2>&1 || true
  chmod -R a+rwX "$ccache_dir"
fi
[[ -z $data_cache ]] || chmod -R a+rwX "$data_cache"
if [[ -n ${GRASSFIELD_PACMAN_CACHE_PRUNE:-} ]]; then
  pacman -Sc --noconfirm >>"$log" 2>&1 || echo "pacman -Sc failed: the cache keeps older packages"
  find /var/cache/pacman/pkg \( -name 'download-*' -o -name '*.part' \) -prune -exec rm -r -- {} + 2>/dev/null || true
  chmod -R a+rX /var/cache/pacman/pkg
fi
mapfile -t built < <(ls /build/pkgs/*.pkg.tar.zst)
for f in "${built[@]}" "${shipped[@]}"; do
  info=$(bsdtar -xOf "$f" .PKGINFO)
  name=$(sed -n 's/^pkgname = //p' <<<"$info")
  [[ $name == grassfield-* ]] || die "$(basename "$f"): $name is not named grassfield-* (ADR-0033 b.6)"
  ! grep -q '^replaces = ' <<<"$info" || die "$(basename "$f"): replaces= is not allowed in the channel (ADR-0033 b.6)"
  # The keyring comes with the desktop (grassfield ADR-0033 O22): a release whose grassfield-desktop does not depend on it
  # would install without the key that verifies its updates.
  [[ $name != grassfield-desktop ]] || grep -qx 'depend = grassfield-keyring' <<<"$info" ||
    die "$(basename "$f"): grassfield-desktop does not depend on grassfield-keyring (grassfield ADR-0033 O22): a ref from before that change"
done
# BUILD-DEPS (grassfield ADR-0033 s3.4) is what Software Update's compatibility check compares with an update: each version
# it records must be the one an Omarchy stable machine installs (the first repository of build/pacman.conf that has it,
# as pacman picks), or every update that changes one would be refused there, or pass unchecked.
desktop=$(printf '%s\n' "${built[@]}" | grep '/grassfield-desktop-[^/]*\.pkg\.tar\.zst$' || true)
[[ -n $desktop ]] || die "makepkg built no grassfield-desktop"
deps=$(bsdtar -xOf "$desktop" usr/share/grassfield/BUILD-DEPS 2>/dev/null) && [[ -n $deps ]] ||
  die "grassfield-desktop has no BUILD-DEPS: a ref from before Software Update's compatibility check (grassfield ADR-0033 s3.4)"
while read -r dep dep_version; do
  [[ -n $dep ]] || continue
  served=$(pacman -Sddp --print-format '%r %v' "$dep" </dev/null 2>>"$log") || die "BUILD-DEPS names $dep, which no repository of build/pacman.conf serves"
  [[ ${served#* } == "$dep_version" ]] ||
    die "BUILD-DEPS records $dep $dep_version, but an Omarchy stable machine installs $dep ${served#* } (from [${served%% *}])"
  echo "BUILD-DEPS: $dep $dep_version, from [${served%% *}]"
done < <(printf '%s\n' "$deps")
from_omarchy=$(comm -12 <(pacman -Qq | sort) <(pacman -Sl omarchy 2>/dev/null | awk '{ print $2 }' | sort) | tr '\n' ' ')
echo "installed from [omarchy]: ${from_omarchy:-none}"
for f in "${built[@]}"; do sign "$f"; done
printf '%s\n' "${built[@]##*/}" "${shipped[@]##*/}"
hyprland=$(pacman -Q hyprland 2>/dev/null | awk '{print $2}') || true
[[ -n $hyprland ]] || die "hyprland is not installed after makepkg -s: no version for the build record and the rebuild notes"
# A pkgrel rebuild (O7) says which Hyprland it was rebuilt for: the one makepkg -s installed, without its pkgrel.
[[ -z $pkgrel ]] || notes=(--rebuilt-for "${hyprland%-*}")

release_build() { # channel -> releases/<channel>/<packages version>/, a database of this release alone
  local c=$1 out=$tree/releases/$1/$full work f
  [[ ! -e $out ]] || die "$out exists already: each release is built once"
  mkdir -p "$out"
  for f in "${built[@]}" "${shipped[@]}"; do cp "$f" "$f.sig" "$out/"; done
  work=$(mktemp -d /build/db.XXXXXX)
  # Without --include-sigs, repo-add records no signature: pacman fetches each package's .sig beside it. The databases
  # are signed below, by the same key.
  (cd "$out" && repo-add --quiet "$work/grassfield.db.tar.gz" ./*.pkg.tar.zst) >>"$log" 2>&1 || die "repo-add $c (see $log)"
  cp -L "$work/grassfield.db.tar.gz" "$out/grassfield.db"
  cp -L "$work/grassfield.files.tar.gz" "$out/grassfield.files"
  rm -rf "$work"
  python3 -I "$here/scripts/notes.py" --channel "$c" --version "$full" --date "$(date -u +%F)" "${notes[@]}" \
    --history /build/src >"$out/grassfield-notes.json" || die "release notes for $c"
  for f in grassfield.db grassfield.files grassfield-notes.json; do sign "$out/$f"; done
  echo "$c: release build $full ($(python3 -I -c 'import json, sys; print(" ".join(r["version"] for r in json.load(open(sys.argv[1]))["releases"]))' "$out/grassfield-notes.json") in its notes)"
}

# The publisher checks every release file against a keyring folder: for this tree, the key that signed it (a throwaway
# one; the real publisher checks against grassfield-keyring's files, the project's key).
treekeys=$(mktemp -d)
gpg --homedir "$gnupghome" --batch --no-tty --export "$key" >"$treekeys/grassfield.gpg" 2>>"$log"
printf '%s:4:\n' "$key" >"$treekeys/grassfield-trusted"
: >"$treekeys/grassfield-revoked"
publish() { # channel: the channel's one publisher on this tree (tools/publish.py, ADR-0037 g), from its release builds
  local c=$1 out rc=0
  out=$(python3 -I "$here/tools/publish.py" --store "$tree" --channel "$c" --releases "$tree/releases/$c" \
    --keyring-dir "$treekeys" 2>&1) || rc=$?
  printf '%s\n' "$out" | sed "s/^/$c: /"
  ((rc == 0)) || die "$c: tools/publish.py exit $rc"
  [[ $out =~ snapshot\ ([0-9]{8}T[0-9]{6}Z-[0-9a-f]{12})\ \( ]] && updated+=("$c:${BASH_REMATCH[1]}")
  return 0
}

step "the release builds"
for c in "${channels[@]}"; do release_build "$c"; done
step "the channels"
updated=()
for c in "${channels[@]}"; do publish "$c"; done
abi=$(bsdtar -xOf /build/pkgs/grassfield-compositor-*.pkg.tar.zst usr/lib/grassfield/grassfield-compositor.abi 2>/dev/null | head -n 1 || true)
{
  echo "ref $ref"
  echo "commit $commit"
  echo "version $version"
  echo "packages $full"
  echo "keyring $kv${reused:+ (built before)}"
  echo "apps ${app_versions[*]}"
  echo "releases ${channels[*]/%//$full}"
  echo "snapshots ${updated[*]:-none}"
  echo "signing-key $key"
  echo "hyprland $hyprland"
  echo "plugin-abi ${abi:-unknown}"
  echo "package-set:"
  pacman -Q
} >"$tree/build-$(date -u +%Y%m%dT%H%M%SZ)-${commit:0:12}.txt"
echo "done: ${updated[*]:-no channel changed}"
