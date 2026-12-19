# Wiithon-NG — PySide6 rewrite handover TODO

**English** | [中文](#wiithon-ng--pyside6-重写交接-todo)

> Decision: drop the Rust/GTK4 plan and rewrite the **UI layer** in Python 3 +
> PySide6; reuse the business layer (`config` / `util` / `wiitdb_schema`).
> The GTK3 interface was retired in 0.5: `wiithon_ng.py` is the only entry point
> and the project no longer ships or imports GTK.

## 0. Current status (0.12.0)

- Version `0.12.0` (`doc/REVISION` 17), Semantic Versioning `X.Y.Z`; public
  documentation is bilingual with English first: `README.md` (English) and
  `README_CN.md` (Chinese), `CHANGELOG.md` with `### English` / `### 中文`
  subsections per version, and complete English versions ahead of the Chinese
  text in the `docs/` files.
- Tests: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` →
  **897 passed, 1 skipped** (the skip is `makepkg` being unavailable; final
  post-review run is recorded in `docs/TESTING.md`).
- The GTK/CLI front-end, the gettext catalogues and the Python 2 packaging are
  gone (`docs/REFACTOR-PLAN.md` phases 1-5). All P0, P1 and P2 items are
  complete: FAT32 `wbfs/` library write wiring, light/dark theme adaptation,
  keyboard navigation/shortcuts and drag-and-drop import shipped in 0.8.
- 0.9.0 moved the Wii tooling to the distribution: `wiithon_ng/services/toolchain.py`
  drives `wwt`/`wit`/`wdf` (package `wit`) and `bsdtar` (package `libarchive`),
  and the four vendored C/C++ helper directories were deleted.
- 0.9.1 starts the incremental tidy-up of `docs/REFACTOR-PLAN.md` phase 6:
  `doc/` keeps only `VERSION`/`REVISION`/`LICENCIA`, the historical Spanish
  documents moved to `docs/history/`, and `pyproject.toml` now carries the
  project metadata and the pytest configuration (formerly `pytest.ini`).
- 0.9.2 continues phase 6: the bundled read-only assets moved from
  `recursos/` to `resources/` with `git mv`, and the runtime anchor
  (`wiithon_ng/core/paths.py`, `config.WIITHON_FILES_RESOURCES*`), the three
  packagers and the tests were updated together. Installed copies now live in
  `/usr/share/wiithon-ng/resources/`; XDG user data was not touched and nothing
  is copied into the source tree.
- 0.9.3 starts the `wiithon_ng/` split: after adding the import/behaviour
  safety net (`tests/test_import_layout.py`), the Qt shell (`app`,
  `main_window`, `models`, `settings_dialog`, `theme`, `i18n`, `cover_ui`,
  `wiitdb_ui`, `task_qt`) moved with `git mv` into `wiithon_ng/ui/`;
  `wiithon_ng.py` calls `wiithon_ng.ui.app.main()`. At that point the service
  modules stayed at the package root for the next batch. No compatibility
  shims were created, `translations/` stays at `wiithon_ng/translations/`, and
  services never import the UI package.
- 0.9.4 completes the split: `repository`, `tasks`, `toolchain`, `archive`,
  `covers`, `device`, `progress` and `wiitdb_import` moved with `git mv` into
  `wiithon_ng/services/` (new `services/__init__.py`). The import/behaviour
  safety net was expanded before the move and now also forbids `core` from
  depending on services or UI. Imports, mock targets, packaging and docs use
  the new paths; `core/`, `ui/`, `translations/` and the entry point stayed
  put, with no shims, API changes or business-logic changes.
- 0.10.0 implements phase 7 T0-T5: the opt-in `scripts/benchmark.py`
  baseline, one shared `PartitionLocks` registry for the queue and the
  repository (with the transaction lock scoped to the database), chunked
  cancellable FAT32 `.wbfs` copies with byte progress, the add-folder scan and
  pre-check moved to a cancellable worker, 10 Hz progress coalescing with a
  guaranteed final 100 %, and a rotating `proceso.log` in the XDG state root
  that records task lifecycle.
- 0.11.0 finishes phase 7: `TaskManager(parallel_devices=True)` is an explicit
  cross-device switch (default one worker, so 0.10 behaviour is unchanged; four
  workers when enabled, same-partition jobs still serialised by
  `PartitionLocks`), the window opts in with `WIITHON_NG_PARALLEL_DEVICES=1`,
  and `_log_task_final()` writes one structured line per finished/cancelled task
  with duration, exit code and throughput. The switch stays **off** until the
  real two-drive acceptance (HW-70) passes.
- 0.12.0 adds the L1 library boundary: imports are inert,
  `repository.initialize()` is explicit (called by Qt startup and the isolated
  test fixture), `wiithon_ng.api` is the common façade, and
  `wiithon-ng-core` builds a SQLAlchemy-only wheel/sdist without `ui/`,
  translations or resources. See [`LIBRARY.md`](LIBRARY.md); GUI package
  splitting and a 1.0 API freeze remain out of scope.
- 0.9.5 is a documentation and planning patch: §5A audits the project against a
  generic optimisation checklist and lists the real gaps (T0-T7), and
  `docs/REFACTOR-PLAN.md` gains phase 7 (performance and observability). No
  business code, test or dependency changed.
- Hardware acceptance and a real PKGBUILD install check are still required
  before a release; see §8 and §9.

## 1. Goals

- Provide a modern desktop interface that starts and browses WBFS/FAT32
  partitions and game libraries.
- The project depends only on the Qt shell and the business layer and never
  imports GTK; a toolkit-free data/task layer keeps the UI replaceable.
- Incremental delivery: every step is runnable and revertible; without WBFS
  hardware the app must not crash and must not wipe the database.
- Reach functional parity with the old version (add/delete/rename games,
  extract, covers, WIITDB, settings) inside the Qt window.

## 2. Modern UI direction

- Three panes: partition navigation on the left, game list with search in the
  middle, details on the right.
- Built-in light and dark themes (indigo accent, 8–10px radii, thin borders,
  generous spacing), Fusion style, following the desktop colour scheme at
  runtime.
- The list is the primary view: left-aligned headers, comfortable row height,
  cover thumbnails as row icons.
- All long-running work happens on background threads and never blocks the UI;
  the status bar always shows counts and operation feedback.
- Empty states must state the reason and the next action (scan / clear search).
- English msgids; the Qt side uses `.ts`/`.qm` translations (Simplified Chinese
  done).

## 3. Module split (0.3)

| File | Responsibility |
| --- | --- |
| `wiithon_ng.py` | Entry point, calls `wiithon_ng.ui.app.main()` |
| `wiithon_ng/ui/app.py` | `QApplication` startup, theme, main window |
| `wiithon_ng/ui/main_window.py` | Main window: toolbar/menu, partition pane, list, details, status bar, refresh thread, write-operation wiring |
| `wiithon_ng/ui/models.py` | `GameTableModel`: in-memory filtering (partition + search), cover icon cache |
| `wiithon_ng/services/covers.py` | Cover/disc-image cache: URL building, PNG/JPEG validation, atomic writes, expiry and batch download |
| `wiithon_ng/ui/cover_ui.py` | Cover settings mapping (provider/language/size/type/cache dir) and background loading service |
| `wiithon_ng/services/repository.py` | Data access: partitions/games/WIITDB metadata, detection and sync, transactional write operations (including FAT32 `wbfs/`), clone/convert/archive tasks, returns dataclasses |
| `wiithon_ng/services/tasks.py` | Background task queue: command building, priorities, partition locks, progress parsing and cancellation, result retention |
| `wiithon_ng/ui/task_qt.py` | Task queue → Qt signal bridge (`TaskBridge`) |
| `wiithon_ng/services/progress.py` | Tool output parsing (`ls`/`df`/percentages) |
| `wiithon_ng/services/device.py` | Per-partition write lock `PartitionLocks` |
| `wiithon_ng/services/archive.py` | RAR/7z extraction (tool discovery, temp-dir cleanup, recursive image collection) |
| `wiithon_ng/services/wiitdb_import.py` | GTK-free WIITDB download, validation and import (writes `wiitdb_schema`) |
| `wiithon_ng/ui/wiitdb_ui.py` | Qt bridge for WIITDB download/import: background worker, phase progress, language/region filters |
| `wiithon_ng/ui/settings_dialog.py` | Settings dialog, reads and writes the shared `preferencias` table |
| `wiithon_ng/ui/theme.py` | Built-in light/dark QSS themes, `colorScheme()`/palette detection, `colorSchemeChanged` listener, KDE/GNOME desktop theme hints and fonts |
| `wiithon_ng/ui/i18n.py` | Language preference resolution and `QTranslator` loading (follow system / English / Simplified Chinese) |
| `wiithon_ng/core/` | Shared GTK-free `config`, `util`, `wiitdb_schema`, `xdg_paths` and `paths` (resource-root/version resolution); import as `wiithon_ng.core.*`, with no root-level shims |
| `wiithon_ng/translations/` | Qt translation source `wiithon_ng_zh_CN.ts` and runtime `wiithon_ng_zh_CN.qm` |
| `tests/` | Single pytest suite: data layer, task layer, models, settings and headless UI |
| `docs/TODO-pyside6.md` | This file |

Reuse: `repository.py` → `wiithon_ng.core.config`, `util`, `wiitdb_schema`; the business layer
never imports a UI toolkit (enforced by `tests/test_no_gtk_in_qt.py`).

## 4. Dependency order

1. `repository` data contract (partitions, games, details, sync semantics) —
   done.
2. UI shell and refresh pipeline — done.
3. List capabilities (filter/sort/multi-select) → details linkage → cover
   thumbnails — done.
4. Write operations (rename, delete, add, extract, format, clone, convert),
   confirmation before every write — done.
5. Cover/disc-image download and WIITDB import — done.
6. Settings, i18n and packaging — done. The GTK/CLI front-end was retired in
   0.5 instead of being kept for CLI parity.

Principle: read-only before writes, single items before batches, and write
operations must be transaction-wrapped inside `repository`.

## 5. Priorities and acceptance criteria

### P0 — Required (smallest releasable loop)

- [x] Drop the Rust plan and scaffolding, create the `rewrite-qt` branch
- [x] `docs/TODO-pyside6.md` (this file)
- [x] Main window + toolbar/search + partition pane + list + details + status bar
- [x] Empty state without partitions + rescan
- [x] Background refresh with busy indicator; failures are reported without crashing
- [x] `compileall` + `QT_QPA_PLATFORM=offscreen` smoke test pass
- [x] Game search filter (title / IDGAME, case-insensitive) —
      `tests/test_models.py` and `tests/test_game_model.py`
- [x] Selecting a list row updates the details — `tests/test_details_panel.py`
      and `tests/test_smoke_offscreen.py`
- [x] Rename title / IDGAME, delete game (confirmation dialog + error display +
      cancellable)
- [x] Extract ISO/WBFS/WDF and refresh the list afterwards
- [x] Pre-checks before adding (duplicate game/duplicate file, corrupt image /
      not a Wii image, missing file) and before extracting (already exists, not
      enough space, not writable, FAT 4 GiB) — `tests/test_ui_precheck.py`
- [x] Packaging depends on PySide6 and installs `wiithon_ng/`, `wiithon_ng.py`
      and `wiithon_ng/translations/*.qm` (Arch PKGBUILD; real install check in
      §8)
- [x] GitHub Actions CI runs headless pytest on push/PR to `main`
      (`.github/workflows/ci.yml`, separate from the release workflow)
- [x] Packaging layout regression: `tests/test_packaging_layout.py` validates
      the `wiithon_ng/translations/*.qm` install rule and simulates the layout
- [x] Pre-release hardware acceptance checklist: `docs/ACCEPTANCE-hardware.md`
- [x] Empty FAT32 partition detection (data layer):
      `repository.detect_fat32_partitions()`, `tests/test_fat32_detect.py`
- [x] Empty FAT32 wiring into the UI: three sidebar states + "Format as WBFS"
      double confirmation, `tests/test_fat32_ui.py`
- [x] FAT32 `wbfs/` library writes (data layer): `add_game()` dispatch,
      delete/rename/extract through the filesystem with database sync,
      pre-checks and rollback on failure, `tests/test_fat32_write.py`

### P1 — Important (experience and completeness)

- [x] Column sorting, column-width persistence, per-partition filter memory
- [x] List multi-select (Ctrl/Shift) with batch delete/extract: one
      confirmation, item-by-item execution, current/total progress, global
      cancellation and success/failure/cancelled summary
- [x] Cover thumbnail placeholders in the list and fallback on load failure
- [x] Add ISO/WBFS/WDF (file chooser + task progress)
- [x] Add RAR/7z archives, recursive directory add and clone all:
      `tests/test_archive_clone_ui.py`
- [x] Partition formatting (double confirmation, disabled by default)
- [x] Settings dialog covering the common `preferencias.py` entries
- [x] Status bar showing space usage and last sync time
- [x] Game list context menu: copy title/IDGAME, open containing partition,
      view on WiiTDB and common search jumps (URLs from settings templates)
- [x] Settings for cover/disc-image size and provider, WiiTDB
      language/URL/proxy, search engine URLs, colours, RAR options and default
      cover type
- [x] Startup sorting by `ORDEN_INICIAL` and remembering `idgame_seleccionado`
- [x] **FAT32 `wbfs/` library write UI wiring**: the data layer already
      supports add/delete/rename/extract, but the UI shows FAT32 libraries as
      read-only (`FAT32 (wbfs library, read-only)`) and disables the actions;
      enable them, reuse the existing progress/cancel and refresh logic, and add
      headless tests — done in 0.8 (`FAT32 (wbfs library)`, add/archive/folder/
      extract/rename/delete wired through the FAT32 repository helpers, FAT32
      pre-check, progress/cancel and refresh; `tests/test_fat32_ui.py` and
      `tests/test_fat32_ui_write.py`)

### P2 — Enhancements (can be deferred)

- [x] Batch cover/disc-image download and custom cover management
- [x] WIITDB XML import UI with progress (`wiithon_ng/ui/wiitdb_ui.py`)
- [x] Simplified Chinese Qt translations (`.ts`/`.qm`, follow system / English
      / Simplified Chinese)
- [x] Retire the GTK interface and its gettext catalogues: `legacy/`,
      `wiithon_ng_gtk.py`, `recursos/glade/`, `po/` and the old `debian/` tree
      are deleted (`docs/REFACTOR-PLAN.md` phase 5)
- [x] Retire the command line together with the GTK front-end (no CLI is
      planned; every operation runs in the Qt window)
- [x] **Application style / dark mode adaptation**: always follow the system
      colour scheme and switch between built-in light/dark stylesheets; do not
      gate custom styling on whether a Qt desktop theme is detected — done in
      0.8 (`wiithon_ng/ui/theme.py`, `tests/test_theme.py`).
  - Detect dark mode primarily with Qt 6.5+
    `QGuiApplication.styleHints().colorScheme()` (`Qt.ColorScheme.Dark` means
    dark) and listen to `colorSchemeChanged` to react automatically when the
    system switches. Some Linux desktops (e.g. GNOME, XFCE) may always report
    `Light`, so keep a `QPalette` fallback that compares the brightness of
    `Window` and `WindowText`; the palette role check is often more reliable
    there.
  - There is no official unified Qt API for "is a desktop Qt theme
    configured"; handle desktops individually. The generic hint is the
    `QT_QPA_PLATFORMTHEME` environment variable (`gtk3`/`gtk2`/`kde` etc. means
    a platform theme plugin is selected, but cannot distinguish the actual
    theme content). On KDE Plasma read `kdeglobals` under
    `QStandardPaths.ConfigLocation` with `QSettings` `IniFormat`
    (`[General] ColorScheme`; values containing `Dark` usually mean a dark
    theme), or query `org.kde.GlobalSettings.readEntry` over D-Bus. On GNOME
    read the `org.gnome.desktop.interface` `color-scheme` property over D-Bus
    (`prefer-dark` means dark).
  - Only use a detected explicit desktop theme configuration to fine-tune
    colours; otherwise use the built-in dark/light stylesheets. In all cases
    the application should still follow the light/dark value from
    `colorScheme()`.
  - Edge case: a machine may have both Qt and GTK theme configurations
    installed, and `QT_QPA_PLATFORMTHEME` may point to a GTK plugin (the Qt app
    then uses the GTK theme appearance). In that setup "a desktop Qt theme is
    configured" is false, yet the app must still respond to dark mode
    correctly.
- [x] Keyboard navigation, drag-and-drop import — done in 0.8: arrow/Home/End/
      PageUp/PageDown navigation, Delete/F2/Ctrl+E/Ctrl+O/Ctrl+F shortcuts and
      drag-and-drop of ISO/WBFS/WDF, RAR/7z archives and folders through the
      existing add flow with confirmation and error prompts
      (`tests/test_keyboard_dnd.py`)

Common acceptance criteria: no abnormal exit; empty state without WBFS
hardware; confirmations and failure messages for write operations; no QThread
warnings after threads finish; `compileall` and the smoke script pass.

## 5A. Optimization TODO (audit against generic advice)

Audited on 2026-12-19 on `main` `a7b65ef` (0.9.4) against a generic
desktop-file-manager optimisation checklist. Every row was checked in this tree
first; only the gaps that actually exist here became tasks. Rows marked
*already present* or *not applicable* are audit findings, not work items, and
are deliberately not repeated as TODO entries.

### Audit findings

| # | Area | Status | Evidence | Conclusion |
| --- | --- | --- | --- | --- |
| 1 | UI / engine decoupling | Mostly present | no module under `wiithon_ng/services/` or `wiithon_ng/core/` imports Qt (whole-tree search), and the one-way dependency is enforced by `tests/test_import_layout.py:205-232` plus `tests/test_no_gtk_in_qt.py`; writes run on `WriteWorker` (`wiithon_ng/ui/main_window.py:146-182`) or in the task queue; every `Task` owns a `threading.Event` (`wiithon_ng/services/tasks.py:184-185`, `:244-251`); per-job errors land in `Task.error`/batch `failures` (`tasks.py:1018-1035`, `main_window.py:3413-3438`) | Only two loops escape the contract: the add-folder scan and its pre-check run on the GUI thread without cancel (**T3**), and one multi-GB Python copy has no cancel/progress (**T2**) |
| 2 | Path scanning | Partly present | the library scan uses `os.scandir` + `DirEntry` (no second `stat`, symlinked dirs not followed) and routes every `OSError` through `on_error` (`repository.py:1110-1144`); system mounts and unreadable mounts are handled (`repository.py:1147-1184`, `:1191-1206`) | the add-folder scan still uses `os.walk` and materialises whole tuples (`repository.py:2542-2577`, `archive.py:287-303`), so it blocks and cannot be cancelled (**T3**) |
| 3 | Copy / big images | Partly present | every Python copy is `shutil.copyfile` (`repository.py:2280`, `:2480`), i.e. CPython's `sendfile`/`copy_file_range` fast path, so a hand-written buffer would be slower; partition writes and image conversion belong to `wwt`/`wit` (`services/toolchain.py`) and must not be re-implemented | one 4 GiB-class copy runs between one cancel check and the final rename (**T2**). Buffer tuning, sparse files and image splitting are not applicable |
| 4 | Move / delete | Present / not applicable | renames stay inside one directory with `os.rename` (`repository.py:2381`, `:2400`, `:2428`, `:2451`), staging is created under the library root so there is no cross-device rename (`:2201`); delete removes the `.wbfs` and `.wbf1` companions after a `realpath` containment check (`:2326-2340`); there is no move-between-partitions feature | no gap; a cross-device `copy+delete` path does not exist by design |
| 5 | Concurrency | Partly present | one scheduler plus N workers (`tasks.py:728-966`), priority order (`:907-936`), per-job `Event`, non-blocking multi-device acquisition so clones cannot deadlock (`:938-948`), workers hold no Qt object (`ui/task_qt.py:51-64`) | the window pins `max_workers=1` (`main_window.py:271-272`), and `repository` serialises all writes with a global `RLock` (`repository.py:48`) that is not the queue's `PartitionLocks` registry (`device.py:25`, `tasks.py:745`) → **T1**, **T6**. Closed: T1 in 0.10.0 (one shared registry), T6 in 0.11.0 (`parallel_devices`, default off until HW-70) |
| 6 | GUI performance | Present | `QTableView` (`main_window.py:569`) over `GameTableModel(QAbstractTableModel)` (`ui/models.py:23`) with in-memory filter/sort and an icon cache; painting never touches a device | no blocking paint path; the per-signal progress-dialog update is the only real cost (**T4**). Lazy loading and log-line caps are not applicable: there is no in-app log view and one partition holds tens to hundreds of games |
| 7 | Packaging | Present / not applicable | Arch `packaging/arch/PKGBUILD` + `.SRCINFO`, Debian `packaging/debian/build-deb.sh`, CI `build-packages.yml`; dependencies are distro packages (`pyside6`, `python-sqlalchemy`, `wit`, `libarchive`) | AppImage/Flatpak would duplicate a distro Qt plus system `wwt`/`wit`/`bsdtar`; not planned |
| 8 | Observability | Gap | `config.HOME_WIITHON_LOGS_PROCESO` is defined (`core/config.py:47-48`) and documented as `proceso.log`, but no handler is installed (`tasks.py:43` and `repository.py:40` only create loggers, `ui/app.py` configures nothing), `Task.started_at`/`finished_at` are never reported, and there is no benchmark script or perf test | **T5** (file log with rotation) and **T7** (duration/throughput). Closed: T5 in 0.10.0 (`core/logging_setup.py`), T7 in 0.11.0 (`_log_task_final`) |

### Real gaps (TODO)

All items below are standard-library only. No new runtime or test dependency is
introduced; if an implementation seems to need one, stop and re-evaluate.

- [x] **T0 (P0) — Baseline harness before any behaviour change.**
  There is no repeatable performance measurement today, so no optimisation can
  be justified or refuted. Add an opt-in benchmark (env/pytest marker gated, not
  part of the default suite and never a CI gate) covering: the WBFS/FAT32
  library scan, the add-folder scan for a synthetic tree (e.g. 1 000 files in
  100 folders), `GameTableModel.set_games` + filter + sort for 500/2 000 games,
  and one 256 MiB `shutil.copyfile`. Record the numbers with machine and
  filesystem in the commit message.
  *Acceptance:* one documented command prints all four numbers; the default
  `pytest -q` collection and runtime are unchanged; `docs/TESTING.md` explains
  how to run it and that the values are informational only.
  *Depends on:* nothing. Every later item must quote a T0 number to justify
  itself.

- [x] **T1 (P1) — One partition-lock registry for queue and repository.**
  `TaskManager` locks per device (`tasks.py:929-948`) while every repository
  write takes the global `_write_lock` (`repository.py:48`), so the two paths do
  not know about each other: a queued `wwt` job and a direct FAT32 write can
  target the same device without mutual exclusion, and unrelated devices are
  serialised globally. Route repository writes through the same
  `PartitionLocks` registry (shared instance) and keep the transaction lock for
  the database only.
  *Acceptance:* same-device queue job vs. repository write is mutually
  exclusive; writes to two different devices proceed concurrently; clone
  (source+target) still takes both locks in one order with no deadlock;
  `tests/test_device.py` and `tests/test_tasks_runtime.py` extended, full suite
  green. *Depends on:* T0; coordinate the repository side with the data-layer
  owner.

- [x] **T2 (P1) — Cancel and progress for the Python-side large copies.**
  `_fat32_convert()` copies a `.wbfs` with a single `shutil.copyfile`
  (`repository.py:2280`) and `_fat32_extract_game()` does the same for the game
  and its `.wbf1` companions (`repository.py:2480`), so a 4 GiB copy cannot be
  cancelled and the dialog shows nothing. Drive the copy in chunks so each
  chunk can poll `cancel_event` (a `copy_file_range` loop keeps the kernel-side
  copy), report bytes copied, and remove the partial destination on cancel.
  *Acceptance:* a cancel request stops the copy within ~1 s and leaves no
  partial file or staging folder; progress advances in bytes and reaches 100 %
  only when the copy finished; automated test with a moderately large temporary
  file and an event set mid-copy; a real 4 GiB USB copy stays in
  `docs/ACCEPTANCE-hardware.md`. *Depends on:* T0.

- [x] **T3 (P1) — Move the folder scan and add pre-check off the GUI thread.**
  `add_folder()` calls `repository.scan_add_directory()` and
  `_precheck_add_images()` synchronously in a slot (`main_window.py:2230`,
  `:2244`, `:1904-1928`); the scan has no `cancel_event`
  (`repository.py:2542-2577`) and `archive.find_images()` behaves the same
  (`archive.py:287-303`). Run both in a cancellable worker (reusing
  `WriteWorker` or a small job handler) and emit progress while scanning.
  *Acceptance:* a scan of a deep/slow tree leaves the window responsive, Cancel
  stops it within ~1 s, scanned counts are reported before the batch starts,
  `OSError` reporting via `DirectoryScan.errors` is preserved, and the existing
  duplicate/invalid summaries still pass (`tests/test_batch_actions.py`).
  *Depends on:* T0.

- [x] **T4 (P1) — Coalesce progress events.**
  `TaskManager._execute()` parses every output line and emits one `PROGRESS`
  event per hit (`tasks.py:989-992`); each event crosses a queued Qt connection
  and calls `QProgressDialog.setValue()`, which pumps the event loop
  (`main_window.py:3352-3411`). Throttle at the listener boundary (or in
  `_report_progress`) to a fixed rate (e.g. 10 Hz) while always delivering the
  final value.
  *Acceptance:* a fake tool printing 1 000 progress lines produces a bounded
  number of listener callbacks, the last value is 100 %, the existing
  re-entrancy guards still pass, and no task finishes without a final progress
  update. *Depends on:* T0 (to show the current rate is actually a cost).

- [x] **T5 (P1) — Write the log to the XDG state directory with rotation.**
  `config.HOME_WIITHON_LOGS_PROCESO` exists (`core/config.py:47-48`) and the
  documentation promises `proceso.log`, but nothing installs a handler, so
  `_LOG` calls in `tasks.py:43` and `repository.py:40` are dropped at default
  level. Configure `logging` at startup with a `RotatingFileHandler` on that
  path, a level from an environment override, and log task lifecycle
  (queued/started/finished/cancelled with kind, device, exit code).
  *Acceptance:* starting the app creates one bounded log file under the state
  root, rotation keeps a fixed number of backups, no log file appears in the
  source tree, and tests assert handler wiring and rotation without leaving
  files behind. *Depends on:* nothing; keep it after T0 for ordering.

- [x] **T6 (P2) — Cross-device parallelism behind an explicit switch.**
  The queue now accepts `TaskManager(parallel_devices=False)`: the default keeps
  one worker (0.10 behaviour), and `parallel_devices=True` raises it to
  `PARALLEL_DEVICE_WORKERS` (4). `_take_eligible()` still non-blocking
  `try_acquire`s every `task.lock_devices` before dispatch, so jobs on one
  device stay serialised whatever the worker count. The window opts in with
  `WIITHON_NG_PARALLEL_DEVICES=1` and nothing else changed in the
  batch/progress code.
  *Code-ready, default off:* the automated cases use fake tools only
  (`tests/test_tasks_runtime.py`: single-worker default, different partitions
  overlapping, same partition serialised, cancellation/failure isolation and
  lock release). Real two-drive overlap, hot unplug and I/O failure recovery
  stay unverified until HW-70 runs, so the switch must not be enabled in the
  field yet.

- [x] **T7 (P2) — Task duration and throughput metrics.**
  `Task` records `started_at`/`finished_at` (`tasks.py:186-187`) but never
  reported them, and nothing measured MB/s. `_log_task_final()` now emits one
  parseable line per finished or cancelled task (kind, devices, status, exit
  code, duration) and appends bytes/total/throughput when the job reported a
  size. `Progress` gained optional `bytes_done`/`bytes_total`, filled by the
  chunked FAT32 copies and preserved by the closing 100 % event; helper
  output that only prints percentages logs no throughput.
  *Acceptance met:* no new dependency and no UI change; tests in
  `tests/test_logging.py` cover the completed and the cancelled line, and
  `tests/test_fat32_write.py` asserts the byte counters reach 100 %.

## 6. Testing and packaging requirements

```bash
# Syntax check
python3 -m compileall -q wiithon_ng wiithon_ng.py

# Regenerate and compile the Qt translations (tools bundled with PySide6)
pyside6-lupdate wiithon_ng/ui/main_window.py wiithon_ng/ui/settings_dialog.py \
    wiithon_ng/ui/models.py wiithon_ng/ui/wiitdb_ui.py -ts wiithon_ng/translations/wiithon_ng_zh_CN.ts
pyside6-lrelease wiithon_ng/translations/wiithon_ng_zh_CN.ts \
    -qm wiithon_ng/translations/wiithon_ng_zh_CN.qm

# Headless startup smoke test (window build + refresh thread settles + empty state)
QT_QPA_PLATFORM=offscreen python3 - <<'PY'
import time
from PySide6.QtWidgets import QApplication
from wiithon_ng.ui.main_window import MainWindow
from wiithon_ng.ui.theme import apply_theme
app = QApplication([])
apply_theme(app)
w = MainWindow(); w.show()
deadline, started = time.time() + 25, False
while time.time() < deadline:
    app.processEvents()
    started = started or w._thread is not None
    if started and w._thread is None:
        break
    time.sleep(0.02)
assert started and w._thread is None, "refresh thread did not finish"
print(w.empty_title.text(), "|", w.status_counts.text())
w.close(); app.processEvents()
print("smoke ok")
PY

# Unit tests (data layer, task queue, models, settings, details, writes, headless UI)
QT_QPA_PLATFORM=offscreen python3 -m pytest -q
```

- User directories follow the XDG Base Directory specification and are
  resolved through `config.resolve_xdg_dir()`. Each `XDG_*_HOME` is used only
  when it is a non-empty absolute path; otherwise the HOME defaults below apply;
  when HOME is missing/empty it falls back to `Path.home()` or the account
  database:

  | Purpose | Environment variable | Default application directory |
  | --- | --- | --- |
  | config root (settings still stored in SQLite) | `XDG_CONFIG_HOME` | `~/.config/wiithon-ng/` |
  | database and persistent data | `XDG_DATA_HOME` | `~/.local/share/wiithon-ng/` |
  | covers, disc images and download cache | `XDG_CACHE_HOME` | `~/.cache/wiithon-ng/` |
  | process logs and state | `XDG_STATE_HOME` | `~/.local/state/wiithon-ng/` |
  | runtime directory (reserved for locks) | `XDG_RUNTIME_DIR` | no spec default; invalid/unset uses `~/.cache/wiithon-ng/runtime/` |

  The database lives under `bdd/` in the data root and `proceso.log` under
  `logs/` in the state root; legacy `caratulas/`, `discos/` and modern `covers/`
  caches all live in the cache root. An explicit
  `WIITHON_NG_HOME=/absolute/root` takes precedence and uses `config/`,
  `data/`, `cache/`, `state/` and `runtime/` beneath it. Partition locks are
  currently in-process thread locks; the runtime directory is reserved for
  future cross-process locks. The old `~/.wiithon-ng` is **not read, migrated
  or symlinked**.
- Resource roots: `WIITHON_NG_FILES` overrides the read-only root; otherwise
  `wiithon_ng.core.paths` prefers the package-adjacent source/install root and
  then `sys.prefix/share/wiithon-ng` or `/usr/share/wiithon-ng`. Version files
  are read from `<root>/doc`, with the resource root's sibling `share/doc`,
  `sys.prefix/share/doc` and `/usr/share/doc` as fallbacks.
- Test base: all cases live in `tests/` at the repository root
  (`pyproject.toml` sets `testpaths = ["tests"]`). `tests/conftest.py` points
  `HOME`,
  `WIITHON_NG_HOME` and all XDG variables at isolated temporary directories so
  the developer's real database, cover cache, `~/.config` and `~/.local` are
  never touched; `tests/test_config_paths.py` covers path precedence and
  derived locations. Nothing in the tree imports GTK any more, so the tests need
  neither a `gi` stub nor system GTK3. When `libEGL.so.1` is missing install
  `libegl1 libgl1` (Arch: `mesa`).
- `tests/test_no_gtk_in_qt.py` scans every Python source of the repository (Qt
  shell, shared layer, tests, build scripts) and asserts that the retired
  `legacy/`, `wiithon_ng_gtk.py`, `resources/glade/`, `po/`, `debian/`,
  `python2_pkgs/` and `wiithon_extract.sh` are gone and unreferenced.
- Current expectation: **897 passed, 1 skipped** (no `makepkg`). The skip in
  `tests/test_srcinfo.py` really runs on an Arch host with `makepkg`.
- `tests/test_core_paths.py` pins the `resources/` rename: the source tree is
  the resource root, `config.ICONO`/`PLACEHOLDER_IMAGE` resolve inside
  `resources/`, a staged `<prefix>/share/wiithon-ng` install resolves icons,
  default cover, `scripts/` and version data, and `_prefix_candidates` keeps
  the `/usr/share/wiithon-ng` fallback for a custom prefix.
  `tests/test_packaging_layout.py` asserts that the `Makefile`, `PKGBUILD` and
  `build-deb.sh` install `resources/` and no longer mention the old name.
- Known flake: `tests/test_tasks_runtime.py::test_cancelled_pending_task_never_runs`
  occasionally fails on loaded/slow machines (race between cancellation and
  worker dequeue); it is stable when run alone and does not block documentation
  or packaging work.
- Scenario matrix: no hardware / WBFS only / FAT32+WBFS / FAT32 `wbfs/`
  directory / `ls` failure / empty partition / read-only media; see
  [`docs/TESTING.md`](TESTING.md).
- Packaging: the `Makefile` provides `run-qt` / `qt-compile` / `qt-check` /
  `test`; the Arch `PKGBUILD` depends on `pyside6` and installs `wiithon_ng/`,
  `wiithon_ng.py`, `wiithon_ng/translations/*.qm`, `scripts/`, `resources/`
  and `/usr/bin/wiithon-ng` (no GTK launcher, no gettext catalogue);
  `packaging/debian/build-deb.sh` stages the same Qt-only layout.
- Never `sudo`-install Python dependencies system-wide; use
  `python3 -m venv .venv` during development. PySide6 needs
  `libEGL.so.1`/`libGL.so.1` and is unrelated to GTK3.

## 7. Git branches and worktrees

- `main` is the release branch (`rewrite-qt` has been merged); feature branches
  use `rewrite/<area>`, commit in small steps and are deleted after merging
  back into `main`.
- Commit messages use the `feat(qt):` / `fix(qt):` / `test(qt):` / `docs:` /
  `ci(pkg):` prefixes; release commits use
  `chore(release): bump version to X`.
- Parallel work uses `git worktree add ../wiithon-<task> main`; one worktree per
  task, rebase onto the latest `main` before merging, and never force-push the
  main branch.
- Legacy Bazaar metadata: the `.bzr/` directory no longer exists but
  `.gitignore` keeps the ignore rules; the root `.bzrignore` was deleted in 0.7
  and no file references it, and no bzr→git history conversion is planned.

## 8. Open items and next steps

1. **Real PKGBUILD install check**: the layout test only simulates the
   `install` rules; before release, install on an Arch host and confirm
   `QTranslator` loads
   `/usr/share/wiithon-ng/wiithon_ng/translations/*.qm`.
2. **Hardware acceptance**: follow `docs/ACCEPTANCE-hardware.md` on real
   WBFS/FAT32 media for add, delete, rename, extract, format and the
   cancellation/failure/out-of-space scenarios.
3. **Flaky test**: `test_tasks_runtime.py::test_cancelled_pending_task_never_runs`
   fails sporadically under load; the task layer must fix the race.

## 9. Known risks

- `config` import side effects are contained by `WIITHON_NG_CONFIG_AUTOINIT`:
  the Qt entry point sets it to 0, which only creates directories and does not
  delete old libraries or copy covers. External scripts that import `config`
  keep the historical default, so a script and the Qt UI must not run write
  operations on the same library concurrently.
- `repository.sync_library()` prunes the database only when a partition is
  detected; if the partition exists but `wwt -H -l ls` fails, games are
  not wiped and only space data is updated — covered by the `ls` failure case
  in `tests/test_repository_sync.py`.
- The detection scripts `wiithon_autodetectar*.sh` live in `scripts/` and are
  resolved through `config.SCRIPTS_DIR` (`WIITHON_NG_SCRIPTS_DIR` →
  `<root>/scripts` → `<root>`; installed as
  `/usr/share/wiithon-ng/scripts/`). They prefer `WIITHON_NG_WWT` (the Qt side
  passes the resolved `wwt` path), then `wwt` on `PATH`; when `df` fails the
  space fields are `0.0;@;0.0;@;0.0` and the Qt side accepts records with
  missing fields.
- External tools are owned by `wiithon_ng/services/toolchain.py`: `wwt` (WBFS
  partitions), `wit` (image conversions and the FAT32 `wbfs/` files), `wdf`
  (capability check) and `bsdtar` (RAR/7z unpacking). Resolution order is
  `WIITHON_NG_WWT`/`WIITHON_NG_WIT`/`WIITHON_NG_WDF`/`WIITHON_NG_BSDTAR`,
  then `PATH`; no bundled helper exists any more, so a missing package is
  reported instead of hidden. `toolchain.diagnostics()` names the missing
  command and the package that ships it (Arch `wit`/`libarchive`, Debian
  `wit`/`libarchive-tools`).
  Formatting still requires the doubled UI confirmation, an explicit
  `force=True` and a `/dev` node or image file; the real-device checks stay in
  `docs/ACCEPTANCE-hardware.md`.
- The FAT32 `wbfs/` layout (`<mountpoint>/wbfs/<game>/*.wbfs`) is detected by
  `repository.detect_wbfs_folders()` from the mount table and scanned into the
  database; the UI now wires its writes through the FAT32 repository helpers
  (0.8), but real-device FAT32 writes still need hardware acceptance. Format
  remains offered for mounted FAT32 libraries and is destructive, so the double
  confirmation stays mandatory.
- Empty FAT32 detection only covers `vfat`/`msdos`/`fat`; exFAT and NTFS are
  never formatting targets. `wiithon_autodetectar_fat32.sh` enumerates
  `/proc/partitions` only and falls back to the mount table in
  containers/without `/proc/partitions`; unmounted devices without the sysfs
  `removable` flag are skipped.
- The `Juego`/`Particion` constructors rely on `;@;`-separated 3/7 fields and
  fall back to exceptions when fields are missing; changes in upstream tool
  output are skipped silently.
- `wiitdb_schema` uses SQLAlchemy 2.0's legacy `session.query` API; an upgrade
  needs an evaluation.
- The Qt layer owns all write logic inside `repository`; there is no second
  front-end to compare against any more, so behavior changes need a test.
- Cross-thread database access relies on the "one session per thread"
  convention; CI only runs headless tests, so real USB hot-plug, I/O failures
  and destructive formatting still need manual acceptance.
- The install-layout test only simulates the `install` rules and is not a real
  `makepkg` install; the translation directory still has to be verified on an
  Arch host before release.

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

**Status (0.5, branch `refactor/retire-gtk`):** phases 1-3 were applied in 0.4
(the proven-dead files are gone, the GTK/CLI cluster lived in `legacy/` and the
detection/debug scripts in `scripts/`), and **phase 5 is applied in 0.5**: the
user confirmed the retirement, so `legacy/`, `wiithon_ng_gtk.py`,
`recursos/glade/`, `po/`, the root `debian/`, `python2_pkgs/` and
`wiithon_extract.sh` are deleted, the shared layer lost its GTK hooks
(`config.LOADING_APP`, `util`'s lazy proxy and `Entry`), and both packagers ship
the Qt application only. **Phase 4 was subsequently executed in 0.6** on
`refactor/core-package`: the four shared modules moved into
`wiithon_ng/core/` without compatibility shims, `paths.py` owns resource-root
and version resolution, and `wiithon_ng/__init__.py` forces
`WIITHON_NG_CONFIG_AUTOINIT=0` before importing `config`, including an
external preset of `1`. The old phase-4 plan for GTK migration and temporary
root shims is superseded by the Qt-only implementation; see REFACTOR-PLAN.md
§6 for the 0.6 result.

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

**状态（0.5，分支 `refactor/retire-gtk`）：** 阶段 1-3 已在 0.4 完成（死文件删除、
GTK/CLI 簇曾进入 `legacy/`、检测/调试脚本进入 `scripts/`），**阶段 5 已在 0.5
落地**：用户确认退役后，`legacy/`、`wiithon_ng_gtk.py`、`recursos/glade/`、`po/`、
根目录 `debian/`、`python2_pkgs/` 与 `wiithon_extract.sh` 已删除，共享层去掉 GTK
挂钩（`config.LOADING_APP`、`util` 的惰性代理与 `Entry`），两个打包入口只发布 Qt
应用。**阶段 4 随后在 0.6 的 `refactor/core-package` 分支重新执行并完成**：
四个共享模块无转发 shim 地迁入 `wiithon_ng/core/`，`paths.py` 负责资源根与版本
解析，`wiithon_ng/__init__.py` 在导入 `config` 前强制设置
`WIITHON_NG_CONFIG_AUTOINIT=0`（外部预置 `1` 时也覆盖）。旧方案中的 GTK
迁移与临时根目录 shim 已被纯 Qt 实现取代；0.6 结果见 REFACTOR-PLAN.md §6。

---

# Wiithon-NG — PySide6 重写交接 TODO

[English](#wiithon-ng--pyside6-rewrite-handover-todo) | **中文**

> 决策：放弃 Rust/GTK4 方案，改用 Python 3 + PySide6 重写**界面层**；
> 业务层（`config` / `util` / `wiitdb_schema`）复用。
> 旧 GTK3 界面已在 0.5 退役：`wiithon_ng.py` 是唯一入口，项目不再随包发布或导入
> GTK。

## 0. 当前状态（0.12.0）

- 版本 `0.12.0`（`doc/REVISION` 17），采用语义化版本 `X.Y.Z`；对外文档双语、
  英语为主：`README.md`（英文）与
  `README_CN.md`（中文），`CHANGELOG.md` 每个版本分 `### English` / `### 中文`，
  `docs/` 下文档在中文正文前提供英文摘要。
- 测试：`QT_QPA_PLATFORM=offscreen python3 -m pytest -q`
  → **897 passed, 1 skipped**（跳过项为环境无 `makepkg`；审查修复后的最终
  全量结果以 `docs/TESTING.md` 为准）。
- GTK/CLI 前端、gettext 目录与 Python 2 打包已移除
  （`docs/REFACTOR-PLAN.md` 阶段 1-5）。P0、P1、P2 已全部完成：FAT32 `wbfs/`
  库写操作接线、浅/深色主题适配、键盘导航/快捷键与拖放导入均已在 0.8 落地。
- 0.9.0 把 Wii 工具链交给发行版：`wiithon_ng/services/toolchain.py` 统一驱动
  `wwt`/`wit`/`wdf`（包 `wit`）与 `bsdtar`（包 `libarchive`），四个 vendored
  C/C++ 辅助源码目录已删除。
- 0.9.1 启动 `docs/REFACTOR-PLAN.md` 阶段 6 的渐进整理：`doc/` 只保留
  `VERSION`/`REVISION`/`LICENCIA`，历史西语文档移入 `docs/history/`；
  `pyproject.toml` 承载项目元数据与 pytest 配置（原 `pytest.ini`）。
- 0.9.2 继续阶段 6：随包的只读资源目录用 `git mv` 从 `recursos/` 改名为
  `resources/`，运行期锚点（`wiithon_ng/core/paths.py`、
  `config.WIITHON_FILES_RESOURCES*`）、三个打包入口与测试一起更新。安装后位于
  `/usr/share/wiithon-ng/resources/`；XDG 用户数据未动，也没有任何用户数据被复制
  进源码树。
- 0.9.3 开始拆分 `wiithon_ng/`：先补导入/行为安全网
  （`tests/test_import_layout.py`），再用 `git mv` 将 Qt 外壳（`app`、
  `main_window`、`models`、`settings_dialog`、`theme`、`i18n`、`cover_ui`、
  `wiitdb_ui`、`task_qt`）移入 `wiithon_ng/ui/`；`wiithon_ng.py` 改为调用
  `wiithon_ng.ui.app.main()`。当时服务模块暂留包根，等待下一批；没有兼容 shim，
  `translations/` 仍在 `wiithon_ng/translations/`，服务层不导入 UI 包。
- 0.9.4 完成拆分：`repository`、`tasks`、`toolchain`、`archive`、`covers`、
  `device`、`progress`、`wiitdb_import` 用 `git mv` 移入
  `wiithon_ng/services/`（新增 `services/__init__.py`）。移动前先扩展导入/行为
  安全网，现同时禁止 `core` 反向依赖 services/UI。导入、mock 目标、打包与文档
  均改用新路径；`core/`、`ui/`、`translations/` 与入口位置不变，无 shim、
  接口变化或业务逻辑改动。
- 0.10.0 落地阶段 7 的 T0-T5：可选的 `scripts/benchmark.py` 基线、队列与
  repository 共用的 `PartitionLocks` 注册表（事务锁只覆盖数据库）、按字节上报进度
  且可取消的 FAT32 `.wbfs` 分块复制、移入可取消 worker 的目录扫描与添加预检、
  10 Hz 进度合并并保证最终 100%，以及写入 XDG state 根、记录任务生命周期的轮转
  `proceso.log`。
- 0.11.0 收尾阶段 7：`TaskManager(parallel_devices=True)` 是显式的跨设备并行
  开关（默认单 worker，0.10 行为不变；打开后四个 worker，同分区任务仍由
  `PartitionLocks` 串行），窗口用 `WIITHON_NG_PARALLEL_DEVICES=1` 打开；同时
  `_log_task_final()` 为每个完成/取消任务输出一行结构化日志，含耗时、退出码与
  吞吐。在真机双盘验收（HW-70）通过前该开关保持**关闭**。
- 0.12.0 落地 L1 库边界：导入零副作用，`repository.initialize()` 显式初始化
  （Qt 启动与隔离测试 fixture 调用），`wiithon_ng.api` 作为常用 façade，
  `wiithon-ng-core` 只依赖 SQLAlchemy，wheel/sdist 不含 `ui/`、翻译与资源。
  详见 [`LIBRARY.md`](LIBRARY.md)；GUI 拆包与 1.0 API 冻结不在本次范围。
- 0.9.5 是文档与规划补丁：§5A 对照通用优化清单完成审计并列出真实缺口（T0-T7），
  `docs/REFACTOR-PLAN.md` 新增阶段 7（性能与可观测性）。未改业务代码、测试或依赖。
- 发布前仍需真机验收与 PKGBUILD 实体安装验证，见 §8、§9。

## 1. 目标

- 提供可启动、可浏览 WBFS/FAT32 分区与游戏库的现代桌面界面。
- 项目只依赖 Qt 外壳与业务层，不 `import` GTK；无工具包的 data/task 层让界面可替换。
- 增量交付：每步可运行、可回滚；无 WBFS 硬件时不崩溃、不误删数据库。
- 在 Qt 窗口内与旧版功能对齐（游戏增删改、提取、封面、WIITDB、设置）。

## 2. 现代 UI 方向

- 三栏：左侧分区导航，中间游戏列表 + 搜索，右侧详情。
- 内置浅色/深色两套主题（indigo 强调色、8–10px 圆角、细边框、充足留白），
  Fusion 风格，运行时跟随桌面深浅色。
- 列表为主视图：表头左对齐、行高适中、封面缩略图作为行图标。
- 耗时操作全部后台线程，UI 不阻塞；状态栏常驻计数与操作反馈。
- 空状态必须给出原因与下一步动作（扫描 / 清除搜索）。
- 文案英文 msgid，Qt 侧用 `.ts`/`.qm` 翻译（简体中文已完成）。

## 3. 模块拆分（0.3）

| 文件 | 职责 |
| --- | --- |
| `wiithon_ng.py` | 入口，调用 `wiithon_ng.ui.app.main()` |
| `wiithon_ng/ui/app.py` | `QApplication` 启动、主题、主窗口 |
| `wiithon_ng/ui/main_window.py` | 主窗口：工具栏/菜单、分区栏、列表、详情、状态栏、刷新线程、写操作接线 |
| `wiithon_ng/ui/models.py` | `GameTableModel`：内存过滤（分区 + 搜索）、封面图标缓存 |
| `wiithon_ng/services/covers.py` | 封面/光盘图缓存：URL 构建、PNG/JPEG 校验、原子写入、过期与批量下载 |
| `wiithon_ng/ui/cover_ui.py` | 封面设置映射（provider/语言/尺寸/类型/缓存目录）与后台加载服务 |
| `wiithon_ng/services/repository.py` | 数据访问：分区/游戏/WIITDB 元数据、检测与同步、事务化写操作（含 FAT32 `wbfs/`）、克隆/转换/压缩包任务，返回 dataclass |
| `wiithon_ng/services/tasks.py` | 后台任务队列：命令构建、优先级、分区锁、进度解析与取消、结果保留 |
| `wiithon_ng/ui/task_qt.py` | 任务队列 → Qt 信号桥（`TaskBridge`） |
| `wiithon_ng/services/progress.py` | 工具输出解析（`ls`/`df`/百分比） |
| `wiithon_ng/services/device.py` | 每分区写锁 `PartitionLocks` |
| `wiithon_ng/services/archive.py` | RAR/7z 解包（工具发现、临时目录清理、递归收集镜像） |
| `wiithon_ng/services/wiitdb_import.py` | GTK-free 的 WIITDB 下载、校验与导入（写 `wiitdb_schema`） |
| `wiithon_ng/ui/wiitdb_ui.py` | WIITDB 下载/导入的 Qt 桥：后台 worker、阶段进度、语言/区域筛选 |
| `wiithon_ng/ui/settings_dialog.py` | 设置对话框，读写共享 `preferencias` 表 |
| `wiithon_ng/ui/theme.py` | 内置浅/深色 QSS 主题、`colorScheme()`/调色板检测、`colorSchemeChanged` 监听、KDE/GNOME 桌面主题提示与字体 |
| `wiithon_ng/ui/i18n.py` | 语言偏好解析与 `QTranslator` 装载（跟随系统 / English / 简体中文） |
| `wiithon_ng/core/` | 共享的无 GTK `config`、`util`、`wiitdb_schema`、`xdg_paths` 与 `paths`（资源根/版本解析）；统一使用 `wiithon_ng.core.*`，不保留根目录转发模块 |
| `wiithon_ng/translations/` | Qt 翻译源 `wiithon_ng_zh_CN.ts` 与运行时 `wiithon_ng_zh_CN.qm` |
| `tests/` | 统一 pytest 套件：数据层、任务层、模型、设置与无头 UI |
| `docs/TODO-pyside6.md` | 本文件 |

复用关系：`repository.py` → `wiithon_ng.core.config`、`util`、`wiitdb_schema`；业务层不含任何 UI
工具包（由 `tests/test_no_gtk_in_qt.py` 保证）。

## 4. 依赖顺序

1. `repository` 数据契约（分区、游戏、详情、同步语义）——已完成。
2. UI 外壳与刷新链路——已完成。
3. 列表能力（过滤/排序/多选）→ 详情联动 → 封面缩略图——已完成。
4. 写操作（重命名、删除、添加、提取、格式化、克隆、转换），每次写前确认——已完成。
5. 封面/磁盘图下载与 WIITDB 导入——已完成。
6. 设置、i18n、打包——已完成；GTK/CLI 前端在 0.5 退役，不再追求 CLI 对齐。

原则：先只读后写；先单条后批量；写操作必须在 `repository` 内封装事务。

## 5. 优先级与验收标准

### P0 — 必须（可发布的最小闭环）

- [x] 删除 Rust 计划与脚手架，建立 `rewrite-qt` 分支
- [x] `docs/TODO-pyside6.md`（本文件）
- [x] 主窗口 + 工具栏/搜索 + 分区栏 + 列表 + 详情 + 状态栏
- [x] 无分区空状态 + 重新扫描
- [x] 后台线程刷新，忙碌指示，失败只提示不崩溃
- [x] `compileall` + `QT_QPA_PLATFORM=offscreen` 冒烟通过
- [x] 游戏搜索过滤（标题 / IDGAME，大小写不敏感）——`tests/test_models.py` 与
      `tests/test_game_model.py`
- [x] 选中列表项联动详情——`tests/test_details_panel.py` 与
      `tests/test_smoke_offscreen.py`
- [x] 重命名标题 / IDGAME，删除游戏（确认框 + 错误回显 + 可取消）
- [x] 提取 ISO/WBFS/WDF，结束后刷新列表
- [x] 添加前预检（重复游戏/重复文件、坏镜像/非 Wii、文件缺失）与提取目标
      预检（已存在、空间不足、不可写、FAT 4 GiB）——`tests/test_ui_precheck.py`
- [x] 打包依赖补 PySide6，安装 `wiithon_ng/`、`wiithon_ng.py` 与
      `wiithon_ng/translations/*.qm`（Arch PKGBUILD；实体安装验证见 §8）
- [x] GitHub Actions CI 在 push/PR 到 `main` 时跑无头 pytest
      （`.github/workflows/ci.yml`，与发布 workflow 分离）
- [x] 打包安装布局回归：`tests/test_packaging_layout.py` 校验 PKGBUILD 的
      `wiithon_ng/translations/*.qm` 安装规则并模拟安装布局
- [x] 发布前真机验收清单：`docs/ACCEPTANCE-hardware.md`
- [x] 空 FAT32 分区识别（数据层）：`repository.detect_fat32_partitions()`，
      `tests/test_fat32_detect.py`
- [x] 空 FAT32 分区接线到界面：侧栏三种状态 + “格式化为 WBFS”二次确认，
      `tests/test_fat32_ui.py`
- [x] FAT32 `wbfs/` 库写操作（数据层）：`add_game()` 分派、删除/重命名/提取
      走文件系统并同步数据库，写前预检与失败回滚，`tests/test_fat32_write.py`

### P1 — 重要（体验与完整性）

- [x] 列排序、列宽持久化、按分区过滤的状态记忆
- [x] 列表多选（Ctrl/Shift）与批量删除/提取：一次确认、逐条执行、
      当前/总数进度、整体取消与成功/失败/取消汇总
- [x] 列表封面缩略图占位图与加载失败降级
- [x] 添加 ISO/WBFS/WDF（文件选择 + 任务进度）
- [x] RAR/7z 压缩包添加、目录递归添加与克隆全部：
      `tests/test_archive_clone_ui.py`
- [x] 分区格式化（二次确认，默认禁用）
- [x] 设置对话框覆盖 `preferencias.py` 常用项
- [x] 状态栏显示空间占用与最近同步时间
- [x] 游戏列表右键菜单：复制标题/IDGAME、打开所在分区、WiiTDB 查看与
      常用搜索跳转（URL 走设置模板）
- [x] 设置补齐封面/磁盘图尺寸与 provider、WiiTDB 语言/URL/代理、搜索引擎 URL、
      颜色、RAR 选项与默认封面类型
- [x] 启动应用 `ORDEN_INICIAL` 排序并记住 `idgame_seleccionado`
- [x] **FAT32 `wbfs/` 库写操作界面接线**：数据层已支持添加/删除/重命名/提取，
      界面仍把 FAT32 库显示为只读（`FAT32 (wbfs library, read-only)`）并禁用
      相关动作；需要放开动作、沿用现有进度/取消与刷新逻辑，并补无头测试——
      已在 0.8 完成（`FAT32 (wbfs library)`，添加/压缩包/目录/提取/重命名/删除
      接入 FAT32 repository 辅助函数、FAT32 预检、进度/取消与刷新；
      `tests/test_fat32_ui.py` 与 `tests/test_fat32_ui_write.py`）

### P2 — 增强（可延后）

- [x] 批量封面/磁盘图下载与自定义封面管理
- [x] WIITDB XML 导入界面与进度（`wiithon_ng/ui/wiitdb_ui.py`）
- [x] Qt 界面简体中文翻译（`.ts`/`.qm`，跟随系统 / English / 简体中文）
- [x] 退役 GTK 界面及其 gettext 目录：`legacy/`、`wiithon_ng_gtk.py`、
      `recursos/glade/`、`po/` 与旧 `debian/` 树均已删除
      （`docs/REFACTOR-PLAN.md` 阶段 5）
- [x] 命令行随 GTK 前端一起退役（不再计划 CLI，所有操作都在 Qt 窗口内完成）
- [x] **应用样式/深色模式适配**：始终跟随系统深浅色，在内置的浅色/深色两套
      样式表之间切换；不要把“是否检测到 Qt 桌面主题”作为启用自定义样式的前提——
      已在 0.8 完成（`wiithon_ng/ui/theme.py`、`tests/test_theme.py`）。
  - 深色检测优先使用 Qt 6.5+ 的
    `QGuiApplication.styleHints().colorScheme()`（`Qt.ColorScheme.Dark` 即深色），
    并监听 `colorSchemeChanged` 信号，在系统切换深浅色时自动响应。注意部分 Linux
    桌面（如 GNOME、XFCE）可能始终返回 `Light`，旧的 `QPalette` 颜色角色检测法
    反而更有效，因此应保留基于 `QPalette` 的兜底判断（比较 `Window` 与
    `WindowText` 的亮度关系）。
  - “桌面是否配置了 Qt 主题”没有 Qt 官方统一接口，需分桌面处理：通用辅助信号是
    环境变量 `QT_QPA_PLATFORMTHEME`（`gtk3`/`gtk2`/`kde` 等表示已指定平台主题
    插件，但无法区分具体主题内容）；KDE Plasma 读取 `kdeglobals`
    （`QStandardPaths.ConfigLocation` 下，`QSettings` `IniFormat`，
    `[General] ColorScheme`，含 `Dark` 通常为深色主题，也可经 D-Bus
    `org.kde.GlobalSettings.readEntry`）；GNOME 通过 D-Bus 读取
    `org.gnome.desktop.interface` 的 `color-scheme` 属性，`prefer-dark` 为深色。
  - 仅在检测到明确的桌面主题配置时才用该配置微调颜色，否则使用内置的深/浅两套
    样式表；无论是否检测到桌面主题，都应始终让应用跟随 `colorScheme()` 的深浅值。
  - 边界提醒：一台机器可能同时安装 Qt 与 GTK 主题配置，
    `QT_QPA_PLATFORMTHEME` 也可能指向 GTK 插件（Qt 应用使用 GTK 主题外观）；
    此时“桌面配置了 Qt 主题”并不成立，但应用仍应正确响应深色模式。
- [x] 键盘导航、拖放导入——已在 0.8 完成：方向键/Home/End/PageUp/PageDown
      导航，Delete/F2/Ctrl+E/Ctrl+O/Ctrl+F 快捷键，以及 ISO/WBFS/WDF、RAR/7z
      压缩包与目录拖放走现有添加流程并带确认与错误提示
      （`tests/test_keyboard_dnd.py`）

验收通用标准：无异常退出；无 WBFS 硬件时显示空状态；写操作有确认与失败提示；
线程结束后无 QThread 警告；`compileall` 与冒烟脚本通过。

## 5A. 优化 TODO（对照通用建议）

2026-12-19 在 `main` `a7b65ef`（0.9.4）上对照一份通用桌面文件管理器优化清单逐项核实：
每一行都先读本仓库代码再判断，只有本项目真实存在的缺口才列为任务；标注为
「已具备」或「不适用」的条目属于审计结论，不再重复写成 TODO。

### 审计结论

| # | 方面 | 状态 | 证据 | 结论 |
| --- | --- | --- | --- | --- |
| 1 | UI 与文件引擎解耦 | 大部分已具备 | `wiithon_ng/services/`、`wiithon_ng/core/` 下没有任何模块导入 Qt（全树检索），单向依赖由 `tests/test_import_layout.py:205-232` 与 `tests/test_no_gtk_in_qt.py` 强制；写操作走 `WriteWorker`（`wiithon_ng/ui/main_window.py:146-182`）或任务队列；每个 `Task` 自带 `threading.Event`（`wiithon_ng/services/tasks.py:184-185`、`:244-251`）；单任务错误进入 `Task.error` 与批次 `failures`（`tasks.py:1018-1035`、`main_window.py:3413-3438`） | 仍有两个循环在契约之外：添加目录的扫描与预检在 GUI 线程且不可取消（**T3**）；一次 GB 级 Python 复制无进度/取消（**T2**） |
| 2 | 路径扫描 | 部分具备 | 库扫描用 `os.scandir` + `DirEntry`（不做二次 `stat`，不跟随符号链接目录），所有 `OSError` 走 `on_error`（`repository.py:1110-1144`）；系统挂载与不可读挂载已处理（`repository.py:1147-1184`、`:1191-1206`） | 添加目录扫描仍用 `os.walk` 且整份返回元组（`repository.py:2542-2577`、`archive.py:287-303`），会阻塞且无法取消（**T3**） |
| 3 | 复制 / 大文件分割 | 部分具备 | Python 侧复制都是 `shutil.copyfile`（`repository.py:2280`、`:2480`），即 CPython 的 `sendfile`/`copy_file_range` 快路径，手写缓冲只会更慢；分区写入与镜像转换属于 `wwt`/`wit`（`services/toolchain.py`），不应重复实现 | 一次 4 GiB 级复制只在复制前检查一次取消，之后到 rename 之间无进度（**T2**）；缓冲区调优、稀疏文件与镜像分割不适用 |
| 4 | 移动 / 删除 | 已具备 / 不适用 | 重命名都在同目录内用 `os.rename`（`repository.py:2381`、`:2400`、`:2428`、`:2451`），staging 建在库根下，因此不存在跨设备 rename（`:2201`）；删除在 `realpath` 越界检查后移除 `.wbfs` 与 `.wbf1`（`:2326-2340`）；没有「跨分区移动」功能 | 无缺口；`copy+delete` 的跨设备移动路径按设计不存在 |
| 5 | 并发模型 | 部分具备 | 单调度线程 + N 个 worker（`tasks.py:728-966`）、优先级（`:907-936`）、每任务独立 `Event`、克隆按非阻塞方式同时取多把锁避免死锁（`:938-948`），worker 不持有任何 Qt 对象（`ui/task_qt.py:51-64`） | 窗口写死 `max_workers=1`（`main_window.py:271-272`），且 `repository` 用全局 `RLock`（`repository.py:48`）串行化写，与队列使用的 `PartitionLocks`（`device.py:25`、`tasks.py:745`）不是同一注册表 → **T1**、**T6**。已关闭：T1 由 0.10.0（共享注册表）、T6 由 0.11.0（`parallel_devices`，默认关闭待 HW-70） |
| 6 | GUI 性能 | 已具备 | `QTableView`（`main_window.py:569`）配 `GameTableModel(QAbstractTableModel)`（`ui/models.py:23`），内存过滤/排序与图标缓存，绘制路径不访问设备 | 无阻塞绘制的路径；唯一真实成本是逐个进度信号刷新对话框（**T4**）。懒加载与日志行数上限不适用：没有应用内日志视图，单分区通常几十到几百个游戏 |
| 7 | 打包分发 | 已具备 / 不适用 | Arch `packaging/arch/PKGBUILD` + `.SRCINFO`、Debian `packaging/debian/build-deb.sh`、CI `build-packages.yml`；依赖全部来自发行版（`pyside6`、`python-sqlalchemy`、`wit`、`libarchive`） | AppImage/Flatpak 会重复发行版 Qt 与系统 `wwt`/`wit`/`bsdtar`，不引入 |
| 8 | 可观测性 | 缺口 | `config.HOME_WIITHON_LOGS_PROCESO` 已定义（`core/config.py:47-48`）并在文档中承诺为 `proceso.log`，但没有任何 handler（`tasks.py:43`、`repository.py:40` 只创建 logger，`ui/app.py` 未配置 logging）；`Task.started_at`/`finished_at` 从不输出；没有基准脚本或性能测试 | **T5**（文件日志 + 轮转）与 **T7**（耗时/吞吐）。已关闭：T5 由 0.10.0（`core/logging_setup.py`）、T7 由 0.11.0（`_log_task_final`） |

### 真实缺口（TODO）

以下各项只用标准库，不引入任何新的运行或测试依赖；若某个实现看起来需要新依赖，
先停下重新评估。

- [x] **T0（P0）— 先建基线，再改行为。**
  目前没有任何可复现的性能测量，无法证明或否证优化收益。新增一个可选基准（用环境变量
  或 pytest marker 开关，不进入默认用例、不作为 CI 门禁），覆盖：WBFS/FAT32 库扫描、
  合成目录（如 100 个目录 1 000 个文件）的添加目录扫描、`GameTableModel.set_games`
  + 过滤 + 排序（500 / 2 000 条游戏）、一次 256 MiB `shutil.copyfile`。结果连同机器
  与文件系统写进提交说明。
  *验收：* 一条有文档的命令输出上述四个数值；默认 `pytest -q` 的收集与耗时不变；
  `docs/TESTING.md` 说明如何运行且数值仅供参考。
  *依赖：* 无。后续每项都必须引用 T0 数值说明必要性。

- [x] **T1（P1）— 队列与 repository 共用一套分区锁。**
  `TaskManager` 按设备持锁（`tasks.py:929-948`），而 repository 的每次写都取全局
  `_write_lock`（`repository.py:48`），两条路径互不知情：排队的 `wwt` 作业与直接的
  FAT32 写可能同时指向同一设备而没有互斥，不同设备之间又被全局串行化。让 repository
  写操作改用同一个 `PartitionLocks` 注册表（共享实例），全局锁只保留给数据库事务。
  *验收：* 同设备的队列作业与 repository 写互斥；不同设备的写可以并行；克隆
  （源+目标）仍按固定顺序取两把锁且不死锁；扩展 `tests/test_device.py` 与
  `tests/test_tasks_runtime.py`，全量用例通过。
  *依赖：* T0；repository 侧需与数据层负责人对齐。

- [x] **T2（P1）— Python 侧大文件复制支持取消与进度。**
  `_fat32_convert()` 用单次 `shutil.copyfile` 复制 `.wbfs`（`repository.py:2280`），
  `_fat32_extract_game()` 对游戏与其 `.wbf1` 同样处理（`repository.py:2480`），
  4 GiB 复制无法取消且对话框无反馈。保留内核快路径，但改为分块循环（或
  `copy_file_range`）驱动，每块检查 `cancel_event` 并上报已复制字节；取消时删除
  半成品。
  *验收：* 取消请求在约 1 秒内停止复制且不留半成品文件或 staging 目录；进度按字节
  推进，只有在复制真正完成后才到 100%；用较大的临时文件与中途置位的事件做自动化
  测试；真实 4 GiB U 盘复制仍记录在 `docs/ACCEPTANCE-hardware.md`。
  *依赖：* T0。

- [x] **T3（P1）— 把目录扫描与添加预检移出 GUI 线程。**
  `add_folder()` 在槽函数里同步调用 `repository.scan_add_directory()` 与
  `_precheck_add_images()`（`main_window.py:2230`、`:2244`、`:1904-1928`）；
  该扫描没有 `cancel_event`（`repository.py:2542-2577`），`archive.find_images()`
  同理（`archive.py:287-303`）。改为可取消的 worker（复用 `WriteWorker` 或一个小的
  作业 handler），扫描期间上报进度。
  *验收：* 扫描深/慢目录时窗口保持响应，取消在约 1 秒内生效，批次开始前先报告扫描
  数量；保留 `DirectoryScan.errors` 的错误上报；现有重复/无效汇总用例
  （`tests/test_batch_actions.py`）仍通过。
  *依赖：* T0。

- [x] **T4（P1）— 合并进度事件。**
  `TaskManager._execute()` 对每一行输出解析并逐条发送 `PROGRESS`
  （`tasks.py:989-992`）；每个事件跨一次 queued Qt 连接并调用
  `QProgressDialog.setValue()`，而后者会驱动事件循环
  （`main_window.py:3352-3411`）。在监听器边界（或 `_report_progress`）按固定频率
  （如 10 Hz）节流，但最终值必须照常送达。
  *验收：* 假工具输出 1 000 行进度时监听回调数量有上限，最后值为 100%；现有重入保护
  用例仍通过；没有任务在缺少最终进度的情况下结束。
  *依赖：* T0（先证明当前速率确实构成开销）。

- [x] **T5（P1）— 日志写入 XDG state 目录并轮转。**
  `config.HOME_WIITHON_LOGS_PROCESO` 已存在（`core/config.py:47-48`），文档也承诺
  `proceso.log`，但没有安装任何 handler，`tasks.py:43` 与 `repository.py:40` 的
  `_LOG` 调用在默认级别下被丢弃。启动时配置 `logging`：在该路径挂
  `RotatingFileHandler`，级别可用环境变量覆盖，并记录任务生命周期
  （queued/started/finished/cancelled，含 kind、设备、退出码）。
  *验收：* 启动后 state 根下生成一个有上限的日志文件，轮转保留固定数量的备份，源码树
  中不产生日志文件，测试断言 handler 接线与轮转且不残留文件。
  *依赖：* 仅为排序依赖 T0。

- [x] **T6（P2）— 跨设备并行改为显式开关。**
  队列新增 `TaskManager(parallel_devices=False)`：默认仍是单 worker（0.10 行为
  不变），`parallel_devices=True` 时提升到 `PARALLEL_DEVICE_WORKERS`（4）。
  `_take_eligible()` 派发前仍会非阻塞 `try_acquire` 任务涉及的全部
  `task.lock_devices`，因此无论 worker 多少，同一设备的作业始终串行。窗口用
  `WIITHON_NG_PARALLEL_DEVICES=1` 显式打开，批次/进度代码未改。
  *代码就绪、默认关闭：* 自动化用例只使用假工具
  （`tests/test_tasks_runtime.py`：默认单 worker、不同分区重叠、同分区串行、
  取消/失败隔离与锁释放）。真实双盘重叠、热插拔与 I/O 失败恢复在 HW-70 执行前
  仍未验证，因此实机暂不启用该开关。

- [x] **T7（P2）— 任务耗时与吞吐埋点。**
  `Task` 记录了 `started_at`/`finished_at`（`tasks.py:186-187`）却从不输出，也没有
  MB/s。现在 `_log_task_final()` 会为每个完成或取消的任务输出一行可解析日志
  （kind、设备、状态、退出码、耗时），作业报告大小时追加字节数/总量/吞吐。
  `Progress` 新增可选的 `bytes_done`/`bytes_total`，由分块 FAT32 复制填充，并在
  最终 100% 事件中保留；只打印百分比的 helper 不记录吞吐。
  *验收达成：* 不新增依赖、不改 UI；`tests/test_logging.py` 覆盖完成与取消两行，
  `tests/test_fat32_write.py` 断言字节计数最终到达 100%。

## 6. 测试与打包要求

```bash
# 语法检查
python3 -m compileall -q wiithon_ng wiithon_ng.py

# 重新生成并编译 Qt 翻译（PySide6 自带工具，无需额外依赖）
pyside6-lupdate wiithon_ng/ui/main_window.py wiithon_ng/ui/settings_dialog.py \
    wiithon_ng/ui/models.py wiithon_ng/ui/wiitdb_ui.py -ts wiithon_ng/translations/wiithon_ng_zh_CN.ts
pyside6-lrelease wiithon_ng/translations/wiithon_ng_zh_CN.ts \
    -qm wiithon_ng/translations/wiithon_ng_zh_CN.qm

# 无头启动冒烟（窗口构建 + 刷新线程收敛 + 空状态）
QT_QPA_PLATFORM=offscreen python3 - <<'PY'
import time
from PySide6.QtWidgets import QApplication
from wiithon_ng.ui.main_window import MainWindow
from wiithon_ng.ui.theme import apply_theme
app = QApplication([])
apply_theme(app)
w = MainWindow(); w.show()
deadline, started = time.time() + 25, False
while time.time() < deadline:
    app.processEvents()
    started = started or w._thread is not None
    if started and w._thread is None:
        break
    time.sleep(0.02)
assert started and w._thread is None, "refresh thread did not finish"
print(w.empty_title.text(), "|", w.status_counts.text())
w.close(); app.processEvents()
print("smoke ok")
PY

# 单元测试（数据层、任务队列、模型、设置、详情、写操作、无头 UI）
QT_QPA_PLATFORM=offscreen python3 -m pytest -q
```

- 用户目录遵循 XDG Base Directory 规范，由 `config.resolve_xdg_dir()` 统一解析。
  每个 `XDG_*_HOME` 只有在非空且为绝对路径时才生效，否则使用下表的 HOME 默认值；
  HOME 缺失/为空时通过 `Path.home()` 或账户数据库兜底：

  | 用途 | 环境变量 | 默认应用目录 |
  | --- | --- | --- |
  | 配置根（设置目前仍存 SQLite） | `XDG_CONFIG_HOME` | `~/.config/wiithon-ng/` |
  | 数据库等持久数据 | `XDG_DATA_HOME` | `~/.local/share/wiithon-ng/` |
  | 封面、光盘图与下载缓存 | `XDG_CACHE_HOME` | `~/.cache/wiithon-ng/` |
  | 进程日志与状态 | `XDG_STATE_HOME` | `~/.local/state/wiithon-ng/` |
  | 运行时目录（预留锁文件） | `XDG_RUNTIME_DIR` | 无规范默认值；无效/未设置时为 `~/.cache/wiithon-ng/runtime/` |

  数据库位于 data 根的 `bdd/`，`proceso.log` 位于 state 根的 `logs/`；传统
  `caratulas/`、`discos/` 与现代 `covers/` 缓存均位于 cache 根。显式
  `WIITHON_NG_HOME=/absolute/root` 优先级最高，并分别使用其下的 `config/`、
  `data/`、`cache/`、`state/`、`runtime/`。当前分区锁是进程内线程锁，runtime
  目录仅为后续跨进程锁预留。**不读取、不迁移也不软链旧 `~/.wiithon-ng`。**
- 资源根：`WIITHON_NG_FILES` 可覆盖只读资源根；否则 `wiithon_ng.core.paths`
  优先使用包相邻的源码/安装根，再尝试 `sys.prefix/share/wiithon-ng` 与
  `/usr/share/wiithon-ng`。版本文件优先读 `<root>/doc`，再回退到资源根同级
  `share/doc`、`sys.prefix/share/doc` 与 `/usr/share/doc`。资源根必须包含
  `resources/`（0.9.2 前的 `recursos/` 不再识别）；该目录只放只读安装资源，
  XDG cache/data 下的封面与数据库不迁移、也不复制进去。
- 测试基座：所有用例集中在仓库根目录 `tests/`（`pyproject.toml` 的
  `testpaths = ["tests"]`）。`tests/conftest.py` 把 `HOME`、`WIITHON_NG_HOME` 和各
  XDG 变量指向独立临时目录，避免读写开发者真实数据库、封面缓存或
  `~/.config`/`~/.local`；`tests/test_config_paths.py` 覆盖路径优先级与派生
  落点。源码树中已没有任何 GTK 导入，因此测试不需要 `gi` stub，也不依赖系统
  GTK3。缺 `libEGL.so.1` 时安装 `libegl1 libgl1`（Arch：`mesa`）。
- `tests/test_no_gtk_in_qt.py` 扫描全仓 Python 源码（Qt 外壳、共享层、测试与构建
  脚本），并断言 `legacy/`、`wiithon_ng_gtk.py`、`resources/glade/`、`po/`、
  `debian/`、`python2_pkgs/`、`wiithon_extract.sh` 已删除且无人引用。
- 当前预期：**897 passed, 1 skipped**（无 `makepkg`）。`tests/test_srcinfo.py`
  的跳过项在有 `makepkg` 的 Arch 环境会真正执行。
- `tests/test_core_paths.py` 固定 `resources/` 改名：源码树即资源根，
  `config.ICONO`/`PLACEHOLDER_IMAGE` 落在 `resources/` 内；模拟
  `<prefix>/share/wiithon-ng` 安装根能解析图标、默认封面、`scripts/` 与版本数据；
  `_prefix_candidates` 保留自定义前缀对 `/usr/share/wiithon-ng` 的回退。
  `tests/test_packaging_layout.py` 断言 `Makefile`、`PKGBUILD` 与 `build-deb.sh`
  安装 `resources/` 且不再出现旧名。
- 已知偶发：`tests/test_tasks_runtime.py::test_cancelled_pending_task_never_runs`
  在满载/慢机器上偶发失败（取消与 worker 出队的竞争），单独运行稳定；
  归任务层负责人修复，不阻塞文档与打包工作。
- 场景矩阵：无硬件 / 仅 WBFS / FAT32+WBFS / FAT32 `wbfs/` 目录 / `ls` 失败 /
  空分区 / 只读介质，详见 [`docs/TESTING.md`](TESTING.md)。
- 打包：`Makefile` 提供 `run-qt` / `qt-compile` / `qt-check` / `test`；
  Arch `PKGBUILD` 依赖 `pyside6` 与 `wit`/`libarchive`，安装 `wiithon_ng/`、
  `wiithon_ng.py`、
  `wiithon_ng/translations/*.qm`、`scripts/`、`resources/` 与
  `/usr/bin/wiithon-ng`（不再有 GTK 启动器、gettext 目录或编译出的原生工具）；
  `packaging/debian/build-deb.sh` 暂存同样的纯 Qt 布局，并在 Depends 中声明
  `wit`/`libarchive-tools`。
- 不在系统上 `sudo` 安装 Python 依赖；开发期使用 `python3 -m venv .venv`。
  PySide6 需要 `libEGL.so.1`/`libGL.so.1`，与 GTK3 无关。

## 7. Git 分支与 worktree 约定

- `main` 是发布分支（`rewrite-qt` 已合并）；功能分支用 `rewrite/<area>`，
  小步提交，合回 `main` 后删除。
- 提交信息用 `feat(qt):` / `fix(qt):` / `test(qt):` / `docs:` / `ci(pkg):` 等前缀；
  发版提交用 `chore(release): bump version to X`。
- 并行开发用 `git worktree add ../wiithon-<task> main`，一个 worktree 一个任务，
  合并前 rebase 到 `main` 最新；禁止 force-push 主分支。
- 旧 Bazaar 元数据：`.bzr/` 目录已不存在，`.gitignore` 仍保留忽略规则；
  根目录 `.bzrignore` 已在 0.7 删除且无任何文件引用，也不计划做 bzr→git 历史转换。

## 8. 未完成项与下一步

1. **PKGBUILD 实体安装验证**：安装布局测试只模拟 `install` 规则，发布前需在
   Arch 环境实际安装并确认 `QTranslator` 能加载
   `/usr/share/wiithon-ng/wiithon_ng/translations/*.qm`。
2. **真机验收**：按 `docs/ACCEPTANCE-hardware.md` 在真实 WBFS/FAT32 介质上跑
   添加、删除、重命名、提取、格式化与取消/失败/空间不足场景。
3. **偶发测试**：`test_tasks_runtime.py::test_cancelled_pending_task_never_runs`
   在满载时偶发失败，需任务层修复竞争。

## 9. 已知风险

- `config` 导入副作用由 `WIITHON_NG_CONFIG_AUTOINIT` 收敛：Qt 入口设为 0，只创建
  目录、不删除旧库、不复制封面；外部脚本导入 `config` 时仍走历史默认行为，因此
  脚本与 Qt 界面不要同时对同一库做写操作。
- `repository.sync_library()` 只在检测到分区时裁剪数据库；分区存在而
  `wwt -H -l ls` 失败时不会清空游戏，只更新空间数据——已由
  `tests/test_repository_sync.py` 的 `ls` 失败用例覆盖。
- 检测脚本 `wiithon_autodetectar*.sh` 位于 `scripts/`，由
  `config.SCRIPTS_DIR` 解析（`WIITHON_NG_SCRIPTS_DIR` → `<root>/scripts` →
  `<root>`；安装到 `/usr/share/wiithon-ng/scripts/`）。脚本优先用
  `WIITHON_NG_WWT`（Qt 侧传解析后的 `wwt` 路径），其次 `PATH` 上的 `wwt`；
  `df` 失败时空间字段输出 `0.0;@;0.0;@;0.0`，Qt 侧接受缺字段记录。
- 外部工具由 `wiithon_ng/services/toolchain.py` 统一管理：`wwt`（WBFS 分区）、`wit`
  （镜像转换与 FAT32 `wbfs/` 文件）、`wdf`（能力检查）、`bsdtar`（RAR/7z 解包）。
  解析顺序为 `WIITHON_NG_WWT`/`WIITHON_NG_WIT`/`WIITHON_NG_WDF`/
  `WIITHON_NG_BSDTAR` → `PATH`；不再有随包编译的 `wiithon_wwt`，
  缺失的发行版包会直接报告。`toolchain.diagnostics()` 会指出缺失命令与发行版
  包名（Arch `wit`/`libarchive`，Debian `wit`/`libarchive-tools`）。格式化仍要求
  界面双重确认、显式 `force=True` 以及 `/dev` 设备或镜像文件；真机验收仍见
  `docs/ACCEPTANCE-hardware.md`。
- FAT32 `wbfs/` 布局（`<挂载点>/wbfs/<游戏>/*.wbfs`）由
  `repository.detect_wbfs_folders()` 走挂载表识别并扫描入库；界面已在 0.8 通过
  FAT32 repository 辅助函数接入写操作，但真实介质上的 FAT32 写操作仍需真机验收。
  已挂载的 FAT32 库仍可被格式化为 WBFS（破坏性操作），二次确认必须保留。
- 空 FAT32 识别只覆盖 `vfat`/`msdos`/`fat`；exFAT、NTFS 不会作为格式化目标。
  `wiithon_autodetectar_fat32.sh` 只按 `/proc/partitions` 枚举，容器/无
  `/proc/partitions` 时依赖挂载表回退；未挂载且 sysfs 无 `removable` 标志的
  设备会被跳过。
- `Juego`/`Particion` 构造器依赖 `;@;` 分隔的 3/7 字段，字段缺失靠异常兜底；
  上游工具输出格式变化会静默跳过。
- `wiitdb_schema` 使用 SQLAlchemy 2.0 的 legacy `session.query` API；升级需评估。
- 写操作逻辑只存在于 `repository`；不再有第二个前端可供对照，行为变更必须有测试。
- 跨线程数据库访问依赖“每线程独立 session”约定；CI 只跑无头测试，真实 USB
  热插拔、I/O 失败与格式化破坏性场景仍需人工验收。
- 安装布局测试只模拟 `install` 规则，不等于 `makepkg` 实体安装；发布前仍需在
  Arch 环境验证安装后的翻译目录加载。
