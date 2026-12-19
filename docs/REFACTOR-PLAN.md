# Root directory refactor plan (Python modules, shell scripts, Makefile)

> Status: **all phases applied**. This file was the deliverable of the
> planning round and changed no code. Phases 1-3 (dead-file removal, `legacy/`,
> `scripts/`) were applied on branch `refactor/layout-phase1` on top of `main`
> `0ab3895e1953f267e751143e9b4f9a38c05765d8` (`v0.3`); phase 5 (GTK/CLI
> retirement) was applied on branch `refactor/retire-gtk` on top of `main`
> `7368bc897307fa19e91718c612cf9b64e969731e` (`v0.4`) and shipped in 0.5.
> Phase 4 (`wiithon_ng/core/`) was subsequently executed for 0.6 on
> `refactor/core-package`, using the Qt-only approach and **no root-level
> compatibility shims**; the original GTK migration instructions below are
> historical. Each phase section records its status and deviations.
> Phase 6 (incremental tidy-up) started in 0.9.1: items 1-2 (`doc/` vs
> `docs/history/` split and `pyproject.toml`) are applied; item 3
> (`recursos/` → `resources/`) is applied in 0.9.2; item 4 (the `ui/`/
> `services/` split) was completed across 0.9.3 and 0.9.4: the UI group is in
> `wiithon_ng/ui/` and the service group in `wiithon_ng/services/`, with no
> compatibility shims.
> Chinese translation follows the English part: see [§11](#11-中文版).

**Part I — English**

Contents

1. [Why the root is a problem](#1-why-the-root-is-a-problem)
2. [Verified baseline](#2-verified-baseline)
3. [File-by-file inventory](#3-file-by-file-inventory)
4. [Classification: keep / move / delete / needs confirmation](#4-classification)
5. [Target layouts](#5-target-layouts)
6. [Phased migration](#6-phased-migration)
7. [Redundancy removal list with evidence](#7-redundancy-removal-list)
8. [Verification matrix](#8-verification-matrix)
9. [Risks and open questions](#9-risks-and-open-questions)
10. [Draft TODO entry (not applied)](#10-draft-todo-entry)
11. [中文版](#11-中文版)

## 1. Why the root is a problem

The repository root holds 24 Python modules (8,652 lines), 6 shell scripts (5 of
them shipped) and a 500-line `Makefile`. Only three of those modules are
consumed by the PySide6 shell (`config`, `util`, `wiitdb_schema`); of the
remaining 20, nineteen form a closed GTK/CLI cluster that only
`wiithon_ng_gtk.py` reaches and one (`test.py`) is reached by nothing. Nothing
in the tree records which files are shared, which are legacy and which are dead,
and the file lists are duplicated in three packagers (`Makefile`
`copy_archives`, `packaging/arch/PKGBUILD` `package()`,
`packaging/debian/build-deb.sh`), so any move silently changes what users get
while the test suite stays green.

## 2. Verified baseline

Measured in a throw-away venv (Python 3.13.5, PySide6 + SQLAlchemy + pytest);
the sandbox image lacks `libEGL.so.1`, so `libegl1` was unpacked locally and
exposed through `LD_LIBRARY_PATH`.

| Check | Command | Result |
| --- | --- | --- |
| Full suite | `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` | **488 passed, 1 skipped** (skip: `makepkg` not installed), 107 s |
| Byte-compile (CI set) | `python3 -m compileall -q wiithon_ng wiithon_ng.py` | exit 0 |
| Byte-compile (all root modules) | `python3 -m compileall -q .` | exit 0; one `SyntaxWarning` at `test.py:180` |
| PKGBUILD/.SRCINFO sync | `python3 packaging/arch/make-srcinfo.py --check` | exit 0 |
| Shell syntax | `bash -n` on all 6 `.sh` | all exit 0 |
| Ruff (pyflakes rules) | `ruff check --select F,E9 *.py` | 606 findings, dominated by `_` from `gettext.install()`; real ones in [§7](#7-redundancy-removal-list) |
| Vulture, whole tree, 80 % | `vulture --min-confidence 80 *.py wiithon_ng tests` | **no** unused function/class/method |

Consequence used throughout this plan: the legacy cluster cannot be executed in
CI at all. This sandbox has no PyGObject (`import gi` → `ModuleNotFoundError`)
and no Python `libxml2` binding (`import libxml2` → `ModuleNotFoundError`), so
`gui.py`, `core.py`, `preferencias.py` and `trabajo.py`/`wiitdb_xml.py` are
verifiable only by importing them on a GTK host.

## 3. File-by-file inventory

"Shipped by" = which packager installs the file: **M** = `Makefile`
(`copy_archives`), **A** = `packaging/arch/PKGBUILD`, **D** =
`packaging/debian/build-deb.sh`.

### 3.1 Root Python modules

| File | LOC | Responsibility | Referenced by | Shipped by | Still needed? |
| --- | --- | --- | --- | --- | --- |
| `wiithon_ng.py` | 12 | Qt entry, calls `wiithon_ng.ui.app.main()` | `Makefile` (`run-qt`, `qt-compile`), PKGBUILD/deb launchers, `tests/test_no_gtk_in_qt.py`, README | M A D | Yes — primary entry |
| `config.py` | 186 | XDG profile paths (config/data/cache/state/runtime; default DB under `~/.local/share/wiithon-ng`), DB URI, helper/script paths, import-time `AUTOINIT` side effects | `wiithon_ng/{__init__,models,main_window,repository,covers,cover_ui,tasks,archive}.py`, `util.py`, 16 test modules, 15 root modules | M A D | Yes — shared layer |
| `util.py` | 833 | Lazy GTK proxy, SQLAlchemy sessions, HTTP/download helpers, wrapper glue, `getVersionRevision()` | `wiithon_ng/repository.py`, `config.py`, 13 root modules | M A D | Yes — shared layer |
| `wiitdb_schema.py` | 454 | SQLAlchemy models (`Juego`, `Particion`, `Preferencia`, `JuegoWIITDB`, …) | `repository.py`, `wiitdb_import.py`, 20 test modules, 7 root modules | M A D | Yes — shared layer |
| `core.py` | 482 | `WiithonCORE`: legacy business facade (unpack, sync, jobs) | `wiithon_ng_gtk.py` only | M A D | Legacy only; `from gi_compat import gtk` (l.12) is unused (ruff F401), so the module is behaviourally GTK-free |
| `trabajo.py` | 718 | Threaded job pool + WIITDB jobs; imports `wiitdb_xml` | `gui.py`, `extraer.py` | M A D | Legacy only |
| `gui.py` | 2,775 | GTK3 main window (`WiithonGUI`) | `wiithon_ng_gtk.py` | M A D | Legacy only |
| `preferencias.py` | 491 | GTK settings dialog; reads/writes `Preferencia` rows | `core.py`, `wiithon_ng_gtk.py` | M A D | Legacy only (Qt uses `wiithon_ng/ui/settings_dialog.py`, which does **not** import it) |
| `wiitdb_xml.py` | 450 | WIITDB importer built on the `libxml2` binding | `trabajo.py` | M A D | Legacy only (Qt uses `wiithon_ng/wiitdb_import.py`) |
| `cli.py` | 521 | `WiithonCLI` (list/add/extract/format/…) | `wiithon_ng_gtk.py` | M A D | Yes for now — the only CLI; retirable only after the Qt CLI (TODO §8 P2) |
| `test.py` | 186 | Scratchpad: four `if False:` blocks plus string blobs | nothing | M A D (via `./*.py`) | **No** |
| `wiithon_ng_gtk.py` | 141 | Legacy entry: GTK UI or CLI depending on arguments | `wiithon-ng-gtk` launchers (M A D), README | M A D | Yes while GTK is shipped |
| `animar.py` | 55 | Busy-icon animation driver | `gui.py` | M A D | GTK only |
| `builder_wrapper.py` | 57 | `GtkBuilder` wrapper | `gui.py` | M A D | GTK only |
| `conversor.py` | 111 | ISO↔WBFS/WDF conversion action | `gui.py` | M A D | GTK only |
| `extraer.py` | 85 | Extract action | `gui.py` | M A D | GTK only |
| `estadistica.py` | 218 | Combinatorics helpers + `MuestraEstadistica` for the stats view | `gui.py` | M A D | GTK UI only (no GTK import itself) |
| `fila_treeview.py` | 26 | `FilaTreeview`: selected-row wrapper for `GtkTreeView` | `gui.py` | M A D | GTK only |
| `informacion_gui.py` | 103 | Details-panel markup builder | `gui.py` | M A D | GTK only |
| `loading.py` | 63 | GTK splash window; computes its own `recursos/imagenes` path | spawned from `wiithon_ng_gtk.py:121` via `config.LOADING_APP`; `chmod 755` in M A D | M A D | GTK only; **path change is packaging-visible** |
| `pool.py` | 73 | Generic worker-thread pool | `trabajo.py`, `test.py` | M A D | Legacy only |
| `selector_ficheros.py` | 57 | GTK file chooser | `gui.py` | M A D | GTK only |
| `textview_custom.py` | 227 | `GtkTextView` markup/tag helpers; imports `libxml2` | `gui.py` | M A D | GTK only |
| `gi_compat.py` | 328 | GTK2→GTK3 compatibility shims (`gtk`, `gobject`, `pango`, glade) | 12 legacy modules, `util.py` (lazily) | M A D | Legacy only |

### 3.2 Root shell scripts

| Script | Size | Responsibility | Referenced by | Shipped by | Still needed? |
| --- | --- | --- | --- | --- | --- |
| `wiithon_autodetectar.sh` | 1,943 B | Enumerates WBFS partitions, prints `;@;` records | `config.DETECTOR_WBFS` (`config.py:146`), `repository.py:1351-1352`, `wiithon_debug.sh:9` | M A D | Yes |
| `wiithon_autodetectar_lector.sh` | 951 B | Detects optical reader devices | `config.DETECTOR_WBFS_LECTOR` (`config.py:147`) → only `cli.py:411` | M A D | Only for the legacy CLI |
| `wiithon_autodetectar_fat32.sh` | 2,706 B | Enumerates FAT32 partitions with a `wbfs/` library | `config.DETECTOR_WBFS_FAT32` (`config.py:148`), `repository.py:1303`, `tests/test_fat32_detect.py:35` | M A D | Yes |
| `wiithon_debug.sh` | 485 B | Collects a bug-report log | no code reference; hardcodes `/usr/share/wiithon-ng/wiithon_autodetectar.sh` (l.9) and `/usr/bin/wiithon-ng` (l.5) | M A D | Yes (support tool) |
| `wiithon_extract.sh` | 2,963 B | Batch extraction through the installed CLI | no code reference; README/man page do not mention it | M A D | Needs confirmation |
| `publish.sh` | 55 B | `vim COMMIT; make commit; bzr push lp:wiithon` | nothing; `.bzr` does not exist | not shipped | **No** |

### 3.3 Makefile targets

| Target(s) | Role | Status |
| --- | --- | --- |
| `help`/`ayuda`, `run-qt`, `qt-compile`, `qt-smoke`, `qt-check`, `test` | developer entry points | keep |
| `compile`, `all` | aggregate build: `gen_rev_now` + `lang` + 6 native tools | native part removed in 0.9.0; `compile` is a no-op, `gen_rev_now` (Bazaar) is gone and gettext is decoupled |
| ~~`wbfs_file_2.9/wiithon_wbfs_file`, `libwbfs_binding/wiithon_wrapper`, `unrar-nonfree/wiithon_unrar`, `wiimms-wbfs-tool/{wwt,wdf2iso,iso2wdf}`~~ | vendored native helpers | **removed in 0.9.0**: `wiithon_ng/toolchain.py` + the `wit`/`libarchive` packages replace them |
| `making_directories`, `preinst`, `copy_archives`, `set_permisses`, `postinst`, `install`, `install4ppa`, `install_auto`, `permisos`, `uninstall`, `delete_archives_installation`, `postrm`, `purge` | system install layout for `DESTDIR` builds | keep — **must be updated by every layout phase** |
| `clean`, `clean_*` | per-tool clean-up | keep |
| `po/plantilla.pot`, `recursos/glade/%.ui.h`, `po/%.po`, `po/locale/%/…mo`, `lang`, `lang_enable`, `lang_disable`, `fuzzyies`, `clean_gettext` | GTK gettext pipeline; the pot rule depends on `*.py` and `recursos/glade/*.ui` | keep until GTK retires; **breaks if `legacy/` or `recursos/glade/` move without the rule** |
| `dependencies`, `dependencies_extra` | apt packages + `dpkg -i python2_pkgs/*.deb` (Makefile:63-67) | needs confirmation (Py2 GTK2 debs) |
| `deb`, `deb_sign`, `deb_and_install`, `deb_only_install`, `generate_changelog`, `inc-ppa`, `ppa-upload-inc`, `new-ppa`, `ppa-upload-new` | debhelper / PPA / Launchpad, not used by CI | needs confirmation (`build-deb.sh` does not use `debian/`) |
| `commit`, `log`, `gen_rev_now`, `gen_rev_next` | Bazaar commits and revision bump | delete (no `.bzr`) |
| `runEN` | `LANGUAGE=en wiithon-ng` on an installed system | needs confirmation |

### 3.4 Other root entries (context, not moved by this plan)

`pytest.ini` (`testpaths = tests` — root `test.py` is therefore not collected),
`wiithon-ng.desktop` (`Exec=/usr/bin/wiithon-ng`, unaffected by module moves),
`AGENTS.md`, `NOTES.md`, `CHANGELOG.md`, `LICENSE`, `.gitignore`, `.bzrignore`
(removed in 0.7; the earlier TODO §7 retention decision was reversed), `TODO` (Spanish scratch
list), `doc/` (historical Spanish docs + `VERSION`/`REVISION` read at runtime),
`po/` (GTK gettext + man pages), `recursos/` (glade UI, images, icons),
`debian/` (legacy debhelper tree), `python2_pkgs/` (868 KB of Py2 `.deb`s),
`packaging/`, `docs/`, `tests/`.

## 4. Classification

**keep at the root (all phases)**
`wiithon_ng.py`, `wiithon_ng_gtk.py` (thin legacy launcher), `pytest.ini`,
`Makefile`, `LICENSE`, `CHANGELOG.md`, `AGENTS.md`, `NOTES.md`,
`.gitignore`, `wiithon-ng.desktop` (`.bzrignore` was kept then and removed in 0.7).

**keep, then `move` to `wiithon_ng/core/` (phase 4)**
`config.py`, `util.py`, `wiitdb_schema.py` (file name kept — it is referenced by
tests, docs and `from wiitdb_schema import *` in `trabajo.py`).

**move to `legacy/` (phase 2), delete with the GTK UI (phase 5)**
`gui.py`, `cli.py`, `core.py`, `trabajo.py`, `preferencias.py`, `wiitdb_xml.py`,
`gi_compat.py`, `animar.py`, `builder_wrapper.py`, `conversor.py`, `extraer.py`,
`estadistica.py`, `fila_treeview.py`, `informacion_gui.py`, `loading.py`,
`pool.py`, `selector_ficheros.py`, `textview_custom.py`.

**move to `scripts/` (phase 3)**
`wiithon_autodetectar.sh`, `wiithon_autodetectar_lector.sh`,
`wiithon_autodetectar_fat32.sh`, `wiithon_debug.sh`; `wiithon_extract.sh` only
with maintainer approval.

**delete**
`test.py` (phase 1), `publish.sh` (phase 1),
`recursos/bazaar-plugins/gnulog.py` (phase 1), root `TODO` (phase 1);
`gi_compat.py`, `recursos/glade/`, `debian/`, `python2_pkgs/` and the Bazaar/deb
Makefile targets after phase 5.

**needs confirmation**
`cli.py` + `wiithon_autodetectar_lector.sh` (when does the CLI retire?),
`wiithon_extract.sh`, `wiithon_debug.sh`, `python2_pkgs/*.deb`,
`debian/` + `make deb`/PPA targets, `recursos/nautilus-wiithon-ng-extension/`,
`doc/` Spanish documents, `po/` GTK catalogues,
and the `util.py` per-file vulture candidates (used only by `gui.py`).

## 5. Target layouts

Two options: the first is low risk and recommended for 0.3, the second is the
thorough end state.

### 5.1 Option A — low risk (recommended for 0.3)

```
wiithon_ng.py            Qt entry (unchanged)
wiithon_ng_gtk.py        legacy entry, kept as a thin launcher
config.py                shared layer stays at the root
util.py
wiitdb_schema.py
legacy/                  __init__.py + the 18 GTK/CLI/demo modules
scripts/                 wiithon_autodetectar*.sh, wiithon_debug.sh(, wiithon_extract.sh)
recursos/ po/ doc/ docs/ packaging/ tests/ Makefile …   unchanged
```

Why this is the low-risk option: `python3 wiithon_ng_gtk.py` puts the repository
root on `sys.path[0]`, so `import config` / `import util` inside `legacy/*.py`
keep resolving without a shim. The only functional edits are (a) the sibling
imports inside `legacy/`, (b) `config.LOADING_APP` → `legacy/loading.py`, and
(c) the three packaging file lists. Entry points, launchers and the desktop
file do not change.

### 5.2 Option B — thorough (0.4, or 0.3 if the team accepts more churn)

```
wiithon_ng.py                 # 3-line bootstrap: main()
wiithon_ng/
    core/                     # shared, GTK-free layer
        __init__.py
        config.py
        util.py
        wiitdb_schema.py
        paths.py              # NEW: install-root / data-dir / scripts resolution
    app.py … (existing Qt modules)
legacy/                       # until GTK parity
scripts/
recursos/                     # keep the name: it is referenced by config, gui, loading, packaging
doc/ docs/ packaging/ tests/ po/ Makefile
```

The root then contains only the entry point plus build/meta files. The layout
sketch above is the plan as written for 0.4; the tree that actually shipped
uses `resources/` instead of `recursos/` (renamed in 0.9.2) and no longer has
`legacy/`, `po/` or `debian/`.

Three prerequisites come from the code itself:

1. **`config.WIITHON_FILES` is the anchor of everything.** It is
   `os.path.dirname(config.py)` (`config.py:26`) and is used to derive
   `recursos/` (`models.py:20`, `gui.py`, `animar.py`), `doc/` (`util.py:626`),
   the detection scripts and `LOADING_APP`. The helper constants that used to
   hang off it (`WBFS_APP`, `WBFS_FILE`, `WDF_TO_ISO`, `ISO_TO_WDF`, `WWT`,
   `config.py:36-37,149-152`) were deleted together with the vendored sources in
   0.9.0. Moving `config.py` into `wiithon_ng/core/` silently repoints the rest
   to `/usr/share/wiithon-ng/wiithon_ng/core/…`. A `paths.py` that resolves the
   install root independently (env override → installed root → source root) is
   mandatory, not optional.
2. **`config` has import-time side effects** (`config.py:140-144`), and
   `wiithon_ng/__init__.py:15-19` switches them off with
   `WIITHON_NG_CONFIG_AUTOINIT=0` *before* importing `config`. As soon as the
   GTK entry imports `wiithon_ng.core.config`, the package `__init__` runs
   first and the GTK behaviour (delete old DBs, copy bundled covers) changes.
   The clean fix is to delete the import-time block and call
   `config.inicializar_almacenamiento(...)` explicitly from both entries; the
   GTK entry must then request the legacy defaults (`migrar_bdd=True,
   copiar_elementos=True`).
3. **`config` ↔ `util` circular import** (`config.py:14` imports `util`;
   `util.py:34` imports `config`). Inside a package the cycle stays legal, but
   it is the reason both modules must move together in one commit.

Recommended shim for one release: root `config.py`, `util.py` and
`wiitdb_schema.py` that re-export the package module with a
`DeprecationWarning`, so user scripts that do `python3 -c "import config"`
keep working; delete the shims in the next release.

### 5.3 `scripts/` feasibility and packaging impact

Feasible, with a bounded blast radius — the complete reference set is:

- code: three constants (`config.py:146-148`);
- tests: one path (`tests/test_fat32_detect.py:35`);
- packagers: `Makefile` (`copy_archives` l.141-145, `set_permisses` l.180-182),
  `PKGBUILD` (`package()`, l.106-108), `build-deb.sh` (l.139-142);
- scripts themselves: `wiithon_debug.sh:9`.

Installed path changes from `/usr/share/wiithon-ng/<script>` to
`/usr/share/wiithon-ng/scripts/<script>`. No man page or README references the
old path (checked `po/man`, `doc/MANUAL`, `README.md`). Because tests
monkeypatch `config.DETECTOR_*` with fake scripts, **the suite cannot detect a
wrong install path** — all three packagers must move in the same commit as
`config.py`, and §8 adds an explicit layout assertion.

## 6. Phased migration

Global rule: each phase is its own branch/commit series; a phase may not start
before the previous phase's row in [§8](#8-verification-matrix) is green on
`main`. Phases must not be mixed with feature work, and every phase ships a
`NOTES.md` review entry.

### Phase 1 — remove proven-dead files (0.3)

**Status: done** (0.4, `refactor/layout-phase1`): `test.py`, `publish.sh`,
`recursos/bazaar-plugins/gnulog.py` and root `TODO` are deleted; no build edit
was needed.

- Scope: delete `test.py`, `publish.sh`, `recursos/bazaar-plugins/`, root
  `TODO`. No build edit is required: none of them is referenced by code, tests,
  `Makefile` or the release workflows (they are only swept into packages by
  `./*.py` and `cp -a recursos`).
- Imports: none.
- Tests/packaging/desktop: no change; `test.py` simply stops being installed.
- Rollback: `git revert`.
- Exit criteria: suite 488/1;
  `git grep -nE 'test\.py|publish\.sh|bazaar-plugins' -- '*.py' Makefile packaging`
  prints nothing; `make-srcinfo.py --check` still exit 0.

### Phase 2 — `legacy/` for the GTK cluster (0.3)

**Status: done** (0.4, `refactor/layout-phase1`): the 18 modules moved and every
sibling import is now `legacy.<module>`; `config.LOADING_APP`,
`util._GtkLazy`, `legacy/loading.py`'s `recursos/` path, the three packagers and
the `po/plantilla.pot` prerequisites were updated. The manual GTK start is still
required on a GTK host (CI has no PyGObject).

- Scope: add `legacy/__init__.py`, move the 18 modules listed in §4. Keep
  `wiithon_ng_gtk.py` at the root as the launcher contract
  (`/usr/bin/wiithon-ng-gtk`).
- Import changes: 15 sibling import lines inside `legacy/*.py`
  (`from legacy.animar import Animador`, …); `wiithon_ng_gtk.py` imports
  `legacy.{preferencias,cli,gui,core}`; `config.LOADING_APP` →
  `<root>/legacy/loading.py`. Imports of `config`/`util`/`wiitdb_schema` stay
  unchanged (root remains on `sys.path`).
- Shims: none.
- Packaging: add `legacy/` to `copy_archives`, `PKGBUILD` and `build-deb.sh`;
  move the `chmod 755` of `loading.py` to the new path; add `legacy/*.py` to the
  `po/plantilla.pot` prerequisites (otherwise GTK translations lose strings).
- Desktop entry: unchanged.
- Rollback: revert the single commit; no user data is touched.
- Exit criteria: suite green; `compileall` covers `legacy/`;
  `bash -n` unchanged; layout tests green; **manual** check on a GTK host that
  `python3 wiithon_ng_gtk.py -h` and the GTK window still start (CI cannot).

### Phase 3 — `scripts/` + explicit path resolution (0.3)

**Status: done** (0.4, `refactor/layout-phase1`): the four detection/debug
scripts moved, `config.SCRIPTS_DIR` resolves `WIITHON_NG_SCRIPTS_DIR` →
`<root>/scripts` → `<root>`, `wiithon_debug.sh` points at the new installed
path, and `tests/test_packaging_layout.py` asserts the packager layout against
`config.DETECTOR_*`. `wiithon_extract.sh` stays at the root (needs confirmation).

- Scope: create `scripts/`, move the four detection/debug scripts (and
  `wiithon_extract.sh` if approved). Add script-directory resolution to
  `config.py` (`WIITHON_NG_SCRIPTS_DIR` → `<root>/scripts` → `<root>` fallback)
  and point `DETECTOR_*` at it; fix `wiithon_debug.sh:9`.
- Import changes: none.
- Shims: the fallback order above keeps an un-repackaged checkout working.
- Tests/packaging/desktop: `tests/test_fat32_detect.py:35`; `Makefile`
  (`copy_archives`, `set_permisses`), `PKGBUILD`, `build-deb.sh`; desktop entry
  unchanged.
- Rollback: revert; the fallback makes the old and new layouts coexist during
  the transition.
- Exit criteria: §8 row 3, including a real run of
  `bash scripts/wiithon_autodetectar_fat32.sh` and an assertion that the
  installed script path in each packager matches `config.DETECTOR_WBFS`.

### Phase 4 — shared layer into `wiithon_ng/core/` (implemented in 0.6)

**Status: done in 0.6 with a revised Qt-only scope.** `config.py`, `util.py`,
`wiitdb_schema.py` and `xdg_paths.py` moved to `wiithon_ng/core/`; there are no
root-level forwarding shims. New `core/paths.py` resolves `WIITHON_NG_FILES`,
the package-adjacent source/install root, then `sys.prefix/share/wiithon-ng`
and `/usr/share/wiithon-ng`; it also reads `doc/VERSION`/`REVISION` before the
installed `share/doc/wiithon-ng` fallback. The circular `config` ↔ `util`
import was removed by moving version/path primitives into `paths.py`.
`wiithon_ng/__init__.py` forces `WIITHON_NG_CONFIG_AUTOINIT=0` before importing
`config` (overriding an external `1`), and its existing explicit directory
initialisation is unchanged. All Qt, test, Makefile, Arch and deb
imports/install rules were updated; scripts themselves do not import these
Python modules. The GTK migration and one-release shims below were obsolete
after phase 5. Automated
result: **677 passed, 1 skipped**, plus real Arch `package()` and deb
build/extraction layout simulations using placeholder native executables.
Physical native-tool operation and real hardware remain unverified.

- Original scope (historical, superseded where it mentions GTK/shims): move
  `config.py`, `util.py`, `wiitdb_schema.py`; add `paths.py`;
  remove the `AUTOINIT` import-time block and call
  `inicializar_almacenamiento()` explicitly from `wiithon_ng.py`/`app.py` and
  from the GTK entry (with the legacy defaults).
- Import changes: 8 Qt modules (`config`), 1 (`util`), 2 (`wiitdb_schema`);
  16 test modules (`config`) and 20 (`wiitdb_schema`); 15 root modules (`config`),
  13 (`util`) and 7 (`wiitdb_schema`) — the root counts include `test.py`, which
  is gone after phase 1.
- Shims: the three root re-export modules (§5.2) for one release.
- Tests/packaging/desktop: packagers must stop copying `./*.py` blindly and
  list the real set; `tests/test_no_gtk_in_qt.py` gains the new package path;
  desktop entry unchanged.
- Rollback: revert; the shims keep the previous commit importable during the
  transition, and the XDG data layout (`$XDG_DATA_HOME/wiithon-ng`, default
  `~/.local/share/wiithon-ng`) is untouched.
- Exit criteria: suite 488/1; `pytest tests/test_no_gtk_in_qt.py` proves
  `wiithon_ng.core` imports without `gi`; packaging layout tests; a manual GTK
  run confirming that old-DB migration still happens on the GTK path.

### Phase 5 — retire the GTK front-end (0.5)

**Status: done** (0.5, `refactor/retire-gtk`): the user confirmed the
retirement, so `legacy/`, `wiithon_ng_gtk.py`, `recursos/glade/`, `po/`, the
root `debian/`, `python2_pkgs/` and `wiithon_extract.sh` are deleted; the
shared layer lost `config.LOADING_APP`, the `recursos/glade` paths and
`util`'s GTK proxy/`Entry`/gettext helpers; `Makefile`, `PKGBUILD`,
`.SRCINFO`, `build-deb.sh` and the package workflow ship the Qt application
only. `po/man` disappears with `po/`, so neither packager installs a man page
any more. Phase 4 was initially dropped with the second front-end, then
reopened and completed in 0.6 as recorded above.

- Scope: delete `legacy/`, `wiithon_ng_gtk.py`, `recursos/glade/`, `debian/`,
  `python2_pkgs/`, the `wiithon-ng-gtk` launchers, the Bazaar/deb/PPA/py2
  Makefile targets and the gettext pipeline rules; `po/` and
  `wiithon_extract.sh` go with them.
- Import changes: none.
- Shims: none.
- Tests/packaging/desktop: remove the GTK launcher from both packagers,
  `depends` (`python-gobject`, `gtk3`, `python-cairo`, `libxml2`) and the README
  GTK section.
- Rollback: revert; this is the only phase that removes a user-visible feature,
  so it needs the acceptance sign-off recorded in
  `docs/ACCEPTANCE-hardware.md`.
- Exit criteria: suite green after the removals, packages build, desktop entry
  still launches the Qt UI. **Met in 0.5**: `658 passed, 1 skipped`, the Arch
  `package()` and `build-deb.sh` staging were simulated into temporary roots
  (no `legacy/`, GTK launcher, gettext catalogue, man page or `python2_pkgs`
  entry), and `bash -n`/`make-srcinfo.py --check` pass. A real `makepkg` install
  and the hardware checklist are still pending.

### Phase 6 — incremental tidy-up (0.9.1 onwards)

**Status: items 1-2 done in 0.9.1, item 3 done in 0.9.2; item 4 was completed
across 0.9.3 (UI group) and 0.9.4 (service group).**
The user asked for small batches: the first one explicitly skipped renaming
`recursos/` and splitting `wiithon_ng/` into `ui/`/`services/`; the second one
did the rename only, leaving the module split for a later batch.

1. **Separate `doc/` from `docs/` — done in 0.9.1.** `doc/` now holds only
   release metadata: `VERSION`, `REVISION` and `LICENCIA`. The eleven
   historical Spanish documents (`CARACTERISTICAS`, `CHANGELOG`, `DEPS.txt`,
   `INSTALAR`, `LEEME`, `LINKS`, `MANUAL`, `NOVEDADES`,
   `PROCESO_NUEVO_IDIOMA`, `PROCESO_WBFS_FILE_ADAPTACION`, `TRANSLATORS`) moved
   to `docs/history/` with `git mv`, so their contents and history are intact.
   All consumers were re-checked: `wiithon_ng/core/paths.py` still reads
   `<root>/doc/VERSION`/`REVISION` (no change needed),
   `packaging/debian/build-deb.sh` still installs `doc/LICENCIA` as the Debian
   `copyright` file, and `Makefile`, `PKGBUILD` and `build-deb.sh` now take
   `TRANSLATORS` from `docs/history/`. `.github/workflows/build-packages.yml`
   only reads `doc/VERSION`/`REVISION`, so it is unaffected. New assertions in
   `tests/test_core_paths.py` and `tests/test_packaging_layout.py` pin the split.
2. **Add `pyproject.toml` — done in 0.9.1.** Project metadata, the real runtime
   dependencies (`PySide6`, `SQLAlchemy>=1.4`), optional `test`/`dev` extras and
   the pytest configuration (formerly `pytest.ini`, now deleted). Arch/Debian
   packaging and installation are unchanged and no PyPI installation is
   required. `doc/VERSION` + `doc/REVISION` remain the single source of truth;
   the `[project].version` copy only feeds Python tooling and
   `tests/test_core_paths.py::test_pyproject_version_matches_doc_version` fails
   if they drift, so the release bump updates both.
   - Risk (closed for this batch): moving the pytest configuration could change
     collection roots; `testpaths = ["tests"]` keeps the same 785 cases.
3. **Rename `recursos/` to `resources/` — done in 0.9.2.** The tree moved with
   `git mv`, so `icons`, `imagenes`, `caratulas_fix`, `discos_fix`,
   `donate.html` and `nautilus-wiithon-ng-extension` keep their contents and
   history. `wiithon_ng/core/paths.py` now anchors the root on `resources/`
   (`RESOURCES_DIR`), `config` renamed `WIITHON_FILES_RECURSOS*` to
   `WIITHON_FILES_RESOURCES*`, and `models.PLACEHOLDER_IMAGE` plus
   `config.ICONO` follow it. The `Makefile`, `PKGBUILD` and `build-deb.sh`
   install `/usr/share/wiithon-ng/resources/`; `.github/workflows/` and
   `scripts/` referenced no resource directory and needed no edit. No XDG user
   directory was touched: covers stay in the cache root and the database in the
   data root, and nothing is copied into the source tree. `tests/` gained a
   source-tree assertion, a staged `<prefix>/share/wiithon-ng` install check,
   the `/usr/share/wiithon-ng` prefix-candidate check and a packager-layout
   assertion so a half-renamed tree now fails.
   - Risk (closed for this batch): an existing installed 0.9.1 tree still has
     `recursos/`; the resolver only accepts `resources/`, so upgrading requires
     reinstalling the package (or `make install`) rather than mixing trees.
4. **Split `wiithon_ng/` into `ui/` and `services/` — UI group moved in 0.9.3;
   service group completed in 0.9.4.** The prerequisite safety net
   (`tests/test_import_layout.py`) was added first: it imports the entry point
   and every UI module, checks key behaviour of each and pins the one-way
   dependency (`services` must not import UI). Then `app.py`,
   `main_window.py`, `models.py`, `settings_dialog.py`, `theme.py`, `i18n.py`,
   `cover_ui.py`, `wiitdb_ui.py` and `task_qt.py` moved with `git mv` into
   `wiithon_ng/ui/` (with `wiithon_ng/ui/__init__.py`); `wiithon_ng.py` now
   calls `wiithon_ng.ui.app.main()`. `repository.py`, `tasks.py`,
   `toolchain.py`, `archive.py`, `covers.py`, `device.py`, `progress.py` and
   `wiitdb_import.py` remain at the `wiithon_ng/` root for the next batch;
   `core/` is untouched. `translations/` stays at `wiithon_ng/translations/`
   and `ui/i18n.py` resolves it from the parent package, so the installed
   catalogue layout is unchanged. No compatibility shims were created. The
   import-direction check found no service module importing a UI module. The
   packagers (`PKGBUILD` now installs `wiithon_ng/ui/*.py`; `Makefile` and
   `build-deb.sh` copy the whole package) and `pyproject.toml`
   (`packages = ["wiithon_ng", "wiithon_ng.ui", "wiithon_ng.core"]`) were
   updated; tests and docs use the new paths. Business logic and UI behaviour
   were not changed.

   The second sub-batch (0.9.4) expanded the safety net before moving anything:
   all eight service modules were imported and key pure behaviours checked,
   and the dependency guard was extended to `ui → services → core` (48 tests
   passed on the old layout). The same eight modules then moved with `git mv`
   into `wiithon_ng/services/` with a new `services/__init__.py`. Service
   imports, the Qt shell, lazy imports, tests, mock/dynamic targets,
   `PKGBUILD`, `pyproject.toml` and current documentation were updated.
   Debian's whole-tree copy and the Makefile needed no file-list change.
   `translations/`, `core/`, `ui/` and `wiithon_ng.py` stayed in place; no
   old-path shim, public API change or business-logic change was introduced.

Verification for the service batch (0.9.4): full offscreen pytest (844 passed,
1 skipped), `compileall`, isolated headless entry smoke
(`0 partitions · 0 games · DB v7`), `make-srcinfo.py --check`, `bash -n`,
`git diff --check` and documentation-link checks. A temporary
`0.9.4+trixie` `.deb` was built and unpacked; all service/UI modules imported
from its installed tree, the zh_CN `.qm` loaded, the icon resolved under the
package root and `util.getVersionRevision()` returned `('0.9.4', '')`.
`makepkg`, real `dpkg` installation and hardware acceptance remain unverified.

Verification for the split batch (0.9.3): full offscreen pytest (825 passed,
1 skipped), `compileall`, isolated headless smoke, `make-srcinfo.py --check`,
`bash -n` and `git diff --check`; a staged install and a built `.deb` both
resolved `wiithon_ng/ui/i18n.py` to `wiithon_ng/translations/*.qm` and
`config.WIITHON_FILES` to `<prefix>/share/wiithon-ng` with `resources/`
intact. A real `makepkg` install and the hardware checklist are still pending.

Verification for this batch (0.9.1): full offscreen pytest (785 passed,
1 skipped), `compileall`, isolated headless smoke, `make-srcinfo.py --check`,
`bash -n` and `git diff --check`; the `doc/VERSION` lookup, the packaged
`doc/LICENCIA` path and the new `docs/history/` paths were checked explicitly.

Verification for the rename batch (0.9.2): full offscreen pytest (789 passed,
1 skipped), `compileall`, isolated headless smoke, `make-srcinfo.py --check`,
`bash -n` and `git diff --check`; `build-deb.sh` was run and the resulting
`.deb` was unpacked to confirm `/usr/share/wiithon-ng/resources/` (icons,
images, `donate.html`, the bundled covers) plus the untouched XDG user-data
locations. A real `makepkg` install and the hardware checklist are still
pending.

### Phase 8 — L1 core-library boundary (shipped in 0.12.0)

**Status (0.12.0):** implemented as a source-distribution boundary, not a GUI
package split. `wiithon_ng`, `core` and `services` import without creating XDG
directories, a database, logs or Qt; `repository.initialize()` owns explicit
engine/session/schema setup and is called by `ui/app.py`. `wiithon_ng.api`
aggregates the existing common dataclasses and operations with `__all__` and
compatibility docstrings. `pyproject.toml` builds `wiithon-ng-core` with only
`SQLAlchemy>=1.4`, moves PySide6 to the `gui` extra and excludes
`ui/`/translations/resources from the wheel and sdist. Version metadata comes
from `importlib.metadata` first. [`LIBRARY.md`](LIBRARY.md) records embedding,
XDG, tool/detector, cancellation/progress and lock semantics.

Not done: separate GUI/Arch/deb binary packages, a cross-process device lock,
a stable 1.0 API or a PyPI release. Automatic detection still needs the
application `scripts/` directory outside the core wheel. Real USB/WBFS/FAT32
acceptance remains manual and unchanged.

### Phase 7 — performance and observability (T0-T7 shipped in 0.11.0)

**Status (0.11.0):** 7.0 (T0), 7.1 (T1), 7.2 (T2 + T3), 7.3 (T4), 7.4 (T5 +
T7) and 7.5 (T6) are implemented. T6 is code-ready but **disabled by default**
(`parallel_devices=False`, one worker, same-partition jobs still serialised) and
waits for the real two-drive acceptance before the switch is enabled; 7.6 (GUI
model changes) is deliberately not scheduled. The plan below is kept as the
reference and each completed item names its tests. 0.9.5 added the plan only;
0.10.0 delivered T0-T5 and 0.11.0 delivered T6/T7. The items come from the
audit in [`TODO-pyside6.md`](TODO-pyside6.md) §5A (IDs T0-T7). The
order is dependency-driven: measure first, then fix the correctness-critical
concurrency gap, then the cancellation/progress gaps, then logging, and only
then consider parallelism or GUI-model changes. Every step must keep the full
offscreen suite, `compileall`, `make-srcinfo.py --check` and the headless smoke
green.

1. **7.0 — Measurement before behaviour (T0, P0).** Add the opt-in benchmark
   harness described in §5A T0 (library scan, add-folder scan, model
   rebuild/filter/sort, 256 MiB copy). It must not join the default pytest
   selection and must not become a CI gate, because timing assertions are
   flaky on shared runners. Record machine and filesystem with every run.
   *Done when:* the command and its output format are documented in
   [`TESTING.md`](TESTING.md), and no existing test changes behaviour.
   *No device needed.*
2. **7.1 — One lock registry (T1, P1).** Make `repository` take the same
   `PartitionLocks` instance as `TaskManager` per device; keep the global lock
   for the SQLite transaction only. This is the prerequisite for any
   parallelism, so it comes before the copy/cancel work that may run inside the
   same helpers. Requires agreement with the data-layer owner on transaction
   boundaries and error semantics.
   *Done when:* same-device mutual exclusion between a queued job and a direct
   repository write is covered by a test, two devices run concurrently, and a
   clone still acquires both locks without deadlock.
   *Real hardware needed for the final confirmation (two WBFS drives).*
3. **7.2 — Cancellable long Python-side work (T2 + T3, P1).** First the two
   `shutil.copyfile` sites (FAT32 add and extract, including `.wbf1`
   companions) with a chunked copy that polls `cancel_event`, reports bytes and
   removes the partial output; then move the add-folder scan and its pre-check
   off the GUI thread and give `scan_add_directory()`/`find_images()` a cancel
   hook and optional progress callback.
   *Done when:* cancel is honoured within ~1 s and leaves no partial file, the
   window stays responsive during a deep scan, and the duplicate/invalid
   summaries keep their current behaviour.
   *Real hardware needed for the 4 GiB-class USB copy and for cancelling a
   real `wit`/`wwt` write (partial-write refresh behaviour).*
4. **7.3 — Progress coalescing (T4, P1).** Throttle task progress to a fixed
   rate at the listener boundary, always delivering the final value; keep the
   existing re-entrancy guards in the dialog code.
   *Done when:* a high-rate fake tool produces a bounded callback count and the
   last value is 100 %.
   *No device needed.*
5. **7.4 — Logging and metrics (T5 + T7, P1/P2).** Install a
   `RotatingFileHandler` on `config.HOME_WIITHON_LOGS_PROCESO`, add a level
   override, and emit one structured line per finished task (kind, devices,
   status, exit code, duration, MB/s when the tool reports a size). Log only;
   no UI change.
   *Done when:* starting the app produces one bounded, rotating log under the
   XDG state root and a finished add/clone/convert leaves a parseable duration
   line; no log file is created inside the source tree.
   *No device needed.*
6. **7.5 — Cross-device parallelism (T6, P2, shipped default-off).**
   `TaskManager` gained `parallel_devices` (default `False` → one worker;
   `True` → four workers) and `MainWindow` opts in only through
   `WIITHON_NG_PARALLEL_DEVICES=1`. Batch/progress semantics are unchanged and
   `_take_eligible()` still acquires every `task.lock_devices` lock before
   dispatch, so one drive keeps serialising.
   *Done when:* two drives overlap with a wall-clock proof and one drive still
   serialises. Fake-tool cases in `tests/test_tasks_runtime.py` cover the
   overlap, the same-partition serialisation and cancellation/failure
   isolation; the switch stays off until HW-70 passes on real hardware.
7. **7.6 — GUI model changes (conditional, not scheduled).** Lazy/batched
   list loading and search debouncing are **not** planned: there is no evidence
   of a bottleneck and a partition holds tens to hundreds of games. Revisit
   only if 7.0 measures `set_games`/filter/sort above ~100 ms or a refresh above
   ~1 s at a realistic library size; otherwise record the measurement and close
   the item.

Out of scope for this phase: changing the copy buffer size (CPython already uses
`sendfile`/`copy_file_range`), sparse-file handling, image splitting, a
cross-device `copy+delete` move, `as_completed`-style dispatch, AppImage/Flatpak
packaging and any new dependency.

## 7. Redundancy removal list

Every item below was re-verified in this workspace; the `doc/LICENCIA`, the GPL
texts, `LICENSE`, `docs/history/CHANGELOG` and the historical documents in
`docs/history/` are **explicitly excluded** from deletion.

### 7.1 Safe to delete now

| Item | Evidence |
| --- | --- |
| `test.py` (186 lines) | AST dump: four `if False:` blocks + three string expressions; no executable module-level code; `grep -rn "import test\b"` → nothing; `pytest.ini` has `testpaths = tests` and the default `python_files = test_*.py`, so it is not collected; it shadows the stdlib `test` package when the root is on `sys.path`; `compileall` emits a `SyntaxWarning` at `test.py:180` |
| `publish.sh` (55 B) | Content is `vim COMMIT; make commit; bzr push lp:wiithon`; `.bzr` does not exist; not referenced by any workflow, packager or test |
| `recursos/bazaar-plugins/gnulog.py` (10.6 KB) | Bazaar log plug-in; no reference in `*.py`, `Makefile`, `PKGBUILD`, `build-deb.sh` or `tests/`; only reaches the package through `cp -a recursos` |
| Root `TODO` (837 B) | Spanish scratch list; not referenced by code, `Makefile` or packaging; not installed by any packager (all three copy only `*.py`, the scripts, `recursos/`, `doc/`, `po/`, `LICENSE`, icons and the desktop file) |

### 7.2 Delete after the migration

| Item | Blocking dependency |
| --- | --- |
| 18 `legacy/` modules + `wiithon_ng_gtk.py` | all of them are reachable from `wiithon_ng_gtk.py`; the 12 widget/support modules are imported by `gui.py` (usage counts: `FilaTreeview` 4, `TextViewCustom` 4, `SelectorFicheros` 7, `InformacionGuiPresentacion` 2, `ActionConversor`/`ActionExtraer`/`Animador` 2 each, `PoolTrabajo` 3, `MuestraEstadistica` used at `gui.py:1628`) |
| `recursos/glade/` (`wiithon-ng.ui`, `.ui.h`) | loaded by `builder_wrapper.py` → `gui.py:43`; also an input of the `po/plantilla.pot` rule |
| `debian/` | only `make deb`/PPA targets; `build-deb.sh:4-6` states the directory is not used by the maintained path |
| `python2_pkgs/*.deb` (868 KB) | `Makefile:63-67` (`dependencies`) and `copy_archives` |
| Makefile: `commit`, `log`, `gen_rev_now`, `gen_rev_next`, `deb*`, `*-ppa*`, `generate_changelog`, `runEN`, `dependencies*`, gettext rules | Bazaar, debhelper/PPA and Py2 deps; drop with the files above |
| `po/` GTK catalogues | only the GTK UI and the man pages use them; Qt ships `.qm` |

### 7.3 Needs maintainer confirmation

| Item | Question / evidence |
| --- | --- |
| `cli.py` (+ `wiithon_autodetectar_lector.sh`) | The only CLI; `DETECTOR_WBFS_LECTOR` is referenced solely by `cli.py:411`, so retiring the CLI retires that script too. TODO §8 P2 says the Qt CLI is not implemented yet |
| `wiithon_extract.sh` | No code reference; no README/man mention; shipped by all three packagers |
| `wiithon_debug.sh` | No code reference, but it is the only bug-report helper |
| `core.py`, `trabajo.py`, `wiitdb_xml.py`, `preferencias.py` | Duplicated by `wiithon_ng/repository.py`, `wiitdb_import.py` and `settings_dialog.py`; deleting them early removes the only reference implementation |
| `recursos/nautilus-wiithon-ng-extension/` | Nautilus extension, self-contained `Makefile` + `nautilus.py`; not imported by the application and not a dead-code finding in the usual sense |
| `doc/*` (Spanish legacy docs; since 0.9.1 in `docs/history/`) and `po/` | historical/licence material: keep, do not list as redundant |
| `.bzrignore` | Removed in 0.7 by user request; the earlier TODO §7 retention decision was reversed and no file references it |
| `util.py` candidates from a per-file vulture run (`SesionWiiTDB` 103 lines, `descargarImagen`, `configurarLenguaje`, `getMagicISO`, …) | whole-tree vulture at 80 % reports **none** of them as unused: they are used by `gui.py`/`core.py`/`trabajo.py` (e.g. `trabajo.py:14` imports `SesionWiiTDB`). Removing them is only justified together with the GTK UI |

Incidental dead code worth a later cleanup (not a file removal):
`core.py` unused `import gi_compat.gtk` (ruff F401 at `core.py:12`),
`estadistica.py` unused `import math`, `trabajo.py` unused
`threading`/`subprocess`/`Semaphore`, `pool.py` unused `sys`/`subprocess`/
`threading`, `cli.py:65` unreachable code after `raise`, `textview_custom.py`
`a(...)` calls in `cargar_otros_tags` referring to an undefined local
(ruff F821, 29 hits).

## 8. Verification matrix

`QT = QT_QPA_PLATFORM=offscreen`. "Suite" = `$QT python3 -m pytest -q`
(expect **488 passed, 1 skipped** until a phase legitimately changes the count,
in which case the new number must be recorded in `docs/TESTING.md`).

| Phase | Required checks |
| --- | --- |
| 0 (baseline, before any change) | Suite; `python3 -m compileall -q wiithon_ng wiithon_ng.py`; `python3 -m compileall -q .`; `python3 packaging/arch/make-srcinfo.py --check`; `bash -n` on every `.sh`; `$QT python3 -m pytest -q tests/test_smoke_offscreen.py` |
| 1 (deletions) | Suite; `compileall`; `git grep -nE 'test\.py\|publish\.sh\|bazaar-plugins'`; `make-srcinfo.py --check`; `bash -n` on the 5 remaining scripts; packaging file lists unchanged |
| 2 (`legacy/`) | Suite; `compileall` (root + `legacy/` + `wiithon_ng/`); `make-srcinfo.py --check`; `bash -n`; `tests/test_packaging_layout.py` and `tests/test_srcinfo.py`; layout assertion that each packager copies `legacy/` and chmods `legacy/loading.py`; manual GTK start on a GTK host |
| 3 (`scripts/`) | Suite; `compileall`; `make-srcinfo.py --check`; `bash -n scripts/*.sh`; `bash scripts/wiithon_autodetectar_fat32.sh` runs and prints `;@;` records; `tests/test_fat32_detect.py`; PKGBUILD/deb layout simulation (§ below); manual GTK start |
| 4 (`wiithon_ng/core/`) | Suite; `compileall`; `$QT python3 -m pytest -q tests/test_no_gtk_in_qt.py`; `make-srcinfo.py --check`; packaging layout simulation; `python3 wiithon_ng.py` offscreen smoke; manual GTK start incl. old-DB migration |
| 5 (retire GTK) | Suite after removal; `compileall`; `make-srcinfo.py --check`; both package builds (`makepkg` on Arch, `build-deb.sh` on Debian); desktop entry launches the Qt UI; `docs/ACCEPTANCE-hardware.md` sign-off |
| Every phase | Documentation link check: every Markdown link in `README.md` and `docs/*.md` whose target ends in `.md` must resolve to an existing file; `docs/TODO-pyside6.md` phase status must be updated by the integrator |

Applied result: after phases 1-3 the suite reported **552 passed, 1 skipped**
(the new cases pinned the `legacy/`+`scripts/` packaging layout, the
`config.SCRIPTS_DIR` resolution and the "Qt sources never import `legacy`"
rule); after phase 5 it reports **658 passed, 1 skipped**, because
`tests/test_no_gtk_in_qt.py` now scans every Python source of the tree and
pins the retired paths. After the 0.6 phase-4 move and its new
resource-root/startup tests it reports **677 passed, 1 skipped**.
`docs/TESTING.md` records the current number; the 488 figure above is the
original phase-4 gate, not a current baseline.

Additional commands used above:

```bash
# package layout simulation (no makepkg needed; 0.5 Qt-only layout)
python3 - <<'PY'
import pathlib
pkg = pathlib.Path('packaging/arch/PKGBUILD').read_text()
for needle in ('scripts', 'wiithon_ng/translations'):
    assert needle in pkg, needle
for retired in ('legacy', 'wiithon_ng_gtk', 'wiithon_extract.sh', 'po/'):
    assert retired not in pkg, retired
print('PKGBUILD layout ok')
PY

# documentation links
python3 - <<'PY'
import pathlib, re
root = pathlib.Path('.')
for doc in [root/'README.md', *sorted((root/'docs').glob('*.md'))]:
    for target in re.findall(r'\]\(([^)#]+\.md)\)', doc.read_text(encoding='utf-8')):
        assert (doc.parent / target).exists(), (doc, target)
print('doc links ok')
PY
```

## 9. Risks and open questions

1. **`config.WIITHON_FILES` is a global anchor** (`config.py:26`). Any code move
   without `paths.py` repoints `resources/`, `doc/` and the detection scripts.
   This is the single largest hazard of Option B.
2. **`AUTOINIT` coupling** (`config.py:140-144` vs
   `wiithon_ng/__init__.py:15-19`): moving `config` into the package flips the
   GTK entry to the "no side effects" behaviour unless the entry is made
   explicit.
3. **`config` ↔ `util` circular import**: both must move in one commit.
4. **Duplicated packaging lists**: `Makefile` (`cp *.py`), `PKGBUILD`
   (`install -m644 ./*.py`), `build-deb.sh` (`cp -a *.py`). A new root module is
   shipped automatically; a moved module disappears silently. Every layout
   phase must edit all three plus `.SRCINFO` when `depends`/`install` change.
5. **The legacy cluster is not testable in CI** (no PyGObject, no `libxml2`
   binding here; `PKGBUILD` declares the C `libxml2`, not a Python binding). A
   move can "pass CI" and still break GTK; phases 2–5 therefore need a manual
   GTK checklist step.
6. **`po/` gettext pipeline** depends on `*.py` and `recursos/glade/*.ui`
   (`Makefile` `po/plantilla.pot`). Moving `legacy/` or `recursos/glade/`
   without updating the prerequisites silently drops GTK strings.
7. **Installed script path change** (phase 3) can break external users' habits
   and `wiithon_debug.sh:9`; tests monkeypatch the detectors, so only a layout
   assertion catches it.
8. **`loading.py` mode**: it is `chmod 755`-ed in three packagers; moving it
   means three edits plus `config.LOADING_APP`.
9. **Desktop entry / launchers** stay valid only while `wiithon_ng.py` and
   `wiithon_ng_gtk.py` remain at the root — that is the reason both are
   `keep`.
10. **Timing**: the team decided that `docs/TODO-pyside6.md` changes are merged
    by the integrator after 0.3 to avoid a bilingual-document conflict, so this
    plan's TODO entry (§10) is a draft only.

## 10. Draft TODO entry

> Do **not** apply this to `docs/TODO-pyside6.md` yet. It is written to be
> inserted as the next numbered section (after §9 of that file) once 0.3 is
> merged, and it is intentionally self-contained and bilingual.

```markdown
## 10. 目录重构 / Directory refactor (after 0.3)

**EN —** The root-level Python modules, shell scripts and Makefile targets are
inventoried and staged in [REFACTOR-PLAN.md](REFACTOR-PLAN.md). The shared
layer (`config`, `util`, `wiitdb_schema`) stays at the root for 0.3; the
GTK/CLI/demo modules move to `legacy/`, the detector/debug scripts to
`scripts/`, and the shared layer later to `wiithon_ng/core/`. Phases:
1. remove proven-dead files (`test.py`, `publish.sh`,
   `recursos/bazaar-plugins/`, root `TODO`);
2. move the GTK/CLI modules to `legacy/` (entry stays `wiithon_ng_gtk.py`);
3. move the detector/debug scripts to `scripts/` and resolve install paths
   explicitly (no more `dirname(config.py)` guessing);
4. move `config`/`util`/`wiitdb_schema` to `wiithon_ng/core/`, add `paths.py`
   and drop `config`'s import-time side effects;
5. retire `legacy/` + `wiithon_ng_gtk.py` once the GTK front-end is dropped.
Each phase must keep `QT_QPA_PLATFORM=offscreen pytest -q`, `compileall`,
`make-srcinfo.py --check`, `bash -n` and the headless smoke green; see
REFACTOR-PLAN.md §6-§8 for the gates and rollback per phase.

**中文 —** 根目录 Python 模块、Shell 脚本与 Makefile 目标的盘点与分阶段方案见
[REFACTOR-PLAN.md](REFACTOR-PLAN.md)。0.3 内共享层（`config`、`util`、
`wiitdb_schema`）暂留根目录；GTK/CLI/演示模块迁入 `legacy/`，检测与调试脚本迁入
`scripts/`，共享层随后收进 `wiithon_ng/core/`。阶段划分：
1. 删除已有证据的死文件（`test.py`、`publish.sh`、`recursos/bazaar-plugins/`、根 `TODO`）；
2. GTK/CLI 模块迁入 `legacy/`（入口仍为 `wiithon_ng_gtk.py`）；
3. 检测/调试脚本迁入 `scripts/`，安装路径改为显式解析（不再靠 `dirname(config.py)` 推断）；
4. `config`/`util`/`wiitdb_schema` 迁入 `wiithon_ng/core/`，新增 `paths.py`，
   去掉 `config` 的导入期副作用；
5. GTK 前端退役后删除 `legacy/` 与 `wiithon_ng_gtk.py`。
每阶段都必须保持 `QT_QPA_PLATFORM=offscreen pytest -q`、`compileall`、
`make-srcinfo.py --check`、`bash -n` 与无头冒烟为绿；各阶段的验收门槛与回滚方式见
REFACTOR-PLAN.md §6-§8。
```

## 11. 中文版

**Part II — 中文**

### 11.1 为什么需要重构

仓库根目录现有 24 个 Python 模块（8,652 行）、6 个 Shell 脚本（其中 5 个随包安装）
和一个约 500 行的 `Makefile`。其中只有 3 个模块被 PySide6 界面使用（`config`、
`util`、`wiitdb_schema`）；其余 20 个里，19 个构成一个只由 `wiithon_ng_gtk.py`
触达的 GTK/CLI 封闭簇，另 1 个（`test.py`）无人引用。仓库里没有任何地方记录
"哪些是共享层、哪些是旧界面、哪些已经死了"，而文件清单在三个打包入口
（`Makefile` 的 `copy_archives`、`packaging/arch/PKGBUILD` 的 `package()`、
`packaging/debian/build-deb.sh`）里各写一遍，导致任何一次移动都会静默改变用户
实际拿到的内容，而测试仍然是绿的。

### 11.2 已核实的基线

在临时 venv 中实测（Python 3.13.5，PySide6 + SQLAlchemy + pytest；沙箱镜像缺
`libEGL.so.1`，因此本地解包 `libegl1` 并用 `LD_LIBRARY_PATH` 指向）：

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 全量测试 | `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` | **488 passed, 1 skipped**（跳过项：无 `makepkg`），107 秒 |
| 字节编译（CI 口径） | `python3 -m compileall -q wiithon_ng wiithon_ng.py` | 退出码 0 |
| 字节编译（全部根模块） | `python3 -m compileall -q .` | 退出码 0；`test.py:180` 一条 `SyntaxWarning` |
| PKGBUILD/.SRCINFO 同步 | `python3 packaging/arch/make-srcinfo.py --check` | 退出码 0 |
| Shell 语法 | 6 个 `.sh` 全跑 `bash -n` | 全部 0 |
| Ruff（pyflakes 规则） | `ruff check --select F,E9 *.py` | 606 条，绝大多数是 `gettext.install()` 注入的 `_`；真实项见 §11.7 |
| Vulture 全树 80% | `vulture --min-confidence 80 *.py wiithon_ng tests` | **没有**未使用的函数/类/方法 |

贯穿全文的结论：旧 GTK 簇在 CI 里根本跑不起来。本沙箱既没有 PyGObject
（`import gi` 失败）也没有 Python 的 `libxml2` 绑定（`import libxml2` 失败），
所以 `gui.py`、`core.py`、`preferencias.py`、`trabajo.py`/`wiitdb_xml.py` 只能在
装有 GTK 的主机上人工验证。

### 11.3 逐文件盘点

"打包"列：**M** = `Makefile`（`copy_archives`），**A** =
`packaging/arch/PKGBUILD`，**D** = `packaging/debian/build-deb.sh`。

#### 11.3.1 根目录 Python 模块

| 文件 | 行数 | 职责 | 被谁引用 | 打包 | 是否仍需要 |
| --- | --- | --- | --- | --- | --- |
| `wiithon_ng.py` | 12 | Qt 入口，调用 `wiithon_ng.ui.app.main()` | `Makefile`（`run-qt`、`qt-compile`）、PKGBUILD/deb 启动器、`tests/test_no_gtk_in_qt.py`、README | M A D | 需要，主入口 |
| `config.py` | 186 | XDG 用户目录（config/data/cache/state/runtime；数据库默认位于 `~/.local/share/wiithon-ng`）、数据库 URI、工具/脚本路径、导入期 `AUTOINIT` 副作用 | `wiithon_ng/{__init__,models,main_window,repository,covers,cover_ui,tasks,archive}.py`、`util.py`、16 个测试模块、15 个根模块 | M A D | 需要，共享层 |
| `util.py` | 833 | GTK 懒加载代理、SQLAlchemy 会话、下载、wrapper 调用、`getVersionRevision()` | `wiithon_ng/repository.py`、`config.py`、13 个根模块 | M A D | 需要，共享层 |
| `wiitdb_schema.py` | 454 | SQLAlchemy 模型（`Juego`、`Particion`、`Preferencia`、`JuegoWIITDB`…） | `repository.py`、`wiitdb_import.py`、20 个测试模块、7 个根模块 | M A D | 需要，共享层 |
| `core.py` | 482 | `WiithonCORE`：旧业务门面（解包、同步、任务） | 仅 `wiithon_ng_gtk.py` | M A D | 仅旧界面；第 12 行的 `from gi_compat import gtk` 未被使用（ruff F401），实际不依赖 GTK |
| `trabajo.py` | 718 | 线程任务池与 WIITDB 任务，导入 `wiitdb_xml` | `gui.py`、`extraer.py` | M A D | 仅旧界面 |
| `gui.py` | 2,775 | GTK3 主窗口（`WiithonGUI`） | `wiithon_ng_gtk.py` | M A D | 仅旧界面 |
| `preferencias.py` | 491 | GTK 设置对话框，读写 `Preferencia` 表 | `core.py`、`wiithon_ng_gtk.py` | M A D | 仅旧界面（Qt 用 `settings_dialog.py`，**不**导入它） |
| `wiitdb_xml.py` | 450 | 基于 `libxml2` 的 WIITDB 导入 | `trabajo.py` | M A D | 仅旧界面（Qt 用 `wiitdb_import.py`） |
| `cli.py` | 521 | `WiithonCLI`（列出/添加/提取/格式化等） | `wiithon_ng_gtk.py` | M A D | 暂时需要：唯一 CLI，Qt 侧 CLI（TODO §8 P2）完成前不能删 |
| `test.py` | 186 | 草稿：4 个 `if False:` 块 + 字符串片段 | 无 | M A D（`./*.py`） | **不需要** |
| `wiithon_ng_gtk.py` | 141 | 旧入口：按参数选择 GTK 界面或 CLI | M A D 的 `wiithon-ng-gtk` 启动器、README | M A D | GTK 仍随包发布时需要 |
| `animar.py` | 55 | 忙图标动画 | `gui.py` | M A D | 仅 GTK |
| `builder_wrapper.py` | 57 | `GtkBuilder` 封装 | `gui.py` | M A D | 仅 GTK |
| `conversor.py` | 111 | ISO↔WBFS/WDF 转换动作 | `gui.py` | M A D | 仅 GTK |
| `extraer.py` | 85 | 提取动作 | `gui.py` | M A D | 仅 GTK |
| `estadistica.py` | 218 | 组合数学函数与 `MuestraEstadistica` | `gui.py` | M A D | 仅 GTK 界面（本身不 import GTK） |
| `fila_treeview.py` | 26 | `GtkTreeView` 当前行封装 | `gui.py` | M A D | 仅 GTK |
| `informacion_gui.py` | 103 | 详情面板标记构建 | `gui.py` | M A D | 仅 GTK |
| `loading.py` | 63 | GTK 启动动画窗口，自带 `recursos/imagenes` 路径 | `wiithon_ng_gtk.py:121` 通过 `config.LOADING_APP` 启动；M A D 各自 `chmod 755` | M A D | 仅 GTK；**路径变动对打包可见** |
| `pool.py` | 73 | 通用线程池 | `trabajo.py`、`test.py` | M A D | 仅旧界面 |
| `selector_ficheros.py` | 57 | GTK 文件选择器 | `gui.py` | M A D | 仅 GTK |
| `textview_custom.py` | 227 | `GtkTextView` 标记/标签辅助，导入 `libxml2` | `gui.py` | M A D | 仅 GTK |
| `gi_compat.py` | 328 | GTK2→GTK3 兼容层（`gtk`、`gobject`、`pango`、glade） | 12 个旧模块、`util.py`（懒加载） | M A D | 仅旧界面 |

#### 11.3.2 根目录 Shell 脚本

| 脚本 | 大小 | 职责 | 被谁引用 | 打包 | 是否仍需要 |
| --- | --- | --- | --- | --- | --- |
| `wiithon_autodetectar.sh` | 1,943 B | 枚举 WBFS 分区，输出 `;@;` 记录 | `config.DETECTOR_WBFS`（`config.py:146`）、`repository.py:1351-1352`、`wiithon_debug.sh:9` | M A D | 需要 |
| `wiithon_autodetectar_lector.sh` | 951 B | 光驱设备检测 | `config.DETECTOR_WBFS_LECTOR`（`config.py:147`），只有 `cli.py:411` 使用 | M A D | 只服务旧 CLI |
| `wiithon_autodetectar_fat32.sh` | 2,706 B | 枚举带 `wbfs/` 库的 FAT32 分区 | `config.DETECTOR_WBFS_FAT32`（`config.py:148`）、`repository.py:1303`、`tests/test_fat32_detect.py:35` | M A D | 需要 |
| `wiithon_debug.sh` | 485 B | 收集缺陷报告日志 | 无代码引用；硬编码 `/usr/share/wiithon-ng/wiithon_autodetectar.sh`（第 9 行）与 `/usr/bin/wiithon-ng`（第 5 行） | M A D | 需要（支持工具） |
| `wiithon_extract.sh` | 2,963 B | 通过已安装 CLI 批量提取 | 无代码引用；README/man 均未提及 | M A D | 需确认 |
| `publish.sh` | 55 B | `vim COMMIT; make commit; bzr push lp:wiithon` | 无；`.bzr` 已不存在 | 不打包 | **不需要** |

#### 11.3.3 Makefile 目标

| 目标 | 作用 | 结论 |
| --- | --- | --- |
| `help`/`ayuda`、`run-qt`、`qt-compile`、`qt-smoke`、`qt-check`、`test` | 开发入口 | 保留 |
| `compile`、`all` | 聚合构建：`gen_rev_now` + `lang` + 6 个原生工具 | 原生部分已在 0.9.0 移除；`compile` 变为空操作，`gen_rev_now`（Bazaar）已删除，gettext 已解耦 |
| ~~6 个原生工具规则（`wiithon_wbfs_file`、`wiithon_wrapper`、`wiithon_unrar`、`wwt`、`wdf2iso`、`iso2wdf`）~~ | 打包与 CI 原来都需要 | **0.9.0 已删除**：改由 `wiithon_ng/toolchain.py` + 发行版包 `wit`/`libarchive` 提供 |
| `making_directories`、`preinst`、`copy_archives`、`set_permisses`、`postinst`、`install`、`install4ppa`、`install_auto`、`permisos`、`uninstall`、`delete_archives_installation`、`postrm`、`purge` | `DESTDIR` 系统安装布局 | 保留，但**每个布局阶段都必须同步修改** |
| `clean`、`clean_*` | 各工具清理 | 保留 |
| `po/plantilla.pot`、`recursos/glade/%.ui.h`、`po/%.po`、`po/locale/%/…mo`、`lang*`、`fuzzyies`、`clean_gettext` | GTK gettext 流水线；pot 规则依赖 `*.py` 与 `recursos/glade/*.ui` | GTK 退役前保留；**`legacy/` 或 `recursos/glade/` 移动后不同步修改会漏字符串** |
| `dependencies`、`dependencies_extra` | apt 安装 + `dpkg -i python2_pkgs/*.deb`（Makefile:63-67） | 需确认（Py2 GTK2 依赖） |
| `deb`、`deb_sign`、`deb_and_install`、`deb_only_install`、`generate_changelog`、`inc-ppa`、`ppa-upload-inc`、`new-ppa`、`ppa-upload-new` | debhelper / PPA / Launchpad，CI 未使用 | 需确认（`build-deb.sh` 不使用 `debian/`） |
| `commit`、`log`、`gen_rev_now`、`gen_rev_next` | Bazaar 提交与修订号 | 删除（无 `.bzr`） |
| `runEN` | 已安装系统上 `LANGUAGE=en wiithon-ng` | 需确认 |

#### 11.3.4 其余根目录条目（背景信息，本方案不移动）

`pytest.ini`（`testpaths = tests`，因此根 `test.py` 不会被收集）、
`wiithon-ng.desktop`（`Exec=/usr/bin/wiithon-ng`，模块移动不影响它）、
`AGENTS.md`、`NOTES.md`、`CHANGELOG.md`、`LICENSE`、`.gitignore`、
`.bzrignore`（0.7 已删除；此前 TODO §7 的保留决定已撤销）、`TODO`（西语草稿清单）、`doc/`
（历史西语文档 + 运行时读取的 `VERSION`/`REVISION`）、`po/`（GTK gettext 与
man 手册）、`recursos/`（glade 界面、图片、图标）、`debian/`（旧 debhelper
树）、`python2_pkgs/`（868 KB 的 Py2 `.deb`）、`packaging/`、`docs/`、`tests/`。

### 11.4 分类结论

**始终留在根目录**
`wiithon_ng.py`、`wiithon_ng_gtk.py`（薄启动器）、`pytest.ini`、`Makefile`、
`LICENSE`、`CHANGELOG.md`、`AGENTS.md`、`NOTES.md`、`.gitignore`、
`wiithon-ng.desktop`（`.bzrignore` 当时保留，0.7 删除）。

**保留，但在阶段 4 `move` 到 `wiithon_ng/core/`**
`config.py`、`util.py`、`wiitdb_schema.py`（文件名保持不变：测试、文档以及
`trabajo.py` 的 `from wiitdb_schema import *` 都依赖这个名字）。

**阶段 2 `move` 到 `legacy/`，阶段 5 随 GTK 一起删除**
`gui.py`、`cli.py`、`core.py`、`trabajo.py`、`preferencias.py`、
`wiitdb_xml.py`、`gi_compat.py`、`animar.py`、`builder_wrapper.py`、
`conversor.py`、`extraer.py`、`estadistica.py`、`fila_treeview.py`、
`informacion_gui.py`、`loading.py`、`pool.py`、`selector_ficheros.py`、
`textview_custom.py`。

**阶段 3 `move` 到 `scripts/`**
`wiithon_autodetectar.sh`、`wiithon_autodetectar_lector.sh`、
`wiithon_autodetectar_fat32.sh`、`wiithon_debug.sh`；`wiithon_extract.sh` 需维护者
同意后再迁。

**`delete`**
`test.py`（阶段 1）、`publish.sh`（阶段 1）、
`recursos/bazaar-plugins/gnulog.py`（阶段 1）、根 `TODO`（阶段 1）；阶段 5 之后
再删 `gi_compat.py`、`recursos/glade/`、`debian/`、`python2_pkgs/` 以及
Bazaar/deb 相关的 Makefile 目标。

**`needs confirmation`**
`cli.py` + `wiithon_autodetectar_lector.sh`（CLI 何时退役）、
`wiithon_extract.sh`、`wiithon_debug.sh`、`python2_pkgs/*.deb`、`debian/` 与
`make deb`/PPA 目标、`recursos/nautilus-wiithon-ng-extension/`、`doc/` 西语文档、
`po/` GTK 目录，以及 `util.py` 中仅被 `gui.py` 使用的候选项。

### 11.5 目标目录结构

#### 11.5.1 低风险方案（建议 0.3 采用）

```
wiithon_ng.py            Qt 入口（不变）
wiithon_ng_gtk.py        旧入口，保留为薄启动器
config.py                共享层暂留根目录
util.py
wiitdb_schema.py
legacy/                  __init__.py + 18 个 GTK/CLI/演示模块
scripts/                 wiithon_autodetectar*.sh、wiithon_debug.sh（可选 wiithon_extract.sh）
recursos/ po/ doc/ docs/ packaging/ tests/ Makefile …   不变
```

低风险的原因：`python3 wiithon_ng_gtk.py` 会把仓库根目录放进 `sys.path[0]`，
`legacy/*.py` 里的 `import config` / `import util` 不需要任何 shim 就能继续解析。
真正要改的只有三处：(a) `legacy/` 内部 15 行同级导入；(b) `config.LOADING_APP`
指向 `legacy/loading.py`；(c) 三个打包入口的文件清单。入口、启动器、桌面文件都
不动。

#### 11.5.2 彻底方案（0.4，或团队接受更大改动时放在 0.3）

```
wiithon_ng.py                 # 3 行 bootstrap：main()
wiithon_ng/
    core/                     # 共享、无 GTK 依赖层
        __init__.py
        config.py
        util.py
        wiitdb_schema.py
        paths.py              # 新增：安装根目录 / 数据目录 / 脚本目录解析
    app.py …（现有 Qt 模块）
legacy/                       # 到 GTK 功能对齐为止
scripts/
recursos/                     # 保留原名：config、gui、loading 与打包都引用它
doc/ docs/ packaging/ tests/ po/ Makefile
```

根目录此后只剩入口与构建/元数据文件。上面的布局草图为 0.4 时的方案；实际落地
的目录用 `resources/`（0.9.2 改名）而非 `recursos/`，并且已不再有 `legacy/`、
`po/` 与 `debian/`。代码本身给出了三个前置条件：

1. **`config.WIITHON_FILES` 是全局锚点。** 它等于 `os.path.dirname(config.py)`
   （`config.py:26`），并用它派生 `recursos/`（`models.py:20`、`gui.py`、
   `animar.py`）、`doc/`（`util.py:626`）、检测脚本与 `LOADING_APP`。原先挂在它
   下面的原生工具常量（`WBFS_APP`、`WBFS_FILE`、`WDF_TO_ISO`、`ISO_TO_WDF`、
   `WWT`，`config.py:36-37,149-152`）已在 0.9.0 随 vendored 源码一起删除。把
   `config.py` 移进 `wiithon_ng/core/` 会让其余引用静默指向
   `/usr/share/wiithon-ng/wiithon_ng/core/…`。因此 `paths.py`（env 覆盖 → 安装
   根 → 源码根）是**必需项**，不是可选项。
2. **`config` 有导入期副作用**（`config.py:140-144`），而
   `wiithon_ng/__init__.py:15-19` 在导入 `config` **之前** 把
   `WIITHON_NG_CONFIG_AUTOINIT` 设为 `0`。一旦 GTK 入口导入
   `wiithon_ng.core.config`，包 `__init__` 会先执行，旧行为（删除旧库、复制随包
   封面）就被悄悄改变。正确做法是删掉导入期代码块，由两个入口显式调用
   `config.inicializar_almacenamiento(...)`，GTK 入口传旧默认值
   （`migrar_bdd=True, copiar_elementos=True`）。
3. **`config` ↔ `util` 循环导入**（`config.py:14` 导入 `util`，`util.py:34` 导入
   `config`）。放进包后语法上仍然成立，但这正是两者必须在同一次提交里一起移动的
   原因。

建议保留一个版本的 shim：根目录 `config.py`/`util.py`/`wiitdb_schema.py` 转发到包
内模块并抛 `DeprecationWarning`，让 `python3 -c "import config"` 之类的用户脚本
继续可用；下个版本删除。

#### 11.5.3 `scripts/` 可行性与打包影响

可行，且影响面可枚举——完整引用集只有：

- 代码：三个常量（`config.py:146-148`）；
- 测试：一个路径（`tests/test_fat32_detect.py:35`）；
- 打包：`Makefile`（`copy_archives` 141-145 行、`set_permisses` 180-182 行）、
  `PKGBUILD`（`package()` 106-108 行）、`build-deb.sh`（139-142 行）；
- 脚本自身：`wiithon_debug.sh:9`。

安装路径会从 `/usr/share/wiithon-ng/<脚本>` 变成
`/usr/share/wiithon-ng/scripts/<脚本>`。已确认 man 手册、`doc/MANUAL` 与
`README.md` 都没有引用旧路径。由于测试用假脚本 monkeypatch 了
`config.DETECTOR_*`，**测试套件发现不了安装路径写错**，所以三个打包入口必须与
`config.py` 同一次提交一起改，并在 §11.8 增加布局断言。

### 11.6 分阶段迁移

总规则：每个阶段独立分支/提交，上一阶段在 `main` 上把 §11.8 对应的整行检查跑绿
之后才允许开始下一阶段；阶段之间不得混入功能开发；每个阶段都要在 `NOTES.md` 留
审查记录。

**阶段 1 — 删除已证实死文件（0.3）**

**状态：已完成**（0.4，分支 `refactor/layout-phase1`）：`test.py`、`publish.sh`、
`recursos/bazaar-plugins/gnulog.py` 与根 `TODO` 已删除，无需改动构建。
- 范围：删除 `test.py`、`publish.sh`、`recursos/bazaar-plugins/`、根 `TODO`。
  不需要改构建：它们没有被代码、测试、`Makefile` 或发布工作流引用，只是通过
  `./*.py` 与 `cp -a recursos` 被顺手打进包里。
- 导入调整：无。
- shim：无。
- 测试/打包/桌面入口：无改动；`test.py` 不再被打包。
- 回滚：`git revert`。
- 门槛：488/1 全绿；
  `git grep -nE 'test\.py|publish\.sh|bazaar-plugins' -- '*.py' Makefile packaging`
  无输出；`make-srcinfo.py --check` 仍为 0。

**阶段 2 — 旧 GTK 簇迁入 `legacy/`（0.3）**

**状态：已完成**（0.4，分支 `refactor/layout-phase1`）：18 个模块已迁移，同级
导入全部改为 `legacy.<模块>`；`config.LOADING_APP`、`util._GtkLazy`、
`legacy/loading.py` 的 `recursos/` 相对路径、三个打包入口与
`po/plantilla.pot` 依赖均已同步。GTK 主机上的人工启动仍需执行（CI 无
PyGObject）。
- 范围：新增 `legacy/__init__.py`，移动 §11.4 的 18 个模块；`wiithon_ng_gtk.py`
  留在根目录作为启动器契约（`/usr/bin/wiithon-ng-gtk`）。
- 导入调整：`legacy/*.py` 内 15 行同级导入（如
  `from legacy.animar import Animador`）；`wiithon_ng_gtk.py` 改为
  `from legacy.{preferencias,cli,gui,core} import …`；`config.LOADING_APP` →
  `<root>/legacy/loading.py`。对 `config`/`util`/`wiitdb_schema` 的导入保持不变
  （根目录仍在 `sys.path`）。
- shim：无。
- 打包：`copy_archives`、`PKGBUILD`、`build-deb.sh` 都要新增 `legacy/`；
  `loading.py` 的 `chmod 755` 改到新路径；`po/plantilla.pot` 的依赖补上
  `legacy/*.py`（否则 GTK 翻译会漏字符串）。
- 桌面入口：不变。
- 回滚：revert 单次提交；不涉及用户数据。
- 门槛：测试全绿；`compileall` 覆盖 `legacy/`；`bash -n` 不变；布局测试通过；
  **人工**在 GTK 主机上确认 `python3 wiithon_ng_gtk.py -h` 与 GTK 窗口仍能启动
  （CI 做不到）。

**阶段 3 — `scripts/` 与显式路径解析（0.3）**

**状态：已完成**（0.4，分支 `refactor/layout-phase1`）：4 个检测/调试脚本已迁移，
`config.SCRIPTS_DIR` 按 `WIITHON_NG_SCRIPTS_DIR` → `<root>/scripts` → `<root>`
解析，`wiithon_debug.sh` 指向新的安装路径，
`tests/test_packaging_layout.py` 用 `config.DETECTOR_*` 校验打包布局。
`wiithon_extract.sh` 仍留在根目录（需维护者确认）。
- 范围：新建 `scripts/`，移动 4 个检测/调试脚本（`wiithon_extract.sh` 视批准
  情况）；在 `config.py` 增加脚本目录解析
  （`WIITHON_NG_SCRIPTS_DIR` → `<root>/scripts` → `<root>` 兜底）并让
  `DETECTOR_*` 指向它；修正 `wiithon_debug.sh:9`。
- 导入调整：无。
- shim：上述兜底顺序让未重新打包的工作副本继续可用。
- 测试/打包/桌面入口：`tests/test_fat32_detect.py:35`；`Makefile`
  （`copy_archives`、`set_permisses`）、`PKGBUILD`、`build-deb.sh`；桌面入口不变。
- 回滚：revert；兜底顺序让新旧布局在过渡期共存。
- 门槛：§11.8 第 3 行，包含实际执行
  `bash scripts/wiithon_autodetectar_fat32.sh` 并输出 `;@;` 记录，以及断言三个
  打包入口安装的脚本路径与 `config.DETECTOR_WBFS` 一致。

**阶段 4 — 共享层收进 `wiithon_ng/core/`（0.6 实施）**

**状态：0.6 已按纯 Qt 的修订范围完成。** `config.py`、`util.py`、
`wiitdb_schema.py`、`xdg_paths.py` 均迁入 `wiithon_ng/core/`，不保留根目录转发
shim。新增 `core/paths.py`：优先 `WIITHON_NG_FILES`，其次包相邻的源码/安装根，
再尝试 `sys.prefix/share/wiithon-ng` 与 `/usr/share/wiithon-ng`；版本文件优先读
`<root>/doc`，再回退到已安装的 `share/doc/wiithon-ng`。`config` ↔ `util` 循环
通过把版本/路径原语下沉到 `paths.py` 消除。`wiithon_ng/__init__.py` 在导入
`config` 前强制设置 `WIITHON_NG_CONFIG_AUTOINIT=0`（覆盖外部 `1`），随后只显式
创建目录。Qt、测试、Makefile、Arch、deb 的导入和安装规则均已更新；Shell 脚本
本身不导入这些 Python 模块。下述 GTK 迁移与单版本 shim 在阶段 5 后已过时。
自动验证为
**677 passed, 1 skipped**；另执行真实 Arch `package()` 与 deb 构建/解包布局
模拟（原生可执行文件为占位文件）。真实原生工具与硬件未验证。

- 原范围（历史内容；其中 GTK/shim 部分已被上述修订取代）：移动
  `config.py`、`util.py`、`wiitdb_schema.py`；新增 `paths.py`；删除
  `AUTOINIT` 导入期代码块，改由 `wiithon_ng.py`/`app.py` 与 GTK 入口显式调用
  `inicializar_almacenamiento()`（GTK 传旧默认值）。
- 导入调整：Qt 侧 8 个模块（`config`）、1 个（`util`）、2 个（`wiitdb_schema`）；
  测试 16 个（`config`）、20 个（`wiitdb_schema`）；根模块 15 个（`config`）、
  13 个（`util`）、7 个（`wiitdb_schema`）——根模块计数包含 `test.py`，阶段 1
  之后已删除。
- shim：根目录三个转发模块（§11.5.2），保留一个版本。
- 测试/打包/桌面入口：打包入口不再盲目 `cp ./*.py`，改为显式清单；
  `tests/test_no_gtk_in_qt.py` 增加新包路径；桌面入口不变。
- 回滚：revert；shim 让上一提交在过渡期仍可导入，XDG 数据目录（默认
  `~/.local/share/wiithon-ng`）不受影响。
- 门槛：488/1；`pytest tests/test_no_gtk_in_qt.py` 证明 `wiithon_ng.core` 在没有
  `gi` 的环境下可导入；打包布局测试；人工 GTK 运行确认旧库迁移仍然发生。

**阶段 5 — 旧 GTK 前端退役（0.5）**

**状态：已完成**（0.5，分支 `refactor/retire-gtk`）：用户确认退役后，`legacy/`、
`wiithon_ng_gtk.py`、`recursos/glade/`、`po/`、根目录 `debian/`、`python2_pkgs/`
与 `wiithon_extract.sh` 均已删除；共享层去掉 `config.LOADING_APP`、
`recursos/glade` 路径与 `util` 的 GTK 代理/`Entry`/gettext 辅助函数；
`Makefile`、`PKGBUILD`、`.SRCINFO`、`build-deb.sh` 与打包 workflow 只发布 Qt
应用。`po/man` 随 `po/` 一起消失，因此两个打包入口都不再安装 man 手册。阶段 4
曾随第二个前端一起取消，后于 0.6 重新启动并按上文完成。

- 范围：删除 `legacy/`、`wiithon_ng_gtk.py`、`recursos/glade/`、`debian/`、
  `python2_pkgs/`、`wiithon-ng-gtk` 启动器、Bazaar/deb/PPA/py2 相关 Makefile
  目标与 gettext 规则；`po/` 与 `wiithon_extract.sh` 一并删除。
- 导入调整：无。
- shim：无。
- 测试/打包/桌面入口：两个打包入口去掉 GTK 启动器与 `depends`
  （`python-gobject`、`gtk3`、`python-cairo`、`libxml2`）；README 删除 GTK 段落。
- 回滚：revert；这是唯一删除用户可见功能的阶段，因此需要
  `docs/ACCEPTANCE-hardware.md` 的验收签字。
- 门槛：删除后测试全绿，两个包都能构建，桌面入口仍启动 Qt 界面。**0.5 已达成**：
  `658 passed, 1 skipped`，Arch `package()` 与 `build-deb.sh` 已模拟安装到临时
  根目录（无 `legacy/`、GTK 启动器、gettext 翻译、man 手册与 `python2_pkgs`
  条目），`bash -n` 与 `make-srcinfo.py --check` 通过；`makepkg` 实体安装与真机
  验收仍待执行。

**阶段 6 — 渐进整理（0.9.1 起）**

**状态：第 1、2 项在 0.9.1 完成，第 3 项在 0.9.2 完成；第 4 项在 0.9.3 移动
UI 组，并在 0.9.4 将服务组迁入 `wiithon_ng/services/`，两批均无兼容 shim。** 用户要求
分批小幅整理：第一批明确**不重命名 `recursos/`**、**不拆 `wiithon_ng/` 的
`ui/`/`services/`**；第二批只做重命名，第三批先补安全网测试再移动 UI 组。

1. **`doc/` 与 `docs/` 分离——0.9.1 完成。** `doc/` 现在只保留发布元数据：
   `VERSION`、`REVISION`、`LICENCIA`。11 个历史西语文档（`CARACTERISTICAS`、
   `CHANGELOG`、`DEPS.txt`、`INSTALAR`、`LEEME`、`LINKS`、`MANUAL`、
   `NOVEDADES`、`PROCESO_NUEVO_IDIOMA`、`PROCESO_WBFS_FILE_ADAPTACION`、
   `TRANSLATORS`）用 `git mv` 移到 `docs/history/`，内容与历史记录保持不变。
   所有消费方均已复核：`wiithon_ng/core/paths.py` 仍读 `<root>/doc/VERSION`/
   `REVISION`（无需改动）；`packaging/debian/build-deb.sh` 仍把 `doc/LICENCIA`
   安装为 Debian 的 `copyright`；`Makefile`、`PKGBUILD`、`build-deb.sh` 的
   `TRANSLATORS` 来源改为 `docs/history/`；
   `.github/workflows/build-packages.yml` 只读 `doc/VERSION`/`REVISION`，
   不受影响。`tests/test_core_paths.py` 与 `tests/test_packaging_layout.py`
   新增断言固定该布局。
2. **新增 `pyproject.toml`——0.9.1 完成。** 包含项目元数据、真实运行依赖
   （`PySide6`、`SQLAlchemy>=1.4`）、可选 `test`/`dev` 依赖与 pytest 配置
   （原 `pytest.ini` 已删除）。Arch/Debian 打包与安装方式不变，也不要求从 PyPI
   安装。`doc/VERSION` + `doc/REVISION` 仍是唯一事实来源；
   `[project].version` 只供 Python 工具使用，
   `tests/test_core_paths.py::test_pyproject_version_matches_doc_version`
   在两者不一致时失败，因此发版时同步更新。
   - 风险（本批已关闭）：迁移 pytest 配置可能改变收集根；`testpaths = ["tests"]`
     保持同一批 785 个用例。
3. **`recursos/` → `resources/`——0.9.2 完成。** 用 `git mv` 整体移动，
   `icons`、`imagenes`、`caratulas_fix`、`discos_fix`、`donate.html` 与
   `nautilus-wiithon-ng-extension` 的内容与历史均保留。`wiithon_ng/core/paths.py`
   改为以 `resources/`（`RESOURCES_DIR`）判定资源根，`config` 的
   `WIITHON_FILES_RECURSOS*` 更名为 `WIITHON_FILES_RESOURCES*`，
   `models.PLACEHOLDER_IMAGE` 与 `config.ICONO` 随之更新。`Makefile`、`PKGBUILD`
   与 `build-deb.sh` 安装到 `/usr/share/wiithon-ng/resources/`；
   `.github/workflows/` 与 `scripts/` 未引用资源目录，无需改动。没有任何 XDG
   用户目录被触碰：封面仍在 cache 根、数据库仍在 data 根，也没有文件被复制进
   源码树。`tests/` 新增源码树断言、模拟 `<prefix>/share/wiithon-ng` 安装根检查、
   `/usr/share/wiithon-ng` 前缀候选检查与打包布局断言，“只改了一半”的树现在会失败。
   - 风险（本批已关闭）：已安装的 0.9.1 目录里仍是 `recursos/`，解析器只接受
     `resources/`，因此升级需要重新安装包（或 `make install`），不能混用两棵树。
4. **`wiithon_ng/` 拆 `ui/`/`services/`——0.9.3 移动 UI 组，0.9.4 完成服务组。**
   先用 `tests/test_import_layout.py` 补齐安全网：覆盖入口与全部 UI 模块的导入及
   关键行为，并固定单向依赖（服务模块不得导入 UI）。随后用 `git mv` 将 `app.py`、
   `main_window.py`、`models.py`、`settings_dialog.py`、`theme.py`、`i18n.py`、
   `cover_ui.py`、`wiitdb_ui.py`、`task_qt.py` 移入 `wiithon_ng/ui/`（新增
   `wiithon_ng/ui/__init__.py`）；`wiithon_ng.py` 改为调用
   `wiithon_ng.ui.app.main()`。`repository.py`、`tasks.py`、`toolchain.py`、
   `archive.py`、`covers.py`、`device.py`、`progress.py`、`wiitdb_import.py`
   暂留 `wiithon_ng/` 根目录，留给下一批服务组；`core/` 不动。
   `translations/` 仍位于 `wiithon_ng/translations/`，`ui/i18n.py` 从父包解析，
   安装后的翻译目录布局不变；没有创建兼容 shim。导入方向检查未发现任何服务模块
   反向依赖 UI。打包入口（`PKGBUILD` 新增安装 `wiithon_ng/ui/*.py`，
   `Makefile`/`build-deb.sh` 复制整包）与 `pyproject.toml`
   （`packages = ["wiithon_ng", "wiithon_ng.ui", "wiithon_ng.core"]`）同步更新，
   测试与文档改用新路径；未改业务逻辑或 UI 行为。

   服务组第二小批（0.9.4）先扩展 `tests/test_import_layout.py`，在移动前覆盖
   八个服务模块的导入、关键行为和 `ui → services → core` 依赖方向（48 passed），
   再用 `git mv` 将上述八个模块移入 `wiithon_ng/services/` 并新增
   `services/__init__.py`。服务内部、UI、测试导入与 mock/动态导入目标、
   `PKGBUILD`、`pyproject.toml` 和文档同步更新；Debian 整包复制与 Makefile
   无需改变文件清单。`translations/`、`core/`、`ui/` 和 `wiithon_ng.py`
   位置不变，未创建旧路径 shim，也未改业务逻辑或对外接口。

拆分批次验证（0.9.3）：全量 offscreen pytest（825 passed, 1 skipped）、
`compileall`、隔离无头冒烟、`make-srcinfo.py --check`、`bash -n` 与
`git diff --check`；模拟安装与构建的 `.deb` 都确认 `wiithon_ng/ui/i18n.py`
仍解析到 `wiithon_ng/translations/*.qm`，`config.WIITHON_FILES` 指向
`<prefix>/share/wiithon-ng` 且 `resources/` 完整。`makepkg` 实体安装与真机验收
仍待执行。

本批验证（0.9.1）：全量 offscreen pytest（785 passed, 1 skipped）、
`compileall`、隔离无头冒烟、`make-srcinfo.py --check`、`bash -n` 与
`git diff --check`；并额外确认 `doc/VERSION` 读取路径、打包的 `doc/LICENCIA`
路径和新的 `docs/history/` 路径均正常。

重命名批次验证（0.9.2）：全量 offscreen pytest（789 passed, 1 skipped）、
`compileall`、隔离无头冒烟、`make-srcinfo.py --check`、`bash -n` 与
`git diff --check`；另外运行 `build-deb.sh` 并解包生成的 `.deb`，确认
`/usr/share/wiithon-ng/resources/`（图标、图片、`donate.html`、随包封面）以及
XDG 用户数据位置未被改动。`makepkg` 实体安装与真机验收仍待执行。

**阶段 8 —— L1 核心库边界（0.12.0 交付）**

**状态（0.12.0）：** 已完成源码分发边界，不是 GUI 拆包。`wiithon_ng`、`core`、
`services` 导入时不再创建 XDG 目录、数据库、日志或导入 Qt；
`repository.initialize()` 统一显式配置引擎/session/schema，`ui/app.py` 在启动时
调用。`wiithon_ng.api` 以 `__all__` 和兼容文档聚合常用 dataclass 与操作。
`pyproject.toml` 构建 `wiithon-ng-core`，只依赖 `SQLAlchemy>=1.4`，PySide6 移至
`gui` extra，wheel/sdist 排除 `ui/`、翻译与资源；版本优先读取
`importlib.metadata`。嵌入、XDG、工具/检测脚本、取消/进度与锁边界见
[`LIBRARY.md`](LIBRARY.md)。

未做：独立 GUI/Arch/deb 二进制包、跨进程设备锁、稳定 1.0 API 或 PyPI 发布。
核心 wheel 不含自动检测脚本，仍需应用 `scripts/` 目录；真实 USB/WBFS/FAT32
验收继续按硬件清单人工执行。

**阶段 7 —— 性能与可观测性（T0-T7 已在 0.11.0 交付）**

**状态（0.11.0）：** 7.0（T0）、7.1（T1）、7.2（T2 + T3）、7.3（T4）、
7.4（T5 + T7）与 7.5（T6）均已实施。T6 代码就绪但**默认关闭**
（`parallel_devices=False`，单 worker，同分区仍串行），需等真实双盘验收通过后才
打开开关；7.6（GUI 模型改动）有意不排期。下面的计划保留作为参照，已完成项注明
对应测试。0.9.5 仅加入规划，0.10.0 交付 T0-T5，0.11.0 交付 T6/T7。条目来自
[`TODO-pyside6.md`](TODO-pyside6.md) §5A 的审计（编号 T0-T7）。顺序按依赖排列：
先测量，再修与正确性直接相关的并发锁缺口，然后补取消/进度，再做日志，最后才考虑
并行度或 GUI 模型改动。每一步都必须保持全量 offscreen 用例、`compileall`、
`make-srcinfo.py --check` 与无头冒烟为绿。

1. **7.0 —— 先测量再改行为（T0，P0）。** 加入 §5A T0 的可选基准
   （库扫描、添加目录扫描、模型重建/过滤/排序、256 MiB 复制）。它不能进入默认
   pytest 选择，也不能作为 CI 门禁（共享 runner 上时间断言必然抖动）。每次运行记录
   机器与文件系统信息。
   *完成标准：* 命令与输出格式写入 [`TESTING.md`](TESTING.md)，现有用例行为不变。
   *无需真机。*
2. **7.1 —— 统一锁注册表（T1，P1）。** 让 `repository` 按设备取用与 `TaskManager`
   相同的 `PartitionLocks` 实例，全局锁只留给 SQLite 事务。这是任何并行度的前提，
   因此排在可能复用同一批 helper 的复制/取消工作之前。需与数据层负责人就事务边界与
   错误语义达成一致。
   *完成标准：* 队列作业与直接的 repository 写在同一设备上互斥已有用例覆盖，两个
   设备可并行，克隆仍按顺序取两把锁且不死锁。
   *最终确认需要真机（两块 WBFS 盘）。*
3. **7.2 —— Python 侧长任务可取消（T2 + T3，P1）。** 先处理两处
   `shutil.copyfile`（FAT32 添加与提取，含 `.wbf1` 同伴文件），改为分块复制、轮询
   `cancel_event`、上报字节数并删除半成品；再把添加目录的扫描与预检移出 GUI 线程，
   并给 `scan_add_directory()`/`find_images()` 增加取消钩子与可选进度回调。
   *完成标准：* 取消在约 1 秒内生效且不留半成品，深目录扫描期间窗口保持响应，重复/
   无效汇总行为不变。
   *需要真机验证 4 GiB 级 U 盘复制，以及真实 `wit`/`wwt` 写操作中断后的部分写入与
   刷新行为。*
4. **7.3 —— 进度合并（T4，P1）。** 在监听器边界把任务进度限制到固定频率，最终值必须
   送达；保留对话框现有的重入保护。
   *完成标准：* 高频假工具产生的回调数量有上限，最后值为 100%。
   *无需真机。*
5. **7.4 —— 日志与埋点（T5 + T7，P1/P2）。** 在
   `config.HOME_WIITHON_LOGS_PROCESO` 上挂 `RotatingFileHandler`，支持级别覆盖，
   每个任务结束输出一行结构化记录（kind、设备、状态、退出码、耗时，工具报告大小时
   附 MB/s）。只写日志，不改 UI。
   *完成标准：* 启动后在 XDG state 根下生成有上限、会轮转的日志，完成的添加/克隆/
   转换留下可解析的耗时行；源码树内不产生日志文件。
   *无需真机。*
6. **7.5 —— 跨设备并行（T6，P2，已交付但默认关闭）。** `TaskManager` 新增
   `parallel_devices`（默认 `False` → 单 worker；`True` → 四个 worker），
   `MainWindow` 仅通过 `WIITHON_NG_PARALLEL_DEVICES=1` 打开。批次/进度语义不变，
   `_take_eligible()` 仍在派发前取满 `task.lock_devices` 全部锁，因此单盘继续串行。
   *完成标准：* 两块盘以墙钟数据证明重叠，单盘仍串行。
   `tests/test_tasks_runtime.py` 的假工具用例覆盖重叠、同分区串行与取消/失败隔离；
   在 HW-70 真机通过前开关保持关闭。
7. **7.6 —— GUI 模型改动（条件项，暂不排期）。** 列表懒加载/分批刷新与搜索防抖
   **不计划实施**：目前没有任何瓶颈证据，单分区通常只有几十到几百个游戏。只有 7.0
   在真实库规模下测得 `set_games`/过滤/排序超过约 100 ms 或刷新超过约 1 s 时才重新
   评估，否则记录测量结果并关闭该项。

本阶段明确不做：调整复制缓冲区（CPython 已用 `sendfile`/`copy_file_range`）、稀疏
文件处理、镜像分割、跨设备 `copy+delete` 移动、`as_completed` 式调度、
AppImage/Flatpak 打包，以及任何新依赖。

### 11.7 冗余代码删除清单

以下每一项都在本工作区重新核实过；`doc/LICENCIA`、GPL 声明、`LICENSE`、
`docs/history/CHANGELOG` 与 `docs/history/` 下的历史文档**明确不在删除范围**。

**可安全删除（现在）**

| 项目 | 证据 |
| --- | --- |
| `test.py`（186 行） | AST 显示仅 4 个 `if False:` 块 + 3 个字符串表达式，没有可执行模块级代码；`grep -rn "import test\b"` 无结果；`pytest.ini` 为 `testpaths = tests`，默认 `python_files = test_*.py`，不会被收集；根目录在 `sys.path` 时会遮蔽标准库 `test` 包；`compileall` 在 `test.py:180` 报警告 |
| `publish.sh`（55 B） | 内容为 `vim COMMIT; make commit; bzr push lp:wiithon`；`.bzr` 不存在；任何工作流、打包入口、测试都未引用 |
| `recursos/bazaar-plugins/gnulog.py`（10.6 KB） | Bazaar 日志插件；`*.py`、`Makefile`、`PKGBUILD`、`build-deb.sh`、`tests/` 均无引用；只因 `cp -a recursos` 进入包 |
| 根 `TODO`（837 B） | 西语草稿清单；代码/Makefile/打包均未引用；三个打包入口都只复制 `*.py`、脚本、`recursos/`、`doc/`、`po/`、`LICENSE`、图标与桌面文件，不会安装它 |

**迁移后删除**

| 项目 | 阻塞依赖 |
| --- | --- |
| 18 个 `legacy/` 模块 + `wiithon_ng_gtk.py` | 它们都能从 `wiithon_ng_gtk.py` 到达；其中 12 个控件/辅助模块被 `gui.py` 导入（使用次数：`FilaTreeview` 4、`TextViewCustom` 4、`SelectorFicheros` 7、`InformacionGuiPresentacion` 2、`ActionConversor`/`ActionExtraer`/`Animador` 各 2、`PoolTrabajo` 3、`MuestraEstadistica` 在 `gui.py:1628`） |
| `recursos/glade/`（`wiithon-ng.ui`、`.ui.h`） | `builder_wrapper.py` → `gui.py:43` 加载；同时是 `po/plantilla.pot` 规则的输入 |
| `debian/` | 只被 `make deb`/PPA 目标使用；`build-deb.sh:4-6` 明确说明维护中的构建不使用该目录 |
| `python2_pkgs/*.deb`（868 KB） | `Makefile:63-67`（`dependencies`）与 `copy_archives` |
| Makefile 的 `commit`、`log`、`gen_rev_now`、`gen_rev_next`、`deb*`、`*-ppa*`、`generate_changelog`、`runEN`、`dependencies*`、gettext 规则 | Bazaar、debhelper/PPA 与 Py2 依赖，随上面的文件一起移除 |
| `po/` GTK 目录 | 只有 GTK 界面与 man 手册使用；Qt 侧用 `.qm` |

**需维护者确认**

| 项目 | 问题/证据 |
| --- | --- |
| `cli.py`（+ `wiithon_autodetectar_lector.sh`） | 唯一 CLI；`DETECTOR_WBFS_LECTOR` 只被 `cli.py:411` 使用，CLI 退役则该脚本一并退役。TODO §8 P2 指出 Qt 侧尚无 CLI |
| `wiithon_extract.sh` | 无代码引用，README/man 未提及，但三个打包入口都会安装 |
| `wiithon_debug.sh` | 无代码引用，但它是唯一的缺陷报告工具 |
| `core.py`、`trabajo.py`、`wiitdb_xml.py`、`preferencias.py` | 逻辑已被 `wiithon_ng/repository.py`、`wiitdb_import.py`、`settings_dialog.py` 复写；过早删除会失去唯一的参考实现 |
| `recursos/nautilus-wiithon-ng-extension/` | Nautilus 扩展，自带 `Makefile` 与 `nautilus.py`；不被应用导入，属于用户可见功能而非典型死代码 |
| `doc/*`（西语旧文档；0.9.1 起位于 `docs/history/`）与 `po/` | 历史/授权材料，保留，不列入冗余 |
| `.bzrignore` | 0.7 按用户要求删除；此前 TODO §7 的保留决定已撤销，且没有任何文件引用它 |
| `util.py` 单文件 vulture 候选（`SesionWiiTDB` 103 行、`descargarImagen`、`configurarLenguaje`、`getMagicISO` 等） | 全树 80% 置信度下**没有**一个被判为未使用：它们被 `gui.py`/`core.py`/`trabajo.py` 使用（例如 `trabajo.py:14` 导入 `SesionWiiTDB`）。只有随 GTK 一起删除才成立 |

顺带记录、留待后续清理的零散死代码（不是整文件删除）：
`core.py:12` 未使用的 `gi_compat.gtk`（ruff F401）、`estadistica.py` 未使用的
`import math`、`trabajo.py` 未使用的 `threading`/`subprocess`/`Semaphore`、
`pool.py` 未使用的 `sys`/`subprocess`/`threading`、`cli.py:65` `raise` 之后的
不可达代码、`textview_custom.py` 中 `cargar_otros_tags` 调用未定义局部变量 `a`
（ruff F821，29 处）。

### 11.8 验证矩阵

`QT = QT_QPA_PLATFORM=offscreen`。"测试"指 `$QT python3 -m pytest -q`
（预期 **488 passed, 1 skipped**；若某阶段合理地改变了用例数量，必须把新数字写进
`docs/TESTING.md`）。

| 阶段 | 必跑检查 |
| --- | --- |
| 0（基线，改动前） | 测试；`python3 -m compileall -q wiithon_ng wiithon_ng.py`；`python3 -m compileall -q .`；`python3 packaging/arch/make-srcinfo.py --check`；所有 `.sh` 的 `bash -n`；`$QT python3 -m pytest -q tests/test_smoke_offscreen.py` |
| 1（删文件） | 测试；`compileall`；`git grep -nE 'test\.py\|publish\.sh\|bazaar-plugins'`；`make-srcinfo.py --check`；剩余 5 个脚本 `bash -n`；三个打包入口文件清单不变 |
| 2（`legacy/`） | 测试；`compileall`（根 + `legacy/` + `wiithon_ng/`）；`make-srcinfo.py --check`；`bash -n`；`tests/test_packaging_layout.py` 与 `tests/test_srcinfo.py`；断言三个打包入口都复制 `legacy/` 并 `chmod` `legacy/loading.py`；GTK 主机人工启动 |
| 3（`scripts/`） | 测试；`compileall`；`make-srcinfo.py --check`；`bash -n scripts/*.sh`；实际执行 `bash scripts/wiithon_autodetectar_fat32.sh` 并输出 `;@;`；`tests/test_fat32_detect.py`；PKGBUILD/deb 布局模拟（见下）；GTK 主机人工启动 |
| 4（`wiithon_ng/core/`） | 测试；`compileall`；`$QT python3 -m pytest -q tests/test_no_gtk_in_qt.py`；`make-srcinfo.py --check`；打包布局模拟；`python3 wiithon_ng.py` 无头冒烟；GTK 主机人工启动（含旧库迁移） |
| 5（退役 GTK） | 删除后测试；`compileall`；`make-srcinfo.py --check`；两个包实体构建（Arch `makepkg`、Debian `build-deb.sh`）；桌面入口启动 Qt 界面；`docs/ACCEPTANCE-hardware.md` 签字 |
| 每阶段 | 文档链接检查：`README.md` 与 `docs/*.md` 中所有指向 `.md` 的 Markdown 链接都必须指向存在的文件；`docs/TODO-pyside6.md` 的阶段状态由集成负责人更新 |

上表用到的补充命令（不需要 `makepkg`）：

```bash
# 打包布局模拟
python3 - <<'PY'
import pathlib
pkg = pathlib.Path('packaging/arch/PKGBUILD').read_text()
for needle in ('legacy', 'scripts', 'wiithon_ng/translations'):
    assert needle in pkg, needle
print('PKGBUILD layout ok')
PY

# 文档链接检查
python3 - <<'PY'
import pathlib, re
root = pathlib.Path('.')
for doc in [root/'README.md', *sorted((root/'docs').glob('*.md'))]:
    for target in re.findall(r'\]\(([^)#]+\.md)\)', doc.read_text(encoding='utf-8')):
        assert (doc.parent / target).exists(), (doc, target)
print('doc links ok')
PY
```

### 11.9 风险与待决问题

1. **`config.WIITHON_FILES` 是全局锚点**（`config.py:26`）。没有 `paths.py` 的
   任何代码移动都会让 `resources/`、`doc/` 与检测脚本错位——这是彻底方案
   最大的风险。
2. **`AUTOINIT` 耦合**（`config.py:140-144` 与 `wiithon_ng/__init__.py:15-19`）：
   把 `config` 收进包内会让 GTK 入口自动切到"无副作用"行为，除非入口显式化。
3. **`config` ↔ `util` 循环导入**：两者必须同一提交移动。
4. **打包清单重复三份**：`Makefile`（`cp *.py`）、`PKGBUILD`
   （`install -m644 ./*.py`）、`build-deb.sh`（`cp -a *.py`）。新增根模块会被
   自动打进包，被移动的模块则静默消失。每个布局阶段都必须同时改三处，`depends`/
   `install` 变化时还要重新生成 `.SRCINFO`。
5. **旧 GTK 簇在 CI 里不可测**（本沙箱无 PyGObject、无 `libxml2` 绑定；PKGBUILD
   声明的是 C 版 `libxml2` 而非 Python 绑定）。一次移动可能"CI 全绿"却弄坏 GTK，
   因此阶段 2–5 都需要人工 GTK 检查项。
6. **`po/` gettext 流水线**依赖 `*.py` 与 `recursos/glade/*.ui`（`Makefile`
   `po/plantilla.pot`）。移动 `legacy/` 或 `recursos/glade/` 而不同步依赖，会静默
   丢 GTK 字符串。
7. **脚本安装路径变化**（阶段 3）可能影响用户习惯与 `wiithon_debug.sh:9`；测试
   用假 detector，只有布局断言能发现。
8. **`loading.py` 权限**：三个打包入口都对它 `chmod 755`，移动意味着三处修改加
   `config.LOADING_APP` 调整。
9. **桌面入口与启动器**只有在 `wiithon_ng.py`、`wiithon_ng_gtk.py` 留在根目录时
   才继续有效——这也是两者被标为 `keep` 的原因。
10. **时机**：团队已决定 `docs/TODO-pyside6.md` 的改动在 0.3 合并后由集成负责人
    统一加入，以避免双语文档补丁冲突，因此本文 §10 的 TODO 段落只是草稿。

### 11.10 补充说明

本文件不修改任何代码、打包脚本、`docs/TODO-pyside6.md`、`README.md`、
`CHANGELOG.md`、`AGENTS.md`，也不改版本号；它只提供可执行的方案与证据。评审记录
写入 `NOTES.md`（仓库 `AGENTS.md` 要求）。
