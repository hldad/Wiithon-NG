# Testing and smoke-run guide

**English** | [中文](#测试与冒烟运行说明)

For Wiithon-NG development and packaging: how to run pytest locally, start the
Qt interface headless, and which cases cover each scenario. Related conventions
are in [TODO-pyside6.md](TODO-pyside6.md) §6.

## 1. Environment setup

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -U pip
pip install PySide6 SQLAlchemy pytest
```

- Python 3.10+; this integration round was verified with Python 3.13 +
  PySide6 6.11.3 + SQLAlchemy 2.0.
- **GTK is not a prerequisite and is no longer shipped**: the GTK3 front-end was
  retired in 0.5, so no source file imports `gi`, `gtk` or `gi_compat` and the
  pytest suite runs on a host without PyGObject/GTK3.
- **System graphics libraries**: PySide6 needs `libEGL.so.1` / `libGL.so.1`
  (also in headless mode). Debian/Ubuntu: `sudo apt install libegl1 libgl1`;
  Arch: `mesa`.
- No `make compile` and no `wwt`/`wit`/`wdf`/`bsdtar` binaries are required: the
  tests install fake executables through the `WIITHON_NG_WWT`,
  `WIITHON_NG_WIT`, `WIITHON_NG_WDF` and `WIITHON_NG_BSDTAR` overrides (an
  autouse fixture points them at a missing path, so the host's tools are never
  run by accident).
- Manual acceptance of the real tools stays isolated: run
  `wwt`/`wit`/`bsdtar` on a temporary image file or a real drive following
  `docs/ACCEPTANCE-hardware.md`. Formatting and real device writes are never
  part of the automated suite.
- `.venv/` and `.pytest_cache/` are in `.gitignore`; do not commit them.

## 2. Running the tests

All tests live in `tests/` at the repository root (`testpaths = ["tests"]` in
`pyproject.toml`), so a single `pytest` run collects the data layer, task layer,
models, settings and headless UI cases. `pyproject.toml` also declares the same
runtime dependencies (`PySide6`, `SQLAlchemy>=1.4`) and a `test` extra; the test
commands below are unchanged.

```bash
# Full suite (QT_QPA_PLATFORM=offscreen is set by tests/conftest.py)
python -m pytest -q

# Data layer only (read/write and the four sync scenarios)
python -m pytest -q tests/test_data_layer.py tests/test_repository_sync.py

# Headless UI smoke test only
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_smoke_offscreen.py

# Or use the Makefile
make test        # full suite
make qt-check    # compileall + headless smoke test
```

Expected result for 0.12.0 (898 tests collected):

```text
897 passed, 1 skipped
```

- `tests/test_tasks_runtime.py` covers the T6 switch: the manager defaults to a
  single worker, `parallel_devices=True` lets two fake devices overlap, jobs on
  one partition still serialise, and cancellation/failure on one device leaves
  the other untouched with every lock released. These are fake-tool cases only;
  the real two-drive run is HW-70 in
  [ACCEPTANCE-hardware.md](ACCEPTANCE-hardware.md).
- `tests/test_logging.py` covers T7: a finished job logs one line with
  `status`, `duration`, `exit` and the byte counters/throughput, and a cancelled
  job logs the same line with `status=cancelled`.
- `tests/test_fat32_write.py` additionally asserts that the chunked copy reports
  `bytes_done`/`bytes_total` and finishes at exactly the file size.

- `tests/conftest.py` redirects `HOME`, `WIITHON_NG_HOME` and all XDG variables
  (`XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_CACHE_HOME`, `XDG_STATE_HOME`,
  `XDG_RUNTIME_DIR`) to isolated temporary directories, so the real
  `~/.config`, `~/.cache` and `~/.local` are never touched. Since 0.12 importing
  `wiithon_ng.core.config` has no delete/create side effects; the session
  fixture explicitly calls `repository.initialize(create_schema=True)`.
  `tests/test_config_paths.py` covers absolute values, empty/relative
  fallbacks, missing HOME, the
  application single-root override and the derived locations.
- `tests/test_core_paths.py` pins the absence of root-level
  `config.py`/`util.py`/`wiitdb_schema.py`/`xdg_paths.py`, source and
  `WIITHON_NG_FILES` resource roots, package-adjacent and `sys.prefix/share`
  installed layouts, `doc/VERSION`/`REVISION` lookup, the Qt package's
  forced `AUTOINIT=0` guarantee (an old-version database file survives import,
  including when the environment presets `AUTOINIT=1`), (since 0.9.1) that
  `doc/` holds only `VERSION`/`REVISION`/`LICENCIA` while the historical
  documents live in `docs/history/` and `pyproject.toml` matches the declared
  version, and (since 0.9.2) that the bundled assets live in `resources/`:
  `config.ICONO`/`PLACEHOLDER_IMAGE` resolve inside it, `resources/` keeps its
  six entries, a staged `<prefix>/share/wiithon-ng` install resolves icon,
  default cover, `scripts/` and version data, and `_prefix_candidates` keeps
  the `/usr/share/wiithon-ng` fallback for a custom prefix.
- `tests/test_import_layout.py` is the import/behaviour safety net for the Qt
  shell: it imports `wiithon_ng.py` and every module in `wiithon_ng/ui/`
  (`app`, `main_window`, `models`, `settings_dialog`, `theme`, `i18n`,
  `cover_ui`, `wiitdb_ui`, `task_qt`), exercises key behaviour of each, asserts
  the UI and service modules live under `wiithon_ng/ui/` and
  `wiithon_ng/services/` without root shims, that services never import UI
  modules, that `core/` does not depend on either upper layer, and that a
  staged install still resolves `wiithon_ng/translations/*.qm` and
  `resources/`.
- `tests/test_packaging_layout.py` also asserts that the `Makefile`, `PKGBUILD`
  and `build-deb.sh` install `resources/` (icons included) and never mention
  the old `recursos/` name, that `PKGBUILD` ships `wiithon_ng/ui/*.py` and
  `wiithon_ng/services/*.py`, and that the `pyproject.toml` core package list
  contains only `wiithon_ng`, `core` and `services`, with PySide6 in the `gui`
  extra. `tests/test_core_library.py` additionally pins inert imports, explicit
  temporary-DB initialization, failed-initialization rollback, scoped-session
  cleanup, documented façade exports and metadata-first version resolution.
- `tests/test_no_gtk_in_qt.py` scans every Python source of the repository (Qt
  shell, shared layer, tests and build scripts) for `gi`/`gtk`/`gobject`/`pango`/
  `gi_compat` imports, asserts that the retired `legacy/`, `wiithon_ng_gtk.py`,
  `resources/glade/`, `po/`, `debian/`, `python2_pkgs/` and `wiithon_extract.sh`
  are gone, and imports `wiithon_ng.services.repository` in a subprocess with those
  modules blocked. Its case count is the reason the suite grew from 552 to 658
  cases in 0.5.
- GTK is not required, so nothing is skipped for it; only the UI cases would
  skip with a reason if PySide6 were missing. The only skip is
  `tests/test_srcinfo.py` comparing the real `.SRCINFO` when `makepkg` is
  unavailable.
- Known flake: `tests/test_tasks_runtime.py::test_cancelled_pending_task_never_runs`
  can fail on loaded/slow machines due to the race between cancellation and
  worker dequeue; it is stable when run alone (see
  [TODO-pyside6.md](TODO-pyside6.md) §8).

CI is a separate `.github/workflows/ci.yml`: on push/PR to `main` it installs
Python 3.13, PySide6, SQLAlchemy, pytest and the Qt runtime libraries
`libegl1`/`libgl1`, then runs the same
`QT_QPA_PLATFORM=offscreen python -m pytest -q` as locally. The release
workflow `build-packages.yml` stays independent and does not build packages in
CI.

## 3. Scenario matrix (fake detector / wrapper)

| Scenario | Test case | Key assertions |
| --- | --- | --- |
| No hardware | `test_no_hardware_keeps_existing_library` | `refreshed == False`; existing partitions and games are kept |
| WBFS only | `test_wbfs_only_populates_library` | partition `kind == wbfs`; game count/title/ID stored |
| FAT32 + WBFS | `test_fat32_and_wbfs_partitions_are_listed_separately` | the two partitions have separate lists and filter correctly by device |
| FAT32 + `wbfs/` directory | `test_reported_layout_is_detected_and_listed` | paths with two consecutive spaces, Chinese text, single quotes, parentheses or brackets still store partitions and games |
| `ls` failure | `test_ls_failure_does_not_wipe_games` | space data is updated, existing games are not wiped (TODO §9 regression) |

Additionally:

- `tests/test_data_layer.py`: write operations (rename title/IDGAME, delete,
  add, extract, format) and end-to-end behaviour with the fake wrapper.
- `tests/test_models.py`, `tests/test_game_model.py`: search/partition
  filtering (case-insensitive, title and IDGAME) and column sorting.
- `tests/test_no_gtk_in_qt.py`: scans the whole tree to forbid `gi` / `gtk` /
  `gi_compat` imports and the retired `legacy` package, checks that the retired
  files/directories are gone, and verifies in a subprocess that importing the
  shared layer and `wiithon_ng.services.repository` never loads GTK.
- `tests/test_settings_dialog.py`, `tests/test_window_state.py`,
  `tests/test_details_panel.py`: settings dialog, column-width/partition
  memory, empty details state.
- `tests/test_smoke_offscreen.py`: main window construction, refresh thread
  settling, empty state, list and details with data (no WIITDB metadata, no
  cover fallback).
- `tests/test_write_actions.py`: main-window write integration — actions
  enabled by selection/partition, cancelling delete and format confirmations,
  add/extract task progress and cancellation, refresh and selection restore
  after success, error display on failure; busy progress dialog and Cancel
  button for rename/delete/format (sets the cancel event, closes the dialog),
  `RepositoryCancelled` only shows "Operation cancelled" instead of an error
  box, forced refresh after cancellation (format cancellation relies on
  `sync_library` re-detecting the partition type) and action-state restore.
- `tests/test_ui_precheck.py`: P0 pre-check wiring — summarise and skip
  duplicate games, duplicate files in one batch, corrupt images/non-Wii images
  and missing files before adding; compute the extract target from
  `FORMATO_WBFS_SALIDA`, block non-writable targets, insufficient space, the
  FAT 4 GiB limit and unpredictable layouts, and show the actual target path in
  the status bar on success.
- `tests/test_clone_convert_ui.py`: clone/convert wiring — clone enabled by
  WBFS source/target partition and wrapper availability, target selection,
  confirmation/cancellation, progress and cancellation, refresh the target
  partition and reselect the cloned game on success; conversion only offers
  supported format pairs and covers confirmation and cancellation, pre-check
  and execution failures, and the actual output path on success.
- `tests/test_fat32_ui.py`: empty FAT32 wiring — the sidebar distinguishes empty
  FAT32, existing writable `wbfs/` libraries and unmounted devices (unmounted
  entries are not selectable); FAT32 libraries enable add/archive/folder/
  extract/rename/delete and the details buttons while clone/clone-all stay
  disabled; on empty FAT32 those game actions and details buttons stay
  disabled while format is enabled; both format confirmations can be cancelled,
  confirming calls `repository.format_partition`, shows a progress dialog,
  Cancel stops the tool, and success refreshes and switches the sidebar to the
  new WBFS partition; key zh_CN strings are translated.
- `tests/test_fat32_ui_write.py`: FAT32 `wbfs/` write UI wiring — add, folder
  add, archive add, single/batch extract and batch delete on a FAT32 library
  route through `repository.add_game`/`extract_game`/`delete_game` (handlers on
  the shared task queue), keep progress, cancellation and failure reporting,
  use the FAT32 add pre-check (`fat32_add_target`), refuse WDF extraction, and
  rename goes through `repository.rename_title`/`rename_idgame`; refresh and
  selection restore are asserted.
- `tests/test_theme.py`: light/dark adaptation — `colorScheme()` Dark/Light/
  Unknown priority, QPalette `Window`/`WindowText` brightness fallback, the
  `colorSchemeChanged` listener and single-listener idempotence, built-in light
  and dark stylesheets, KDE `kdeglobals` `ColorScheme`/accent parsing, GNOME
  D-Bus `color-scheme` property and portal fallback, `QT_QPA_PLATFORMTHEME`
  not gating styling, and the Qt+GTK theme configs with a GTK platform-theme
  plugin edge case.
- `tests/test_keyboard_dnd.py`: keyboard and drag-and-drop — arrow/Home/End/
  PageUp/PageDown row navigation, Delete/F2/Ctrl+E/Ctrl+O/Ctrl+F shortcuts,
  drag-enter filtering and viewport drop handling, and drops of images,
  folders, archives and unsupported files with confirmation, pre-check
  warnings/errors, missing-target and missing-extractor errors, summary and
  refresh.
- `tests/test_detect_paths.py`: detection-chain regression — `wbfs/` directory
  layout, mount points with spaces/quotes and detection script paths,
  partition records without space data, `WIITHON_NG_WRAPPER` propagation.
- `tests/test_tasks_*.py`, `tests/test_progress.py`, `tests/test_device.py`:
  task queue, progress parsing, cancellation and partition locks.

## 4. Manual headless smoke test

Minimal verification without pytest (equivalent to the snippet in TODO §6):

```bash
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
```

Current output with the real detector:

```text
No WBFS partition found | 0 partitions · 0 games · DB v7
smoke ok
```

## 5. Packaging notes

```bash
make run-qt      # start the PySide6 interface: python3 wiithon_ng.py
make qt-compile  # python3 -m compileall -q wiithon_ng wiithon_ng.py
```

- Arch: `packaging/arch/PKGBUILD` depends on `pyside6`, `wit` and `libarchive`
  and installs `wiithon_ng/` (including `wiithon_ng/ui/`, the service modules
  and the complete `wiithon_ng/core/` package), `wiithon_ng.py`,
  `wiithon_ng/translations/*.qm`, `scripts/`
  (`/usr/share/wiithon-ng/scripts/`) and a `/usr/bin/wiithon-ng` launcher; there
  is no GTK launcher, gettext catalogue or man page any more, and no native
  helper is compiled or installed. `tests/test_packaging_layout.py` parses the
  install rules, simulates the `install` layout and checks that `Makefile`,
  `build-deb.sh` and `config.DETECTOR_*` agree, so neither the "the source has
  `.qm` files but the package does not" regression, a silently dropped
  `scripts/` path nor a reintroduced vendored helper can come back.
- Debian: `packaging/debian/build-deb.sh` stages the same Qt-only layout (no
  `python3-gi`, `gir1.2-gtk-3.0`, GTK launcher or `legacy/`) and declares
  `wit` + `libarchive-tools` in Depends.

## 6. Pre-release hardware acceptance

The automated tests use a fake detector/wrapper and cannot cover real USB
media, partition formats or failure recovery. Before a release, follow
[ACCEPTANCE-hardware.md](ACCEPTANCE-hardware.md) to manually run add, delete,
rename, extract and format on WBFS and FAT32 media, plus the cancellation,
failure and out-of-space scenarios, and keep the record as the release basis.

## 7. Performance benchmark (opt-in)

`scripts/benchmark.py` prints the timings that the phase 7 items (T0-T7 in
[`TODO-pyside6.md`](TODO-pyside6.md) §5A) must justify their changes with. It is
**informational only**: pytest does not collect it, it is not part of the
default test run and it is never a CI gate, because timing assertions are flaky
on shared runners.

```bash
python3 scripts/benchmark.py                  # 3 repetitions per measurement
python3 scripts/benchmark.py --repeat 5       # more repetitions
python3 scripts/benchmark.py --size-mib 512   # larger copy file
python3 scripts/benchmark.py --json           # machine-readable output too
```

The script creates its synthetic data in a throw-away folder (100-game FAT32
`wbfs/` library, 1 000 images in 100 folders, 500/2 000 model rows and a
256 MiB copy) and redirects `HOME`/XDG to a temporary profile, so it never
touches the real library. Every run prints the machine, the Python version,
the working folder and its filesystem; quote those with the numbers so two
runs can be compared honestly.

Baseline recorded on 2026-12-19, before the T1-T5 behaviour changes, on
`Linux-6.18.5-x86_64-with-glibc2.41` / CPython 3.13.5, working folder on
`virtiofs`, `--repeat 3`:

| Benchmark | Median | Min | Max | Detail |
| --- | --- | --- | --- | --- |
| library-scan | 0.0125 s | 0.0123 s | 0.0279 s | 100 games |
| add-folder-scan | 0.0169 s | 0.0161 s | 0.0171 s | 1 000 images / 100 dirs |
| model-500 | 0.0004 s | 0.0004 s | 0.0005 s | 500 rows |
| model-2000 | 0.0015 s | 0.0015 s | 0.0016 s | 2 000 rows |
| copy-256MiB | 1.0636 s | 0.3839 s | 1.5207 s | 240.7 MiB/s |

These values are informational and depend on the machine, the filesystem and
the page cache; a later run is only comparable on the same host. The scan and
model numbers are dominated by Python bookkeeping, not by device I/O; the copy
number is the one that T2 replaces with a chunked, cancellable loop.

After T0-T5, on the same host and filesystem with `--repeat 3`:

| Benchmark | Median | Min | Max | Detail |
| --- | --- | --- | --- | --- |
| library-scan | 0.0127 s | 0.0126 s | 0.0280 s | 100 games |
| add-folder-scan | 0.0167 s | 0.0166 s | 0.0174 s | 1 000 images / 100 dirs |
| model-500 | 0.0004 s | 0.0004 s | 0.0005 s | 500 rows |
| model-2000 | 0.0015 s | 0.0015 s | 0.0016 s | 2 000 rows |
| copy-256MiB | 1.0785 s | 0.4046 s | 1.7331 s | 237.4 MiB/s (CPython fast path) |
| chunked-copy-256MiB | 0.2065 s | 0.1741 s | 1.4920 s | 1 239.7 MiB/s (`repository._copy_file`) |

The scan and model rows are within run-to-run noise (the first `os.walk` pass
became a `scandir` walk without changing cost at this tree size). The
`chunked-copy-256MiB` row exercises the new cancellable loop used by the FAT32
add/extract paths; it is the row to compare after future copy changes. The copy
rows are page-cache sensitive (both min and max vary by several times), so
compare medians on the same host only, never as a CI threshold.

---

# 测试与冒烟运行说明

[English](#testing-and-smoke-run-guide) | **中文**

面向 Wiithon-NG 开发与打包：如何在本地跑 pytest、无头启动 Qt 界面，以及各场景
对应的用例。相关约定见 [TODO-pyside6.md](TODO-pyside6.md) §6。

## 1. 环境准备

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -U pip
pip install PySide6 SQLAlchemy pytest
```

- Python 3.10+；本轮集成验证环境为 Python 3.13 + PySide6 6.11.3 + SQLAlchemy 2.0。
- **GTK 不是运行前提，也不再随包发布**：旧 GTK3 前端已在 0.5 退役，源码中已无任何
  `gi`/`gtk`/`gi_compat` 导入，整个 pytest 套件可在未安装 PyGObject/GTK3 的主机上
  运行。
- **系统图形库**：PySide6 需要 `libEGL.so.1` / `libGL.so.1`（无头模式同样会加载）。
  Debian/Ubuntu：`sudo apt install libegl1 libgl1`；Arch：`mesa`。
- 无需 `make compile`，也不需要 `wwt`/`wit`/`wdf`/`bsdtar` 等二进制：测试通过
  `WIITHON_NG_WWT`、`WIITHON_NG_WIT`、`WIITHON_NG_WDF`、`WIITHON_NG_BSDTAR`
  安装假可执行文件（autouse 夹具默认把它们指向不存在的路径，因此绝不会误跑宿主机
  上的真实工具）。
- 真实工具的验收保持隔离：按 `docs/ACCEPTANCE-hardware.md`，在临时镜像文件或真实
  介质上手动运行 `wwt`/`wit`/`bsdtar`；格式化与真实设备写入不进入自动测试。
- `.venv/`、`.pytest_cache/` 已在 `.gitignore` 中，不要提交。

## 2. 运行测试

全部测试统一放在仓库根目录的 `tests/`（`pyproject.toml` 中
`testpaths = ["tests"]`），一次 `pytest` 即可收集数据层、任务层、模型、设置与
无头 UI 用例。`pyproject.toml` 同时声明相同的运行依赖（`PySide6`、
`SQLAlchemy>=1.4`）与 `test` extra；下面的测试命令保持不变。

```bash
# 全量（QT_QPA_PLATFORM=offscreen 由 tests/conftest.py 设置）
python -m pytest -q

# 只跑数据层（读写与四类同步场景）
python -m pytest -q tests/test_data_layer.py tests/test_repository_sync.py

# 只跑无头 UI 冒烟
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_smoke_offscreen.py

# 或者用 Makefile
make test        # 全量
make qt-check    # compileall + 无头冒烟
```

当前 0.12.0 的预期结果（共收集 898 个测试）：

```text
897 passed, 1 skipped
```

- `tests/test_tasks_runtime.py` 覆盖 T6 开关：管理器默认单 worker，
  `parallel_devices=True` 时两个假设备可重叠，同一分区的作业仍串行，一端取消/
  失败不会影响另一端且所有锁都被释放。这些只用假工具；真实双盘运行对应
  [ACCEPTANCE-hardware.md](ACCEPTANCE-hardware.md) 的 HW-70。
- `tests/test_logging.py` 覆盖 T7：完成任务输出一行含 `status`、`duration`、
  `exit` 与字节计数/吞吐的日志；取消任务输出同样一行且 `status=cancelled`。
- `tests/test_fat32_write.py` 另外断言分块复制会上报 `bytes_done`/`bytes_total`，
  且最终值正好等于文件大小。

- `tests/conftest.py` 会把 `HOME` 与 `WIITHON_NG_HOME` 重定向到独立临时目录，
  并设置 `XDG_CONFIG_HOME`、`XDG_DATA_HOME`、`XDG_CACHE_HOME`、
  `XDG_STATE_HOME`、`XDG_RUNTIME_DIR`，避免污染真实 `~/.config`、`~/.cache`、
  `~/.local`；0.12 起导入 `wiithon_ng.core.config` 本身不再删库/建目录，session
  fixture 显式调用 `repository.initialize(create_schema=True)`。
  `tests/test_config_paths.py` 覆盖各变量的绝对路径、空值/相对路径回退、HOME
  缺失、应用单根覆盖和实际派生路径。
- `tests/test_core_paths.py` 断言根目录不再保留
  `config.py`/`util.py`/`wiitdb_schema.py`/`xdg_paths.py`，覆盖源码根、
  `WIITHON_NG_FILES`、包相邻安装根与 `sys.prefix/share` 布局、
  `doc/VERSION`/`REVISION` 查找，Qt 包强制 `AUTOINIT=0`（即使外部预置
  `1`，导入后旧版本数据库文件仍保留），0.9.1 起 `doc/` 只保留
  `VERSION`/`REVISION`/`LICENCIA`、历史文档位于 `docs/history/`、
  `pyproject.toml` 的版本与声明版本一致，以及 0.9.2 起随包资源位于
  `resources/`：`config.ICONO`/`PLACEHOLDER_IMAGE` 落在该目录内、六个条目齐全、
  模拟 `<prefix>/share/wiithon-ng` 安装根能解析图标/默认封面/`scripts/`/版本数据、
  `_prefix_candidates` 保留自定义前缀对 `/usr/share/wiithon-ng` 的回退。
- `tests/test_import_layout.py` 是 Qt 外壳与服务层的导入/行为安全网：覆盖
  `wiithon_ng.py` 入口、`wiithon_ng/ui/` 下全部模块与八个服务模块的导入及关键
  行为，断言 UI/服务分别位于 `wiithon_ng/ui/`、`wiithon_ng/services/` 且无根目录
  shim、服务不反向导入 UI、`core/` 不依赖两个上层，并验证模拟安装后仍能解析
  `wiithon_ng/translations/*.qm` 与 `resources/`。
- `tests/test_packaging_layout.py` 另断言 `Makefile`、`PKGBUILD` 与
  `build-deb.sh` 安装 `resources/`（含图标）且不再出现旧的 `recursos/`，
  `PKGBUILD` 安装 `wiithon_ng/ui/*.py` 与 `wiithon_ng/services/*.py`，且
  `pyproject.toml` 的核心包列表只含 `wiithon_ng`、`core`、`services`，GUI 由
  `gui` extra 提供 PySide6；`tests/test_core_library.py` 覆盖导入零副作用、
  临时 DB、初始化失败回滚、façade 导出文档和版本元数据优先。
- `tests/test_no_gtk_in_qt.py` 扫描全仓 Python 源码（Qt 外壳、共享层、测试与构建
  脚本）禁止 `gi`/`gtk`/`gobject`/`pango`/`gi_compat` 导入，断言
  `legacy/`、`wiithon_ng_gtk.py`、`resources/glade/`、`po/`、`debian/`、
  `python2_pkgs/`、`wiithon_extract.sh` 均已删除，并在屏蔽这些模块的子进程中
  导入 `wiithon_ng.services.repository`。0.5 用例数从 552 增加到 658 就是它的全仓扫描。
- 不依赖 GTK，因此没有相关 skip；缺少 PySide6 时只有 UI 用例会带原因跳过。
  唯一的跳过项是 `tests/test_srcinfo.py` 在无 `makepkg` 环境下跳过真实
  `.SRCINFO` 比对。
- 已知偶发：`tests/test_tasks_runtime.py::test_cancelled_pending_task_never_runs`
  在满载/慢机器上会因取消与 worker 出队的竞争偶发失败，单独运行稳定
  （见 [TODO-pyside6.md](TODO-pyside6.md) §8）。

CI 由独立的 `.github/workflows/ci.yml` 承担：push/PR 到 `main` 时安装
Python 3.13、PySide6、SQLAlchemy、pytest 以及 Qt 运行库 `libegl1`/`libgl1`，
然后执行与本地一致的 `QT_QPA_PLATFORM=offscreen python -m pytest -q`。发布
workflow `build-packages.yml` 保持独立，不在 CI 中构建包。

## 3. 场景矩阵（假 detector / wrapper）

| 场景 | 用例 | 断言要点 |
| --- | --- | --- |
| 无硬件 | `test_no_hardware_keeps_existing_library` | `refreshed == False`，原有分区与游戏保留 |
| 仅 WBFS | `test_wbfs_only_populates_library` | 分区 `kind == wbfs`，游戏数/标题/ID 写入 |
| FAT32 + WBFS | `test_fat32_and_wbfs_partitions_are_listed_separately` | 两个分区各自列表，按设备过滤正确 |
| FAT32 + `wbfs/` 目录 | `test_reported_layout_is_detected_and_listed` | 路径含两个连续空格、中文、单引号、括号、方括号时分区与游戏仍入库 |
| `ls` 失败 | `test_ls_failure_does_not_wipe_games` | 空间数据更新，已有游戏不被清空（TODO §9 回归） |

外加：

- `tests/test_data_layer.py`：写操作（重命名标题/IDGAME、删除、添加、提取、
  格式化）与假 wrapper 的端到端行为。
- `tests/test_models.py`、`tests/test_game_model.py`：搜索/分区过滤（大小写
  不敏感、标题与 IDGAME）与列排序。
- `tests/test_no_gtk_in_qt.py`：全仓扫描，禁止 `gi` / `gtk` / `gi_compat` 与被
  删除的 `legacy` 包导入；断言退役文件/目录已不存在；并在子进程验证导入共享层与
  `wiithon_ng.services.repository` 不会加载 GTK。
- `tests/test_settings_dialog.py`、`tests/test_window_state.py`、
  `tests/test_details_panel.py`：设置对话框、列宽/分区记忆、详情空态。
- `tests/test_smoke_offscreen.py`：主窗口构建、刷新线程收敛、空状态、
  有数据时的列表与详情（无 WIITDB 元数据、无封面降级）。
- `tests/test_write_actions.py`：主窗口写操作集成——按选择/分区启用动作、
  删除与格式化确认框取消、添加/提取的任务进度与取消、成功后刷新并恢复选择、
  失败错误回显；重命名/删除/格式化的忙碌进度框与 Cancel 按钮（点击后置取消
  事件、进度框关闭）、`RepositoryCancelled` 只提示“Operation cancelled”而不
  弹错误框、取消后强制刷新（格式化取消依赖 `sync_library` 重新检测分区类型）
  与动作状态恢复。
- `tests/test_ui_precheck.py`：主窗口 P0 预检接线——添加前汇总并跳过重复游戏、
  同一批次重复文件、坏镜像/非 Wii 与缺失文件；提取前按
  `FORMATO_WBFS_SALIDA` 计算目标，阻止不可写、空间不足、FAT 4 GiB 与不可预测
  布局，成功后状态栏显示实际目标路径。
- `tests/test_clone_convert_ui.py`：主窗口克隆/转换接线——克隆按 WBFS 源/目标
  分区与 wrapper 可用性启用，目标选择、确认/取消、进度与取消、成功后刷新
  目标分区并恢复克隆游戏选中；转换只提供受支持的格式对，覆盖确认与取消、
  预检/执行失败提示、成功显示实际输出路径。
- `tests/test_fat32_ui.py`：空 FAT32 界面接线——侧栏区分空 FAT32、已有可写
  `wbfs/` 库与未挂载设备（未挂载条目不可选）；FAT32 库启用添加/压缩包/目录/
  提取/重命名/删除与详情按钮，克隆/克隆全部保持禁用；空 FAT32 上这些游戏动作
  与详情按钮保持禁用而格式化启用；格式化两次确认均可取消，确认后调用
  `repository.format_partition`、显示进度框、Cancel 停止工具，成功后刷新并把
  侧栏切到新的 WBFS 分区；zh_CN 关键文案有翻译。
- `tests/test_fat32_ui_write.py`：FAT32 `wbfs/` 写操作界面接线——在 FAT32 库上
  添加、目录添加、压缩包添加、单条/批量提取与批量删除均经共享任务队列的
  handler 调用 `repository.add_game`/`extract_game`/`delete_game`，保留进度、
  取消与失败提示，添加预检走 `fat32_add_target`，拒绝 WDF 提取；重命名走
  `repository.rename_title`/`rename_idgame`；断言刷新与选中恢复。
- `tests/test_theme.py`：浅/深色适配——`colorScheme()` Dark/Light/Unknown 优先
  级、`QPalette` 的 `Window`/`WindowText` 亮度兜底、`colorSchemeChanged` 监听
  与重复注册幂等、内置浅/深两套样式表、KDE `kdeglobals` 的
  `ColorScheme`/强调色解析、GNOME D-Bus `color-scheme` 属性与 portal 回退、
  `QT_QPA_PLATFORMTHEME` 不作为启用自定义样式前提，以及 Qt 与 GTK 主题配置
  共存且平台主题指向 GTK 插件的边界场景。
- `tests/test_keyboard_dnd.py`：键盘与拖放——方向键/Home/End/PageUp/PageDown
  行导航、Delete/F2/Ctrl+E/Ctrl+O/Ctrl+F 快捷键、拖入过滤与视图拖放处理，
  以及镜像、目录、压缩包与不支持文件的拖放：确认框、预检警告/错误、无目标
  分区与无解包工具错误、汇总与刷新。
- `tests/test_detect_paths.py`：检测链路回归——`wbfs/` 目录布局、含空格/引号
  的挂载点与检测脚本路径、缺空间数据的分区记录、`WIITHON_NG_WRAPPER` 传递。
- `tests/test_tasks_*.py`、`tests/test_progress.py`、`tests/test_device.py`：
  任务队列、进度解析、取消与分区锁。

## 4. 手工无头冒烟

不依赖 pytest 的最小验证（等价于 TODO §6 的 snippet）：

```bash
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
```

真实 detector 下当前输出：

```text
No WBFS partition found | 0 partitions · 0 games · DB v7
smoke ok
```

## 5. 打包相关

```bash
make run-qt      # 启动 PySide6 界面：python3 wiithon_ng.py
make qt-compile  # python3 -m compileall -q wiithon_ng wiithon_ng.py
```

- Arch：`packaging/arch/PKGBUILD` 依赖 `pyside6`、`wit` 与 `libarchive`，会安装
  `wiithon_ng/`（含 `wiithon_ng/ui/`、服务模块与完整的 `wiithon_ng/core/` 包）、
  `wiithon_ng.py`、`wiithon_ng/translations/*.qm`、`scripts/`（位于
  `/usr/share/wiithon-ng/scripts/`）与 `/usr/bin/wiithon-ng` 启动器；
  不再有 GTK 启动器、gettext 翻译、man 手册，也不再编译或安装任何原生辅助工具。
  `tests/test_packaging_layout.py`
  解析安装规则、模拟 `install` 布局，并校验 `Makefile`、`build-deb.sh` 与
  `config.DETECTOR_*` 一致，既防止“源码有 `.qm`、装好的包却没有”的回归，也防止
  `scripts/` 路径被静默漏装或重新引入 vendored 辅助工具。
- Debian：`packaging/debian/build-deb.sh` 暂存同样的纯 Qt 布局（无 `python3-gi`、
  `gir1.2-gtk-3.0`、GTK 启动器与 `legacy/`）。

## 6. 发布前真机验收

自动化测试使用假 detector/wrapper，无法覆盖真实 USB、分区格式与失败恢复。
发布前按 [ACCEPTANCE-hardware.md](ACCEPTANCE-hardware.md) 在 WBFS 与 FAT32
介质上人工执行添加、删除、重命名、提取、格式化，以及取消、失败、空间不足
场景，并保留记录作为发布依据。

## 7. 性能基准（可选）

`scripts/benchmark.py` 输出阶段 7（[`TODO-pyside6.md`](TODO-pyside6.md) §5A
的 T0-T7）每项改动都必须引用的耗时数据。它**仅供参考**：pytest 不会收集它，
它不进入默认测试、也不作为 CI 门禁，因为共享 runner 上的时间断言并不稳定。

```bash
python3 scripts/benchmark.py                  # 每项测 3 次
python3 scripts/benchmark.py --repeat 5       # 增加重复次数
python3 scripts/benchmark.py --size-mib 512   # 更大的复制文件
python3 scripts/benchmark.py --json           # 额外输出 JSON
```

脚本在临时目录生成合成数据（100 个游戏的 FAT32 `wbfs/` 库、100 个目录共
1 000 张镜像、500/2 000 行模型数据、256 MiB 复制），并把 `HOME`/XDG 指向临时
配置，因此不会触碰真实游戏库。每次运行都会打印机器、Python 版本、工作目录及
其文件系统；对比两次结果时必须一并引用这些信息。

2026-12-19 在 T1-T5 行为改动之前记录的基线：`Linux-6.18.5-x86_64-with-glibc2.41`
/ CPython 3.13.5，工作目录位于 `virtiofs`，`--repeat 3`：

| 基准 | 中位数 | 最小 | 最大 | 说明 |
| --- | --- | --- | --- | --- |
| library-scan | 0.0125 s | 0.0123 s | 0.0279 s | 100 个游戏 |
| add-folder-scan | 0.0169 s | 0.0161 s | 0.0171 s | 1 000 镜像 / 100 目录 |
| model-500 | 0.0004 s | 0.0004 s | 0.0005 s | 500 行 |
| model-2000 | 0.0015 s | 0.0015 s | 0.0016 s | 2 000 行 |
| copy-256MiB | 1.0636 s | 0.3839 s | 1.5207 s | 240.7 MiB/s |

这些数值仅供参考，受机器、文件系统与页缓存影响；只有同一台主机上的结果才可
比较。扫描与模型数据主要耗时在 Python 簿记而非设备 I/O；复制一项由 T2 改为
可分块、可取消的循环。

T0-T5 完成后，在同一主机与文件系统上 `--repeat 3` 的结果：

| 基准 | 中位数 | 最小 | 最大 | 说明 |
| --- | --- | --- | --- | --- |
| library-scan | 0.0127 s | 0.0126 s | 0.0280 s | 100 个游戏 |
| add-folder-scan | 0.0167 s | 0.0166 s | 0.0174 s | 1 000 镜像 / 100 目录 |
| model-500 | 0.0004 s | 0.0004 s | 0.0005 s | 500 行 |
| model-2000 | 0.0015 s | 0.0015 s | 0.0016 s | 2 000 行 |
| copy-256MiB | 1.0785 s | 0.4046 s | 1.7331 s | 237.4 MiB/s（CPython 快路径） |
| chunked-copy-256MiB | 0.2065 s | 0.1741 s | 1.4920 s | 1 239.7 MiB/s（`repository._copy_file`） |

扫描与模型行处于运行间噪声范围内（首个 `os.walk` 改为 `scandir` 后在此树规模下
成本不变）。`chunked-copy-256MiB` 行测试 FAT32 添加/提取使用的新分块取消循环，
后续复制改动应与该行对比。复制行对页缓存敏感（最小/最大相差数倍），只能在同主机
比较中位数，不能作为 CI 阈值。
