# Wiithon-NG — PySide6 rewrite handover TODO

**English** | [中文](#wiithon-ng--pyside6-重写交接-todo)

> Decision: drop the Rust/GTK4 plan and rewrite the **UI layer** in Python 3 +
> PySide6; reuse the business layer (`config` / `core` / `trabajo` / `util` /
> `wiitdb_schema`) wherever possible.
> The legacy GTK3 interface (`gui.py`) stays as a behavioural reference and gets
> no new features.
> `wiithon_ng.py` is the default entry point and the main flow does not depend
> on GTK.

## 0. Current status (0.3)

- Version `0.3` (`doc/REVISION` 2); public documentation is bilingual with
  English first: `README.md` (English) and `README_CN.md` (Chinese),
  `CHANGELOG.md` with `### English` / `### 中文` subsections per version, and
  complete English versions ahead of the Chinese text in the `docs/` files.
- Tests: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` →
  **552 passed, 1 skipped** (the skip is `makepkg` being unavailable).
- All P0 items are complete; P1 only lacks the FAT32 `wbfs/` library UI wiring;
  P2 still has GTK gettext translations, CLI parity and dark theme / keyboard
  navigation / drag-and-drop.
- Hardware acceptance and a real PKGBUILD install check are still required
  before a release; see §8 and §9.

## 1. Goals

- Provide a modern desktop interface that starts and browses WBFS/FAT32
  partitions and game libraries.
- The Qt layer depends only on the business layer and never `import`s GTK;
  anything that needs GTK stays in the legacy interface.
- Incremental delivery: every step is runnable and revertible; without WBFS
  hardware the app must not crash and must not wipe the database.
- Reach functional parity with the old version (add/delete/rename games,
  extract, covers, WIITDB, settings, CLI).

## 2. Modern UI direction

- Three panes: partition navigation on the left, game list with search in the
  middle, details on the right.
- Light theme (indigo accent, 8–10px radii, thin borders, generous spacing),
  Fusion style.
- The list is the primary view: left-aligned headers, comfortable row height,
  cover thumbnails as row icons.
- All long-running work happens on background threads and never blocks the UI;
  the status bar always shows counts and operation feedback.
- Empty states must state the reason and the next action (scan / clear search).
- English msgids; the Qt side uses `.ts`/`.qm` translations (Simplified Chinese
  done; the GTK side keeps its own gettext).

## 3. Module split (0.3)

| File | Responsibility |
| --- | --- |
| `wiithon_ng.py` | Entry point, calls `wiithon_ng.app.main()` |
| `wiithon_ng/app.py` | `QApplication` startup, theme, main window |
| `wiithon_ng/main_window.py` | Main window: toolbar/menu, partition pane, list, details, status bar, refresh thread, write-operation wiring |
| `wiithon_ng/models.py` | `GameTableModel`: in-memory filtering (partition + search), cover icon cache |
| `wiithon_ng/covers.py` | Cover/disc-image cache: URL building, PNG/JPEG validation, atomic writes, expiry and batch download |
| `wiithon_ng/cover_ui.py` | Cover settings mapping (provider/language/size/type/cache dir) and background loading service |
| `wiithon_ng/repository.py` | Data access: partitions/games/WIITDB metadata, detection and sync, transactional write operations (including FAT32 `wbfs/`), clone/convert/archive tasks, returns dataclasses |
| `wiithon_ng/tasks.py` | Background task queue: command building, priorities, partition locks, progress parsing and cancellation, result retention |
| `wiithon_ng/task_qt.py` | Task queue → Qt signal bridge (`TaskBridge`) |
| `wiithon_ng/progress.py` | Tool output parsing (`ls`/`df`/percentages) |
| `wiithon_ng/device.py` | Per-partition write lock `PartitionLocks` |
| `wiithon_ng/archive.py` | RAR/7z extraction (tool discovery, temp-dir cleanup, recursive image collection) |
| `wiithon_ng/wiitdb_import.py` | GTK-free WIITDB download, validation and import (writes `wiitdb_schema`) |
| `wiithon_ng/wiitdb_ui.py` | Qt bridge for WIITDB download/import: background worker, phase progress, language/region filters |
| `wiithon_ng/settings_dialog.py` | Settings dialog, reads and writes the shared `preferencias` table |
| `wiithon_ng/theme.py` | QSS theme and fonts |
| `wiithon_ng/i18n.py` | Language preference resolution and `QTranslator` loading (follow system / English / Simplified Chinese) |
| `wiithon_ng/translations/` | Qt translation source `wiithon_ng_zh_CN.ts` and runtime `wiithon_ng_zh_CN.qm` |
| `tests/` | Single pytest suite: data layer, task layer, models, settings and headless UI |
| `docs/TODO-pyside6.md` | This file |

Reuse: `repository.py` → `config`, `util`, `wiitdb_schema`; it does **not**
import `core.py`, whose top-level `from gi_compat import gtk` would pull GTK
into the Qt process.

## 4. Dependency order

1. `repository` data contract (partitions, games, details, sync semantics) —
   done.
2. UI shell and refresh pipeline — done.
3. List capabilities (filter/sort/multi-select) → details linkage → cover
   thumbnails — done.
4. Write operations (rename, delete, add, extract, format, clone, convert),
   confirmation before every write — done.
5. Cover/disc-image download and WIITDB import — done.
6. Settings, i18n, packaging — done; CLI parity outstanding.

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
- [ ] **FAT32 `wbfs/` library write UI wiring**: the data layer already
      supports add/delete/rename/extract, but the UI shows FAT32 libraries as
      read-only (`FAT32 (wbfs library, read-only)`) and disables the actions;
      enable them, reuse the existing progress/cancel and refresh logic, and add
      headless tests

### P2 — Enhancements (can be deferred)

- [x] Batch cover/disc-image download and custom cover management
- [x] WIITDB XML import UI with progress (`wiithon_ng/wiitdb_ui.py`)
- [x] Simplified Chinese Qt translations (`.ts`/`.qm`, follow system / English
      / Simplified Chinese)
- [ ] Legacy GTK interface gettext Chinese/Spanish translations (independent of
      the Qt translations; `.po` files are not shared)
- [ ] CLI parity with the legacy `cli.py` (no command-line entry point on the
      Qt side yet)
- [ ] Dark theme, keyboard navigation, drag-and-drop import

Common acceptance criteria: no abnormal exit; empty state without WBFS
hardware; confirmations and failure messages for write operations; no QThread
warnings after threads finish; `compileall` and the smoke script pass.

## 6. Testing and packaging requirements

```bash
# Syntax check
python3 -m compileall -q wiithon_ng wiithon_ng.py

# Regenerate and compile the Qt translations (tools bundled with PySide6)
pyside6-lupdate wiithon_ng/main_window.py wiithon_ng/settings_dialog.py \
    wiithon_ng/models.py wiithon_ng/wiitdb_ui.py -ts wiithon_ng/translations/wiithon_ng_zh_CN.ts
pyside6-lrelease wiithon_ng/translations/wiithon_ng_zh_CN.ts \
    -qm wiithon_ng/translations/wiithon_ng_zh_CN.qm

# Headless startup smoke test (window build + refresh thread settles + empty state)
QT_QPA_PLATFORM=offscreen python3 - <<'PY'
import time
from PySide6.QtWidgets import QApplication
from wiithon_ng.main_window import MainWindow
from wiithon_ng.theme import apply_theme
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
- Test base: all cases live in `tests/` at the repository root (`pytest.ini`
  sets `testpaths = tests`). `tests/conftest.py` points `HOME`,
  `WIITHON_NG_HOME` and all XDG variables at isolated temporary directories so
  the developer's real database, cover cache, `~/.config` and `~/.local` are
  never touched; `tests/test_config_paths.py` covers path precedence and
  derived locations. `util.py` loads GTK lazily, so the tests need neither a
  `gi` stub nor system GTK3. When `libEGL.so.1` is missing install `libegl1
  libgl1` (Arch: `mesa`).
- Current expectation: **552 passed, 1 skipped** (no `makepkg`). The skip in
  `tests/test_srcinfo.py` really runs on an Arch host with `makepkg`.
- Known flake: `tests/test_tasks_runtime.py::test_cancelled_pending_task_never_runs`
  occasionally fails on loaded/slow machines (race between cancellation and
  worker dequeue); it is stable when run alone and does not block documentation
  or packaging work.
- Scenario matrix: no hardware / WBFS only / FAT32+WBFS / FAT32 `wbfs/`
  directory / `ls` failure / empty partition / read-only media; see
  [`docs/TESTING.md`](TESTING.md).
- Packaging: the `Makefile` provides `run-qt` / `qt-compile` / `qt-check` /
  `test`; the Arch `PKGBUILD` depends on `pyside6` and installs `wiithon_ng/`,
  `wiithon_ng.py`, `wiithon_ng/translations/*.qm` and `/usr/bin/wiithon-ng`
  (legacy GTK entry point: `/usr/bin/wiithon-ng-gtk`); `debian/control` only
  keeps the legacy GTK3 entry point and is marked as not actively maintained.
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
  `.gitignore` keeps the ignore rules; `.bzrignore` is not removed yet and no
  bzr→git history conversion is planned.

## 8. Open items and next steps

1. **FAT32 `wbfs/` UI wiring** (P1): lift the sidebar "read-only" restriction,
   wire add/delete/rename/extract, add headless tests and zh_CN strings.
2. **Legacy GTK gettext translations** (P2): independent from the Qt `.ts`
   files.
3. **CLI parity** (P2): no command entry point on the Qt side yet; the legacy
   `cli.py` defines the expected argument behaviour.
4. **Dark theme, keyboard navigation, drag-and-drop import** (P2).
5. **Real PKGBUILD install check**: the layout test only simulates the
   `install` rules; before release, install on an Arch host and confirm
   `QTranslator` loads
   `/usr/share/wiithon-ng/wiithon_ng/translations/*.qm`.
6. **Hardware acceptance**: follow `docs/ACCEPTANCE-hardware.md` on real
   WBFS/FAT32 media for add, delete, rename, extract, format and the
   cancellation/failure/out-of-space scenarios.
7. **Flaky test**: `test_tasks_runtime.py::test_cancelled_pending_task_never_runs`
   fails sporadically under load; the task layer must fix the race.

## 9. Known risks

- `config` import side effects are contained by `WIITHON_NG_CONFIG_AUTOINIT`:
  the Qt entry point sets it to 0, which only creates directories and does not
  delete old libraries or copy covers; the legacy GTK entry point keeps the
  old behaviour. Qt and legacy GTK processes running at the same time can still
  delete each other's old-version DB.
- `repository.sync_library()` prunes the database only when a partition is
  detected; if the partition exists but `wiithon_wrapper ls` fails, games are
  not wiped and only space data is updated — covered by the `ls` failure case
  in `tests/test_repository_sync.py`.
- The detection scripts `wiithon_autodetectar*.sh` live in `scripts/` and are
  resolved through `config.SCRIPTS_DIR` (`WIITHON_NG_SCRIPTS_DIR` →
  `<root>/scripts` → `<root>`; installed as
  `/usr/share/wiithon-ng/scripts/`). They prefer `WIITHON_NG_WRAPPER` (the Qt
  side passes `config.WBFS_APP`), then the script directory or its parent, then
  the system install path; when `df` fails the space fields
  are `0.0;@;0.0;@;0.0` and the Qt side accepts records with missing fields.
- The FAT32 `wbfs/` layout (`<mountpoint>/wbfs/<game>/*.wbfs`) is detected by
  `repository.detect_wbfs_folders()` from the mount table and scanned into the
  database; the data layer supports writes for this layout, but the UI still
  treats FAT32 libraries as read-only (see §5 P1).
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
- The Qt layer deliberately does not import `core.py`; write logic is rewritten
  inside `repository`. Do not copy GTK-dependent code from `core` for new
  features.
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

**Status (0.4, branch `refactor/layout-phase1`):** phases 1-3 are applied — the
proven-dead files are gone, the 18 GTK/CLI/demo modules live in `legacy/` and the
detection/debug scripts in `scripts/` (`config.SCRIPTS_DIR`, installed as
`/usr/share/wiithon-ng/scripts/`). The shared layer still sits at the root and
`wiithon_ng_gtk.py` still launches the legacy UI; phase 4 (`wiithon_ng/core/`)
and phase 5 (GTK retirement) are not started. `wiithon_extract.sh` stays at the
root pending maintainer confirmation, and the manual GTK start on a GTK host is
still outstanding because CI has no PyGObject/libxml2.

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

**状态（0.4，分支 `refactor/layout-phase1`）：** 阶段 1-3 已完成——已证实的
死文件删除，18 个 GTK/CLI/演示模块进入 `legacy/`，检测/调试脚本进入 `scripts/`
（`config.SCRIPTS_DIR`，安装到 `/usr/share/wiithon-ng/scripts/`）。共享层仍在
根目录，`wiithon_ng_gtk.py` 仍是旧界面启动器；阶段 4（`wiithon_ng/core/`）与
阶段 5（GTK 退役）尚未开始。`wiithon_extract.sh` 留在根目录待维护者确认；
GTK 主机上的人工启动仍待执行，因为 CI 没有 PyGObject/libxml2。

---

# Wiithon-NG — PySide6 重写交接 TODO

[English](#wiithon-ng--pyside6-rewrite-handover-todo) | **中文**

> 决策：放弃 Rust/GTK4 方案，改用 Python 3 + PySide6 重写**界面层**；
> 业务层（`config` / `core` / `trabajo` / `util` / `wiitdb_schema`）尽量复用。
> 旧 GTK3 界面（`gui.py`）保留作行为参考，不再新增功能。
> `wiithon_ng.py` 是默认入口，主流程不依赖 GTK。

## 0. 当前状态（0.3）

- 版本 `0.3`（`doc/REVISION` 2）；对外文档双语、英语为主：`README.md`（英文）与
  `README_CN.md`（中文），`CHANGELOG.md` 每个版本分 `### English` / `### 中文`，
  `docs/` 下文档在中文正文前提供英文摘要。
- 测试：`QT_QPA_PLATFORM=offscreen python3 -m pytest -q`
  → **552 passed, 1 skipped**（跳过项为环境无 `makepkg`）。
- P0 已全部完成；P1 只剩 FAT32 `wbfs/` 库的界面接线；P2 剩 GTK 翻译、
  CLI 对齐、深色主题/键盘导航/拖放。
- 发布前仍需真机验收与 PKGBUILD 实体安装验证，见 §8、§9。

## 1. 目标

- 提供可启动、可浏览 WBFS/FAT32 分区与游戏库的现代桌面界面。
- Qt 层只依赖业务层，不 `import` GTK；需要 GTK 的逻辑留在旧界面。
- 增量交付：每步可运行、可回滚；无 WBFS 硬件时不崩溃、不误删数据库。
- 最终与旧版功能对齐（游戏增删改、提取、封面、WIITDB、设置、CLI）。

## 2. 现代 UI 方向

- 三栏：左侧分区导航，中间游戏列表 + 搜索，右侧详情。
- 浅色主题（indigo 强调色、8–10px 圆角、细边框、充足留白），Fusion 风格。
- 列表为主视图：表头左对齐、行高适中、封面缩略图作为行图标。
- 耗时操作全部后台线程，UI 不阻塞；状态栏常驻计数与操作反馈。
- 空状态必须给出原因与下一步动作（扫描 / 清除搜索）。
- 文案英文 msgid，Qt 侧用 `.ts`/`.qm` 翻译（简体中文已完成；GTK 侧 gettext 独立）。

## 3. 模块拆分（0.3）

| 文件 | 职责 |
| --- | --- |
| `wiithon_ng.py` | 入口，调用 `wiithon_ng.app.main()` |
| `wiithon_ng/app.py` | `QApplication` 启动、主题、主窗口 |
| `wiithon_ng/main_window.py` | 主窗口：工具栏/菜单、分区栏、列表、详情、状态栏、刷新线程、写操作接线 |
| `wiithon_ng/models.py` | `GameTableModel`：内存过滤（分区 + 搜索）、封面图标缓存 |
| `wiithon_ng/covers.py` | 封面/光盘图缓存：URL 构建、PNG/JPEG 校验、原子写入、过期与批量下载 |
| `wiithon_ng/cover_ui.py` | 封面设置映射（provider/语言/尺寸/类型/缓存目录）与后台加载服务 |
| `wiithon_ng/repository.py` | 数据访问：分区/游戏/WIITDB 元数据、检测与同步、事务化写操作（含 FAT32 `wbfs/`）、克隆/转换/压缩包任务，返回 dataclass |
| `wiithon_ng/tasks.py` | 后台任务队列：命令构建、优先级、分区锁、进度解析与取消、结果保留 |
| `wiithon_ng/task_qt.py` | 任务队列 → Qt 信号桥（`TaskBridge`） |
| `wiithon_ng/progress.py` | 工具输出解析（`ls`/`df`/百分比） |
| `wiithon_ng/device.py` | 每分区写锁 `PartitionLocks` |
| `wiithon_ng/archive.py` | RAR/7z 解包（工具发现、临时目录清理、递归收集镜像） |
| `wiithon_ng/wiitdb_import.py` | GTK-free 的 WIITDB 下载、校验与导入（写 `wiitdb_schema`） |
| `wiithon_ng/wiitdb_ui.py` | WIITDB 下载/导入的 Qt 桥：后台 worker、阶段进度、语言/区域筛选 |
| `wiithon_ng/settings_dialog.py` | 设置对话框，读写共享 `preferencias` 表 |
| `wiithon_ng/theme.py` | QSS 主题与字体 |
| `wiithon_ng/i18n.py` | 语言偏好解析与 `QTranslator` 装载（跟随系统 / English / 简体中文） |
| `wiithon_ng/translations/` | Qt 翻译源 `wiithon_ng_zh_CN.ts` 与运行时 `wiithon_ng_zh_CN.qm` |
| `tests/` | 统一 pytest 套件：数据层、任务层、模型、设置与无头 UI |
| `docs/TODO-pyside6.md` | 本文件 |

复用关系：`repository.py` → `config`、`util`、`wiitdb_schema`；**不**导入 `core.py`
（其顶层 `from gi_compat import gtk` 会把 GTK 拉进 Qt 进程）。

## 4. 依赖顺序

1. `repository` 数据契约（分区、游戏、详情、同步语义）——已完成。
2. UI 外壳与刷新链路——已完成。
3. 列表能力（过滤/排序/多选）→ 详情联动 → 封面缩略图——已完成。
4. 写操作（重命名、删除、添加、提取、格式化、克隆、转换），每次写前确认——已完成。
5. 封面/磁盘图下载与 WIITDB 导入——已完成。
6. 设置、i18n、打包——已完成；CLI 对齐未完成。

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
- [ ] **FAT32 `wbfs/` 库写操作界面接线**：数据层已支持添加/删除/重命名/提取，
      界面仍把 FAT32 库显示为只读（`FAT32 (wbfs library, read-only)`）并禁用
      相关动作；需要放开动作、沿用现有进度/取消与刷新逻辑，并补无头测试

### P2 — 增强（可延后）

- [x] 批量封面/磁盘图下载与自定义封面管理
- [x] WIITDB XML 导入界面与进度（`wiithon_ng/wiitdb_ui.py`）
- [x] Qt 界面简体中文翻译（`.ts`/`.qm`，跟随系统 / English / 简体中文）
- [ ] 旧 GTK 界面 gettext 中文/西语翻译（与 Qt 翻译各自独立，互不复用 `.po`）
- [ ] CLI 参数与旧 `cli.py` 行为对齐（Qt 侧尚无命令行入口）
- [ ] 深色主题、键盘导航、拖放导入

验收通用标准：无异常退出；无 WBFS 硬件时显示空状态；写操作有确认与失败提示；
线程结束后无 QThread 警告；`compileall` 与冒烟脚本通过。

## 6. 测试与打包要求

```bash
# 语法检查
python3 -m compileall -q wiithon_ng wiithon_ng.py

# 重新生成并编译 Qt 翻译（PySide6 自带工具，无需额外依赖）
pyside6-lupdate wiithon_ng/main_window.py wiithon_ng/settings_dialog.py \
    wiithon_ng/models.py wiithon_ng/wiitdb_ui.py -ts wiithon_ng/translations/wiithon_ng_zh_CN.ts
pyside6-lrelease wiithon_ng/translations/wiithon_ng_zh_CN.ts \
    -qm wiithon_ng/translations/wiithon_ng_zh_CN.qm

# 无头启动冒烟（窗口构建 + 刷新线程收敛 + 空状态）
QT_QPA_PLATFORM=offscreen python3 - <<'PY'
import time
from PySide6.QtWidgets import QApplication
from wiithon_ng.main_window import MainWindow
from wiithon_ng.theme import apply_theme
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
- 测试基座：所有用例集中在仓库根目录 `tests/`（`pytest.ini` 的
  `testpaths = tests`）。`tests/conftest.py` 把 `HOME`、`WIITHON_NG_HOME` 和各
  XDG 变量指向独立临时目录，避免读写开发者真实数据库、封面缓存或
  `~/.config`/`~/.local`；`tests/test_config_paths.py` 覆盖路径优先级与派生
  落点。`util.py` 懒加载 GTK，因此测试不需要 `gi` stub，也不依赖系统 GTK3。
  缺 `libEGL.so.1` 时安装 `libegl1 libgl1`（Arch：`mesa`）。
- 当前预期：**552 passed, 1 skipped**（无 `makepkg`）。`tests/test_srcinfo.py`
  的跳过项在有 `makepkg` 的 Arch 环境会真正执行。
- 已知偶发：`tests/test_tasks_runtime.py::test_cancelled_pending_task_never_runs`
  在满载/慢机器上偶发失败（取消与 worker 出队的竞争），单独运行稳定；
  归任务层负责人修复，不阻塞文档与打包工作。
- 场景矩阵：无硬件 / 仅 WBFS / FAT32+WBFS / FAT32 `wbfs/` 目录 / `ls` 失败 /
  空分区 / 只读介质，详见 [`docs/TESTING.md`](TESTING.md)。
- 打包：`Makefile` 提供 `run-qt` / `qt-compile` / `qt-check` / `test`；
  Arch `PKGBUILD` 依赖 `pyside6`，安装 `wiithon_ng/`、`wiithon_ng.py`、
  `wiithon_ng/translations/*.qm` 与 `/usr/bin/wiithon-ng`（旧 GTK 入口为
  `/usr/bin/wiithon-ng-gtk`）；`debian/control` 仅保留旧 GTK3 入口并标注不再
  积极维护。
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
  `.bzrignore` 暂不删除，也不计划做 bzr→git 历史转换。

## 8. 未完成项与下一步

1. **FAT32 `wbfs/` 界面接线**（P1）：放开侧栏“只读”限制，接添加/删除/重命名/
   提取，补无头测试与 zh_CN 文案。
2. **旧 GTK 界面 gettext 翻译**（P2）：与 Qt `.ts` 相互独立。
3. **CLI 对齐**（P2）：Qt 侧尚无命令入口，参数行为以旧 `cli.py` 为准。
4. **深色主题、键盘导航、拖放导入**（P2）。
5. **PKGBUILD 实体安装验证**：安装布局测试只模拟 `install` 规则，发布前需在
   Arch 环境实际安装并确认 `QTranslator` 能加载
   `/usr/share/wiithon-ng/wiithon_ng/translations/*.qm`。
6. **真机验收**：按 `docs/ACCEPTANCE-hardware.md` 在真实 WBFS/FAT32 介质上跑
   添加、删除、重命名、提取、格式化与取消/失败/空间不足场景。
7. **偶发测试**：`test_tasks_runtime.py::test_cancelled_pending_task_never_runs`
   在满载时偶发失败，需任务层修复竞争。

## 9. 已知风险

- `config` 导入副作用由 `WIITHON_NG_CONFIG_AUTOINIT` 收敛：Qt 入口设为 0，只创建
  目录、不删除旧库、不复制封面；旧 GTK 入口保持原行为。Qt 与旧 GTK 进程同时
  运行时，仍可能互相删除旧版本 DB。
- `repository.sync_library()` 只在检测到分区时裁剪数据库；分区存在而
  `wiithon_wrapper ls` 失败时不会清空游戏，只更新空间数据——已由
  `tests/test_repository_sync.py` 的 `ls` 失败用例覆盖。
- 检测脚本 `wiithon_autodetectar*.sh` 位于 `scripts/`，由
  `config.SCRIPTS_DIR` 解析（`WIITHON_NG_SCRIPTS_DIR` → `<root>/scripts` →
  `<root>`；安装到 `/usr/share/wiithon-ng/scripts/`）。脚本优先用
  `WIITHON_NG_WRAPPER`（Qt 侧传 `config.WBFS_APP`），其次脚本目录或其父目录，
  最后才是系统安装路径；`df` 失败时空间
  字段输出 `0.0;@;0.0;@;0.0`，Qt 侧接受缺字段记录。
- FAT32 `wbfs/` 布局（`<挂载点>/wbfs/<游戏>/*.wbfs`）由
  `repository.detect_wbfs_folders()` 走挂载表识别并扫描入库；数据层写操作已支持
  该布局，但界面仍把 FAT32 库当只读（见 §5 P1 未完成项）。
- 空 FAT32 识别只覆盖 `vfat`/`msdos`/`fat`；exFAT、NTFS 不会作为格式化目标。
  `wiithon_autodetectar_fat32.sh` 只按 `/proc/partitions` 枚举，容器/无
  `/proc/partitions` 时依赖挂载表回退；未挂载且 sysfs 无 `removable` 标志的
  设备会被跳过。
- `Juego`/`Particion` 构造器依赖 `;@;` 分隔的 3/7 字段，字段缺失靠异常兜底；
  上游工具输出格式变化会静默跳过。
- `wiitdb_schema` 使用 SQLAlchemy 2.0 的 legacy `session.query` API；升级需评估。
- Qt 层刻意不导入 `core.py`，写操作逻辑在 `repository` 内重写；新增功能不要
  直接从 `core` 复制依赖 GTK 的代码。
- 跨线程数据库访问依赖“每线程独立 session”约定；CI 只跑无头测试，真实 USB
  热插拔、I/O 失败与格式化破坏性场景仍需人工验收。
- 安装布局测试只模拟 `install` 规则，不等于 `makepkg` 实体安装；发布前仍需在
  Arch 环境验证安装后的翻译目录加载。
