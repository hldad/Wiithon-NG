## [0.12.2] - 2026-12-20

### English

#### Changed

- **Public-repository cleanup (C group).** `README.md` / `README_CN.md` no
  longer carry the internal version chronicle, maintainer plan references
  (`TODO-pyside6.md`, `REFACTOR-PLAN.md`) or the "not uploaded to PyPI" note;
  the feature, installation, usage and release sections remain.
- `.github/workflows/build-packages.yml` now triggers only on pushes to `main`,
  `v*` tags and `workflow_dispatch`; the merged `rewrite-qt` branch trigger is
  gone and the README packaging section matches.
- `wiithon-ng.desktop` drops `MimeType=application/x-iso9660-image;` because
  `Exec` does not accept `%f` and the application has no file-argument
  handling. Every localised `GenericName[...]`/`Comment[...]` entry except
  `zh_CN` is removed, leaving the English base values and Simplified Chinese.
- Arch packaging text is English: `pkgdesc` in `PKGBUILD`/`.SRCINFO`, the
  `wiithon-ng.install` post-install message and the PKGBUILD comments. Package
  name, dependencies and install layout are unchanged; `.SRCINFO` is
  regenerated.
- `.gitignore` drops the stale Bazaar (`/.bzr/`) and gettext (`po/locale/`,
  `*.mo`, `*.pot`, `make lang`) entries; the local-document, IDE, Python,
  native-build and packaging-output rules remain.
- `docs/TESTING.md` and `docs/ACCEPTANCE-hardware.md` no longer reference
  maintainer plans or release-by-release history; the commands, expected
  results (`899 passed, 1 skipped`) and hardware cases stay.
- New `doc/README.md` documents the split between `doc/` (runtime version
  metadata) and `docs/` (user/developer documentation); neither directory is
  renamed.
- Version `0.12.2` (revision `19`); `pyproject.toml`, `PKGBUILD` and
  `.SRCINFO` are aligned.

#### Verification and known limitations

- Full offscreen suite, `compileall`, the headless smoke test,
  `make-srcinfo.py --check`, maintained-script `bash -n`, `git diff --check`
  and a local `.deb` staging build were run. Automated tests still fake the
  detectors/tools and do not replace the real-device checklist in
  `docs/ACCEPTANCE-hardware.md`; no real Arch/deb installation was performed
  in this environment.

### 中文

#### 变更

- **公开仓库 C 类清理。**`README.md` / `README_CN.md` 去掉内部版本编年史、
  维护者计划引用（`TODO-pyside6.md`、`REFACTOR-PLAN.md`）与“未上传 PyPI”
  说明，保留功能、安装、使用与发版段落。
- `.github/workflows/build-packages.yml` 只在 push 到 `main`、推送 `v*` tag 与
  `workflow_dispatch` 时触发；已合并的 `rewrite-qt` 分支触发删除，README 的
  打包段落同步。
- `wiithon-ng.desktop` 移除 `MimeType=application/x-iso9660-image;`：`Exec`
  不含 `%f`，应用也没有文件参数打开逻辑。除 `zh_CN` 外的
  `GenericName[...]`/`Comment[...]` 本地化条目全部删除，只保留英文基础值与
  简体中文。
- Arch 打包文案改为英文：`PKGBUILD`/`.SRCINFO` 的 `pkgdesc`、
  `wiithon-ng.install` 安装提示与 PKGBUILD 注释。包名、依赖与安装布局不变；
  `.SRCINFO` 已重新生成。
- `.gitignore` 删除失效的 Bazaar（`/.bzr/`）与 gettext（`po/locale/`、
  `*.mo`、`*.pot`、`make lang`）条目；本地文档、IDE、Python、原生构建与
  打包产物规则保留。
- `docs/TESTING.md` 与 `docs/ACCEPTANCE-hardware.md` 去掉维护者计划与逐版本
  历史叙述，保留可执行命令、预期结果（`899 passed, 1 skipped`）与真机用例。
- 新增 `doc/README.md`，说明 `doc/`（运行时版本元数据）与 `docs/`（用户/开发者
  文档）的分工；两个目录都不改名。
- 版本 `0.12.2`（revision `19`）；`pyproject.toml`、`PKGBUILD`、`.SRCINFO`
  已对齐。

#### 验证与已知限制

- 已运行全量无头 pytest、`compileall`、无头冒烟、`make-srcinfo.py --check`、
  脚本 `bash -n`、`git diff --check` 与本地 `.deb` 暂存构建。自动化测试仍使用
  假检测器/工具，不能替代 `docs/ACCEPTANCE-hardware.md` 的真机清单；本环境
  未做 Arch/deb 实体安装。

## [0.12.1] - 2026-12-19

### English

#### Removed

- **Public-repository cleanup (A/B groups).** Local maintainer notes are no
  longer tracked: `NOTES.md`, `AGENTS.md`, `TODO-pyside6.md` and
  `REFACTOR-PLAN.md` stay on the maintainer's disk but are anchored in
  `.gitignore` and removed from the repository.
- `resources/nautilus-wiithon-ng-extension/` (GNOME Files extension). The
  whole-tree GTK scan in `tests/test_no_gtk_in_qt.py` now covers every tree with
  no `resources/` exception.
- `docs/history/`: the ten historical Spanish documents were deleted. The
  translator credit `TRANSLATORS` is preserved as `docs/TRANSLATORS`, and the
  `Makefile`, `PKGBUILD` and `build-deb.sh` install that path.
