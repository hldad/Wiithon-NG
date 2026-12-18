# Wiithon-NG

**English** | [中文](README_CN.md)

Wiithon-NG is a Wii backup manager for GNU/Linux: it writes ISO/WBFS/WDF images
to a WBFS partition or to the `wbfs/` directory of a FAT32 partition, and
manages the games stored there (rename, delete, extract, clone, covers and
metadata).

Current version **0.4**. The UI layer has moved from GTK3 to **PySide6**:

- `wiithon_ng.py` — PySide6 interface, the default entry point; the main flow
  does not depend on GTK;
- `wiithon_ng_gtk.py` — the old GTK3 interface and command line, kept as a
  behavioural reference and retired once feature parity is reached.

The roadmap and remaining work are tracked in
[docs/TODO-pyside6.md](docs/TODO-pyside6.md).

## Features

- **Partition detection**: WBFS partitions, FAT32 `wbfs/` libraries, empty
  FAT32 volumes and unmounted devices; the sidebar shows the state of each one
  and offers "Format as WBFS".
- **Game management**: add ISO/WBFS/WDF images, RAR/7z archives, recursive
  directory import; rename title and IDGAME, delete, extract, format (two
  confirmations).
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
| `wiithon_ng/` | Qt shell: main window, models, data access, task queue, covers, WIITDB, settings, theme, translations |
| `wiithon_ng_gtk.py` | Legacy GTK3/CLI entry point (thin launcher, `/usr/bin/wiithon-ng-gtk`) |
| `legacy/` | Legacy GTK3 window, CLI and helpers; reference only, never imported by the Qt shell |
| `scripts/` | Detection/debug scripts resolved by `config.DETECTOR_*` (`wiithon_extract.sh` is still at the root) |
| `config.py`, `util.py`, `wiitdb_schema.py`, `xdg_paths.py` | Shared, GTK-free business layer reused by both front-ends |
| `libwbfs_binding/`, `wbfs_file_2.9/`, `unrar-nonfree/`, `wiimms-wbfs-tool/` | C helper tools shipped with the source |
| `tests/` | pytest suite (data layer, task layer, headless UI) |
| `packaging/arch/` | Arch `PKGBUILD` and `.SRCINFO` |
| `packaging/debian/build-deb.sh` | Debian/Ubuntu `.deb` build script |
| `docs/` | Testing guide, rewrite TODO, hardware acceptance checklist |

## Requirements

- Python 3.10+ (CI uses 3.13).
- Python dependencies: `PySide6`, `SQLAlchemy`.
- Qt runtime libraries: `libEGL.so.1`, `libGL.so.1`
  (Debian/Ubuntu: `libegl1 libgl1`; Arch: `mesa`).
- Native helper tools (`wiithon_wrapper`, `wiithon_wbfs_file`, `wiithon_unrar`,
  `wwt`, `wdf2iso`, `iso2wdf`): built from source, see below.
- Other runtime tools: `wget`, `unzip`, `file`, `util-linux`, `imagemagick`,
  `xdg-utils`, `systemd`.
- Accessing disk devices requires the current user to be in the `disk` group:
  `sudo gpasswd -a $USER disk` (takes effect after logging in again).
- GTK3 (`python-gobject`, `gir1.2-gtk-3.0`) is only needed by the legacy GTK
  interface; the Qt interface and the test suite no longer depend on it.

## Installation and running

### From source (recommended for development)

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -U pip
pip install PySide6 SQLAlchemy pytest

# Build the C helper tools shipped with the source (same target set as CI)
make libwbfs_binding/wiithon_wrapper unrar-nonfree/wiithon_unrar \
     wbfs_file_2.9/wiithon_wbfs_file wiimms-wbfs-tool/wwt \
     wiimms-wbfs-tool/wdf2iso wiimms-wbfs-tool/iso2wdf

