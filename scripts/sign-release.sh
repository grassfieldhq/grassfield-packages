#!/usr/bin/env bash
# A tested release build signed with the project's key, for the channel's publisher (grassfield ADR-0033 b.7, g; ADR-0037
# g). Two steps in two containers, so the key never meets anything that reads package contents (review M1: repo-add
# evaluates each .PKGINFO line, so a crafted package runs code where repo-add runs):
#
#   sign-release.sh prepare --release DIR --keyring DIR [--published DIR]      a container WITHOUT the key
#   sign-release.sh sign --release DIR --gnupghome DIR --key FPR               a container with the key, gpg only
#
#   --release DIR    releases/<channel>/<version>/ as build-channel.sh wrote it and the test job installed it
#   --keyring DIR    grassfield-keyring's sources in this repository (keyring/): the keys the release may be signed by
#   --published DIR  the channel's package files already published, each with its .sig
#
# prepare: a package already published under the same name is used as it is, with its signature, which must be by a key
# keyring/ trusts (a package file name never changes content: grassfield-keyring, which every release names); the
# release's grassfield-keyring must be keyring/'s, the whole package (keyring-check.sh); repo-add makes the
# database again (without --include-sigs it records no signature: pacman fetches each .sig beside its package); every
# signature that sign must make is removed (the build's throwaway ones, the databases' and the notes'). An optional package
# (scripts/app-lib.sh) that --published holds (published-optional.sh put it there: the channel's current one) joins the release,
# published file and signature, on the same condition, when the release has none or an older one: a channel never goes back.
# sign: only gpg runs. The release folder must hold nothing but regular files named grassfield.db, grassfield.files,
# grassfield-notes.json or grassfield-*.pkg.tar.zst, or those names with .sig; each such file without a .sig gets one by
# --key. It reads no file's content but to sign it. A passphrase, when the key has one, comes from
# GRASSFIELD_SIGNING_PASSPHRASE.
# Then check-tree.sh --trusted --keyring-src keyring/ checks the folder as a client would, its exact contents and its
# keyring, in a container without the key, before anything is uploaded. Runs only as root inside a throwaway container.
# Exit 0, 1 refused or failed, 2 usage.
set -euo pipefail
self=$(cd "$(dirname "$0")" && pwd)
mode=${1:-} release="" gnupghome="" key="" published="" keyring=""
usage() {
  echo "usage: sign-release.sh prepare --release DIR --keyring DIR [--published DIR]" >&2
  echo "       sign-release.sh sign --release DIR --gnupghome DIR --key FPR" >&2
  exit 2
}
die() { echo "sign-release.sh: $*" >&2; exit 1; }
[[ $mode == prepare || $mode == sign ]] || usage
shift
while (($#)); do
  [[ $# -ge 2 ]] || usage
  case $1 in
    --release) release=$2 ;;
    --gnupghome) gnupghome=$2 ;;
    --key) key=$2 ;;
    --published) published=$2 ;;
    --keyring) keyring=$2 ;;
    *) usage ;;
  esac
  shift 2
done
[[ -d $release ]] || usage
[[ -f /.dockerenv && $EUID == 0 ]] || { echo "sign-release.sh: refused: runs only as root inside a throwaway container" >&2; exit 2; }
META='^grassfield(\.db|\.files|-notes\.json)$'
PACKAGE='^grassfield-[a-z0-9@_+][a-z0-9@._+-]*-(x86_64|any)\.pkg\.tar\.zst$'