- `doc/LICENCIA` (duplicate of the original project's Spanish licence file).
  The GPLv3 text `LICENSE` remains the single licence source: the `Makefile`
  and the Arch/deb packages install `LICENSE`, and the Debian `copyright` file
  is now a copy of it.
- Unused bundled graphics: `resources/donate.html`, `resources/imagenes/`
  `busy-icon0..14.png`, `idle-icon.png`, `loading.gif`, `ranking/pegi.gif` and
  `disco.png`. The 15 accessory images under `resources/imagenes/accesorio/`
  and the `caratula.png` placeholder are still installed.
- `scripts/benchmark.py`, `scripts/wiithon_debug.sh` and
  `scripts/wiithon_autodetectar_lector.sh`, plus the unused
  `config.DETECTOR_WBFS_LECTOR` constant that pointed at the last one. The
  remaining detectors are `DETECTOR_WBFS` and `DETECTOR_WBFS_FAT32`.
- `resources/icons/wiithon-ng.xpm`; the desktop entry already uses the SVG and
  both the PNG and SVG icons are still installed.

#### Changed

- Documentation and packaging references updated for the deletions above:
  `README.md`, `README_CN.md`, `docs/TESTING.md`, `docs/LIBRARY.md`, the
  `Makefile`, `packaging/arch/PKGBUILD`/`.SRCINFO`, `packaging/debian/build-deb.sh`
  and the packaging/resource tests. `.gitignore` gained only the four local-doc
  entries; the stale C-group entries were left for the next batch.
- Version `0.12.1` (revision `18`); `pyproject.toml`, `PKGBUILD` and
  `.SRCINFO` are aligned.

#### Verification and known limitations

- Full offscreen suite, `compileall`, the headless smoke test,
  `make-srcinfo.py --check`, maintained-script `bash -n`, `git diff --check`
  and a local `.deb` staging build were run; the exact results are recorded in
  `docs/TESTING.md`. Automated tests still fake the detectors/tools and do not
  replace the real-device checklist in `docs/ACCEPTANCE-hardware.md`, and no
  real Arch/deb installation was performed in this environment.

### 中文

#### 删除

- **公开仓库 A/B 清理。**维护者本地文档不再跟踪：`NOTES.md`、`AGENTS.md`、
  `TODO-pyside6.md`、`REFACTOR-PLAN.md` 保留在本地磁盘，写入 `.gitignore`
  锚定并从仓库移除。
- `resources/nautilus-wiithon-ng-extension/`（GNOME Files 扩展）整目录删除；
  `tests/test_no_gtk_in_qt.py` 的全树 GTK 扫描不再为 `resources/` 开例外。
- `docs/history/`：10 个历史西语文档删除；译者 credit `TRANSLATORS` 保留为
  `docs/TRANSLATORS`，`Makefile`、`PKGBUILD`、`build-deb.sh` 改为安装该路径。
- `doc/LICENCIA`（原项目西语许可副本）删除。GPLv3 正文 `LICENSE` 成为唯一许可
  来源：`Makefile` 与 Arch/deb 包安装 `LICENSE`，Debian 的 `copyright` 改为其
  副本。
- 未使用的随包图形：`resources/donate.html`、`resources/imagenes/` 下的
  `busy-icon0..14.png`、`idle-icon.png`、`loading.gif`、`ranking/pegi.gif`、
  `disco.png`。`resources/imagenes/accesorio/` 的 15 张配件图与 `caratula.png`
  占位图仍会安装。
- `scripts/benchmark.py`、`scripts/wiithon_debug.sh`、
  `scripts/wiithon_autodetectar_lector.sh`，以及指向后者的无调用者常量
  `config.DETECTOR_WBFS_LECTOR`。保留的检测器为 `DETECTOR_WBFS` 与
  `DETECTOR_WBFS_FAT32`。
- `resources/icons/wiithon-ng.xpm`；desktop 入口早已使用 SVG，PNG 与 SVG 图标
  仍在安装。

#### 变更

- 同步上述删除涉及的文档与打包引用：`README.md`、`README_CN.md`、
  `docs/TESTING.md`、`docs/LIBRARY.md`、`Makefile`、
  `packaging/arch/PKGBUILD`/`.SRCINFO`、`packaging/debian/build-deb.sh` 及
  打包/资源测试。`.gitignore` 只新增四条本地文档条目，C 类陈旧条目留到下一批。
- 版本 `0.12.1`（revision `18`）；`pyproject.toml`、`PKGBUILD`、`.SRCINFO`
  已对齐。

#### 验证与已知限制

- 已运行全量无头 pytest、`compileall`、无头冒烟、`make-srcinfo.py --check`、
  脚本 `bash -n`、`git diff --check` 与本地 `.deb` 暂存构建，实际结果记录在
  `docs/TESTING.md`。自动化测试仍使用假检测器/工具，不能替代
  `docs/ACCEPTANCE-hardware.md` 的真机清单；本环境未做 Arch/deb 实体安装。

## [0.12.0] - 2026-12-19

### English

#### Added

- L1 core-library packaging under the distribution name
  **`wiithon-ng-core`**. Its only required Python dependency is
  `SQLAlchemy>=1.4`; `PySide6` moved to the `gui` extra. Setuptools ships only
  `wiithon_ng`, `wiithon_ng.core` and `wiithon_ng.services`; the core wheel and
  sdist exclude `ui/`, translations, `resources/`, desktop files, scripts and
  GUI tests. Arch/deb application packaging is unchanged.
- `wiithon_ng.api`, a documented common façade with `__all__`, existing typed
  dataclasses/result models and explicit exception classes. It covers storage
  lifecycle, partition/game/detail reads, preferences, sync, image checks and
  add/archive/folder/extract/delete/rename/format, clone/convert, covers,
  WIITDB validation/download/import/update, progress and `TaskManager`. No API
  freeze is claimed for 1.0; the underlying module paths remain importable.
- `repository.initialize(paths=None, database_path=None,
  create_schema=False, engine=None)` and `reset_storage()`. Initialization is
  explicit and idempotent for the active default database, creates tables only
  when requested, never deletes old database versions and never copies covers.
  Failed path/DDL initialization restores the previous path/engine state.
- `docs/LIBRARY.md` and bilingual README library sections: installation, XDG
  isolation, temporary databases, external tools/detector scripts, cancellation
  and progress, thread/session and non-cross-process-lock limits.

#### Changed

- **Imports are side-effect free.** `wiithon_ng/__init__.py` no longer calls
  `inicializar_almacenamiento()`; `wiitdb_schema` no longer calls `crearBDD` at
  import; `repository` no longer constructs a default `_engine`/`_Session`;
  `config` no longer executes historical directory/database/cover setup or
  `logging.basicConfig` based on `WIITHON_NG_DEBUG`. `AUTOINIT` remains a
  deprecated, always-false compatibility constant and the old environment
  switch is ignored.
- `ui/app.py` calls `repository.initialize(create_schema=True)` before
  configuring logging and building the main window, preserving desktop startup.
  The test session fixture and benchmark initialize their isolated storage
  explicitly. The destructive `migrar_bdd_antigua()` is no longer reachable from
  import or normal startup and remains only an explicit legacy helper.
- Version resolution uses `importlib.metadata` for `wiithon-ng-core` (then the
  legacy `wiithon-ng` distribution), falling back to source-tree
  `doc/VERSION`/`doc/REVISION`. Installed wheels no longer need `doc/` or the
  source layout.
- Version `0.12.0` (revision `17`); `pyproject.toml`, Arch `PKGBUILD` and
  `.SRCINFO` are aligned. PyPI name `wiithon-ng-core` returned 404 on
  2026-12-19; nothing was uploaded.

#### Verification and known limitations

- Final full offscreen suite: **897 passed, 1 skipped** (898 collected; the
  skip is `makepkg` being unavailable). `compileall`, the direct headless smoke
  (`3 passed`), `make-srcinfo.py --check`, maintained-script `bash -n` and
  `git diff --check` passed. `make` itself was unavailable in the sandbox, so
  the equivalent `qt-check` commands were run directly. Details are in
  `NOTES.md` and `docs/TESTING.md`.
- `python -m build` produced wheel/sdist and `twine check` passed. A clean venv
  without PySide6 installed the wheel, read the distribution version and
  created/read a temporary SQLite library. Wheel contents were inspected for
  absent Qt/resources/translations.
- Automated coverage still uses fake detectors/tools and cannot verify real
  USB/WBFS/FAT32 writes. Automatic hardware detection in an installed core
  wheel requires the separate application `scripts/` tree via
  `WIITHON_NG_SCRIPTS_DIR`/`WIITHON_NG_FILES`. The `gui` extra adds only PySide6;
  it does not install the excluded desktop UI into the core wheel. No GUI
  package split, 1.0 freeze or PyPI publication was done.

### 中文

#### 新增

- 以 **`wiithon-ng-core`** 分发名完成 L1 核心库打包：唯一必需 Python 依赖为
  `SQLAlchemy>=1.4`，`PySide6` 移入 `gui` extra。setuptools 只打包
  `wiithon_ng`、`wiithon_ng.core`、`wiithon_ng.services`；核心 wheel/sdist
  不含 `ui/`、翻译、`resources/`、桌面文件、脚本与 GUI 测试。Arch/deb 桌面
  应用打包方式不变。
- `wiithon_ng.api` 提供带 `__all__`、文档与兼容说明的常用 façade，聚合现有类型化
  dataclass/结果模型和明确异常，覆盖存储生命周期、分区/游戏/详情读取、偏好、
  同步、镜像检查与添加/压缩包/目录/提取/删除/重命名/格式化、克隆/转换、封面、
  WIITDB 校验/下载/导入/更新、进度和 `TaskManager`。不承诺冻结 1.0 API，原内部
  模块路径仍可导入。
- 新增 `repository.initialize(paths=None, database_path=None,
  create_schema=False, engine=None)` 与 `reset_storage()`。初始化必须显式调用；
  默认库重复调用可复用，只有请求时才建表；绝不删除旧版数据库或复制封面。路径/
  DDL 初始化失败会恢复旧路径和旧引擎状态。
- 新增 `docs/LIBRARY.md`，README/README_CN 增加 Library usage：安装、XDG 隔离、
  临时 DB、外部工具/检测脚本、取消与进度、线程/session 与非跨进程锁边界。

#### 变更

- **导入零副作用**：`wiithon_ng/__init__.py` 不再调用
  `inicializar_almacenamiento()`；`wiitdb_schema` 不再在导入时 `crearBDD`；
  `repository` 不再创建默认 `_engine/_Session`；`config` 不再因历史初始化或
  `WIITHON_NG_DEBUG` 创建目录、删库、复制封面或调用 `logging.basicConfig`。
  `AUTOINIT` 保留为始终 false 的废弃兼容常量，旧环境开关不再生效。
- `ui/app.py` 在配置日志和创建主窗口前显式调用
  `repository.initialize(create_schema=True)`，保持桌面启动行为；测试 session
  fixture 与基准脚本也显式初始化隔离存储。破坏性的 `migrar_bdd_antigua()` 不再
  由导入或正常启动触发，只能作为显式遗留辅助函数调用。
- 版本解析优先读取 `wiithon-ng-core` 的 `importlib.metadata`（随后兼容旧
  `wiithon-ng` 分发名），源码树再回退到 `doc/VERSION`/`doc/REVISION`；wheel
  安装后不再依赖 `doc/` 或源码目录布局。
- 版本升至 `0.12.0`（revision `17`），同步 `pyproject.toml`、Arch `PKGBUILD`
  与 `.SRCINFO`。2026-12-19 查询 PyPI，`wiithon-ng-core` 返回 404；未上传任何
  分发包。

#### 验证与已知限制

- 最终完整无头测试：**897 passed, 1 skipped**（共收集 898 项；跳过项为无
  `makepkg`）。`compileall`、直接运行的无头冒烟（**3 passed**）、
  `make-srcinfo.py --check`、维护脚本 `bash -n`、`git diff --check` 均通过。
  沙箱没有 `make`，因此 `qt-check` 按等价命令直接执行；详见 `NOTES.md` 与
  `docs/TESTING.md`。
- `python -m build` 生成 wheel/sdist，`twine check` 通过；无 PySide6 的干净
  venv 成功安装 wheel、读取分发版本并用临时 SQLite 库建表/读取。已检查 wheel
  清单不含 Qt/资源/翻译。
- 自动化仍使用假检测器/工具，不能证明真实 USB/WBFS/FAT32 写入。核心 wheel
  安装后的自动硬件检测需要单独的应用 `scripts/` 目录，并通过
  `WIITHON_NG_SCRIPTS_DIR`/`WIITHON_NG_FILES` 指定。`gui` extra 只安装 PySide6，
  不会把排除的桌面 UI 装入核心 wheel。未做 GUI 包拆分、1.0 API 冻结或 PyPI
  发布。

## [0.11.0] - 2026-12-19

### English

#### Added

- Explicit cross-device parallelism in `TaskManager`
  (`parallel_devices=True`). It stays **off by default** and uses one worker,
  so 0.10 behaviour is unchanged; when enabled it runs up to four workers and
  lets different partitions overlap while `PartitionLocks` still serialises
  every job on the same partition. The window accepts
  `WIITHON_NG_PARALLEL_DEVICES=1` as the opt-in switch, but it must not be
  enabled in the field until the real two-drive acceptance (HW-70) passes.
- One final task log line with `status`, `duration`, `exit`, and
  `bytes`/`total`/`throughput` (MiB/s) when the job reported byte counters.
  `Progress` gained optional `bytes_done`/`bytes_total`, filled by the
  chunked FAT32 copies and preserved by the closing 100 % event; jobs whose
  helper only prints percentages log no throughput.
- Tests for the cross-device switch (default single worker, same-partition
  serialisation, two fake devices overlapping, cancellation/failure isolation
  and lock release) and for duration/throughput logging.

#### Changed

- `TaskManager` now defaults to one worker instead of two; an explicit
  `max_workers` keeps working for callers that manage their own concurrency.
- The cancelled-pending and finished/cancelled task logs share one structured
  summary line instead of two slightly different messages.

#### Tests and documentation

- Full offscreen suite, `compileall`, headless smoke, `make-srcinfo.py
  --check`, `bash -n` and `git diff --check` pass; the new automated cases use
  fake tools only.
- README/README_CN, AGENTS, TODO (T6/T7 status), TESTING (T6/T7 matrix) and
  REFACTOR-PLAN describe the switch, the default-off policy and the pending
  real-hardware acceptance.

#### Known limitations

- T6 is code-ready but **disabled by default**; real two-drive overlap, hot
  unplug and I/O failure recovery remain unverified until HW-70 is executed.
- The duration/throughput line uses the byte counters of the chunked FAT32
  copies; `wwt`/`wit` output does not expose bytes, so those jobs log no
  throughput. Real 4 GiB copies and interrupted helper writes are still
  pending (HW-66..HW-70).

### 中文

#### 新增

- `TaskManager` 增加显式的跨设备并行开关（`parallel_devices=True`）。默认
  **关闭**并保持单 worker，0.10 行为不变；打开后最多四个 worker，不同分区可
  重叠执行，同一分区仍由 `PartitionLocks` 串行。窗口支持
  `WIITHON_NG_PARALLEL_DEVICES=1` 作为显式开关，但在真机双盘验收（HW-70）
  通过前不得在实机启用。
- 每个任务结束时输出一行汇总日志：`status`、`duration`、`exit`，作业报告
  字节计数时附 `bytes`/`total`/`throughput`（MiB/s）。`Progress` 新增可选的
  `bytes_done`/`bytes_total`，由分块 FAT32 复制填充，并在最终 100% 事件中
  保留；只打印百分比的 helper 不记录吞吐。
- 新增跨设备开关测试（默认单 worker、同分区串行、两块假设备重叠、取消/失败
  隔离与锁释放）以及耗时/吞吐日志测试。

#### 变更

- `TaskManager` 默认 worker 数由 2 改为 1；显式传入 `max_workers` 的调用方
  仍可自行控制并发。
- pending 取消与 finished/cancelled 日志统一为同一行结构化摘要，不再使用两套
  略有差异的消息。

#### 测试与文档

- 完整无头测试、`compileall`、无头冒烟、`make-srcinfo.py --check`、
  `bash -n`、`git diff --check` 均通过；新增自动化用例只使用假工具。
- README/README_CN、AGENTS、TODO（T6/T7 状态）、TESTING（T6/T7 矩阵）与
  REFACTOR-PLAN 记录开关、默认关闭策略与待完成的真机验收。

#### 已知限制

- T6 代码就绪但**默认关闭**；真实双盘并行、热插拔与 I/O 失败恢复在 HW-70
  执行前仍未验证。
- 耗时/吞吐行依赖分块 FAT32 复制的字节计数；`wwt`/`wit` 输出不含字节数，
  这些任务不记录吞吐。真实 4 GiB 复制与 helper 中断后的部分写入仍待验证
  （HW-66..HW-70）。

## [0.10.0] - 2026-12-19

### English

#### Added

- `scripts/benchmark.py`, an opt-in performance harness for the WBFS/FAT32
  library scan, the add-folder scan (1 000 files in 100 folders), the
  `GameTableModel` filter/sort for 500/2 000 games and a 256 MiB copy. It
  redirects `HOME`/XDG to a throw-away profile, prints machine, filesystem and
  timings, and never joins pytest or CI.
- `wiithon_ng/core/logging_setup.py`: a rotating `proceso.log` under the XDG
  state root (`config.HOME_WIITHON_LOGS_PROCESO`), 1 MiB per file with three
  backups, a level override via `WIITHON_NG_LOG_LEVEL`, and one line per
  queued/started/finished/cancelled task with kind, devices, status and exit
  code (`configure_logging()` is called from `ui/app.py`).
- `ScanWorker` + `_precheck_add_images()` (module level): the add-folder scan
  and its per-image pre-check now run in a cancellable background thread with
  a progress dialog, so the window stays responsive; scanned image/archive
  counts are shown before the batch starts.
- `tests/`: chunked-copy progress/cancel, folder-scan cancel, progress
  coalescing, rotating-log and lock-boundary cases (`test_repository_locks.py`,
  `test_folder_scan.py`, `test_logging.py`, plus extended device, task and
  FAT32/archive UI tests).

#### Changed

- One partition-lock registry (`device.shared_locks()`) is now used by both
  `TaskManager` and every repository write helper. Locks are per device,
  reentrant for their owner, and handed from the scheduler to the worker
  (`PartitionLocks.reown()`); `_write_lock` only covers the SQLite transaction,
  so unrelated devices are no longer serialised by a global writer lock.
  Repository write helpers now list/measure outside the transaction and open
  it only to store rows; the public API is unchanged.
- The two Python `.wbfs` copies (FAT32 add conversion and extraction with its
  `.wbf1` companions) use a chunked `copy_file_range`/read-write loop that
  polls the cancel event per MiB, reports bytes copied, and removes the partial
  destination and staging folder on cancel.
- `repository.scan_add_directory()` and `archive.find_images()` use
  `os.scandir`/`DirEntry`, accept `cancel_event`/`on_progress`, and report
  counted files/folders without materialising an `os.walk` snapshot.
- Task progress is coalesced at the listener boundary to at most 10 Hz; a new
  clone-all step, a percentage reset and the final 100 % are always delivered,
  so a helper printing 1 000 lines cannot flood the GUI event loop.
- The scheduler only dispatches a job when a worker slot is free. A pending job
  no longer holds its partition lock while waiting for a busy worker, and a
  later high-priority job can still jump ahead; cancelled pending jobs are
  finalised deterministically before any worker touches them.
- Version `0.10.0` (revision `15`); `pyproject.toml`, the Arch `PKGBUILD` and
  `.SRCINFO` follow the same release commit.

#### Tests and documentation

- Verification: full offscreen pytest **876 passed, 1 skipped** (the skip is
  the real `.SRCINFO` comparison when `makepkg` is unavailable), `compileall`,
  `make-srcinfo.py --check`, `bash -n` on the maintained scripts, the isolated
  headless entry smoke, `git diff --check` and a Markdown link check.
- `docs/TODO-pyside6.md` §5A marks T0-T5 done and keeps T6/T7 pending;
  `docs/REFACTOR-PLAN.md` phase 7 records the shipped 7.0-7.4 items;
  `docs/TESTING.md` documents the benchmark command and the new expected
  result; `docs/ACCEPTANCE-hardware.md` adds the 4 GiB copy/cancel, interrupted
  `wwt`/`wit` write and two-device checks.

#### Known limitations

- T6 (raising the window's worker count) and T7 (duration/throughput metrics)
  are not implemented in 0.10.0.
- Real 4 GiB USB/FAT32 copies and their cancellation, two physical drives,
  partial writes after killing a real `wwt`/`wit`, and an Arch `makepkg`/`dpkg`
  installation were not executed in this environment; they remain in
  `docs/ACCEPTANCE-hardware.md`.
- Benchmark numbers are machine- and filesystem-dependent and informational
  only.

### 中文

#### 新增

- `scripts/benchmark.py`：可选性能基准，覆盖 WBFS/FAT32 库扫描、添加目录扫描
  （100 个目录 1 000 个文件）、`GameTableModel` 对 500/2 000 条游戏的过滤/排序
  以及 256 MiB 复制。它把 `HOME`/XDG 指向临时配置，输出机器、文件系统与耗时，
  不进入 pytest 或 CI。
- `wiithon_ng/core/logging_setup.py`：在 XDG state 根
  （`config.HOME_WIITHON_LOGS_PROCESO`）写入轮转 `proceso.log`，单文件 1 MiB、
  保留 3 个备份；级别可用 `WIITHON_NG_LOG_LEVEL` 覆盖；每个任务的
  queued/started/finished/cancelled 各记录一行（kind、设备、状态、退出码）；
  `ui/app.py` 启动时调用 `configure_logging()`。
- `ScanWorker` 与模块级 `_precheck_add_images()`：添加目录扫描与逐镜像预检移入
  可取消的后台线程并显示进度对话框，窗口保持响应；批次开始前显示扫描到的镜像/
  压缩包数量。
- `tests/`：新增分块复制进度/取消、目录扫描取消、进度合并、日志轮转与锁边界用例
  （`test_repository_locks.py`、`test_folder_scan.py`、`test_logging.py`，并扩展
  device、任务与 FAT32/压缩包 UI 用例）。

#### 变更

- `TaskManager` 与 repository 的写操作改用同一个分区锁注册表
  （`device.shared_locks()`）。锁按设备划分、对持有线程可重入，并由调度线程移交
  给 worker（`PartitionLocks.reown()`）；`_write_lock` 只覆盖 SQLite 事务，
  不同设备不再被全局写锁串行化。repository 写操作把列举/测量移出事务，只在写库时
  开启事务；公开接口不变。
- 两处 Python `.wbfs` 复制（FAT32 添加转换与含 `.wbf1` 同伴的提取）改为分块
  `copy_file_range`/读写循环，每 MiB 检查取消、上报已复制字节；取消时删除半成品
  目标文件与 staging 目录。
- `repository.scan_add_directory()` 与 `archive.find_images()` 改用
  `os.scandir`/`DirEntry`，支持 `cancel_event`/`on_progress`，按目录上报扫描计数，
  不再生成整份 `os.walk` 快照。
- 任务进度在监听器边界合并到最多 10 Hz；克隆全部的新步骤、百分比回退与最终 100%
  必定送达，因此工具输出 1 000 行也不会淹没 GUI 事件循环。
- 调度器只在有空闲 worker 时才派发任务：等待 worker 的任务不再提前持有分区锁，
  后提交的高优先级任务仍可插队；已取消的 pending 任务会在任何 worker 接触它之前
  确定性地进入终态。
- 版本 `0.10.0`（revision `15`）；`pyproject.toml`、Arch `PKGBUILD` 与
  `.SRCINFO` 在同一发布提交中更新。

#### 测试与文档

- 验证：完整 offscreen pytest **876 passed, 1 skipped**（跳过项为环境无
  `makepkg` 的 `.SRCINFO` 对比）、`compileall`、`make-srcinfo.py --check`、
  维护脚本的 `bash -n`、隔离 HOME/XDG 的无头入口冒烟、`git diff --check` 与
  Markdown 链接检查。
- `docs/TODO-pyside6.md` §5A 勾选 T0-T5，T6/T7 仍待办；`docs/REFACTOR-PLAN.md`
  阶段 7 记录已交付的 7.0-7.4；`docs/TESTING.md` 记录基准命令与新预期结果；
  `docs/ACCEPTANCE-hardware.md` 新增 4 GiB 复制/取消、中断 `wwt`/`wit` 写入与
  双盘检查项。

#### 已知限制

- T6（提高窗口 worker 数）与 T7（耗时/吞吐埋点）未在 0.10.0 实施。
- 真实 4 GiB U 盘/FAT32 复制及其取消、两块实体盘、结束真实 `wwt`/`wit` 后的部分
  写入，以及 Arch `makepkg`/`dpkg` 实体安装均未在本环境执行，仍保留在
  `docs/ACCEPTANCE-hardware.md`。
- 基准数值依赖机器与文件系统，仅供参考。

## [0.9.5] - 2026-12-19

### English

#### Added

- `docs/TODO-pyside6.md` §5A "Optimization TODO (audit against generic
  advice)": the project was audited against a generic desktop-file-manager
  optimisation checklist and every item was verified in this tree first. Eight
  areas are recorded with status, evidence (file and line) and conclusion; only
  real gaps become tasks T0-T7 with P0/P1/P2 priority and acceptance criteria.
  Rows marked already present or not applicable are audit findings, not work
  items.
- `docs/REFACTOR-PLAN.md` phase 7 "performance and observability": the gaps are
  ordered by dependency (measure first, then the lock-registry fix, then
  cancellation/progress, then logging, and only then optional parallelism),
  with the items that need real hardware or a 4 GiB-class file called out. GUI
  model changes and search debouncing are explicitly conditional on the new
  baseline and are not scheduled.

#### Changed

- No business code, test or dependency changed. The only edits are the two
  planning documents above, the bilingual release/status text (`README.md`,
  `README_CN.md`, `AGENTS.md`, `docs/TODO-pyside6.md`, `docs/TESTING.md`,
  `docs/ACCEPTANCE-hardware.md`), the version metadata and the current status
  text.
- Versions follow Semantic Versioning (`X.Y.Z`); this documentation and
  planning patch is `0.9.5` (revision `14`).

#### Audit summary

- Already present: the `ui → services → core` boundary with no Qt import in
  services/core, per-task `threading.Event`, task failure aggregation, the
  `os.scandir`-based library scan with mount/permission handling, the Qt
  delete/rename containment checks, `QTableView` over `QAbstractTableModel`,
  and the Arch/deb packaging route.
- Partly present, now tracked: the add-folder scan and its pre-check still run
  on the GUI thread without cancel (T3); the two Python `.wbfs` copies cannot
  be cancelled and show no progress (T2); the repository write lock is a global
  `RLock` that is not the queue's `PartitionLocks` registry, and the window pins
  one worker (T1, T6); task progress is emitted per output line without
  coalescing (T4).
- Real gaps, now tracked: there is no performance baseline, logging is never
  wired to the documented `proceso.log`, and task duration/throughput are never
  reported (T0, T5, T7).
- Not applicable, with reasons recorded: buffer tuning and sparse-file
  handling on the Python side (CPython already uses `sendfile`/
  `copy_file_range`, and image splitting belongs to `wit`), a cross-device
  `copy+delete` move (the feature does not exist; staging stays on the target
  filesystem), `as_completed`-style dispatch (the scheduler already owns
  ordering and priority), lazy list loading and log-line caps (no in-app log
  view; tens to hundreds of games per partition, pending the T0 baseline), and
  AppImage/Flatpak (they would duplicate the distro Qt and the system
  `wwt`/`wit`/`bsdtar` packages).

#### Tests and documentation

- Verification: full offscreen pytest **844 passed, 1 skipped** (the skip is
  the real `.SRCINFO` comparison when `makepkg` is unavailable), `compileall`,
  `make-srcinfo.py --check`, `bash -n` on the maintained scripts, the isolated
  headless entry smoke, `git diff --check` and the documentation-link check.
  No new test was added because no behaviour changed.

#### Known limitations

- The audit is a code and documentation review. Every "needs hardware" item in
  phase 7 (two WBFS drives, a 4 GiB-class USB copy, cancelling a real
  `wwt`/`wit` write) is unverified; Arch `makepkg` installation and a real
  `dpkg` install also remain unverified in this environment.

### 中文

#### 新增

- `docs/TODO-pyside6.md` §5A「优化 TODO（对照通用建议）」：先逐项在本仓库核实，
  再对照通用桌面文件管理器优化清单给出结论。八个方面均记录状态、证据（文件与行号）
  与结论；只有真实缺口才列为 T0-T7 任务，带 P0/P1/P2 优先级与验收标准。标注为
  「已具备」或「不适用」的条目属于审计结论，不是任务。
- `docs/REFACTOR-PLAN.md` 阶段 7「性能与可观测性」：按依赖排序（先测量，再修锁
  注册表，再补取消/进度，然后做日志，最后才是可选的并行度），并明确标出需要真机或
  4 GiB 级大文件验证的条目。GUI 模型改动与搜索防抖明确以新基线为条件，暂不排期。

#### 变更

- 未改业务代码、测试或依赖。改动仅为上述两份规划文档、双语发布/状态文字
  （`README.md`、`README_CN.md`、`AGENTS.md`、`docs/TODO-pyside6.md`、
  `docs/TESTING.md`、`docs/ACCEPTANCE-hardware.md`）、版本元数据与当前状态描述。
- 版本号遵循语义化版本（`X.Y.Z`），本次为文档与规划补丁 `0.9.5`（revision `14`）。

#### 审计摘要

- 已具备：`ui → services → core` 边界且 services/core 不导入 Qt；每任务独立
  `threading.Event`；任务失败聚合；基于 `os.scandir` 的库扫描与挂载/权限处理；
  删除/重命名的路径越界检查；`QTableView` + `QAbstractTableModel`；Arch/deb
  打包路线。
- 部分具备并已建项：添加目录的扫描与预检仍在 GUI 线程且不可取消（T3）；两处
  Python `.wbfs` 复制无法取消也没有进度（T2）；repository 写锁是全局 `RLock`，
  与队列的 `PartitionLocks` 不是同一注册表，且窗口写死单 worker（T1、T6）；
  任务进度逐行发送未合并（T4）。
- 真实缺口并已建项：缺少性能基线；日志从未接到文档承诺的 `proceso.log`；
  任务耗时/吞吐从未输出（T0、T5、T7）。
- 不适用且已记录原因：Python 侧缓冲区调优与稀疏文件（CPython 已用
  `sendfile`/`copy_file_range`，镜像分割属于 `wit`）；跨设备 `copy+delete`
  移动（该功能不存在，staging 与目标同文件系统）；`as_completed` 式调度
  （调度器已负责顺序与优先级）；列表懒加载与日志行数上限（没有应用内日志视图，
  单分区几十到几百个游戏，待 T0 基线确认）；AppImage/Flatpak（会重复发行版 Qt
  与系统 `wwt`/`wit`/`bsdtar` 包）。

#### 测试与文档

- 验证结果：完整 offscreen pytest **844 passed, 1 skipped**（跳过项为无
  `makepkg` 时的真实 `.SRCINFO` 比较）、`compileall`、`make-srcinfo.py --check`、
  维护脚本 `bash -n`、隔离无头入口冒烟、`git diff --check` 与文档链接检查。
  本次未改行为，因此没有新增用例。

#### 已知限制

- 本次审计是代码与文档审查。阶段 7 中所有「需要真机」的项目（两块 WBFS 盘、
  4 GiB 级 U 盘复制、中断真实 `wwt`/`wit` 写操作）均未验证；Arch `makepkg`
  安装与真实 `dpkg` 安装在本环境中同样未验证。

## [0.9.4] - 2026-12-19

### English

#### Changed

- The service group moved with `git mv` from the `wiithon_ng/` package root
  into `wiithon_ng/services/`: `repository.py`, `tasks.py`, `toolchain.py`,
  `archive.py`, `covers.py`, `device.py`, `progress.py` and
  `wiitdb_import.py`, plus `wiithon_ng/services/__init__.py`. Internal imports,
  the Qt shell, lazy imports, tests and mock targets now use
  `wiithon_ng.services.*`; no compatibility shims were added.
- The dependency contract is explicitly `ui → services → core`. Services never
  import `wiithon_ng.ui`, and `core/` does not import services or UI. The
  `core/`, `ui/` and `translations/` directories and the `wiithon_ng.py` entry
  point stay in place. No business logic, command construction, transactions,
  locking semantics or public function signatures changed.
- `packaging/arch/PKGBUILD` installs `wiithon_ng/services/*.py` and
  `pyproject.toml` lists `wiithon_ng.services`. `packaging/debian/build-deb.sh`
  already copies the whole `wiithon_ng/` tree and only needed its layout note
  updated; the Makefile likewise requires no file-list change.
- Versions follow Semantic Versioning (`X.Y.Z`); this patch release is `0.9.4`
  (revision `13`).

#### Tests and documentation

- Before the move, `tests/test_import_layout.py` was expanded to import all
  eight service modules, exercise key pure behaviours, and enforce the
  dependency direction; it passed as 48 tests on the old package layout. After
  the move it also asserts that the modules exist only under `services/` with
  no root-level shims and that `core/` remains independent.
- `tests/test_packaging_layout.py` pins the `services/` install rule and the
  `wiithon_ng.services` package entry. `README.md`, `README_CN.md`, `AGENTS.md`,
  `docs/TODO-pyside6.md`, `docs/TESTING.md`, `docs/REFACTOR-PLAN.md` and
  `docs/ACCEPTANCE-hardware.md` describe the completed split. Past CHANGELOG/
  NOTES entries and dated verification results were retained; current guidance
  and status text use the new paths.
- Verification: full offscreen pytest **844 passed, 1 skipped** (the skip is
  the real `.SRCINFO` comparison when `makepkg` is unavailable),
  `compileall`, isolated headless entry smoke (`0 partitions · 0 games · DB v7`),
  `make-srcinfo.py --check`, `bash -n` on maintained scripts,
  `git diff --check`, and documentation-link checks. A temporary
  `0.9.4+trixie` `.deb` was built and unpacked: all service/UI modules imported
  from the installed tree, `wiithon_ng/translations/wiithon_ng_zh_CN.qm`
  loaded, `resources/icons/wiithon-ng.png` resolved, and the version helper
  returned `('0.9.4', '')`.

#### Known limitations

- Arch `makepkg` build/install, actual `dpkg` installation, and real USB/WBFS/
  FAT32 operations remain unverified in this environment; the temporary deb
  was unpacked rather than installed with `dpkg`. Real `wwt`/`wit`/`wdf`/
  `bsdtar` hardware acceptance remains subject to
  `docs/ACCEPTANCE-hardware.md`.

### 中文

#### 变更

- 服务组用 `git mv` 从 `wiithon_ng/` 包根移入 `wiithon_ng/services/`：
  `repository.py`、`tasks.py`、`toolchain.py`、`archive.py`、`covers.py`、
  `device.py`、`progress.py`、`wiitdb_import.py`，并新增
  `wiithon_ng/services/__init__.py`。服务内部导入、Qt 外壳、延迟导入、测试与
  mock 目标统一使用 `wiithon_ng.services.*`；没有创建兼容 shim。
- 依赖契约明确为 `ui → services → core`：服务不得导入 `wiithon_ng.ui`，
  `core/` 也不得反向依赖 services 或 UI。`core/`、`ui/`、`translations/`
  目录与 `wiithon_ng.py` 入口位置不变；未改业务逻辑、命令构造、事务、锁语义或
  公开函数签名。
- `packaging/arch/PKGBUILD` 安装 `wiithon_ng/services/*.py`，
  `pyproject.toml` 列出 `wiithon_ng.services`。
  `packaging/debian/build-deb.sh` 原本就复制完整 `wiithon_ng/` 树，只需更新
  布局说明；Makefile 同样无需调整文件清单。
- 版本号遵循语义化版本（`X.Y.Z`），本次为补丁版本 `0.9.4`（revision `13`）。

#### 测试与文档

- 移动前先扩展 `tests/test_import_layout.py`：实际导入八个服务模块、验证关键
  纯行为并固定依赖方向，在旧布局上取得 48 passed。移动后继续断言模块只位于
  `services/`、不存在包根 shim，并检查 `core/` 保持独立。
- `tests/test_packaging_layout.py` 固定 `services/` 安装规则与
  `wiithon_ng.services` 包条目。`README.md`、`README_CN.md`、`AGENTS.md`、
  `docs/TODO-pyside6.md`、`docs/TESTING.md`、`docs/REFACTOR-PLAN.md` 与
  `docs/ACCEPTANCE-hardware.md` 同步记录拆分完成；旧 CHANGELOG/NOTES 条目和带日期
  的验证结果保留，当前指南与状态文字使用新路径。
- 验证结果：完整 offscreen pytest **844 passed, 1 skipped**（跳过项为无
  `makepkg` 时的真实 `.SRCINFO` 比较）、`compileall`、隔离无头入口冒烟
  （`0 partitions · 0 games · DB v7`）、`make-srcinfo.py --check`、维护脚本
  `bash -n`、`git diff --check` 与文档链接检查。临时构建并解包
  `0.9.4+trixie` `.deb`：全部服务/UI 模块从安装目录导入成功，
  `wiithon_ng/translations/wiithon_ng_zh_CN.qm` 加载成功，
  `resources/icons/wiithon-ng.png` 路径存在，版本辅助函数返回
  `('0.9.4', '')`。

#### 已知限制

- 本环境未执行 Arch `makepkg` 构建/安装、真实 `dpkg` 安装以及 USB/WBFS/FAT32
  真机操作；临时 deb 只做了解包验证，没有用 `dpkg` 安装。真实
  `wwt`/`wit`/`wdf`/`bsdtar` 硬件验收仍按 `docs/ACCEPTANCE-hardware.md` 进行。

## [0.9.3] - 2026-12-19

### English

#### Changed

- The Qt shell moved from the `wiithon_ng/` package root into `wiithon_ng/ui/`
  with `git mv`: `app.py`, `main_window.py`, `models.py`,
  `settings_dialog.py`, `theme.py`, `i18n.py`, `cover_ui.py`, `wiitdb_ui.py`
  and `task_qt.py`, plus `wiithon_ng/ui/__init__.py`. `wiithon_ng.py` now
  imports `wiithon_ng.ui.app.main`; no compatibility shims were added.
- The service modules (`repository.py`, `tasks.py`, `toolchain.py`,
  `archive.py`, `covers.py`, `device.py`, `progress.py`, `wiitdb_import.py`)
  and `wiithon_ng/core/` stay at their existing locations for the next batch.
  `wiithon_ng/translations/` stays at the package root and
  `wiithon_ng/ui/i18n.py` resolves it from the parent package, so the
  installed catalogue path is unchanged.
- `packaging/arch/PKGBUILD` installs `wiithon_ng/ui/*.py`,
  `pyproject.toml` lists `wiithon_ng.ui`, and imports in tests plus the
  commands/snippets in the docs use the new paths. No business logic or UI
  behaviour changed.

#### Tests and documentation

- Added `tests/test_import_layout.py` as the regression safety net: it imports
  the entry point and every UI module, checks key behaviour of each, asserts
  that the UI modules live under `wiithon_ng/ui/` without root shims and that
  service modules stay at the package root and never import the UI package,
  and verifies that a staged install still resolves
  `wiithon_ng/translations/*.qm` and `resources/`.
- `tests/test_packaging_layout.py` pins the `wiithon_ng/ui/` install rule and
  the `wiithon_ng.ui` package entry; `README.md`, `README_CN.md`, `AGENTS.md`,
  `docs/TODO-pyside6.md`, `docs/TESTING.md`, `docs/REFACTOR-PLAN.md` and
  `docs/ACCEPTANCE-hardware.md` are aligned with the split.
- Versions follow Semantic Versioning (`X.Y.Z`); this patch release is `0.9.3`
  (revision `12`).

#### Fixed

- A missing `wiithon_ng/ui/` install rule would silently hide the UI in
  packaged builds; `PKGBUILD` now ships the directory and a staging test covers
  the installed layout.

### 中文

#### 变更

- Qt 外壳用 `git mv` 从 `wiithon_ng/` 包根移入 `wiithon_ng/ui/`：
  `app.py`、`main_window.py`、`models.py`、`settings_dialog.py`、`theme.py`、
  `i18n.py`、`cover_ui.py`、`wiitdb_ui.py` 与 `task_qt.py`，并新增
  `wiithon_ng/ui/__init__.py`。`wiithon_ng.py` 改为导入
  `wiithon_ng.ui.app.main`；没有创建兼容 shim。
- 服务模块（`repository.py`、`tasks.py`、`toolchain.py`、`archive.py`、
  `covers.py`、`device.py`、`progress.py`、`wiitdb_import.py`）与
  `wiithon_ng/core/` 保持原位，留给下一批。`wiithon_ng/translations/` 仍在包根，
  `wiithon_ng/ui/i18n.py` 从父包解析，安装后的翻译目录路径不变。
- `packaging/arch/PKGBUILD` 安装 `wiithon_ng/ui/*.py`，`pyproject.toml` 列出
  `wiithon_ng.ui`，测试导入与文档中的命令/片段改用新路径；未改业务逻辑或 UI 行为。

#### 测试与文档

- 新增 `tests/test_import_layout.py` 作为回归安全网：覆盖入口与全部 UI 模块的导入
  及关键行为，断言 UI 模块位于 `wiithon_ng/ui/` 且无根目录 shim、服务模块留在包根
  且不反向导入 UI，并验证模拟安装后仍能解析 `wiithon_ng/translations/*.qm` 与
  `resources/`。
- `tests/test_packaging_layout.py` 固定 `wiithon_ng/ui/` 安装规则与
  `wiithon_ng.ui` 包列表；`README.md`、`README_CN.md`、`AGENTS.md`、
  `docs/TODO-pyside6.md`、`docs/TESTING.md`、`docs/REFACTOR-PLAN.md` 与
  `docs/ACCEPTANCE-hardware.md` 同步更新。
- 版本号遵循语义化版本（`X.Y.Z`），本次为补丁版本 `0.9.3`（revision `12`）。

#### 修复

- 缺少 `wiithon_ng/ui/` 安装规则会让打包版本静默丢失界面；`PKGBUILD` 现已安装该
  目录，并由模拟安装测试固定。

## [0.9.2] - 2026-12-19

### English

#### Changed

- The bundled read-only assets moved from `recursos/` to `resources/` with
  `git mv`; `icons`, `imagenes`, `caratulas_fix`, `discos_fix`, `donate.html`
  and `nautilus-wiithon-ng-extension` keep their contents and history. The old
  Spanish path in `docs/history/` and the past `CHANGELOG` sections were not
  rewritten.
- `wiithon_ng/core/paths.py` anchors the resource root on `resources/`
  (`RESOURCES_DIR`) for the `WIITHON_NG_FILES` override, the source/package
  root, `<prefix>/share/wiithon-ng` and `/usr/share/wiithon-ng`;
  `config.WIITHON_FILES_RECURSOS*` became `WIITHON_FILES_RESOURCES*`, and
  `config.ICONO` plus `models.PLACEHOLDER_IMAGE` resolve inside the renamed
  tree.
- `Makefile`, `packaging/arch/PKGBUILD` and `packaging/debian/build-deb.sh`
  install `/usr/share/wiithon-ng/resources/` (including the icons) instead of
  `/usr/share/wiithon-ng/recursos/`. `.github/workflows/` and `scripts/` did
  not reference the directory and needed no edit.
- Versions follow Semantic Versioning (`X.Y.Z`); this patch release is `0.9.2`
  (revision `11`).

#### Tests and documentation

- `tests/test_core_paths.py` now asserts that the source tree is the resource
  root under `resources/`, that `config.ICONO`/`PLACEHOLDER_IMAGE` live inside
  it, that a staged `<prefix>/share/wiithon-ng` install resolves icons, the
  default cover, `scripts/` and version data, and that `_prefix_candidates`
  keeps the `/usr/share/wiithon-ng` fallback.
- `tests/test_packaging_layout.py` asserts that the three packagers install
  `resources/` and never mention the old name; `tests/test_no_gtk_in_qt.py`
  scans `resources/` as the excluded desktop-integration tree.
- `README.md`, `README_CN.md`, `AGENTS.md`, `docs/TODO-pyside6.md`,
  `docs/TESTING.md`, `docs/REFACTOR-PLAN.md` and
  `docs/ACCEPTANCE-hardware.md` describe `resources/` as the read-only install
  asset tree; XDG user data (covers, database, logs) stays where it was and is
  never copied into the source tree.

#### Fixed

- A half-renamed tree now fails the suite instead of silently resolving an
  empty resource directory.

### 中文

#### 变更

- 随包的只读资源目录用 `git mv` 从 `recursos/` 改名为 `resources/`；
  `icons`、`imagenes`、`caratulas_fix`、`discos_fix`、`donate.html` 与
  `nautilus-wiithon-ng-extension` 的内容与历史均保留。`docs/history/` 里历史
  文档的旧路径与 `CHANGELOG` 既有段落不改写。
- `wiithon_ng/core/paths.py` 改为以 `resources/`（`RESOURCES_DIR`）判定资源根，
  覆盖 `WIITHON_NG_FILES` 覆盖值、源码/包根、`<prefix>/share/wiithon-ng` 与
  `/usr/share/wiithon-ng`；`config.WIITHON_FILES_RECURSOS*` 更名为
  `WIITHON_FILES_RESOURCES*`，`config.ICONO` 与 `models.PLACEHOLDER_IMAGE`
  都指向改名后的目录。
- `Makefile`、`packaging/arch/PKGBUILD` 与 `packaging/debian/build-deb.sh`
  改为安装 `/usr/share/wiithon-ng/resources/`（含图标），不再是
  `/usr/share/wiithon-ng/recursos/`。`.github/workflows/` 与 `scripts/` 未引用
  该目录，无需改动。
- 版本号遵循语义化版本（`X.Y.Z`），本次为补丁版本 `0.9.2`（revision `11`）。

#### 测试与文档

- `tests/test_core_paths.py` 断言源码树即 `resources/` 资源根、`config.ICONO`/
  `PLACEHOLDER_IMAGE` 位于其中、模拟 `<prefix>/share/wiithon-ng` 安装根能解析
  图标/默认封面/`scripts/`/版本数据，且 `_prefix_candidates` 保留
  `/usr/share/wiithon-ng` 回退。
- `tests/test_packaging_layout.py` 断言三个打包入口都安装 `resources/` 且不再
  出现旧名；`tests/test_no_gtk_in_qt.py` 的排除树改为 `resources/`。
- `README.md`、`README_CN.md`、`AGENTS.md`、`docs/TODO-pyside6.md`、
  `docs/TESTING.md`、`docs/REFACTOR-PLAN.md` 与
  `docs/ACCEPTANCE-hardware.md` 均按 `resources/` 描述只读安装资源；XDG 用户
  数据（封面、数据库、日志）位置不变，也不会被复制进源码树。

#### 修复

- “只改了一半”的目录树现在会让测试失败，而不是静默解析到空的资源目录。

## [0.9.1] - 2026-12-19

### English

#### Added

- `pyproject.toml`: project metadata (name, description, Python 3.10+, GPLv3),
  the real runtime dependencies (`PySide6`, `SQLAlchemy>=1.4`), optional
  `test`/`dev` extras and the pytest configuration (`testpaths`, `-ra` and the
  `smoke` marker) that used to live in `pytest.ini`. Arch and Debian packaging
  and installation are unchanged and no PyPI installation is required.
- `docs/REFACTOR-PLAN.md` phase 6 ("incremental tidy-up") now records the four
  accepted follow-up items with their status: `doc/` vs `docs/history/` split
  and `pyproject.toml` done; `recursos/` → `resources/` and the
  `wiithon_ng/` `ui/`/`services/` split **not started**, with the resource
  addressing/packaging/user-data and import-coverage risks written down.

#### Changed

- `doc/` now only holds release metadata: `VERSION`, `REVISION` and
  `LICENCIA`. The eleven historical Spanish documents (`CARACTERISTICAS`,
  `CHANGELOG`, `DEPS.txt`, `INSTALAR`, `LEEME`, `LINKS`, `MANUAL`, `NOVEDADES`,
  `PROCESO_NUEVO_IDIOMA`, `PROCESO_WBFS_FILE_ADAPTACION`, `TRANSLATORS`) moved
  unchanged to `docs/history/`; `Makefile`, `PKGBUILD` and `build-deb.sh` now
  install `TRANSLATORS` from the new path, while `doc/LICENCIA` stays the Debian
  `copyright` source and `wiithon_ng/core/paths.py` keeps reading
  `doc/VERSION`/`REVISION`.
- The version declared in `pyproject.toml` is a copy for Python tooling only;
  `doc/VERSION` + `doc/REVISION` remain the single source of truth and a new
  test fails when the two differ.
- Versions follow Semantic Versioning (`X.Y.Z`); this patch release is `0.9.1`
  (revision `10`).

#### Tests and documentation

- New assertions in `tests/test_core_paths.py` (only
  `VERSION`/`REVISION`/`LICENCIA` remain in `doc/`, the historical files exist
  in `docs/history/`, `pyproject.toml` matches the declared version) and in
  `tests/test_packaging_layout.py` (the three packaging entries read
  `docs/history/TRANSLATORS` and no longer `doc/TRANSLATORS`).
- Updated `README.md`/`README_CN.md`, `AGENTS.md`, `docs/TODO-pyside6.md`,
  `docs/TESTING.md`, `docs/REFACTOR-PLAN.md` and
  `docs/ACCEPTANCE-hardware.md` for the new layout, version and pytest
  configuration.

#### Verification

- `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` → 785 passed, 1 skipped;
  `compileall`, the isolated headless smoke run, `make-srcinfo.py --check`,
  `bash -n` and `git diff --check` all passed.
- `python3 doc/VERSION "$(cat doc/REVISION)"` → `0.9.1`; the packaging scripts
  resolve `doc/LICENCIA` and `docs/history/TRANSLATORS`; real Arch/deb package
  installation, post-install `.qm` loading and the hardware checklist remain
  unverified.

### 中文

#### 新增

- 新增 `pyproject.toml`：项目元数据（名称、描述、Python 3.10+、GPLv3）、真实
  运行依赖（`PySide6`、`SQLAlchemy>=1.4`）、可选 `test`/`dev` 依赖，以及原
  `pytest.ini` 中的 pytest 配置（`testpaths`、`-ra`、`smoke` marker）。Arch 与
  Debian 打包和安装方式不变，也不要求从 PyPI 安装。
- `docs/REFACTOR-PLAN.md` 阶段 6（“渐进整理”）记录四项已确认的后续事项与状态：
  `doc/` 与 `docs/history/` 分离、`pyproject.toml` 已完成；
  `recursos/` → `resources/` 与 `wiithon_ng/` 的 `ui/`/`services/` 拆分
  **未开始**，并写明资源寻址/打包/用户数据与导入覆盖的风险。

#### 变更

- `doc/` 现在只保留发布元数据：`VERSION`、`REVISION`、`LICENCIA`。11 个历史
  西语文档（`CARACTERISTICAS`、`CHANGELOG`、`DEPS.txt`、`INSTALAR`、`LEEME`、
  `LINKS`、`MANUAL`、`NOVEDADES`、`PROCESO_NUEVO_IDIOMA`、
  `PROCESO_WBFS_FILE_ADAPTACION`、`TRANSLATORS`）原样移入 `docs/history/`；
  `Makefile`、`PKGBUILD`、`build-deb.sh` 改为从新路径安装 `TRANSLATORS`，
  `doc/LICENCIA` 仍是 Debian `copyright` 的来源，
  `wiithon_ng/core/paths.py` 继续读取 `doc/VERSION`/`REVISION`。
- `pyproject.toml` 中的版本只是供 Python 工具使用的副本；`doc/VERSION` +
  `doc/REVISION` 仍是唯一事实来源，两者不一致时新增测试会失败。
- 版本号遵循语义化版本 `X.Y.Z`，本次补丁发布为 `0.9.1`（revision `10`）。

#### 测试与文档

- `tests/test_core_paths.py` 新增断言（`doc/` 只剩
  `VERSION`/`REVISION`/`LICENCIA`、历史文件位于 `docs/history/`、
  `pyproject.toml` 与声明版本一致）；`tests/test_packaging_layout.py` 新增断言
  （三个打包入口读取 `docs/history/TRANSLATORS`，不再使用
  `doc/TRANSLATORS`）。
- 同步更新 `README.md`/`README_CN.md`、`AGENTS.md`、`docs/TODO-pyside6.md`、
  `docs/TESTING.md`、`docs/REFACTOR-PLAN.md` 与
  `docs/ACCEPTANCE-hardware.md` 的布局、版本与 pytest 配置说明。

#### 验证

- `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` → 785 passed, 1 skipped；
  `compileall`、隔离无头冒烟、`make-srcinfo.py --check`、`bash -n` 与
  `git diff --check` 均通过。
- `python3 doc/VERSION "$(cat doc/REVISION)"` → `0.9.1`；打包脚本能解析
  `doc/LICENCIA` 与 `docs/history/TRANSLATORS`；Arch/deb 包实体安装、安装后
  `.qm` 加载与真机验收清单仍待验证。

## [0.9.0] - 2026-12-19

### English

#### Added

- `wiithon_ng/toolchain.py`: single adapter for the system Wii tools. It
  discovers `wwt`/`wit`/`wdf`/`bsdtar` (environment override
  `WIITHON_NG_WWT`/`WIITHON_NG_WIT`/`WIITHON_NG_WDF`/`WIITHON_NG_BSDTAR`, then
  `PATH`), probes the version and required subcommands, maps the wiimms exit
  codes (0-3 mean the job finished), parses the `wwt` list/space output and
  builds every argv list, so no caller builds a wiimms command line itself.
  Missing tools are reported with the package that ships them on the detected
  distribution, and `toolchain.diagnostics()` prints the whole report.
- `archive.py` uses `bsdtar` (libarchive) as the default RAR/7z backend, keeps
  `unrar` and `7z`/`7za`/`7zz` on `PATH` as explicit fallbacks.
- New `tests/test_toolchain.py` (discovery, capability probing, parsers, exit
  codes, argv builders, format safety) and packaging-layout regression tests for
  the system-tool dependencies.

#### Changed

- WBFS partition operations (list, space, add, extract, remove, rename,
  settitle, format) and partition-to-partition clone now run through `wwt`;
  image conversions and the FAT32 `wbfs/` files run through `wit`/`wdf`;
  `scripts/wiithon_autodetectar.sh` detects and queries partitions with `wwt`.
- Tasks may emit two commands per job (clone = extract to a temporary WDF, then
  add it), treat exit codes 1-3 as finished jobs and ask for explicit format
  confirmation.
- Arch `PKGBUILD` depends on `wit` and `libarchive` and no longer compiles or
  installs anything; `.SRCINFO` resynced. `packaging/debian/build-deb.sh`
  declares `wit` + `libarchive-tools` in Depends and no longer requires
  pre-built helpers. `build-packages.yml` dropped the native-helper build step.
- Versions follow Semantic Versioning (`X.Y.Z`); this release is `0.9.0`
  (revision `9`).

#### Removed

- The vendored helper sources `libwbfs_binding/`, `wbfs_file_2.9/`,
  `unrar-nonfree/` and `wiimms-wbfs-tool/`, their `Makefile` compile/install/
  clean rules and the CI build step. `make compile` is now a no-op.
- Legacy path constants `config.WBFS_APP`, `config.UNRAR_APP`,
  `config.WBFS_FILE`, `config.WDF_TO_ISO`, `config.ISO_TO_WDF` and `config.WWT`,
  the bundled-`wwt` fallback in `toolchain.find()` and the bundled-`unrar`
  fallback in `archive.available_tools()`.
- The `make compile` / native-tool instructions from `README.md`,
  `README_CN.md`, `AGENTS.md`, `docs/TODO-pyside6.md`,
  `docs/REFACTOR-PLAN.md`, `docs/TESTING.md` and
  `docs/ACCEPTANCE-hardware.md`, and the `wiithon_wwt` discovery paths of
  `scripts/wiithon_autodetectar.sh`.
- `doc/LICENCIA`, `LICENSE` and `recursos/nautilus-wiithon-ng-extension/` are
  untouched.

#### Tests and documentation

- Full offscreen `pytest -q` → **781 passed, 1 skipped** (`.SRCINFO` check
  requiring `makepkg`). New `tests/test_toolchain.py`, updated archive/clone/
  core-path/toolchain cases and two packaging-layout tests that pin the
  `wit`/`libarchive` dependency and forbid the vendored helpers from coming
  back.
- Updated `README.md`/`README_CN.md` (requirements, source and package
  installation, packaging, versioning), `AGENTS.md` (repository map,
  environment, boundaries, release steps), `docs/TODO-pyside6.md` (status 0.9.0),
  `docs/TESTING.md`, `docs/REFACTOR-PLAN.md` and `docs/ACCEPTANCE-hardware.md`.

#### Verification

- `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` → 781 passed, 1 skipped;
  `compileall`, `make-srcinfo.py --check`, `git diff --check`, shell syntax
  checks and the isolated headless smoke run all passed.
- Not verified: this machine has no `wwt`/`wit`/`wdf`/`bsdtar`, so no real
  add/extract/format/conversion/clone was executed. Real USB/WBFS/FAT32 writes
  stay in `docs/ACCEPTANCE-hardware.md`; the Arch/deb package installation and
  the `.qm` loading after installation remain unverified.

### 中文

#### 新增

- 新增 `wiithon_ng/toolchain.py`：系统 Wii 工具的统一适配层。按
  `WIITHON_NG_WWT`/`WIITHON_NG_WIT`/`WIITHON_NG_WDF`/`WIITHON_NG_BSDTAR` →
  `PATH` 的顺序发现 `wwt`/`wit`/`wdf`/`bsdtar`，探测版本与所需子命令，映射
  wiimms 退出码（0-3 表示任务已完成），解析 `wwt` 的列表/空间输出并集中构造
  argv，调用方不再自行拼 wiimms 命令行。工具缺失时按检测到的发行版给出包名，
  `toolchain.diagnostics()` 可输出完整报告。
- `archive.py` 默认使用 `bsdtar`（libarchive）解包 RAR/7z，并保留 `PATH` 上的
  `unrar` 与 `7z`/`7za`/`7zz` 作为显式回退。
- 新增 `tests/test_toolchain.py`（发现、能力探测、解析、退出码、argv 构造、
  格式化安全）以及针对系统工具依赖的打包布局回归测试。

#### 变更

- WBFS 分区操作（列表、空间、添加、提取、删除、重命名、改标题、格式化）与
  分区到分区的 1:1 克隆改由 `wwt` 执行；镜像转换与 FAT32 `wbfs/` 文件改由
  `wit`/`wdf` 执行；`scripts/wiithon_autodetectar.sh` 用 `wwt` 检测并查询分区。
- 任务层允许一个作业发出两条命令（克隆=先导出临时 WDF 再添加），把退出码
  1-3 视为作业已完成，并要求格式化显式确认。
- Arch `PKGBUILD` 增加 `wit`、`libarchive` 依赖且不再编译/安装任何二进制，
  `.SRCINFO` 已同步；`packaging/debian/build-deb.sh` 在 Depends 中声明
  `wit`、`libarchive-tools`，不再要求预编译辅助程序；
  `build-packages.yml` 删除了原生工具构建步骤。
- 版本号改为语义化版本 `X.Y.Z`，本次发布 `0.9.0`（revision `9`）。

#### 移除

- vendored 辅助源码目录 `libwbfs_binding/`、`wbfs_file_2.9/`、
  `unrar-nonfree/`、`wiimms-wbfs-tool/`，以及 `Makefile` 中对应的编译/安装/
  清理规则与 CI 构建步骤；`make compile` 现在是空操作。
- 旧路径常量 `config.WBFS_APP`、`config.UNRAR_APP`、`config.WBFS_FILE`、
  `config.WDF_TO_ISO`、`config.ISO_TO_WDF`、`config.WWT`，
  `toolchain.find()` 中随包 `wwt` 的回退，以及
  `archive.available_tools()` 中随包 `unrar` 的回退。
- `README.md`、`README_CN.md`、`AGENTS.md`、`docs/TODO-pyside6.md`、
  `docs/REFACTOR-PLAN.md`、`docs/TESTING.md`、`docs/ACCEPTANCE-hardware.md`
  中的 `make compile` / 原生工具说明，以及
  `scripts/wiithon_autodetectar.sh` 中的 `wiithon_wwt` 查找路径。
- `doc/LICENCIA`、`LICENSE` 与 `recursos/nautilus-wiithon-ng-extension/`
  保持不变。

#### 测试与文档

- 全量 offscreen `pytest -q` → **781 passed, 1 skipped**（跳过项为需要
  `makepkg` 的 `.SRCINFO` 检查）。新增 `tests/test_toolchain.py`，更新
  归档/克隆/核心路径/工具链用例，并新增两个打包布局测试固定
  `wit`/`libarchive` 依赖、阻止 vendored 辅助工具回归。
- 更新 `README.md`/`README_CN.md`（环境要求、源码与包安装、打包、版本规则）、
  `AGENTS.md`（仓库地图、环境、边界、发版步骤）、`docs/TODO-pyside6.md`
  （状态 0.9.0）、`docs/TESTING.md`、`docs/REFACTOR-PLAN.md` 与
  `docs/ACCEPTANCE-hardware.md`。

#### 验证

- `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` → 781 passed, 1 skipped；
  `compileall`、`make-srcinfo.py --check`、`git diff --check`、shell 语法检查与
  隔离环境无头冒烟均通过。
- 未验证：本机没有 `wwt`/`wit`/`wdf`/`bsdtar`，因此没有执行真实的添加/提取/
  格式化/转换/克隆。真实 USB/WBFS/FAT32 写入仍见
  `docs/ACCEPTANCE-hardware.md`；Arch/deb 包实体安装以及安装后 `.qm` 加载
  仍待验收。

## [0.8] - 2026-12-19

### English

#### Added

- FAT32 `wbfs/` library write UI wiring: the sidebar now labels these drives
  `FAT32 (wbfs library)` instead of read-only and enables add image/archive/
  folder, extract, rename and delete. Adds, extracts and batch deletes on
  FAT32 run through the repository handlers (`add_game`, `extract_game`,
  `delete_game`) on the shared task queue, keeping progress, cancellation,
  error reporting and refresh/selection restore; adds use the FAT32 pre-check
  (`fat32_add_target`) and WDF extraction is refused. Clone/clone-all remain
  WBFS-source only and the destructive format confirmation is unchanged.
- Application style and dark-mode adaptation: `theme.py` ships built-in light
  and dark stylesheets and always applies one according to
  `QGuiApplication.styleHints().colorScheme()`, falling back to a `QPalette`
  `Window`/`WindowText` brightness comparison when desktops always report
  `Light`/`Unknown`. It listens to `colorSchemeChanged` and re-applies the
  sheet live. Explicit desktop theme hints are only used to fine-tune colours
  (KDE `kdeglobals` `ColorScheme`/accent or `org.kde.GlobalSettings.readEntry`;
  GNOME D-Bus `org.gnome.desktop.interface` `color-scheme` with portal
  fallback); `QT_QPA_PLATFORMTHEME` never gates custom styling, including the
  Qt+GTK-configs with a GTK platform-theme plugin edge case.
- Keyboard navigation and drag-and-drop import: arrow/Home/End/PageUp/PageDown
  row navigation and Delete, F2, Ctrl+E, Ctrl+O and Ctrl+F shortcuts. Dropping
  ISO/WBFS/WDF images, RAR/7z archives or folders onto the window/list reuses
  the add flow with a target check, one confirmation, pre-check warnings,
  unsupported/missing-file errors, task progress and a dropped-add summary.
- The search box moved from the toolbar to the list header so it stays visible
  at the default window width and `Ctrl+F` can focus/select it reliably.
- Simplified Chinese translations for the new FAT32, dropped-add and error
  strings; `.ts`/`.qm` regenerated.

#### Tests and documentation

- Added `tests/test_fat32_ui_write.py` (FAT32 add/extract/delete/rename/
  archive/folder wiring, progress/cancel/failure, pre-check), `tests/test_theme.py`
  (colour-scheme priority, palette fallback, live listener, KDE/GNOME hints,
  built-in sheets, GTK platform-theme edge case) and
  `tests/test_keyboard_dnd.py` (keyboard navigation/shortcuts and drop flows);
  updated the FAT32 UI/action expectations in the existing suites.
- Updated bilingual `docs/TODO-pyside6.md` (P1/P2 checked off, status 0.8),
  `docs/TESTING.md` (736 passed, 1 skipped and new test coverage),
  `docs/ACCEPTANCE-hardware.md` (FAT32 libraries writable, HW-04/HW-47),
  README/README_CN, AGENTS, revision `8` / version `0.8` and Arch metadata.

#### Verification

- Full offscreen `pytest -q` → **736 passed, 1 skipped** (`.SRCINFO` check
  requiring `makepkg`). `compileall`, `make-srcinfo.py --check`, shell syntax
  checks and the isolated headless smoke test passed.

### 中文

#### 新增

- FAT32 `wbfs/` 库写操作界面接线：侧栏改为显示 `FAT32 (wbfs library)`（不再
  标记只读），并启用添加镜像/压缩包/目录、提取、重命名与删除。FAT32 上的
  添加、提取与批量删除通过共享任务队列的 repository handler（`add_game`、
  `extract_game`、`delete_game`）执行，保留进度、取消、错误提示与刷新/选中
  恢复；添加走 FAT32 预检（`fat32_add_target`），WDF 提取会被拒绝。克隆/
  克隆全部仍仅限 WBFS 源，破坏性格式化的二次确认保持不变。
- 应用样式与深色模式适配：`theme.py` 内置浅色/深色两套样式表，始终按
  `QGuiApplication.styleHints().colorScheme()` 选择，并在桌面始终返回
  `Light`/`Unknown` 时用 `QPalette` 的 `Window`/`WindowText` 亮度比较兜底；
  监听 `colorSchemeChanged` 实时重新应用。明确的桌面主题提示仅用于微调颜色
  （KDE `kdeglobals` 的 `ColorScheme`/强调色或 `org.kde.GlobalSettings.readEntry`；
  GNOME D-Bus `org.gnome.desktop.interface` 的 `color-scheme` 及 portal 回退）；
  `QT_QPA_PLATFORMTHEME` 不作为启用自定义样式的前提，覆盖 Qt 与 GTK 主题配置
  共存且平台主题指向 GTK 插件的边界场景。
- 键盘导航与拖放导入：支持方向键/Home/End/PageUp/PageDown 行导航，以及
  Delete、F2、Ctrl+E、Ctrl+O、Ctrl+F 快捷键。将 ISO/WBFS/WDF 镜像、RAR/7z
  压缩包或目录拖放到窗口/列表时复用现有添加流程，带目标校验、一次确认、预检
  警告、不支持/缺失文件错误、任务进度与拖放添加汇总。
- 搜索框从工具栏移到列表标题栏，默认窗口宽度下保持可见，`Ctrl+F` 可可靠聚焦
  并全选。
- 为新增 FAT32、拖放添加与错误提示文案补充简体中文翻译，并重新生成
  `.ts`/`.qm`。

#### 测试与文档

- 新增 `tests/test_fat32_ui_write.py`（FAT32 添加/提取/删除/重命名/压缩包/
  目录接线、进度/取消/失败与预检）、`tests/test_theme.py`（深浅色优先级、
  调色板兜底、实时监听、KDE/GNOME 提示、内置样式表、GTK 平台主题边界）与
  `tests/test_keyboard_dnd.py`（键盘导航/快捷键与拖放流程）；同步更新现有
  用例中的 FAT32 界面/动作预期。
- 更新双语 `docs/TODO-pyside6.md`（P1/P2 勾选完成、状态 0.8）、
  `docs/TESTING.md`（736 passed, 1 skipped 与新增覆盖）、
  `docs/ACCEPTANCE-hardware.md`（FAT32 库可写、HW-04/HW-47）、
  README/README_CN、AGENTS、revision `8` / 版本 `0.8` 与 Arch 元数据。

#### 验证

- 全量 offscreen `pytest -q` → **736 passed, 1 skipped**（跳过项为需要
  `makepkg` 的 `.SRCINFO` 检查）。`compileall`、`make-srcinfo.py --check`、
  shell 语法检查与隔离环境无头冒烟均通过。

## [0.7.1] - 2026-12-19

### English

#### Fixed

- Partition detection no longer aborts when a mounted FAT volume cannot be
  listed by the current user. The EFI system partition is mounted `0700` on
  most distributions (including the GitHub runners), so the strict
  `<mount>/wbfs` probe raised `PermissionError` and the whole partition list
  was lost. Detection now checks readability before scanning, skips and logs
  unreadable mounts, and keeps the remaining drives. Read errors on a readable
  mount still abort the refresh and roll back the transaction, so a partial
  listing never prunes stored games.

#### Tests and documentation

- Added regression tests for an unreadable mount (skipped and logged while the
  remaining library is still detected) and for a readable mount whose `wbfs/`
  folder cannot be read (still `RepositoryError`). Reverting the fix reproduces
  the v0.7 CI failure exactly.
- Updated revision `7` / version `0.7.1`, Arch metadata, bilingual README,
  roadmap and testing counts (688 tests).

#### Verification

- Full offscreen `pytest -q` → **688 passed, 1 skipped** (`.SRCINFO` check
  requiring `makepkg`). `compileall`, `make-srcinfo.py --check`,
  `git diff --check`, shell syntax checks and the headless smoke test passed.

### 中文

#### 修复

- 挂载的 FAT 卷对当前用户不可读时，分区检测不再整体失败。多数发行版（包括
  GitHub runner）把 EFI 系统分区挂载为 `0700`，严格模式的 `<mount>/wbfs`
  探测会抛 `PermissionError`，导致整个分区列表丢失。现在检测在读取前检查
  权限，不可读的挂载点跳过并记录日志，其余磁盘照常保留。可读挂载点上的读取
  错误仍会中止刷新并回滚事务，避免部分列表删除既有游戏记录。

#### 测试与文档

- 新增回归测试：不可读挂载点被跳过、记录日志且其余库仍被发现；可读挂载点的
  `wbfs/` 目录不可读时仍抛 `RepositoryError`。去掉修复可精确复现 v0.7 的
  CI 失败。
- 更新 revision `7` / 版本 `0.7.1`、Arch 元数据、双语 README、路线图与测试
  数量（688 个测试）。

#### 验证

- 全量 offscreen `pytest -q` → **688 passed, 1 skipped**（跳过项为需要
  `makepkg` 的 `.SRCINFO` 检查）。`compileall`、`make-srcinfo.py --check`、
  `git diff --check`、shell 语法检查与无头冒烟均通过。

## [0.7] - 2026-12-19

### English

#### Fixed

- WBFS image adds now forward the cancellation event and progress callback
  from `add_game()` to the actual writer. Archive imports pass the same event
  and a per-image progress mapping through every unpacked image; cancellation
  during the WBFS write terminates and reaps the helper, stops later images,
  keeps `RepositoryCancelled`/`ArchiveAddResult.cancelled` semantics, rolls back
  the database transaction and removes temporary extraction files. Existing
  database rows remain. WBFS tools are not device-transactional, so a cancelled
  write can still leave partial on-device state; the usual post-task refresh
  and hardware inspection remain necessary.
- FAT32 library scans no longer mistake unreadable or incomplete directory
  listings for a smaller library. A strict `scandir` walk reports iteration,
  entry-metadata and game-file size errors, including during partition
  detection. Any such error aborts the refresh before replacing stored games;
  the existing transaction rolls back, the current rows stay visible and the
  UI reports `Refresh failed: <path/error>`. Only a complete successful scan
  prunes stale records. A genuinely absent `<mount>/wbfs` still means an empty
  FAT32 volume, and display-only sidebar probing remains best-effort.

#### Tests and documentation

- Added real blocking-subprocess cancellation tests for direct and archive
  WBFS writes, including child termination, progress, rollback with an
  existing row, temporary-directory cleanup and no later-image writes. Added
  FAT32 root/subdirectory/metadata/size-error and partial-listing cases plus a
  headless refresh-failure UI test and a successful replacement control.
- Updated revision `6` / version `0.7`, Arch metadata, bilingual README,
  roadmap/testing counts and hardware cases HW-05a/HW-19. Hardware acceptance
  remains unverified in this environment.
- Deleted the obsolete root `.bzrignore` and cleaned its references from
  `AGENTS.md`, `docs/TODO-pyside6.md` and `docs/REFACTOR-PLAN.md`; added the
  application style / dark-mode adaptation TODO (the former combined
  "dark theme, keyboard navigation, drag-and-drop import" entry is now split,
  keeping keyboard navigation and drag-and-drop import).

#### Verification

- Full offscreen `pytest -q` → **687 passed, 1 skipped** (`.SRCINFO` check
  requiring `makepkg`). `compileall`, `git diff --check`,
  `make-srcinfo.py --check` and shell syntax checks passed.

### 中文

#### 修复

- WBFS 镜像添加现在把取消事件与进度回调从 `add_game()` 传到实际写入命令。
  压缩包导入向每个解压后的镜像传递同一取消事件，并把单图进度映射到归档
  写入阶段；解压完成后的 WBFS 写入期间取消，也会终止并回收子进程、停止后续
  镜像、保持 `RepositoryCancelled`/`ArchiveAddResult.cancelled` 语义、回滚数据库
  事务并清理临时解压文件，已有数据库记录保留。WBFS 工具对设备不是事务性的，
  取消写入仍可能留下设备侧部分状态，任务后刷新和真机检查仍然必要。
- FAT32 库扫描不再把目录读取失败或不完整列表误认为库变小。严格的 `scandir`
  遍历会报告目录迭代、目录项元数据和游戏文件大小读取错误，包括分区检测阶段
  的错误。任一错误都会在替换游戏记录前中止刷新，现有事务整体回滚，当前列表
  保留，界面显示 `Refresh failed: <路径/错误>`。只有完整成功的扫描才允许删除
  失效记录。`<mount>/wbfs` 确实不存在时仍按空 FAT32 卷处理，仅用于侧栏显示的
  探测仍保持容错。

#### 测试与文档

- 新增直接/归档 WBFS 写入的真实阻塞子进程取消测试，覆盖子进程退出、进度、
  带既有记录的事务回滚、临时目录清理及不再添加后续镜像；新增 FAT32 根目录/
  子目录/元数据/文件大小错误与部分列表场景，以及无头 UI 刷新失败测试和成功
  替换对照。
- 更新 revision `6` / 版本 `0.7`、Arch 元数据、双语 README、路线图/测试数量和
  真机用例 HW-05a/HW-19。本环境仍未完成真机验收。
- 删除已废弃的根目录 `.bzrignore`，并清理 `AGENTS.md`、`docs/TODO-pyside6.md`
  与 `docs/REFACTOR-PLAN.md` 中的相关引用；新增“应用样式/深色模式适配”待办，
  原“深色主题、键盘导航、拖放导入”合并条目已拆分，键盘导航与拖放导入条目保留。

#### 验证

- 全量 offscreen `pytest -q` → **687 passed, 1 skipped**（跳过项为需要
  `makepkg` 的 `.SRCINFO` 检查）。`compileall`、`git diff --check`、
  `make-srcinfo.py --check` 与 shell 语法检查均通过。

## [0.6] - 2026-12-19

### English

#### Changed

- Completed phase 4 of `docs/REFACTOR-PLAN.md`: `config.py`, `util.py`,
  `wiitdb_schema.py` and `xdg_paths.py` moved from the repository root into
  the new `wiithon_ng/core/` package. Qt modules, repository/task code, the
  entry-point startup and all tests now import `wiithon_ng.core.*`; no root
  level compatibility shims remain.
- Added `wiithon_ng/core/paths.py`. `WIITHON_NG_FILES` has highest priority;
  otherwise the resource root is the package-adjacent source/install root,
  followed by `sys.prefix/share/wiithon-ng` and `/usr/share/wiithon-ng`.
  `SCRIPTS_DIR` retains `WIITHON_NG_SCRIPTS_DIR` override support. Version
  data comes from `<resource-root>/doc` first and then the installed
  `share/doc/wiithon-ng` beside the resource root, `sys.prefix` or `/usr`, so
  source checkouts do not report a stale system package version and custom
  `make PREFIX` documentation remains readable.
- Removed the `config` ↔ `util` import cycle by moving version/path primitives
  to `paths.py` and using direct directory creation in `config`. The Qt package
  now forces `WIITHON_NG_CONFIG_AUTOINIT=0` before importing `config`, even if
  the environment preset it to `1`; its explicit directory initialisation and
  XDG behaviour are unchanged.
- `Makefile`, Arch `PKGBUILD`/`.SRCINFO` and `packaging/debian/build-deb.sh`
  now install only `wiithon_ng.py` at the application root and copy the whole
  `wiithon_ng/` tree, including `core/`, instead of copying every root-level
  `*.py`. `recursos/`, `scripts/`, native helpers and `doc/VERSION` /
  `doc/REVISION` keep their previous locations.
- Documentation now points to `wiithon_ng/core/`, records the resource-root
  rules and marks refactor phase 4 complete with the revised Qt-only scope.
  HW-00 adds a manual installed-layout/startup check; it is not signed off by
  this environment.

#### Verification

- `QT_QPA_PLATFORM=offscreen pytest -q` → **677 passed, 1 skipped** (the skip
  is the `.SRCINFO` comparison requiring `makepkg`). `compileall`,
  `git diff --check`, `make-srcinfo.py --check` and `bash -n` passed.
- The real Arch `package()` function was executed into a temporary `pkgdir`,
  and the Debian script built and extracted a `.deb`; both installed
  `wiithon_ng/core/` without root shims and resolved `WIITHON_FILES`,
  `SCRIPTS_DIR` and version `0.6` from the staged `/usr/share/wiithon-ng`.
  Native executables were placeholders solely to satisfy packaging checks.
- Not verified here: `makepkg`/full native compilation, a system-wide package
  installation, real helper operations and WBFS/FAT32 hardware. Those remain
  release checklist items; no hardware acceptance is claimed.

### 中文

#### 变更

- 完成 `docs/REFACTOR-PLAN.md` 阶段 4：`config.py`、`util.py`、
  `wiitdb_schema.py`、`xdg_paths.py` 从仓库根目录迁入新的
  `wiithon_ng/core/` 包。Qt 模块、repository/task 代码、入口启动逻辑与全部
  测试统一使用 `wiithon_ng.core.*`，根目录不再保留兼容转发模块。
- 新增 `wiithon_ng/core/paths.py`：优先使用 `WIITHON_NG_FILES`，其次是包相邻的
  源码/安装根，再尝试 `sys.prefix/share/wiithon-ng` 与
  `/usr/share/wiithon-ng`。`SCRIPTS_DIR` 仍支持 `WIITHON_NG_SCRIPTS_DIR`。
  版本数据优先读取 `<资源根>/doc`，再回退到资源根对应的同级
  `share/doc/wiithon-ng`、`sys.prefix` 与 `/usr` 文档目录，因此源码运行不会
  误报旧系统包版本，自定义 `make PREFIX` 也能读取版本。
- 将版本/路径原语下沉到 `paths.py`，并让 `config` 直接创建目录，消除了
  `config` ↔ `util` 循环导入。Qt 包在导入 `config` 前强制设置
  `WIITHON_NG_CONFIG_AUTOINIT=0`，即使外部预置为 `1` 也会覆盖；随后的显式建目录
  与 XDG 行为不变。
- `Makefile`、Arch `PKGBUILD`/`.SRCINFO` 与
  `packaging/debian/build-deb.sh` 不再复制根目录全部 `*.py`，只在应用根安装
  `wiithon_ng.py`，并复制包含 `core/` 的完整 `wiithon_ng/` 包。`recursos/`、
  `scripts/`、原生工具及 `doc/VERSION`/`doc/REVISION` 的位置保持不变。
- 文档目录表与路径说明已切换到 `wiithon_ng/core/`，记录资源根规则，并按修订后
  的纯 Qt 范围标记重构阶段 4 完成。真机清单新增 HW-00 安装布局/启动检查，
  本环境未勾选该项。

#### 验证

- `QT_QPA_PLATFORM=offscreen pytest -q` → **677 passed, 1 skipped**（跳过项为
  无 `makepkg` 时的 `.SRCINFO` 比对）。`compileall`、`git diff --check`、
  `make-srcinfo.py --check` 与 `bash -n` 均通过。
- 在临时 `pkgdir` 中执行了真实 Arch `package()`，并由 Debian 脚本实际生成、
  解包 `.deb`；两种布局都安装了 `wiithon_ng/core/`、没有根目录 shim，并能从
  暂存的 `/usr/share/wiithon-ng` 解析资源根、脚本目录与 `0.6` 版本。原生可执行
  文件仅为满足打包检查的占位文件。
- 本环境未验证：`makepkg`/完整原生编译、系统级安装、真实原生工具操作以及
  WBFS/FAT32 硬件。这些仍是发布前检查项，不声称已通过真机验收。

## [0.5] - 2026-12-19

### English

#### Changed

- Wiithon-NG is now a **Qt-only** application (`docs/REFACTOR-PLAN.md` phase 5).
  The GTK3 interface, its command line and the shared helpers that served them
  are gone, so `wiithon_ng.py` is the only entry point and the project no longer
  depends on PyGObject, GTK3, Pycairo or the Python `libxml2` binding.
- `config.py` no longer exposes `LOADING_APP`, the `recursos/glade` and
  `recursos/imagenes/accesorio` paths, `WIITHON_DONATE_HTML`, `LOCALE` and the
  CLI-only display constants; `util.py` lost the lazy GTK proxy, the PEP 562
  `Entry` class, `setLanguage()` and `configurarLenguaje()`. `import util` and
  the Qt start-up no longer touch `gi` or `legacy`.
- `Makefile`: the Bazaar, debhelper/PPA, gettext and Python 2 targets are gone;
  it keeps the Qt entry points (`run-qt`, `qt-compile`, `qt-smoke`, `qt-check`,
  `test`), `compile` for the native helpers and the `DESTDIR` install rules,
  which now copy only the Qt code, `scripts/` and `recursos/`.
- `packaging/arch/PKGBUILD` (and `.SRCINFO`): the `wiithon-ng-gtk` launcher,
  `legacy/`, the gettext catalogues and the man pages are no longer installed;
  `depends` drops `python-gobject`, `gtk3`, `python-cairo` and `libxml2`, and
  `makedepends` drops `gettext`.
- `packaging/debian/build-deb.sh`: the `.deb` contains the Qt application only;
  `python3-gi`, `gir1.2-gtk-3.0`, `wiithon-ng-gtk`, `legacy/` and the gettext
  translations were removed from the staging rules.
- `.github/workflows/build-packages.yml`: the Arch container no longer installs
  GTK/PyGObject/Pycairo and neither job installs gettext.
- Tests: `tests/test_no_gtk_in_qt.py` now scans every Python source of the tree
  (Qt shell, shared layer, tests, build scripts), asserts that the retired paths
  are gone and that no packager or build file mentions the retired entry
  points; `tests/test_packaging_layout.py` pins the Qt-only packaging layout and
  the absence of GTK dependencies.

#### Removed

- `legacy/` (the 18 GTK/CLI modules plus `__init__.py` and its README),
  `wiithon_ng_gtk.py`, `recursos/glade/`, `po/` (gettext catalogues and man
  pages), the root `debian/` debhelper tree, `python2_pkgs/` and
  `wiithon_extract.sh`.
- The C helper sources, `doc/` (including `doc/LICENCIA`), `LICENSE`,
  `recursos/icons/`, `recursos/imagenes/`, `recursos/nautilus-wiithon-ng-extension/`
  and `packaging/debian/build-deb.sh` are kept.

#### Verification

- `QT_QPA_PLATFORM=offscreen pytest -q` → `658 passed, 1 skipped` (the skip
  needs `makepkg`), `compileall` clean, `make-srcinfo.py --check` passes,
  `bash -n` passes for `scripts/*.sh` and `packaging/debian/build-deb.sh`.
- The Arch `package()` rules and `build-deb.sh` were simulated into temporary
  roots: `103` files (Arch) and the `.deb` contain no `legacy/`, GTK launcher,
  gettext catalogue, man page or `python2_pkgs` entry, and the Qt entry point,
  `scripts/`, shared modules and native helpers land on the expected paths.
- A whole-tree grep finds no active reference to `legacy`, `wiithon_ng_gtk`,
  `recursos/glade`, `python2_pkgs`, `wiithon_extract.sh`, `gi_compat`,
  `python-gobject`, `gtk3`, `python3-gi` or `gir1.2-gtk` (historical notes and
  this changelog aside).
- Not verified here: real WBFS/FAT32 media still needs
  `docs/ACCEPTANCE-hardware.md`, and the packages were not built with `makepkg`
  (it is not installed in this environment).

### 中文

#### 变更

- Wiithon-NG 现在是**纯 Qt** 应用（`docs/REFACTOR-PLAN.md` 阶段 5）。GTK3 界面、
  其命令行以及为它们服务的辅助代码全部移除，`wiithon_ng.py` 成为唯一入口，
  项目不再依赖 PyGObject、GTK3、Pycairo 与 Python 的 `libxml2` 绑定。
- `config.py` 不再暴露 `LOADING_APP`、`recursos/glade` 与
  `recursos/imagenes/accesorio` 路径、`WIITHON_DONATE_HTML`、`LOCALE` 以及仅供
  命令行使用的显示常量；`util.py` 去掉 GTK 惰性代理、PEP 562 的 `Entry`、
  `setLanguage()` 与 `configurarLenguaje()`。`import util` 与 Qt 启动不再触碰
  `gi`/`legacy`。
- `Makefile`：删除 Bazaar、debhelper/PPA、gettext 与 Python 2 相关目标；保留 Qt
  入口（`run-qt`、`qt-compile`、`qt-smoke`、`qt-check`、`test`）、原生工具的
  `compile` 与 `DESTDIR` 安装规则，安装内容只剩 Qt 代码、`scripts/` 与
  `recursos/`。
- `packaging/arch/PKGBUILD`（含 `.SRCINFO`）：不再安装 `wiithon-ng-gtk` 启动器、
  `legacy/`、gettext 翻译与 man 手册；`depends` 去掉 `python-gobject`、`gtk3`、
  `python-cairo` 与 `libxml2`，`makedepends` 去掉 `gettext`。
- `packaging/debian/build-deb.sh`：`.deb` 只包含 Qt 应用；暂存规则中删除
  `python3-gi`、`gir1.2-gtk-3.0`、`wiithon-ng-gtk`、`legacy/` 与 gettext 翻译。
- `.github/workflows/build-packages.yml`：Arch 容器不再安装
  GTK/PyGObject/Pycairo，两个 job 都不再安装 gettext。
- 测试：`tests/test_no_gtk_in_qt.py` 改为扫描全仓 Python 源码（Qt 外壳、共享层、
  测试与构建脚本），断言退役路径已不存在，且任何打包/构建文件都不再提及退役
  入口；`tests/test_packaging_layout.py` 固定纯 Qt 打包布局并校验不再有 GTK
  依赖。

#### 删除

- `legacy/`（18 个 GTK/CLI 模块及 `__init__.py`、README）、`wiithon_ng_gtk.py`、
  `recursos/glade/`、`po/`（gettext 目录与 man 手册）、根目录 `debian/`
  debhelper 树、`python2_pkgs/` 与 `wiithon_extract.sh`。
- 保留 C 辅助工具源码、`doc/`（含 `doc/LICENCIA`）、`LICENSE`、
  `recursos/icons/`、`recursos/imagenes/`、
  `recursos/nautilus-wiithon-ng-extension/` 与 `packaging/debian/build-deb.sh`。

#### 验证

- `QT_QPA_PLATFORM=offscreen pytest -q` → `658 passed, 1 skipped`（跳过项需
  `makepkg`），`compileall` 无输出，`make-srcinfo.py --check` 通过，
  `scripts/*.sh` 与 `packaging/debian/build-deb.sh` 的 `bash -n` 通过。
- Arch `package()` 与 `build-deb.sh` 已模拟安装到临时根目录：Arch 侧 `103` 个
  文件、`.deb` 内容中均无 `legacy/`、GTK 启动器、gettext 翻译、man 手册或
  `python2_pkgs` 条目，Qt 入口、`scripts/`、共享模块与原生工具路径均正确。
- 全仓 grep 已无 `legacy`、`wiithon_ng_gtk`、`recursos/glade`、`python2_pkgs`、
  `wiithon_extract.sh`、`gi_compat`、`python-gobject`、`gtk3`、`python3-gi`、
  `gir1.2-gtk` 的活跃引用（历史说明与本文除外）。
- 本环境未验证：真实 WBFS/FAT32 介质仍需按 `docs/ACCEPTANCE-hardware.md`
  验收；环境无 `makepkg`，未做实体 Arch 打包。

## [0.4] - 2026-12-18

### English

#### Changed

- Root directory layout (`docs/REFACTOR-PLAN.md` phases 1-3). The legacy GTK3
  cluster moved into `legacy/` (`gui.py`, `cli.py`, `core.py`, `trabajo.py`,
  `preferencias.py`, `wiitdb_xml.py`, `gi_compat.py` and the ten GTK helpers);
  sibling imports are now `legacy.<module>` and `config.LOADING_APP` points to
  `legacy/loading.py`. `wiithon_ng_gtk.py` stays at the root as the thin
  launcher for `/usr/bin/wiithon-ng-gtk`, so the desktop entry and the launchers
  are unchanged.
- The detection/debug shell scripts moved into `scripts/` and `config` resolves
  them through `WIITHON_NG_SCRIPTS_DIR` → `<root>/scripts` → `<root>`
  (`config.SCRIPTS_DIR`); installed path is now
  `/usr/share/wiithon-ng/scripts/`. `wiithon_debug.sh` points at the new
  location and `wiithon_autodetectar.sh` also looks one directory up for
  `wiithon_wrapper`, so running it from a source checkout keeps working.
  `wiithon_extract.sh` is unchanged and still installed at
  `/usr/share/wiithon-ng/` pending maintainer confirmation.
- `Makefile`, `packaging/arch/PKGBUILD`, `packaging/debian/build-deb.sh` and
  `po/plantilla.pot` prerequisites now ship `legacy/` and `scripts/`; the
  `loading.py` executable bit follows the new path. The shared layer
  (`config.py`, `util.py`, `wiitdb_schema.py`, `xdg_paths.py`) stays at the root
  until phase 4.
- Tests: `tests/test_packaging_layout.py` now pins the `legacy/`+`scripts/` layout
  and the `config.DETECTOR_*`/`LOADING_APP` paths for all three packagers, and
  `tests/test_no_gtk_in_qt.py` forbids the Qt sources from importing `legacy`.
  `tests/test_fat32_detect.py` reads the detector from `scripts/`.
- Documentation: `README.md` / `README_CN.md` directory tables, `AGENTS.md`
  (repository map, shell checks, architecture rules, boundaries),
  `docs/TODO-pyside6.md` (§10 phase status, §9 script resolution, test count),
  `docs/TESTING.md` and `docs/REFACTOR-PLAN.md` (status markers) are updated.
- Version bumped to `0.4` (`doc/VERSION` maps revision `3` to `0.4`,
  `doc/REVISION` is `3`); `packaging/arch/PKGBUILD` and
  `packaging/arch/.SRCINFO` are synchronised.

#### Removed

- Proven-dead files (`docs/REFACTOR-PLAN.md` §7.1): `test.py` (uncollected
  scratchpad that shadowed the standard-library `test` package), `publish.sh`
  (Bazaar push helper; `.bzr` no longer exists), `recursos/bazaar-plugins/` and
  the root `TODO` scratch list. No code, packaging or workflow referenced them.

#### Verification

- `QT_QPA_PLATFORM=offscreen pytest -q` → `552 passed, 1 skipped` (the skip
  needs `makepkg`), `compileall` clean, `make-srcinfo.py --check` passes,
  `bash -n` passes for `scripts/*.sh`, `wiithon_extract.sh` and
  `packaging/debian/build-deb.sh`, the packaging layout simulation passes, the
  headless startup smoke succeeds and the documentation links resolve.
- Not verified here: the GTK window and CLI still need a manual start on a GTK
  host (CI has no PyGObject/`libxml2` binding); real WBFS/FAT32 media still needs
  `docs/ACCEPTANCE-hardware.md`.

### 中文

#### 变更

- 根目录结构调整（`docs/REFACTOR-PLAN.md` 阶段 1-3）。旧 GTK3 簇迁入
  `legacy/`（`gui.py`、`cli.py`、`core.py`、`trabajo.py`、`preferencias.py`、
  `wiitdb_xml.py`、`gi_compat.py` 与 10 个 GTK 辅助模块）；同级导入改为
  `legacy.<模块>`，`config.LOADING_APP` 指向 `legacy/loading.py`。
  `wiithon_ng_gtk.py` 仍留在根目录作为 `/usr/bin/wiithon-ng-gtk` 的薄启动器，
  桌面入口与启动器无需改动。
- 检测/调试 Shell 脚本迁入 `scripts/`，`config` 通过 `WIITHON_NG_SCRIPTS_DIR`
  → `<root>/scripts` → `<root>` 解析（`config.SCRIPTS_DIR`）；安装路径变为
  `/usr/share/wiithon-ng/scripts/`。`wiithon_debug.sh` 指向新位置，
  `wiithon_autodetectar.sh` 额外向上层目录查找 `wiithon_wrapper`，因此源码树内
  直接运行仍然可用。`wiithon_extract.sh` 未移动，仍安装到
  `/usr/share/wiithon-ng/`，去留待维护者确认。
- `Makefile`、`packaging/arch/PKGBUILD`、`packaging/debian/build-deb.sh` 与
  `po/plantilla.pot` 依赖同步打包 `legacy/` 与 `scripts/`；`loading.py` 的可执行
  权限跟到新路径。共享层（`config.py`、`util.py`、`wiitdb_schema.py`、
  `xdg_paths.py`）在阶段 4 之前仍留在根目录。
- 测试：`tests/test_packaging_layout.py` 固定 `legacy/`+`scripts/` 布局以及三个
  打包入口的 `config.DETECTOR_*`/`LOADING_APP` 路径，
  `tests/test_no_gtk_in_qt.py` 禁止 Qt 源码导入 `legacy`，
  `tests/test_fat32_detect.py` 改从 `scripts/` 读取检测脚本。
- 文档：`README.md` / `README_CN.md` 目录表、`AGENTS.md`（仓库地图、Shell 检查、
  架构规则、边界）、`docs/TODO-pyside6.md`（§10 阶段状态、§9 脚本解析、用例数）、
  `docs/TESTING.md` 与 `docs/REFACTOR-PLAN.md`（进度标记）全部更新。
- 版本提升到 `0.4`（`doc/VERSION` 将修订号 `3` 映射为 `0.4`，`doc/REVISION`
  为 `3`）；`packaging/arch/PKGBUILD` 与 `packaging/arch/.SRCINFO` 同步。

#### 删除

- 已证实的死文件（`docs/REFACTOR-PLAN.md` §7.1）：`test.py`（不会被收集的草稿，
  且会遮蔽标准库 `test` 包）、`publish.sh`（Bazaar 推送脚本，`.bzr` 已不存在）、
  `recursos/bazaar-plugins/`、根 `TODO` 草稿清单。代码、打包与工作流均未引用。

#### 验证

- `QT_QPA_PLATFORM=offscreen pytest -q` → `552 passed, 1 skipped`（跳过项需
  `makepkg`），`compileall` 无输出，`make-srcinfo.py --check` 通过，
  `scripts/*.sh`、`wiithon_extract.sh` 与 `packaging/debian/build-deb.sh` 的
  `bash -n` 通过，打包布局模拟通过，无头启动冒烟成功，文档相对链接全部可解析。
- 本环境未验证：GTK 窗口与 CLI 仍需在 GTK 主机人工启动（CI 无 PyGObject/
  `libxml2` 绑定）；真实 WBFS/FAT32 介质仍需按 `docs/ACCEPTANCE-hardware.md`
  验收。

## [0.3] - 2026-12-18

### English

#### Changed

- Public documentation is now bilingual with English as the primary language.
  `README.md` keeps the complete English content and `README_CN.md` holds the
  complete Chinese version; both start with a language navigation line that
  links to each other. Installation, running, testing, packaging,
  acknowledgements and the GPLv3 notice are covered in both files, and all
  commands and paths are unchanged.
- `CHANGELOG.md` is English-first: every version section now has an
  `### English` and a `### 中文` subsection with matching content.
- `docs/TODO-pyside6.md`, `docs/TESTING.md` and `docs/ACCEPTANCE-hardware.md`
  now put a complete English version ahead of the Chinese text. Titles, key
  steps and acceptance items are bilingual, and the English part can be read on
  its own.
- Added `AGENTS.md` repository guidelines covering the project map,
  environment, commands, architecture rules, boundaries, release process and
  documentation conventions.
- Added the bilingual directory refactor plan in `docs/REFACTOR-PLAN.md` and
  its English + Chinese entry in `docs/TODO-pyside6.md` §10.
- User directories now follow the XDG Base Directory specification: config in
  `$XDG_CONFIG_HOME/wiithon-ng` (default `~/.config/wiithon-ng`), data/DB in
  `$XDG_DATA_HOME/wiithon-ng` (default `~/.local/share/wiithon-ng`),
  cache/covers in `$XDG_CACHE_HOME/wiithon-ng` (default
  `~/.cache/wiithon-ng`), state/logs in `$XDG_STATE_HOME/wiithon-ng` (default
  `~/.local/state/wiithon-ng`), and runtime in `$XDG_RUNTIME_DIR/wiithon-ng`
  (used only when set; otherwise lock files live in cache/runtime). The old
  `~/.wiithon-ng` directory is neither read nor migrated.
- Version bumped to `0.3` (`doc/VERSION` maps revision `2` to `0.3`,
  `doc/REVISION` is `2`); `packaging/arch/PKGBUILD` and
  `packaging/arch/.SRCINFO` are synchronised.

#### Verification

- `compileall` clean, `QT_QPA_PLATFORM=offscreen pytest -q` reports
  `531 passed, 1 skipped` (the skip needs `makepkg`), `make-srcinfo.py --check`
  passes and the headless startup smoke succeeds.

### 中文

#### 变更

- 对外文档改为双语，英语为主。`README.md` 保留完整英文内容，`README_CN.md`
  为完整中文版本；两篇开头都有互相跳转的语言导航。安装、运行、测试、打包、致谢
  与 GPLv3 说明均覆盖，命令与路径保持原样。
- `CHANGELOG.md` 以英文为主：每个版本段落都包含 `### English` 与 `### 中文`
  两个子段，内容对应。
- `docs/TODO-pyside6.md`、`docs/TESTING.md`、`docs/ACCEPTANCE-hardware.md`
  在中文正文前给出完整英文版本；标题、关键步骤与验收项双语，英文部分可独立
  读懂。
- 新增 `AGENTS.md` 仓库贡献指南，覆盖项目结构、环境、命令、架构约束、边界、
  发布流程与文档约定。
- 新增双语目录重构方案 `docs/REFACTOR-PLAN.md`，并在 `docs/TODO-pyside6.md`
  §10 加入英文与中文入口。
- 用户目录改用 XDG Base Directory 规范：配置 `$XDG_CONFIG_HOME/wiithon-ng`
  （默认 `~/.config/wiithon-ng`），数据/数据库 `$XDG_DATA_HOME/wiithon-ng`
  （默认 `~/.local/share/wiithon-ng`），缓存/封面 `$XDG_CACHE_HOME/wiithon-ng`
  （默认 `~/.cache/wiithon-ng`），状态/日志 `$XDG_STATE_HOME/wiithon-ng`
  （默认 `~/.local/state/wiithon-ng`），运行时 `$XDG_RUNTIME_DIR/wiithon-ng`
  （仅设置时使用；未设置时锁文件位于 cache/runtime）。不读取、不迁移旧
  `~/.wiithon-ng`。
- 版本更新为 `0.3`（`doc/VERSION` 将修订 `2` 映射到 `0.3`，`doc/REVISION`
  为 `2`）；`packaging/arch/PKGBUILD` 与 `packaging/arch/.SRCINFO` 同步。

#### 验证

- `compileall` 通过，`QT_QPA_PLATFORM=offscreen pytest -q` 结果为
  `531 passed, 1 skipped`（跳过项需要 `makepkg`），`make-srcinfo.py --check`
  通过，无头启动冒烟通过。

## [0.2] - 2026-12-18

### English

#### Added

- Renamed the project to **Wiithon-NG** across the board: product name, window
  title, About dialog, menus, status bar, error messages, Simplified Chinese
  translations and README/docs all use the new name.
- Added the full GNU GPL v3 license text [LICENSE](LICENSE) and an
  Acknowledgements section in the README stating that the project is based on
  Wiithon (<https://launchpad.net/wiithon>), thanking the original authors and
  contributors.
- Reset the version to `0.2` (`doc/REVISION` = `1`); `doc/VERSION` only keeps
  the `0.2` mapping.

#### Changed

- Renamed the Python package to `wiithon_ng/` and the Qt entry point to
  `wiithon_ng.py`; all imports, tests, Makefile, CI and packaging scripts were
  updated accordingly.
- Renamed the legacy GTK entry point to `wiithon_ng_gtk.py`; installed
  executables are now `wiithon-ng` (Qt) and `wiithon-ng-gtk` (GTK).
- Packaging rename: Arch `pkgname=wiithon-ng`, Debian package name
  `wiithon-ng`, install path `/usr/share/wiithon-ng`, desktop file
  `wiithon-ng.desktop`; icons, man pages and the gettext domain follow suit.
- Data, configuration, cache and database paths are now `~/.wiithon-ng`;
  system paths and autodetect scripts follow; environment variables
  `WIITHON_*` became `WIITHON_NG_*`.
- Repository URL updated to `hldad/Wiithon-NG`; the original Launchpad link is
  kept.
- Merged the data-layer, UI-layer, task-layer and documentation clean-up
  patches: split detail builders, shared progress/dialog helpers, consolidated
  task queue and write-operation wrappers, updated tests and docs.

#### Removed

- Removed migration/cleanup logic for old directories, databases and
  configuration; no backward compatibility for the old paths is kept.
- Removed the old 1.x entries from the CHANGELOG (those releases were deleted).

#### Capability summary

- PySide6 three-pane main window: partition pane, game list
  (search/sort/multi-select/cover thumbnails), detail panel, status bar and
  empty states; background refresh with task progress and cancellation.
- WBFS and FAT32 `wbfs/` library read/write: add, delete, rename title/IDGAME,
  extract, format, 1:1 clone, clone all, ISO ↔ WBFS/WDF conversion, RAR/7z
  archives and recursive directory import.
- Metadata and covers: GameTDB covers/disc images, WIITDB online download and
  local import, settings dialog, Simplified Chinese UI and translations.
- Tests: `QT_QPA_PLATFORM=offscreen pytest -q` is expected to report
  488 passed, 1 skipped.

### 中文

#### 新增

- 全量更名为 **Wiithon-NG**：产品名、窗口标题、About、菜单、状态栏、错误文案、
  简体中文翻译与 README/docs 统一使用新名称。
- 新增 GNU GPL v3 许可证全文 [LICENSE](LICENSE)，并在 README 增加
  致谢，说明项目基于 Wiithon（<https://launchpad.net/wiithon>）并感谢
  原作者与贡献者。
- 版本重置为 `0.2`（`doc/REVISION` = `1`），`doc/VERSION` 仅保留 `0.2` 映射。

#### 变更

- Python 包更名为 `wiithon_ng/`，Qt 入口更名为 `wiithon_ng.py`；所有 import、
  测试、Makefile、CI 与打包脚本同步更新。
- 旧 GTK 入口更名为 `wiithon_ng_gtk.py`；安装的可执行文件统一为
  `wiithon-ng`（Qt）与 `wiithon-ng-gtk`（GTK）。
- 打包改名：Arch `pkgname=wiithon-ng`、Debian 包名 `wiithon-ng`，安装路径
  `/usr/share/wiithon-ng`，桌面文件 `wiithon-ng.desktop`，图标、man 手册与
  gettext 域同步更新。
- 数据、配置、缓存与数据库路径统一为 `~/.wiithon-ng`；系统路径与
  autodetect 脚本同步更新；环境变量 `WIITHON_*` 更名为 `WIITHON_NG_*`。
- 仓库 URL 更新为 `hldad/Wiithon-NG`；原项目 Launchpad 链接保留。
- 合并数据层、界面层、任务层与文档四路清理补丁：拆分详情构建器、共享进度/对话框
  辅助函数、收敛任务队列与写操作封装、更新测试与文档。

#### 移除

- 移除旧目录、旧数据库与旧配置的迁移/清理逻辑，不保留旧路径兼容。
- 移除 CHANGELOG 中旧的 1.x 条目（旧发布已删除）。

#### 能力摘要

- PySide6 三栏主界面：分区栏、游戏列表（搜索/排序/多选/封面缩略图）、详情面板、
  状态栏与空状态；后台刷新与任务进度/取消。
- WBFS 与 FAT32 `wbfs/` 库读写：添加、删除、重命名标题/IDGAME、提取、格式化、
  1:1 克隆、克隆全部、ISO ↔ WBFS/WDF 转换、RAR/7z 压缩包与目录递归导入。
- 元数据与封面：GameTDB 封面/光盘图、WIITDB 在线下载与本地导入、设置对话框、
  简体中文界面与翻译。
- 测试：`QT_QPA_PLATFORM=offscreen pytest -q` 预期 488 passed, 1 skipped。