# Start the PySide6 interface
python3 wiithon_ng.py
# or make run-qt
```

The interface and the tests start without the helper tools (tests use a fake
detector/wrapper), but real write operations such as add, extract and format
need the binaries built above (the old aggregate target `make compile` also
runs gettext and a `bzr` version check; `.bzr` no longer exists, so it is not
recommended).

Legacy GTK3 interface and command line:

```bash
python3 wiithon_ng_gtk.py          # GTK3 interface
python3 wiithon_ng_gtk.py -l       # list games from the command line, see -h for the rest
```

### Arch Linux

```bash
cd packaging/arch
makepkg -si
```

The package installs `/usr/bin/wiithon-ng`, `/usr/bin/wiithon-ng-gtk`, and the
Python code, shared modules, `wiithon_ng/`, `legacy/` (the legacy GTK modules),
`scripts/` (the detection/debug scripts, `/usr/share/wiithon-ng/scripts/`),
translation directory and native tools under `/usr/share/wiithon-ng/`;
`wiithon_extract.sh` stays in the install root. `pkgver` in the PKGBUILD is a
static placeholder that CI overrides from the tag; for local packaging adjust
`pkgver`/`pkgrel` manually. `.SRCINFO` must stay in sync with the PKGBUILD:

```bash
makepkg --printsrcinfo > .SRCINFO          # on Arch
python3 packaging/arch/make-srcinfo.py --write   # when makepkg is unavailable
```

### Debian/Ubuntu

The legacy `debian/` directory only maintains the GTK3 entry point and is
marked as no longer actively maintained. For the PySide6 version use:

```bash
make libwbfs_binding/wiithon_wrapper unrar-nonfree/wiithon_unrar \
     wbfs_file_2.9/wiithon_wbfs_file wiimms-wbfs-tool/wwt \
     wiimms-wbfs-tool/wdf2iso wiimms-wbfs-tool/iso2wdf

bash packaging/debian/build-deb.sh \
  --distro debian --suite trixie --version 0.4 --output dist
```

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
(currently `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` is green). The tests
isolate `HOME` and the XDG directories (config/data/cache/state/runtime), so
they never read or write the real user directories or the old `~/.wiithon-ng`;
they also do not require GTK3. Write
operations, cancellation and failure recovery on real USB/WBFS/FAT32 media are
verified manually according to
[docs/ACCEPTANCE-hardware.md](docs/ACCEPTANCE-hardware.md).

## Packaging and CI

- `.github/workflows/ci.yml`: on push/PR to `main`, installs Python 3.13,
  PySide6, SQLAlchemy, pytest and `libegl1 libgl1`, then runs the headless
  pytest suite.
- `.github/workflows/build-packages.yml`: on push to `main`/`rewrite-qt`, on
  `v*` tag pushes or when triggered manually, builds the Debian (trixie) and
  Ubuntu (resolute) `.deb` packages and the Arch package, and uploads them as
  artifacts; a tag also creates a GitHub Release, uploads all artifacts and
  `SHA256SUMS`. The release body is taken from the matching version section of
  `CHANGELOG.md`.

## Versioning and releases

- The version is derived from `doc/VERSION` (which maps the revision number in
  `doc/REVISION` to a version) together with `doc/REVISION`; the current one is
  `0.4` (revision `3`).
- Version changes are recorded in [CHANGELOG.md](CHANGELOG.md) with Added /
  Changed / Fixed / Removed sections, newest version first.
- Release steps:
  1. add a `## [X] - YYYY-MM-DD` section at the top of `CHANGELOG.md`;
  2. update the revision mapping in `doc/VERSION` and `doc/REVISION`;
  3. commit: `chore(release): bump version to X`;
  4. create an annotated tag on the latest `main` commit:
     `git tag -a vX -m "Wiithon-NG X"`, push `main` first and then the tag;
  5. the tag triggers `build-packages.yml`, which builds and publishes the
     packages; the release body is taken automatically from the `## [X]`
     section of `CHANGELOG.md`.
- Tags are always named `vX` (for example `v0.4`). Never reuse or move an
  existing tag.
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
notices of the original project are kept in [doc/LICENCIA](doc/LICENCIA) and
[debian/copyright](debian/copyright).
