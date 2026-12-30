#!/usr/bin/env bash
# The optional packages (scripts/app-lib.sh, optional_apps) as the channel has them now, when the release build does not hold that very file:
# the file and its .sig, for sign-release.sh prepare. It puts them in the release, after their signature is checked, if the build has none or an
# older one. Without that the new database would not name them, and nobody could install them any more, or it would name an
# older one, which tools/publish.py refuses with the whole release.
#
#   published-optional.sh CHANNEL RELEASE_DIR OUT      BUCKET and ENDPOINT in the environment, and the `aws` command line
#
# "Now" is the database of the snapshot the channel's pointer names, so what is taken is never older than what people have. It only
# downloads: nothing here is believed, the pointer and the database only say which file to fetch. Prints one line for each
# package the build does not have at all. A channel with no pointer, or whose database has no such package, has nothing to keep: exit 0. Any other answer of
# the bucket: exit 1. Usage: 2.
set -euo pipefail
[[ $# == 3 && $1 =~ ^(stable|beta)$ && -d $2 && -d $3 && -n ${BUCKET:-} && -n ${ENDPOINT:-} ]] ||
  { echo "usage: BUCKET=... ENDPOINT=... published-optional.sh stable|beta RELEASE_DIR OUT" >&2; exit 2; }
base=$1/x86_64 release=$2 out=$3
# shellcheck source=app-lib.sh
source "$(dirname "$0")/app-lib.sh"
die() { echo "published-optional.sh: $*" >&2; exit 1; }
get() { aws --endpoint-url "$ENDPOINT" s3api get-object --bucket "$BUCKET" --key "$base/$1" "$2" 2>&1 >/dev/null; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
current="" # the current database's entries, read once
for name in "${optional_apps[@]}"; do
  if [[ -z $current ]]; then
    if ! err=$(get pointer "$work/pointer"); then
      grep -qE '\(404\)|Not Found|NoSuchKey' <<<"$err" || die "$base/pointer: $err"
      exit 0
    fi
    snapshot=$(sed -n 's/^{"snapshot": "\([0-9]\{8\}T[0-9]\{6\}Z-[0-9a-f]\{12\}\)"}$/\1/p' "$work/pointer")
    [[ -n $snapshot ]] || die "$base/pointer names no snapshot"
    err=$(get "snap/$snapshot/grassfield.db" "$work/db") || die "snapshot $snapshot: grassfield.db: $err"
    current=$(tar -xOf "$work/db" --wildcards '*/desc') || die "snapshot $snapshot: grassfield.db cannot be read"
  fi
  file=$(awk -v n="$name" '/^%FILENAME%$/ { getline f } /^%NAME%$/ { getline; if ($0 == n) print f }' <<<"$current")
  [[ -n $file ]] || continue
  [[ $file =~ ^$name-[A-Za-z0-9._+]+-[1-9][0-9]*-x86_64\.pkg\.tar\.zst$ ]] || die "an unexpected file name for $name in the published database"
  [[ ! -f $release/$file ]] || continue # already published, already fetched with the others (build.yml)
  for f in "$file" "$file.sig"; do
    err=$(get "$f" "$out/$f") || die "$base/$f: $err"
  done
  [[ -n $(find "$release" -maxdepth 1 -name "$name-*.pkg.tar.zst" -print -quit) ]] ||
    echo "$name is not in this build: $file, published in $1, stays."
done
