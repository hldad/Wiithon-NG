#!/usr/bin/env bash
# Build a Debian binary package for the PySide6 build of Wiithon-NG.
#
# The legacy debian/ directory is a debhelper 9 / GTK / Python 2 tree kept only
# as a historical reference and is not used here. CI builds the package with
# dpkg-deb directly so the same staging logic runs on Debian, Ubuntu and UOS
# containers without pulling a modern debhelper stack into old releases.
#
# The native helpers (wiithon_wrapper, wiithon_wbfs_file, wiithon_unrar, wwt,
# wdf2iso, iso2wdf) must be built beforehand, for example with:
#   make libwbfs_binding/wiithon_wrapper unrar-nonfree/wiithon_unrar \
#        wbfs_file_2.9/wiithon_wbfs_file wiimms-wbfs-tool/wwt \
#        wiimms-wbfs-tool/wdf2iso wiimms-wbfs-tool/iso2wdf

set -euo pipefail

DISTRO=""
SUITE=""
VERSION=""
ARCH="$(dpkg --print-architecture 2>/dev/null || echo amd64)"
OUTPUT=""
MAINTAINER="Wiithon-NG contributors <wiithon-ng@users.noreply.github.com>"

usage() {
	cat <<'EOF'
Usage: build-deb.sh --distro <debian|ubuntu|uos> --suite <suite> [options]

  --distro NAME   Target distribution family (required)
  --suite NAME    Target suite/codename, used in the package version (required)
  --version VER   Upstream version; defaults to the value of doc/VERSION
  --arch ARCH     Debian architecture; defaults to dpkg --print-architecture
  --output DIR    Directory for the .deb file; defaults to <repo>/dist
EOF
}

die() {
	echo "build-deb.sh: $*" >&2
	exit 1
}

while (( $# )); do
	case "$1" in
		--distro) DISTRO="${2:?--distro needs a value}"; shift 2 ;;
		--suite) SUITE="${2:?--suite needs a value}"; shift 2 ;;
		--version) VERSION="${2:-}"; shift 2 ;;
		--arch) ARCH="${2:?--arch needs a value}"; shift 2 ;;
		--output) OUTPUT="${2:?--output needs a value}"; shift 2 ;;
		-h|--help) usage; exit 0 ;;
		*) die "unknown argument: $1" ;;
	esac
done

[[ -n "$DISTRO" ]] || die "--distro is required"
[[ -n "$SUITE" ]] || die "--suite is required"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
[[ -f "$REPO_ROOT/wiithon_ng.py" ]] || die "not inside the Wiithon-NG source tree: $REPO_ROOT"

if [[ -z "$VERSION" ]]; then
	VERSION="$(python3 "$REPO_ROOT/doc/VERSION" \
		"$(cat "$REPO_ROOT/doc/REVISION" 2>/dev/null || echo 0)")"
fi
[[ -n "$VERSION" ]] || die "cannot determine the package version"

# Per-distribution runtime metadata. python3-gi and gir1.2-gtk-3.0 are needed
# because util.py still imports gi_compat at module level; drop them once the
# business layer no longer imports GTK.
# UOS 20 (Debian 10 base) ships neither PySide6 nor SQLAlchemy >= 1.4, so the
# Qt binding is a Recommends there and the SQLAlchemy constraint is relaxed.
case "$DISTRO" in
	debian)
		DEPENDS="python3, python3-sqlalchemy (>= 1.4), python3-pyside6.qtwidgets, python3-gi, gir1.2-gtk-3.0, unzip, wget, file, util-linux, xdg-utils"
		RECOMMENDS=""
		;;
	ubuntu)
		DEPENDS="python3, python3-sqlalchemy (>= 1.4), python3-pyside6.qtwidgets, python3-gi, gir1.2-gtk-3.0, unzip, wget, file, util-linux, xdg-utils"
		RECOMMENDS=""
		;;
	uos)
		DEPENDS="python3, python3-sqlalchemy, python3-gi, gir1.2-gtk-3.0, unzip, wget, file, util-linux, xdg-utils"
		RECOMMENDS="python3-pyside6"
		;;
	*)
		die "unsupported distro: $DISTRO (expected debian, ubuntu or uos)"
		;;
esac

# "+" sorts newer than the plain 1.31-514 of the old GTK packages, so apt
# upgrades an existing installation instead of holding it back.
PKG_VERSION="${VERSION}+${SUITE}"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
ROOT="$WORK/root"