if [[ $mode == prepare ]]; then
  [[ -d $keyring && -z $gnupghome && -z $key ]] || usage
  [[ -z ${GRASSFIELD_SIGNING_KEY+x}${GRASSFIELD_SIGNING_PASSPHRASE+x} ]] ||
    die "refused: prepare reads package contents (repo-add); it runs where the key is not"
  keyring=$(realpath -m "$keyring")
  [[ -z $published ]] || published=$(realpath -m "$published")
  cd "$release"
  for f in grassfield.db grassfield.files grassfield-notes.json; do [[ -f $f ]] || die "$release has no $f"; done
  # shellcheck source=app-lib.sh
  source "$self/app-lib.sh"
  version() { local v=${2##*/}; v=${v#"$1-"}; echo "${v%-x86_64.pkg.tar.zst}"; } # package file -> pkgver-pkgrel
  kept=()
  for name in "${optional_apps[@]}"; do
    [[ -n $published ]] || continue
    mapfile -t new < <(find . -maxdepth 1 -name "$name-*.pkg.tar.zst")
    own=${new[0]:-} own=${own##*/}
    # The published file of the build's own name is a published package like the others (below).
    mapfile -t old < <(find "$published" -maxdepth 1 -name "$name-*.pkg.tar.zst" ! -name "$own")
    ((${#old[@]})) || continue
    ((${#old[@]} == 1 && ${#new[@]} < 2)) || die "more than one $name"
    if [[ -n $own ]]; then
      [[ $(vercmp "$(version "$name" "$own")" "$(version "$name" "${old[0]}")") == -* ]] || continue
      echo "::warning title=$name goes back in this build::$own is older than the published ${old[0]##*/}, which stays: raise its version (README.md)."
      rm -f "$own" "$own.sig" || die "cannot take $own out"
    fi
    cp "${old[0]}" . || die "cannot copy ${old[0]}"
    kept+=("${old[0]##*/}") # its signature is checked below, like every published package's
  done
  mapfile -t packages < <(ls ./*.pkg.tar.zst 2>/dev/null)
  ((${#packages[@]})) || die "$release holds no package"
  trusted() { # file: file.sig is by a key keyring/ trusts and does not revoke
    local primary
    primary=$(gpgv --keyring "$keyring/grassfield.gpg" --status-fd 1 "$1.sig" "$1" 2>/dev/null |
      awk '$2 == "VALIDSIG" { print $12 }') || return 1
    [[ -n $primary ]] && grep -q "^$primary:" "$keyring/grassfield-trusted" && ! grep -q "^$primary" "$keyring/grassfield-revoked"
  }
  for f in "${packages[@]}"; do
    b=${f#./}
    [[ $b =~ $PACKAGE ]] || die "$b is not a package name of the channel"
    if [[ -n $published && -f $published/$b ]]; then
      cp "$published/$b" "$published/$b.sig" . || die "$published/$b has no signature"
      trusted "$b" || die "the published $b is not signed by a key keyring/ trusts"
      echo "$b: the published file and its signature"
    else
      rm -f "$b.sig"
    fi
  done
  # The keyring this release ships is the one in git: the whole package (scripts/keyring-check.sh).
  k=$(ls ./grassfield-keyring-*.pkg.tar.zst 2>/dev/null | head -n 1)
  [[ -n $k ]] || die "$release holds no grassfield-keyring"
  "$self/keyring-check.sh" "$k" "$keyring" || die "${k#./} is not keyring/'s"
  # The bundled apps this release ships, built or published, are the PKGBUILDs in git, and a release whose desktop depends on
  # one holds it (scripts/release-apps-check.sh). A published package of the same name replaced the new build above after a
  # signature check only: a PKGBUILD changed without a new pkgrel would ship the old package after the new one was tested.
  "$self/release-apps-check.sh" . "${kept[@]}" || die "the bundled apps of $release are not the PKGBUILDs' (see above)"
  work=$(mktemp -d)
  repo-add --quiet "$work/grassfield.db.tar.gz" "${packages[@]}" >/dev/null || die "repo-add"
  cp -L "$work/grassfield.db.tar.gz" grassfield.db
  cp -L "$work/grassfield.files.tar.gz" grassfield.files
  rm -rf "$work"
  rm -f grassfield.db.sig grassfield.files.sig grassfield-notes.json.sig
  echo "prepared: $release"
  exit 0
fi

# sign: gpg only, on names checked against the allowlist.
[[ -n $gnupghome && $key =~ ^[0-9A-F]{40}$ && -z $published && -z $keyring ]] || usage
shopt -s nullglob dotglob
todo=()
for f in "$release"/*; do
  b=${f##*/}
  [[ -f $f && ! -L $f ]] || die "$b is not a regular file"
  n=${b%.sig}
  [[ $n =~ $META || $n =~ $PACKAGE ]] || die "$b is not a name a release build holds"
  [[ $b == *.sig ]] && { [[ -f ${f%.sig} ]] || die "$b signs no file"; continue; }
  [[ -e $f.sig ]] || todo+=("$f")
done
for f in "$release"/grassfield.db "$release"/grassfield.files "$release"/grassfield-notes.json; do
  [[ -f $f ]] || die "$release has no ${f##*/}"
done
for f in "${todo[@]}"; do
  pass=()
  [[ -n ${GRASSFIELD_SIGNING_PASSPHRASE:-} ]] && pass=(--pinentry-mode loopback --passphrase-fd 0)
  printf '%s' "${GRASSFIELD_SIGNING_PASSPHRASE:-}" |
    gpg --homedir "$gnupghome" --batch --no-tty "${pass[@]}" --local-user "$key!" --detach-sign --no-armor \
      --output "$f.sig" "$f" 2>/dev/null || die "cannot sign ${f##*/}"
  echo "${f##*/}: signed"
done
echo "signed by $key: $release"
