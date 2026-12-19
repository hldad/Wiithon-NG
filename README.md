# Wiithon-NG

**English** | [中文](README_CN.md)

Wiithon-NG is a Wii backup manager for GNU/Linux: it writes ISO/WBFS/WDF images
to a WBFS partition or to the `wbfs/` directory of a FAT32 partition, and
manages the games stored there (rename, delete, extract, clone, covers and
metadata).

Current version **0.12.2**. The application is a single **PySide6** desktop
program: `wiithon_ng.py` is the only entry point and nothing in the project
depends on GTK. The Qt shell lives in `wiithon_ng/ui/`, the GTK-free services
(`repository`, `tasks`, `toolchain`, `archive`, `covers`, `device`, `progress`,
`wiitdb_import`) in `wiithon_ng/services/`, and the shared
configuration/XDG/resource-path helpers in `wiithon_ng/core/`. The Wii tooling
is not vendored: `wiithon_ng/services/toolchain.py` drives the distribution
packages `wit` (`wwt`/`wit`/`wdf`) and `libarchive` (`bsdtar`), and the project
compiles no native helper. Versions follow Semantic Versioning (`X.Y.Z`):
backward-compatible features raise the minor number.

## Features

- **Partition detection**: WBFS partitions, FAT32 `wbfs/` libraries, empty
  FAT32 volumes and unmounted devices; the sidebar shows the state of each one
  and offers "Format as WBFS".
- **Game management**: add ISO/WBFS/WDF images, RAR/7z archives, recursive
  directory import; rename title and IDGAME, delete, extract and format (two
  confirmations) on WBFS partitions and FAT32 `wbfs/` libraries alike.
- **Input and theme**: keyboard navigation and shortcuts (Delete, F2, Ctrl+E,
  Ctrl+O, Ctrl+F), drag-and-drop import of images, archives and folders, and
  built-in light/dark themes that follow the desktop colour scheme.
- **Batch and migration**: multi-selection in the list, batch delete/extract,
  batch cover download, 1:1 clone, clone all, ISO ↔ WBFS/WDF conversion.
- **Metadata and covers**: GameTDB covers/disc images (including 3D and custom
  ones), WIITDB online download and local zip/XML import.
- **UI experience**: search filter, column sorting, remembered column widths
  and filters, context menu, storage statistics in the status bar, background
  task progress and cancellation, Simplified Chinese UI (follow system /
  English / Simplified Chinese).

## Repository layout

| Path | Purpose |
| --- | --- |
| `wiithon_ng.py` | PySide6 entry point (run directly during development) |
| `wiithon_ng/ui/` | Qt shell: `app.py`, main window, models, settings dialog, theme, i18n, cover/WIITDB bridges and `task_qt.py` |
| `wiithon_ng/services/` | GTK-free services: data access, task queue, toolchain, archive, covers, locks, progress and WIITDB import |
| `wiithon_ng/core/` | Shared, GTK-free `config`, `util`, `wiitdb_schema`, XDG and resource-path modules |
| `wiithon_ng/translations/` | Qt translation source and compiled catalogue; stays at the package root |
| `scripts/` | Detection scripts resolved by `config.DETECTOR_*` |
| `tests/` | pytest suite (data layer, task layer, headless UI) |
| `packaging/arch/` | Arch `PKGBUILD` and `.SRCINFO` |
| `packaging/debian/build-deb.sh` | Debian/Ubuntu `.deb` build script |
| `docs/` | Testing guide, hardware acceptance checklist, library guide and the translator credit (`TRANSLATORS`) |
| `doc/` | Runtime version metadata (`VERSION`, `REVISION`) and a note on the `doc/` vs `docs/` split |
| `pyproject.toml` | Python project metadata, runtime/test dependencies and pytest configuration |

## Requirements

- Python 3.10+ (CI uses 3.13).
- Python dependencies: `PySide6`, `SQLAlchemy`.
- Qt runtime libraries: `libEGL.so.1`, `libGL.so.1`
  (Debian/Ubuntu: `libegl1 libgl1`; Arch: `mesa`).
- Wii tooling from the distribution: `wwt`/`wit`/`wdf` (Arch/Debian: `wit`)
  and `bsdtar` (Arch: `libarchive`, Debian/Ubuntu: `libarchive-tools`).
  Wiithon-NG ships no native helpers of its own and compiles nothing.
- Other runtime tools: `wget`, `unzip`, `file`, `util-linux`, `imagemagick`,
  `xdg-utils`, `systemd`.
- Accessing disk devices requires the current user to be in the `disk` group:
  `sudo gpasswd -a $USER disk` (takes effect after logging in again).
- No GTK/PyGObject is needed: the GTK3 interface and the old command line were
  removed in 0.5, and neither the application nor the test suite imports `gi`.

