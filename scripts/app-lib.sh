# Shared by the scripts of this folder and the workflows (sourced, not run): where a bundled app's source
# comes from and what its package may hold. grassfield-cast-helper goes the same way: it is no app of ours, but a program of
# someone else's, optional for the desktop (README.md, "The optional program").
#
#   app_names NAME            sets $bin (the app's binary), $desktop (its .desktop file, or empty: then it has no icon either),
#                             $meta (its metainfo file, or empty), $lib (its one helper library under usr/lib/<binary>/, or
#                             empty) and $repo (the one GitHub repository its source may come from); returns 1 for a name that
#                             is not a bundled app
#   app_path_ok NAME PATH     0 if PATH (as bsdtar lists it: a folder ends in /) is one of the app's own paths
#
# The paths are EXACTLY the app's own: .PKGINFO, .BUILDINFO, .MTREE; usr/bin/<its binary> alone; usr/share/applications/<its
# .desktop> alone and its hicolor icons (<binary>.png or .svg under hicolor/<size>/apps/), if it has a .desktop file
# (grassfield-cast-helper has none: its binary and its licences are all it may hold); its metainfo file if it has one; its one
# helper library usr/lib/<binary>/<file> if it has one (Sanaga 0.6's page helper, loaded by WebKit's page processes); and
# usr/share/licenses/<pkgname>/ with what is below. No .INSTALL (no scriptlet), no other binary, no hook, no usr/share/doc.
# And every segment of every path, the licence files included, is made only of [A-Za-z0-9._@+-]: no space, control byte,
# newline or invalid UTF-8 (libalpm writes a file name raw, one per line, into the local database: a name with a newline
# would read back as another entry), and no segment starts with a dot except .PKGINFO, .BUILDINFO and .MTREE at the top.

# The packages of the list below are optional: nothing of the desktop needs them, so none of them can hold a release back. One whose
# fetch or build fails is left out of the build with a warning (build.yml), and what the channel has of it stays there
# (published-optional.sh, sign-release.sh prepare). To take one out of the channel, take its name out of this list: nothing else.
optional_apps=(grassfield-cast-helper)

app_names() {
  case $1 in
    grassfield-sanaga) bin=sanaga desktop=sanaga.desktop meta=site.grassfield.Sanaga.metainfo.xml lib=libsanaga_page_helper.so repo=grassfieldhq/sanaga ;;
    grassfield-notes) bin=grassfield-notes desktop=grassfield-notes.desktop meta="" lib="" repo=grassfieldhq/grassfield-notes ;;
    grassfield-cast-helper) bin=cast-helper desktop="" meta="" lib="" repo=Conava/cast-helper ;;
    *) return 1 ;;
  esac
}

app_path_ok() {
  local LC_ALL=C name=$1 p=$2 bin desktop meta lib repo icon seg rest
  app_names "$name" || return 1
  [[ -n $p && $p != /* && $p != *//* ]] || return 1
  # Plain segments only (bytes, not a locale's idea of letters).
  rest=${p%/}
  while :; do
    seg=${rest%%/*}
    [[ $seg =~ ^[A-Za-z0-9._@+-]+$ ]] || return 1
    if [[ $seg == .* ]]; then
      [[ $rest == "$seg" && ( $seg == .PKGINFO || $seg == .BUILDINFO || $seg == .MTREE ) ]] || return 1
    fi
    [[ $rest == */* ]] || break
    rest=${rest#*/}
  done
  case $p in
    .PKGINFO | .BUILDINFO | .MTREE | usr/ | usr/bin/ | usr/share/ | usr/share/licenses/ | "usr/bin/$bin" | "usr/share/licenses/$name/" | "usr/share/licenses/$name/"*) return 0 ;;
  esac
  [[ -n $desktop ]] || return 1
  case $p in
    usr/share/applications/ | usr/share/icons/ | usr/share/icons/hicolor/ | usr/share/metainfo/ | "usr/share/applications/$desktop") return 0 ;;
  esac
  icon="^usr/share/icons/hicolor/(scalable|[0-9]+x[0-9]+(@2)?)/(apps/($bin\.(png|svg))?)?$"
  [[ $p =~ $icon ]] && return 0
  [[ -n $meta && $p == "usr/share/metainfo/$meta" ]] && return 0
  [[ -n $lib && ( $p == usr/lib/ || $p == "usr/lib/$bin/" || $p == "usr/lib/$bin/$lib" ) ]] && return 0
  return 1
}