install -d "$ROOT/DEBIAN" \
	"$ROOT/usr/bin" \
	"$ROOT/usr/share/wiithon-ng" \
	"$ROOT/usr/share/applications" \
	"$ROOT/usr/share/pixmaps" \
	"$ROOT/usr/share/doc/wiithon-ng" \
	"$ROOT/usr/share/man/man1"

# Python application: Qt entry point plus the business modules and the legacy
# GTK modules needed by the wiithon-ng-gtk launcher.
cp -a "$REPO_ROOT"/*.py "$ROOT/usr/share/wiithon-ng/"
cp -a "$REPO_ROOT/wiithon_ng" "$ROOT/usr/share/wiithon-ng/"
cp -a "$REPO_ROOT/legacy" "$ROOT/usr/share/wiithon-ng/"
find "$ROOT/usr/share/wiithon-ng" -name '__pycache__' -type d -prune -exec rm -rf {} +
find "$ROOT/usr/share/wiithon-ng" -type d -exec chmod 755 {} +
find "$ROOT/usr/share/wiithon-ng" -type f -exec chmod 644 {} +
chmod 755 "$ROOT/usr/share/wiithon-ng/wiithon_ng_gtk.py" \
	"$ROOT/usr/share/wiithon-ng/wiithon_ng.py" \
	"$ROOT/usr/share/wiithon-ng/legacy/loading.py"

# Native helpers built from the bundled C/C++ sources.
NATIVE=(
	"libwbfs_binding/wiithon_wrapper:wiithon_wrapper"
	"unrar-nonfree/wiithon_unrar:wiithon_unrar"
	"wbfs_file_2.9/wiithon_wbfs_file:wiithon_wbfs_file"
	"wiimms-wbfs-tool/wwt:wiithon_wwt"
	"wiimms-wbfs-tool/wdf2iso:wiithon_wdf2iso"
	"wiimms-wbfs-tool/iso2wdf:wiithon_iso2wdf"
)
missing=()
for item in "${NATIVE[@]}"; do
	src="${item%%:*}"
	dst="${item##*:}"
	if [[ ! -x "$REPO_ROOT/$src" ]]; then
		missing+=("$src")
		continue
	fi
	install -m755 "$REPO_ROOT/$src" "$ROOT/usr/share/wiithon-ng/$dst"
done
if (( ${#missing[@]} )); then
	die "missing native helpers: ${missing[*]} (build them with make first)"
fi

# Detection and debug shell scripts: config resolves them through
# WIITHON_NG_SCRIPTS_DIR / <root>/scripts, so they are installed below scripts/.
install -d "$ROOT/usr/share/wiithon-ng/scripts"
install -m755 "$REPO_ROOT"/scripts/wiithon_autodetectar*.sh \
	"$REPO_ROOT/scripts/wiithon_debug.sh" \
	"$ROOT/usr/share/wiithon-ng/scripts/"
install -m755 "$REPO_ROOT/wiithon_extract.sh" "$ROOT/usr/share/wiithon-ng/"

# Resources, documentation and version files read by config/util.
cp -a "$REPO_ROOT/recursos" "$ROOT/usr/share/wiithon-ng/"
find "$ROOT/usr/share/wiithon-ng/recursos" -type d -exec chmod 755 {} +
find "$ROOT/usr/share/wiithon-ng/recursos" -type f -exec chmod 644 {} +
cp -a "$REPO_ROOT/doc" "$ROOT/usr/share/wiithon-ng/"
find "$ROOT/usr/share/wiithon-ng/doc" -type d -exec chmod 755 {} +
find "$ROOT/usr/share/wiithon-ng/doc" -type f -exec chmod 644 {} +
install -m644 "$REPO_ROOT/doc/VERSION" "$REPO_ROOT/doc/REVISION" \
	"$REPO_ROOT/doc/TRANSLATORS" "$ROOT/usr/share/doc/wiithon-ng/"
install -m644 "$REPO_ROOT/LICENSE" "$ROOT/usr/share/doc/wiithon-ng/LICENSE"
install -m644 "$REPO_ROOT/doc/LICENCIA" "$ROOT/usr/share/doc/wiithon-ng/copyright"

# Desktop entry and icons.
install -m644 "$REPO_ROOT/wiithon-ng.desktop" \
	"$ROOT/usr/share/applications/wiithon-ng.desktop"
install -m644 "$REPO_ROOT/recursos/icons/wiithon-ng.png" \
	"$REPO_ROOT/recursos/icons/wiithon-ng.svg" \
	"$REPO_ROOT/recursos/icons/wiithon-ng.xpm" \
	"$ROOT/usr/share/pixmaps/"

# Launchers: the Qt UI is the default entry point, the GTK UI stays available
# next to it until feature parity is reached.
cat > "$ROOT/usr/bin/wiithon-ng" <<'EOF'
#!/bin/sh
exec python3 /usr/share/wiithon-ng/wiithon_ng.py "$@"
EOF
chmod 755 "$ROOT/usr/bin/wiithon-ng"
cat > "$ROOT/usr/bin/wiithon-ng-gtk" <<'EOF'
#!/bin/sh
exec python3 /usr/share/wiithon-ng/wiithon_ng_gtk.py "$@"
EOF
chmod 755 "$ROOT/usr/bin/wiithon-ng-gtk"

# Translations.
if command -v msgfmt >/dev/null 2>&1; then
	for po in "$REPO_ROOT"/po/*.po; do
		[[ -e "$po" ]] || continue
		lang="$(basename "$po" .po)"
		install -d "$ROOT/usr/share/locale/$lang/LC_MESSAGES"
		msgfmt -o "$ROOT/usr/share/locale/$lang/LC_MESSAGES/wiithon-ng.mo" "$po"
	done
else
	echo "build-deb.sh: msgfmt not found, translations skipped" >&2
fi

# Man pages.
install -Dm644 "$REPO_ROOT/po/man/man1/wiithon-ng.1.gz" \
	"$ROOT/usr/share/man/man1/wiithon-ng.1.gz"
if [[ -e "$REPO_ROOT/po/man/es/man1/wiithon-ng.1.gz" ]]; then
	install -Dm644 "$REPO_ROOT/po/man/es/man1/wiithon-ng.1.gz" \
		"$ROOT/usr/share/man/es/man1/wiithon-ng.1.gz"
fi

# Distribution-tagged changelog: makes the target visible with
# "apt changelog wiithon-ng" and in the package metadata.
{
	printf 'wiithon-ng (%s) %s; urgency=medium\n\n' "$PKG_VERSION" "$SUITE"
	printf '  * Automated build for %s (%s).\n' "$DISTRO" "$SUITE"
	printf '  * Source: %s/%s/commit/%s\n' \
		"${GITHUB_SERVER_URL:-https://github.com}" \
		"${GITHUB_REPOSITORY:-hldad/Wiithon-NG}" \
		"${GITHUB_SHA:-unknown}"
	printf '\n -- %s  %s\n' "$MAINTAINER" "$(LC_ALL=C date -R)"
} | gzip -9n > "$ROOT/usr/share/doc/wiithon-ng/changelog.Debian.gz"
chmod 644 "$ROOT/usr/share/doc/wiithon-ng/changelog.Debian.gz"

INSTALLED_SIZE="$(du -sk "$ROOT" | cut -f1)"
{
	printf 'Package: wiithon-ng\n'
	printf 'Version: %s\n' "$PKG_VERSION"
	printf 'Architecture: %s\n' "$ARCH"
	printf 'Maintainer: %s\n' "$MAINTAINER"
	printf 'Installed-Size: %s\n' "$INSTALLED_SIZE"
	printf 'Depends: %s\n' "$DEPENDS"
	if [[ -n "$RECOMMENDS" ]]; then
		printf 'Recommends: %s\n' "$RECOMMENDS"
	fi
	printf 'Section: games\n'
	printf 'Priority: optional\n'
	printf 'Homepage: https://github.com/hldad/Wiithon-NG\n'
	printf 'X-Wiithon-NG-Distro: %s\n' "$DISTRO"
	printf 'X-Wiithon-NG-Suite: %s\n' "$SUITE"
	printf 'Description: WBFS partition manager and Wii backup manager (PySide6)\n'
	printf ' Wiithon-NG manages Wii backup games stored on WBFS and FAT32 partitions.\n'
	printf ' This build ships the PySide6 desktop interface and the bundled native\n'
	printf ' helpers (wiithon_wrapper, wiithon_wbfs_file, wiithon_unrar, wwt,\n'
	printf ' wdf2iso, iso2wdf).\n'
} > "$ROOT/DEBIAN/control"
chmod 644 "$ROOT/DEBIAN/control"

OUTPUT="${OUTPUT:-$REPO_ROOT/dist}"
mkdir -p "$OUTPUT"
DEB="$OUTPUT/wiithon-ng_${PKG_VERSION}_${ARCH}.deb"
rm -f "$DEB"
dpkg-deb --build --root-owner-group "$ROOT" "$DEB"

echo "built: $DEB"
dpkg-deb --info "$DEB"