## Installation and running

### From source (recommended for development)

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -U pip
pip install PySide6 SQLAlchemy pytest

# Distribution packages with the Wii tooling (choose one)
sudo apt install wit libarchive-tools     # Debian/Ubuntu
sudo pacman -S wit libarchive             # Arch

# Start the PySide6 interface
python3 wiithon_ng.py
# or make run-qt
```

The interface and the tests start without those tools (tests fake them through
`WIITHON_NG_WWT`/`WIITHON_NG_WIT`/`WIITHON_NG_WDF`/`WIITHON_NG_BSDTAR`), but
real add/extract/format operations need `wwt`, image conversion needs `wit` and
RAR/7z import needs `bsdtar`. A missing tool is reported with the package that
ships it on the detected distribution.

There is no command-line interface any more: every operation runs from the Qt
window.

### Library usage

The `core/` + `services/` layer can also be installed as the Qt-free
`wiithon-ng-core` distribution (SQLAlchemy is its only required Python
dependency). Importing `wiithon_ng.api` has no XDG/database/logging side
effects; initialize explicit storage before database reads or writes:

```python
import wiithon_ng.api as api

api.initialize(database_path="/tmp/wiithon/library.db", create_schema=True)
print(api.load_partitions())
print(api.load_games())
```

Use `paths=...` for an isolated config/data/cache/state/runtime profile, or
no arguments for the normal XDG profile. The façade exports typed dataclasses,
repository read/write operations, clone/convert/cover/WIITDB helpers, progress
and the task manager; existing internal module paths remain available.
`pip install 'wiithon-ng-core[gui]'` only adds PySide6—it does **not** add the
excluded desktop UI to the core wheel. See [docs/LIBRARY.md](docs/LIBRARY.md)
for installation, external `wwt`/`wit`/`wdf`/`bsdtar` and detector-script
requirements, cancellation/progress contracts and thread/process-lock limits.

## Arch Linux

```bash
cd packaging/arch
makepkg -si
```

The package installs `/usr/bin/wiithon-ng` and, under
`/usr/share/wiithon-ng/`, the Qt entry point, `wiithon_ng/ui/`,
`wiithon_ng/services/`, `wiithon_ng/core/` and the `.qm` translations,
`scripts/` (the detection scripts,
`/usr/share/wiithon-ng/scripts/`) and `resources/`.
It depends on `wit` and `libarchive` for the Wii tooling and does not build or
install any native helper. `pkgver` in the PKGBUILD is a static placeholder
that CI overrides from the tag; for local packaging adjust `pkgver`/`pkgrel`
manually. `.SRCINFO` must stay in sync with the PKGBUILD:

```bash
makepkg --printsrcinfo > .SRCINFO          # on Arch
python3 packaging/arch/make-srcinfo.py --write   # when makepkg is unavailable
```

### Debian/Ubuntu

`packaging/debian/build-deb.sh` stages the Qt application only (no GTK, no
Python 2, no vendored helpers); the generated package depends on `wit` and
`libarchive-tools` for the Wii tooling:

```bash
bash packaging/debian/build-deb.sh \
  --distro debian --suite trixie --version 0.12.2 --output dist
```

## Read-only resource paths

`config.WIITHON_FILES` anchors `resources/`, `doc/` and the detection scripts.
`wiithon_ng.core.paths` resolves it in this order:
non-empty `WIITHON_NG_FILES`; the directory containing the `wiithon_ng` package
(source checkout or `/usr/share/wiithon-ng`); then
`$sys.prefix/share/wiithon-ng` and `/usr/share/wiithon-ng` for site-packages
installations. `config.SCRIPTS_DIR` additionally honours
`WIITHON_NG_SCRIPTS_DIR`, then `<WIITHON_FILES>/scripts`, then
`WIITHON_FILES`. Version data is read from `<WIITHON_FILES>/doc` first, with
the corresponding `share/doc/wiithon-ng` directory beside the resource root,
`sys.prefix`, or `/usr` as fallback. `resources/` only holds read-only install
assets (icons, images, the bundled sample covers and the GNOME Files
extension); downloaded or custom covers stay in the XDG cache and the database
in the XDG data root, so the installed asset tree is never a user-data
location and nothing is migrated into it.

## Data directories

Wiithon-NG follows the XDG Base Directory specification. Each `XDG_*_HOME`
variable is used only when it is a non-empty absolute path; otherwise the
defaults below apply. An absolute `WIITHON_NG_HOME` overrides all five roots
with `config/`, `data/`, `cache/`, `state/` and `runtime/` subdirectories.

| Purpose | Environment variable | Application directory |
| --- | --- | --- |
| config | `XDG_CONFIG_HOME` | `$XDG_CONFIG_HOME/wiithon-ng` (default `~/.config/wiithon-ng`) |
| data/DB | `XDG_DATA_HOME` | `$XDG_DATA_HOME/wiithon-ng` (default `~/.local/share/wiithon-ng`) |
| cache/covers | `XDG_CACHE_HOME` | `$XDG_CACHE_HOME/wiithon-ng` (default `~/.cache/wiithon-ng`) |
| state/logs | `XDG_STATE_HOME` | `$XDG_STATE_HOME/wiithon-ng` (default `~/.local/state/wiithon-ng`) |
| runtime | `XDG_RUNTIME_DIR` | `$XDG_RUNTIME_DIR/wiithon-ng` (only used when set; otherwise lock files live in `$XDG_CACHE_HOME/wiithon-ng/runtime`, default `~/.cache/wiithon-ng/runtime`) |

The database lives under `bdd/` in the data directory, `proceso.log` under
`logs/` in the state directory, and covers/disc images under `covers/`,
`caratulas/` and `discos/` in the cache directory. The old `~/.wiithon-ng`
directory is neither read nor migrated.

## Tests

```bash
# Full suite (conftest sets QT_QPA_PLATFORM=offscreen and isolates HOME)
python3 -m pytest -q

# Headless smoke test only
QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_smoke_offscreen.py

# Syntax check + smoke test
make qt-check
```

Expected results are documented in [docs/TESTING.md](docs/TESTING.md)
(currently `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` reports
`899 passed, 1 skipped`). The tests isolate `HOME` and the XDG directories
(config/data/cache/state/runtime), so they never read or write the real user
directories or the old `~/.wiithon-ng`; they also run without GTK/PyGObject.
Write operations, cancellation and failure recovery on real USB/WBFS/FAT32 media
are verified manually according to
[docs/ACCEPTANCE-hardware.md](docs/ACCEPTANCE-hardware.md).

## Packaging and CI

- `.github/workflows/ci.yml`: on push/PR to `main`, installs Python 3.13,
  PySide6, SQLAlchemy, pytest and `libegl1 libgl1`, then runs the headless
  pytest suite.
- `.github/workflows/build-packages.yml`: on push to `main`, on `v*` tag
  pushes or when triggered manually, builds the Debian (trixie) and Ubuntu
  (resolute) `.deb` packages and the Arch package, and uploads them as
  artifacts; a tag also creates a GitHub Release, uploads all artifacts and
  `SHA256SUMS`. The release body is taken from the matching version section of
  `CHANGELOG.md`.

## Versioning and releases

- The version is derived from `doc/VERSION` (which maps the revision number in
  `doc/REVISION` to a version) together with `doc/REVISION`; the current one is
  `0.12.2` (revision `19`). These two files are the single source of truth for
  source/application versioning; installed core distributions prefer
  `importlib.metadata` as described in [docs/LIBRARY.md](docs/LIBRARY.md). The
  `version` field in `pyproject.toml` only feeds Python tooling and is kept in
  sync in the same release commit (a test fails when they differ). Versions
  follow Semantic Versioning (`X.Y.Z`): backward-compatible features raise the
  minor number.
- Version changes are recorded in [CHANGELOG.md](CHANGELOG.md) with Added /
  Changed / Fixed / Removed sections, newest version first.
- Release steps:
  1. add a `## [X.Y.Z] - YYYY-MM-DD` section at the top of `CHANGELOG.md`;
  2. update the revision mapping in `doc/VERSION` and `doc/REVISION`, then align
     `pyproject.toml` and `packaging/arch/PKGBUILD`/`.SRCINFO`;
  3. commit: `chore(release): bump version to X.Y.Z`;
  4. create an annotated tag on the latest `main` commit:
     `git tag -a vX.Y.Z -m "Wiithon-NG X.Y.Z"`, push `main` first and then the
     tag;
  5. the tag triggers `build-packages.yml`, which builds and publishes the
     packages; the release body is taken automatically from the `## [X.Y.Z]`
     section of `CHANGELOG.md`.
- Tags are always named `vX.Y.Z` (for example `v0.8`, `v0.9.3`). Never reuse or
  move an existing tag.
- The repository Actions need Read and write permissions; the `release` job
  depends on `permissions: contents: write`.

## License

This project is released under the GNU General Public License v3 (GPLv3); see
[LICENSE](LICENSE) for the full text.

## Acknowledgements

Wiithon-NG is based on the code and design of the original **Wiithon** project
(<https://launchpad.net/wiithon>); thanks to the original authors and all
contributors. This project is a new, independently continued version released
under the GNU General Public License v3 (GPLv3); the copyright and license
notices of the original project are kept in [LICENSE](LICENSE) and the
translator credit in [docs/TRANSLATORS](docs/TRANSLATORS).
