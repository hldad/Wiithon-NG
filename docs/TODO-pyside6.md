# Wiithon — PySide6 重写交接 TODO

> 决策：放弃 Rust/GTK4 方案，改用 Python 3 + PySide6 重写**界面层**；
> 业务层（`config` / `core` / `trabajo` / `util` / `wiitdb_schema`）尽量复用。
> 旧 GTK3 界面（`gui.py`）保留作行为参考，不再新增功能。
> 当前第一版 Qt 外壳已完成并验证，**仅作样例：不要在此基线上继续扩功能**。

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
- 文案英文 msgid，后续接 gettext（中文、西语翻译属 P2）。

## 3. 模块拆分（当前实现）

| 文件 | 职责 |
| --- | --- |
| `wiithon_qt.py` | 开发期入口，调用 `qt_app.app.main()` |
| `qt_app/app.py` | `QApplication` 启动、主题、主窗口 |
| `qt_app/main_window.py` | 主窗口：工具栏/菜单、分区栏、列表、详情、状态栏、刷新线程 |
| `qt_app/models.py` | `GameTableModel`：内存过滤（分区 + 搜索）、封面图标缓存 |
| `qt_app/covers.py` | 封面/光盘图缓存：URL 构建、PNG/JPEG 校验、原子写入、过期与批量下载 |
| `qt_app/cover_ui.py` | 封面设置映射（provider/语言/尺寸/类型/缓存目录）与后台加载服务 |
| `qt_app/repository.py` | 数据访问：分区/游戏/WIITDB 元数据读取，检测与同步，事务化写操作，返回 dataclass |
| `qt_app/tasks.py` | 后台任务队列：命令构建、优先级、分区锁、进度解析与取消 |
| `qt_app/task_qt.py` | 任务队列 → Qt 信号桥（`TaskBridge`） |
| `qt_app/progress.py` | 工具输出解析（`ls`/`df`/百分比） |
| `qt_app/device.py` | 每分区写锁 `PartitionLocks` |
| `qt_app/theme.py` | QSS 主题与字体 |
| `qt_app/i18n.py` | 语言偏好解析与 `QTranslator` 装载（跟随系统 / English / 简体中文） |
| `qt_app/translations/` | Qt 翻译源 `wiithon_zh_CN.ts` 与运行时 `wiithon_zh_CN.qm` |
| `qt_app/settings_dialog.py` | 设置对话框，读写共享 `preferencias` 表 |
| `qt_app/wiitdb_ui.py` | WIITDB 下载/导入的 Qt 桥：后台 worker、阶段进度文案、语言/区域筛选对话框 |
| `tests/` | 统一 pytest 套件：数据层、任务层、模型、设置与无头 UI |
| `docs/TODO-pyside6.md` | 本文件 |

复用关系：`repository.py` → `config`、`util`、`wiitdb_schema`；**不**导入 `core.py`
（其顶层 `from gi_compat import gtk` 会把 GTK 拉进 Qt 进程）。

## 4. 依赖顺序

1. `repository` 数据契约（分区、游戏、详情、同步语义）——已完成第一版。
2. UI 外壳与刷新链路——已完成。
3. 列表能力（过滤/排序/多选）→ 详情联动 → 封面缩略图。
4. 写操作（重命名、删除、添加、提取），每次写前确认。
5. 封面/磁盘图下载与 WIITDB 导入。
6. 设置、i18n、CLI 对齐、打包。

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
- [x] 选中列表项联动详情——`tests/test_details_panel.py` 覆盖无元数据、无封面，
      `tests/test_smoke_offscreen.py` 覆盖端到端
- [x] 重命名标题 / IDGAME，删除游戏（确认框 + 错误回显）
- [x] 提取 ISO/WBFS/WDF，结束后刷新列表
- [x] 添加前预检（重复游戏/重复文件、坏镜像/非 Wii、文件缺失）与提取目标
      预检（已存在、空间不足、不可写、FAT 4 GiB），主窗口接线并有
      无头测试（`tests/test_ui_precheck.py`）
- [x] 打包依赖补 PySide6，安装 `qt_app/`、`wiithon_qt.py` 与
      `qt_app/translations/*.qm`（Arch PKGBUILD；实体安装验证待做）
- [x] GitHub Actions CI 在 push/PR 到 `main` 时跑无头 pytest
      （`.github/workflows/ci.yml`，与发布 workflow 分离）
- [x] 打包安装布局回归：`tests/test_packaging_layout.py` 校验 PKGBUILD 的
      `qt_app/translations/*.qm` 安装规则并模拟安装布局
- [x] 发布前真机验收清单：`docs/ACCEPTANCE-hardware.md`（WBFS/FAT32 写操作、
      取消/失败/空间不足）
- [x] 空 FAT32 分区识别（数据层）：`repository.detect_fat32_partitions()` 合并
      `wiithon_autodetectar_fat32.sh` 与挂载表，返回 `kind='fat32'`、设备、
      挂载点、已用/剩余/总量与 `has_wbfs_library`；`tests/test_fat32_detect.py`
      覆盖空盘、已有 `wbfs/`、WBFS、非 FAT32、脚本失败/工具缺失、系统盘过滤
- [x] 空 FAT32 分区接线到界面：侧栏区分空 FAT32、FAT32 `wbfs/` 只读库与
      未挂载设备，“格式化为 WBFS”对已挂载 FAT32 启用并保留二次确认、
      进度/取消与成功后刷新切换；`tests/test_fat32_ui.py` 覆盖空盘状态、
      启用规则、确认取消、格式化调用/刷新/切换、只读库与未挂载
- [x] FAT32 `wbfs/` 库写操作（数据层，界面待接线）：
      `add_game()` 按 `particion.tipo == 'fat32'` 分派，ISO 经 `wbfs_file`
      转 `.wbfs`、WBFS 直接校验后复制、WDF 先 `wdf2iso` 再转；统一写入
      `<mount>/wbfs/<title> [IDGAME]/<IDGAME>.wbfs`（wbfs_file `-l d2`），
      目录名在转换后取盘内头标题并做 FAT 安全化，写前预检重复/空间/
      `.wbf1`/4 GiB，失败或取消清理暂存目录；`delete_game()`、
      `rename_title()`、`rename_idgame()`、`extract_game()` 对 FAT32 改走
      文件系统并同步数据库，路径用 `realpath` 限制在 `<mount>/wbfs/` 内；
      `tests/test_fat32_write.py` 用假 `wbfs_file`/`wdf2iso` 覆盖添加、删除、
      重命名、提取、重复、空间不足、坏文件、目标冲突、取消与越界

### P1 — 重要（体验与完整性）

- [x] 列排序、列宽持久化、按分区过滤的状态记忆
- [x] 列表多选（Ctrl/Shift）与批量删除/提取：一次确认、逐条执行、
      当前/总数进度、整体取消与成功/失败/取消汇总
- [x] 列表封面缩略图占位图与加载失败降级
- [x] 添加 ISO/WBFS/WDF（文件选择 + 任务进度）
- [x] RAR/7z 压缩包添加、目录递归添加与克隆全部：菜单/工具栏动作、
      写入可用性规则、解包/扫描/复制进度、取消与成功/跳过/失败汇总，
      克隆结束后刷新并切到目标分区（`tests/test_archive_clone_ui.py`）
- [x] 分区格式化（二次确认，默认禁用）
- [x] 设置对话框覆盖 `preferencias.py` 常用项
- [x] 状态栏显示空间占用与最近同步时间
- [x] 游戏列表右键菜单：复制标题/IDGAME、打开所在分区、WiiTDB 查看与
      常用搜索跳转（URL 走设置模板）
- [x] 设置补齐封面/磁盘图尺寸与 provider、WiiTDB 语言/URL/账号、
      搜索引擎 URL、颜色、RAR 选项与默认封面类型
- [x] 启动应用 `ORDEN_INICIAL` 排序并记住 `idgame_seleccionado`

### P2 — 增强（可延后）

- [x] 批量封面/磁盘图下载与自定义封面管理
- [x] WIITDB XML 导入界面与进度（`qt_app/wiitdb_ui.py`：菜单下载/本地导入、
      后台线程、阶段进度与取消、统计与失败提示、导入后刷新详情）
- [x] Qt 界面简体中文翻译：`qt_app/translations/` 下 `.ts` 源与 `.qm` 运行时，
      `QTranslator` 装载（跟随系统 / English / 简体中文），改语言后提示重启生效
- [ ] 旧 GTK 界面 gettext 中文/西语翻译（与 Qt 翻译各自独立，互不复用 `.po`）
- [ ] CLI 参数与旧 `cli.py` 行为对齐
- [ ] 深色主题、键盘导航、拖放导入

验收通用标准：无异常退出；无 WBFS 硬件时显示空状态；写操作有确认与失败提示；
线程结束后无 QThread 警告；`compileall` 与冒烟脚本通过。

## 6. 测试与打包要求

```bash
# 语法检查
python3 -m compileall -q qt_app wiithon_qt.py

# 重新生成并编译 Qt 翻译（PySide6 自带工具，无需额外依赖）
pyside6-lupdate qt_app/main_window.py qt_app/settings_dialog.py \
    qt_app/models.py qt_app/wiitdb_ui.py -ts qt_app/translations/wiithon_zh_CN.ts
pyside6-lrelease qt_app/translations/wiithon_zh_CN.ts \
    -qm qt_app/translations/wiithon_zh_CN.qm

# 无头启动冒烟（窗口构建 + 刷新线程收敛 + 空状态）
QT_QPA_PLATFORM=offscreen python3 - <<'PY'
import time
from PySide6.QtWidgets import QApplication
from qt_app.main_window import MainWindow
from qt_app.theme import apply_theme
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

# 单元测试（数据层写操作、同步矩阵、任务队列、模型、设置、详情、写操作集成、无头 UI）
QT_QPA_PLATFORM=offscreen python3 -m pytest -q
```

- 测试基座：所有用例集中在仓库根目录 `tests/`（`pytest.ini` 的
  `testpaths = tests`），一次 `pytest` 即可收集。`tests/conftest.py` 把 `HOME`
  指向临时目录，避免读写开发者真实数据库；`util.py` 懒加载 GTK，因此测试
  不再需要 `gi` stub，也不依赖系统 GTK3。缺 `libEGL.so.1` 时安装
  `libegl1 libgl1`（Arch：`mesa`），GTK3 不作为运行前提。


- 场景矩阵：无硬件 / 仅 WBFS / FAT32+WBFS / 无封面 / 空分区 / 只读介质。
  其中前四类已由 `tests/test_repository_sync.py` 用假 detector/wrapper 覆盖，
  运行方式与依赖见 [`docs/TESTING.md`](TESTING.md)。
- 打包：`Makefile` 增加 Qt 入口目标（`run-qt` / `qt-check` / `test`）；
  Arch `PKGBUILD` 已加 `python-pyside6` 并安装 `qt_app/`、`wiithon_qt.py`
  与 `/usr/bin/wiithon-qt`。`debian/control` 仅保留旧 GTK3 入口并标注不再
  积极维护，避免误导。保留旧 GTK 入口直到功能对齐。
- 不在系统上 `sudo` 安装 Python 依赖；开发期使用 `python3 -m venv .venv`。
  运行 PySide6 需要系统图形库 `libEGL.so.1`/`libGL.so.1`
  （Debian/Ubuntu：`libegl1 libgl1`；Arch：`mesa`），与 GTK3 无关。

## 7. Git 分支与 worktree 约定

- 分支：`main`（旧基线）→ `rewrite`（放弃的 Rust 尝试记录）→ `rewrite-qt`（当前）。
- 每个里程碑一个小步提交；提交信息用 `feat(qt):` / `fix(qt):` / `docs:` 前缀。
- 并行开发用 `git worktree add ../wiithon-<task> rewrite-qt`，一个 worktree 一个任务，
  合并前 rebase 到 `rewrite-qt` 最新；禁止 force-push 主分支。
- 删除 Rust 脚手架与 `.bzr` 的提交独立保存；`.git`、`baseline-py3-gtk3` tag 与历史保留。
- 旧 Bazaar 元数据已备份为 `/tmp/wiithon-bzr-backup-20261218-094031.tar.gz`
  （24 MB，含 `.bzr/repository` pack 与 `.bzrignore`，已解包校验与原件一致）。
  **`.bzr` / `.bzrignore` 的删除尚未执行，等待维护者明确确认**；`/tmp` 非持久，
  需要留存请先复制到长期存储。不计划做 bzr→git 历史转换。

## 8. 当前已完成状态

- Rust 计划 `docs/rewrite-plan.md`、其 `.gitignore` 规则已删除并提交。
- `rewrite-qt` 分支从 `rewrite` 切出。
- `qt_app/` 第一版外壳：三栏布局、工具栏/搜索、状态栏、空状态、详情面板、
  后台刷新线程、封面缩略图、WIITDB 元数据展示。
- 已验证：`compileall` 通过；offscreen 冒烟通过（空库场景 + 假数据详情渲染）；
  扫描过程中关闭窗口会延迟关闭，不会销毁运行中的 QThread；截图人工检查布局无裁切。
- UI 增量（`rewrite/ui`）：列排序（标题/ID/大小/分区）、列宽持久化
  （`qt_column_widths`）、分区筛选记忆（`device_seleccionado`）、设置对话框
  （语言/线程/初始排序/打开命令/路径/提示开关，走共享 `preferencias` 表），
  详情面板补“无 WIITDB 元数据”提示与“无封面”占位。
- 数据层增量（`rewrite/data`）：`util` 懒加载 GTK（`import util` 不再加载 `gi`）、
  `config` 副作用开关 `WIITHON_CONFIG_AUTOINIT`、`repository` 事务化写操作
  （重命名标题/IDGAME、删除、添加、提取、格式化）与对应测试。
- 集成（`rewrite/integration`）：四份补丁按序合并，测试统一到根目录 `tests/`
  （`pytest.ini` 的 `testpaths = tests`），无 GTK 依赖、无 xfail；
  `python -m pytest -q` 105 项全部通过；`compileall` 与 offscreen 冒烟通过。
- 写操作接线（`rewrite/mainwindow-write-actions`）：主窗口菜单/工具栏新增
  添加 ISO、提取、重命名、删除、格式化为 WBFS；详情面板三个按钮同步启用。
  添加/提取走 `tasks.TaskManager` + `task_qt.TaskBridge`（`max_workers=1`），
  显示进度、可取消；重命名/删除/格式化在 `QThread` 中调用
  `repository.rename_title`/`rename_idgame`/`delete_game`/`format_partition`，
  失败回显 `RepositoryError`。删除与格式化有确认框（格式化需两次确认），
  写操作期间互斥并禁用刷新，完成后刷新列表并按设备+IDGAME（或原行号）
  恢复选择；FAT32 `wbfs/` 目录分区仍只读。`tests/test_write_actions.py`
  覆盖启用规则、确认取消、进度/取消、成功刷新与失败路径；当时
  `python -m pytest -q` 160 项全部通过。
- 数据层 P0 预检接线（`rewrite/ui-precheck`）：添加前对每个文件调用
  `repository.check_add_image()`，重复游戏、同一批次重复文件、坏镜像/非 Wii
  与文件缺失会汇总提示并跳过，不再等外部工具报错；提取前用
  `repository.extract_target()` 按 `FORMATO_WBFS_SALIDA` 计算真实目标路径，
  处理已存在确认、空间不足、目录不可写、FAT 4 GiB 单文件限制与不可预测的
  WBFS 布局，成功后状态栏显示该路径。`repository.py` 公开 API 未改动；
  新增 `tests/test_ui_precheck.py` 覆盖预检拒绝/重复跳过/提取目标不可写/已存在/
  成功路径提示；当时 `python -m pytest -q` 202 项全部通过。
- 已知样例限制：拖放导入、CLI 完全对齐等尚未接入 Qt（见第 5 节 P2）。

- 翻译增量（`rewrite/i18n-zh-cn`）：`qt_app/i18n.py` 按 `APPLICATION_LANGUAGE`
  装载 `QTranslator`（`system` 跟随桌面 locale，`en` 用源文案，`zh_CN` 用
  `qt_app/translations/wiithon_zh_CN.qm`），同时装载 Qt 自带的 `qtbase_zh_CN`
  以本地化标准按钮；设置对话框语言项接入该逻辑并在语言变化后提示重启。
  覆盖主窗口、菜单/工具栏、搜索、空状态、列表表头、详情面板、设置与关于、刷新
  失败提示；写操作新增的菜单、确认框、进度与错误文案也已补入 `.ts`/`.qm`。
  `tests/test_i18n.py` 校验 `.qm` 可被 `QTranslator` 加载、`.ts` 无
  未完成条目、zh_CN 下关键文案与英文回退。GTK 界面与 `po/` 未改动。

- CI 与打包测试增量（`rewrite/ci-p0`）：新增独立 `.github/workflows/ci.yml`，
  push/PR 到 `main` 时安装 Python、PySide6、SQLAlchemy、pytest 与
  `libegl1`/`libgl1`，执行 `QT_QPA_PLATFORM=offscreen python -m pytest -q`；
  发布 workflow 未混入。新增 `tests/test_packaging_layout.py`，解析 Arch
  PKGBUILD 的翻译安装规则并模拟 `install` 布局，锁住
  `qt_app/translations/*.qm` 的运行时相对路径。新增
  `docs/ACCEPTANCE-hardware.md`，供发布前在真实 WBFS/FAT32 介质上人工执行。

- 写操作取消接线（`rewrite/mainwindow-cancel`）：重命名/删除/格式化不再静默
  等待，调用 `repository.rename_title`/`rename_idgame`/`delete_game`/
  `format_partition` 时传入 `threading.Event`，并用忙碌进度对话框展示当前
  动作、提供 Cancel 按钮；点取消只置事件，由后台线程收敛。`WriteWorker` 把
  `RepositoryCancelled` 单独上报，窗口提示“Operation cancelled”而不弹错误框，
  随后强制 `refresh_library`（内部 `sync_library` 重新检测分区类型，覆盖
  格式化被中断的情况），并在线程结束后恢复写锁与动作启用状态。删除/格式化
  的原有确认框不变。`tests/test_write_actions.py` 新增取消按钮触发事件、
  `RepositoryCancelled` 分支、取消后刷新与格式化取消恢复状态三类用例，并补
  正常路径断言（事件未触发、进度框关闭）；当时 `python -m pytest -q` 205 项
  全部通过。

- 批量操作增量（`rewrite/batch-actions`）：游戏列表改为 Ctrl/Shift 多选
  （`ExtendedSelection`），详情面板单选保持原样，多选时显示数量、总大小与
  分区汇总并禁用重命名；批量删除只弹一次确认（含数量与前几条标题），按
  DELETE 任务逐条执行，完成后刷新并恢复首个原始行号；批量提取共用一个目标
  目录与输出格式，先按 `repository.extract_target()` 预检，已存在文件一次性
  确认覆盖，进度显示“当前/总数”，取消按钮停止整批，结束汇总成功、失败、
  取消数量。FAT32 只读 `wbfs/` 分区仍禁用，写操作期间动作互斥，单条操作
  路径未改动。新增 `tests/test_batch_actions.py` 覆盖多选状态、批量删除
  确认/取消、批量提取进度/整体取消/部分失败/覆盖确认；zh_CN 同步新增文案；
  当前 `python -m pytest -q` 249 项全部通过。

- 克隆/转换接线（`rewrite/clone-convert-ui`）：菜单与工具栏新增“Clone 1:1…”
  与“Convert image…”。克隆只对单个 WBFS 分区上的游戏启用，且必须存在另一个
  WBFS 目标分区、`config.WBFS_APP` 可执行；目标用列表选择（设备、卷标、
  剩余空间），先调用 `repository.clone_target()` 检查分区类型、同分区、
  目标已有同一 IDGAME 与剩余空间，再确认复制量后经 `WriteWorker` 调用
  `repository.clone_game()`，进度框显示工具输出的百分比并支持取消；
  成功后按 `CloneResult.refresh_device` 把侧栏切到目标分区并刷新、恢复克隆
  游戏的选中。转换先选镜像，再按 `CONVERT_FORMATS`（ISO→WBFS/WDF、
  WBFS→ISO、WDF→ISO）给出输出格式，选目录后用
  `repository.convert_target()` 预检工具缺失、不支持的格式对、已存在输出、
  FAT 4 GiB 限制与剩余空间；已存在时确认覆盖后以 `overwrite=True` 重算，
  成功后弹出 `ConvertResult.path` 实际输出路径。两个动作与任务队列、刷新、
  其他写操作互斥，FAT32 只读 `wbfs/` 分区仍禁用。新增
  `tests/test_clone_convert_ui.py` 覆盖动作启用规则、目标/格式选择、
  确认与取消、覆盖确认、进度与取消、目标分区刷新、预检/执行失败提示与成功
  路径回显；zh_CN 同步新增 20 条文案；当时 `python -m pytest -q` 274 项
  全部通过。

- P1 界面补齐（`rewrite/ui-p1`）：状态栏新增当前分区/全部分区的已用、总量、
  剩余空间，`qt_last_sync` 记录并显示最近同步时间，多选时显示游戏数量与总
  大小，空状态显示“未检测到分区”；游戏列表右键菜单提供复制标题/IDGAME、
  打开所在分区（FAT32 的 `wbfs/` 挂载点或 `/proc/mounts` 中的挂载点，未挂载
  时禁用）、WiiTDB 查看（仅本地有元数据时启用）以及 Google/Wikipedia/
  YouTube/IGN/GameSpot/VGChartz 搜索（模板与打开命令走 `preferencias`）；
  设置对话框新增封面/磁盘图尺寸与 provider、默认封面/光盘类型、WIITDB
  语言/URL/账号、六个搜索模板、分区颜色与 RAR 选项，全部沿用
  `get_preference`/`set_preference`，`qt_app/repository.py` 未改动；启动时按
  `ORDEN_INICIAL` 排序（`F` 按 WiiTDB 最新发售日、`N` 按标题），并记住
  `idgame_seleccionado` 供下次启动恢复选择。新增
  `tests/test_status_bar.py`、`tests/test_context_menu.py`、
  `tests/test_settings_p1.py`、`tests/test_startup_order.py`；zh_CN 同步新增
  46 条文案；当时 `python -m pytest -q` 348 项通过、1 项跳过（无 `makepkg`）。

- AUR 元数据同步（`rewrite/packaging-srcinfo`）：`packaging/arch/.SRCINFO`
  按当前 PKGBUILD 重新生成，补上 `pyside6`、`systemd` 依赖，去掉已不存在的
  `udev`，更新 `pkgdesc`/`url`，并保留 `install`、`options` 与空的
  `source`/`sha256sums`。新增 `packaging/arch/make-srcinfo.py`（无 `makepkg`
  时按 pacman 字段顺序生成）与 `tests/test_srcinfo.py`（PKGBUILD 漂移校验、
  依赖断言、`makepkg` 可用时的真实输出比对）。

- 空 FAT32 识别（`rewrite/fat32-detect`）：`detect_partitions()` 在原有 WBFS
  检测与 `wbfs/` 目录扫描之后，追加 `detect_fat32_partitions()`，把所有可移动
  FAT32 分区（包括没有 `wbfs/` 的空盘）作为 `kind='fat32'` 返回，带
  `mount_point`、已用/剩余/总量和 `has_wbfs_library`；同一设备按 device 去重，
  已有 `wbfs/` 库的记录只出现一次。数据来源为
  `wiithon_autodetectar_fat32.sh`（设备与 udev 厂商名）与 `/proc/mounts`
  （挂载点、文件系统、`shutil.disk_usage` 空间）的并集，脚本失败或
  `blkid`/`file`/`df` 缺失时回退到挂载表，不再误判为“无分区”。过滤规则：
  `/`、`/boot*` 一律排除（EFI 分区是 FAT32）；`/run/media`、`/media`、`/mnt`
  下的挂载视为可移动介质（即使 USB-SATA 桥报 `removable=0`）；其他位置仅接受
  sysfs `removable=1` 的设备；未挂载设备仅在 sysfs 标记为可移动时列出。
  `load_partitions()` 会从挂载表补回 `mount_point`/`has_wbfs_library`（旧
  `particion` 表无这两列）。脚本侧改为 FAT 判定时依次尝试 blkid、file、
  挂载表，`df` 使用 `LC_ALL=C df -P --` 并精确匹配设备名，跳过 loop/ram，
  `/proc` 路径可用 `WIITHON_PROC_PARTITIONS`/`WIITHON_PROC_MOUNTS` 覆盖以便
  无硬件测试。新增 `tests/test_fat32_detect.py`（17 项）；当时
  `qt_app/main_window.py` 未改动，界面接线由下一步 `rewrite/fat32-ui` 完成。

- 空 FAT32 界面接线（`rewrite/fat32-ui`）：侧栏按 `detect_partitions()` 的
  `kind`/`mount_point`/`has_wbfs_library` 区分三种 FAT32 状态——空 FAT32 显示
  “Empty FAT32”并可选中；已有 `wbfs/` 库显示
  “FAT32 (wbfs library, read-only)”，添加/删除/重命名/提取/克隆继续禁用；
  未挂载 FAT32 显示“FAT32 (not mounted)”且条目不可选。选中空 FAT32 时上述
  动作全部禁用；“Format as WBFS…”只在已挂载 FAT32 上启用（空盘与已有库都可
  格式化），确认框明确提示会清空整个分区，并保留第二次确认；格式化继续使用
  `_start_write` 的进度框与 Cancel，成功后把 `device_seleccionado` 指向该设备、
  刷新并切到新的 WBFS 分区。新增 `tests/test_fat32_ui.py`（8 项），既有 FAT32
  测试夹具补 `mount_point`/`has_wbfs_library`；zh_CN 新增 6 条文案；当前
  `QT_QPA_PLATFORM=offscreen python -m pytest -q` 356 项通过、1 项跳过
  （无 `makepkg`）。

- FAT32 `wbfs/` 库写操作数据层（`rewrite/fat32-write`，基线 `main`
  `855289b`）：`add_game()` 依据 `particion.tipo` 分派到 `_fat32_add_game()`，
  ISO 用 `wbfs_file -0 -x 0 … convert`、WBFS 校验后复制、WDF 先 `wdf2iso`
  再转，统一落在 `<mount>/wbfs/<title> [IDGAME]/<IDGAME>.wbfs`；目录标题在
  转换后取盘内头并做 FAT 安全化（非法字符与 `_` → 空格，保证重扫稳定），
  写前预检重复 IDGAME（数据库与磁盘）、目标目录冲突、空间、`.wbf1` 分卷与
  4 GiB；失败或取消会清理暂存目录并回滚数据库。`delete_game()`、
  `rename_title()`、`rename_idgame()`、`extract_game()` 对 FAT32 改走文件系统
  （删除含 `.wbf1` 兄弟文件与空目录、重命名目录/文件并同步数据库、ISO 经
  `wbfs_file` 提取、WBFS 复制），所有路径用 `realpath` 限制在
  `<mount>/wbfs/` 内；深于一级的目录、共享目录、歧义匹配与 `.wbf1` 都明确
  报错。新增 `tests/test_fat32_write.py`（33 项），全量 488 项通过、1 项跳过
  （无 `makepkg`）。`qt_app/main_window.py` 未改动，界面仍把 FAT32 库当只读，
  接线是下一步。

- 封面接线（`rewrite/covers-ui`）：`qt_app/covers.py` 增加 3D 封面与自定义
  光盘图两种 kind、`CoverCache.store()`（本地替换复用同一套签名校验与原子
  写入），并保持旧的 front/back/disc 自定义 provider 映射兼容。新增
  `qt_app/cover_ui.py`：把 `preferencias` 的 `COVER_PROVIDER`、`IDIOMA_CARATULAS`、
  `WIDTH/HEIGHT_COVERS/DISCS`、`tipo_caratula`、`tipo_disc_art`、
  `mostrar_caratulas` 与 `ruta_cache_caratulas` 映射为 `CoverRequest`；列表
  优先读缓存，缺失时画占位图并由 `QThreadPool` 后台加载（不阻塞 UI），
  关闭缩略图开关后不再自动请求；详情面板显示封面/光盘图并标注
  已缓存/缺失/加载失败，提供下载、替换（本地 PNG/JPEG）、删除缓存按钮；
  右键菜单新增下载封面/光盘图与删除本地封面。批量下载（选中/全部）走
  `TaskManager` 的新 `JobKind.COVER` 与 `Task.handler`，按条计数进度、
  支持整批取消并汇总成功/失败/取消；失败项在状态栏与错误框中列出
  IDGAME 与图片类型。新增 `tests/test_covers_ui.py`（缓存命中、占位图后
  台加载、开关、失败状态、下载/替换/删除、批量部分失败、取消、设置生效、
  自定义 provider 与右键菜单）。zh_CN 同步新增 36 条文案；当前
  `QT_QPA_PLATFORM=offscreen python -m pytest -q` 403 项通过、1 项跳过
  （无 `makepkg`）。

- WIITDB 导入接线（`rewrite/wiitdb-ui`，基线 `main` `c46c0da`）：新增
  `qt_app/wiitdb_ui.py`，把已有的 `qt_app/wiitdb_import.py` 接到界面。
  “WiiTDB”菜单提供“从 GameTDB 更新 WIITDB”和“导入本地 WIITDB zip/XML…”；
  下载读取设置里的 `URL_ZIP_WIITDB`、`LANG_PRINCIPAL`、`LANG_SECUNDARIO` 与
  新增的 `PROXY_WIITDB`，本地导入使用主/辅语言；两者都可在筛选对话框里改为
  保存全部语言，并可选 `NTSC-U`/`PAL`/`NTSC-J`/`NTSC-K` 区域。下载/导入在
  `QThread` 中执行，按 `download`/`retry`/`extract`/`validate`/`import`/`commit`
  阶段显示进度并支持取消；完成后弹出新增/更新/跳过/失败统计（含目录版本与
  前几条错误），失败弹出错误文本，取消只显示状态栏提示。导入成功后重新读取
  当前选中游戏的详情元数据。设置页新增“HTTP 代理（可选）”，并明确说明
  下载/导入不需要账号，`USER_WIITDB`/`PASS_WIITDB` 仅供旧版 WiiTDB 编辑器。
  新增 `tests/test_wiitdb_ui.py`（14 项：纯函数、worker 下载/取消/失败/本地导入、
  统计弹窗、失败弹窗、下载取消、设置消费、文件选择、菜单动作、代理持久化），
  另有 `test_no_gtk_in_qt.py` 对新增文件的自动扫描 1 项；
  zh_CN 同步新增 42 条文案；当时
  `QT_QPA_PLATFORM=offscreen python -m pytest -q` 441 项通过、1 项跳过
  （无 `makepkg`）。

- 压缩包/目录添加与克隆全部接线（`rewrite/rar-clone-ui`，基线 `main`
  `d078df0`）：文件菜单与工具栏新增“添加压缩包…/添加目录…”，文件菜单新增
  “克隆全部游戏…”。压缩包通过 `repository.rar_add_task()` 进入任务队列，
  解包百分比与逐镜像“Adding …”阶段共用进度框并可取消；目录由
  `repository.scan_add_directory()` 递归收集 ISO/WBFS/WDF 与 RAR/7z，
  镜像先走 `check_add_image()` 预检，压缩包再走 `rar_add_task()`，进度显示
  当前/总数。克隆全部以当前 WBFS 分区为源、另一个 WBFS 分区为目标，先
  `repository.clone_all_target()` 预检分区类型、同分区、目标已有 IDGAME 与
  剩余空间，确认后由 `repository.clone_all_task()` 执行，进度按“当前/总数”
  显示，结束后汇总成功/跳过/失败并刷新、切换并选中目标分区。三个动作都要求
  可写 WBFS 分区（克隆全部还需另一个 WBFS 目标与 `config.WBFS_APP`），与
  现有写操作互斥，FAT32 只读 `wbfs/` 库继续禁用。任务层 `Task.result`
  保留 `ArchiveAddResult`/`CloneAllResult` 供汇总使用；新增
  `tests/test_archive_clone_ui.py`（14 项：启用规则、压缩包添加/取消/缺少
  解包工具、目录递归与重复/坏镜像汇总、目录取消、克隆全部确认/取消/部分
  失败/预检失败/刷新切换）；zh_CN 同步新增 34 条文案；当前
  `QT_QPA_PLATFORM=offscreen python -m pytest -q` 455 项通过、1 项跳过
  （无 `makepkg`）。

## 9. 已知风险

- `config` 导入副作用已由 `WIITHON_CONFIG_AUTOINIT` 开关收敛：Qt 入口设为 0，
  只创建目录、不删除旧库、不复制封面；旧 GTK 入口保持原行为。
  Qt 进程与旧 GTK 进程若同时运行，仍可能互相删除旧版本 DB（旧入口默认开关为开）。
- `repository.sync_library()` 只在检测到分区时裁剪数据库；分区存在而
  `wiithon_wrapper ls` 失败时不会清空游戏，只更新空间数据——已由
  `tests/test_repository_sync.py` 的 `ls` 失败用例覆盖。
- 检测脚本 `wiithon_autodetectar*.sh` 不再把 wrapper 写死为
  `/usr/share/wiithon/wiithon_wrapper`：优先用 `WIITHON_WRAPPER`（Qt 侧传
  `config.WBFS_APP`），其次脚本同目录，最后才是系统安装路径。`df` 失败时分区的
  三个空间字段输出为 `0.0;@;0.0;@;0.0`，Qt 侧也接受缺字段的记录，避免把“有分区
  但读不到”当成“无分区”。
- FAT32 分区的 `wbfs/` 目录布局（`<挂载点>/wbfs/<游戏>/*.wbfs`，USB Loader
  风格）由 `repository.detect_wbfs_folders()` 走挂载表识别并扫描目录入库，不经过
  shell，空格/中文/单引号/括号都安全；数据层写操作已支持该布局（添加/删除/
  重命名/提取），但 Qt 界面尚未接线，仍把 FAT32 库当只读。
- 空 FAT32 识别只覆盖 FAT12/16/32（Linux 的 `vfat`/`msdos`/`fat`）；exFAT、NTFS
  不算 FAT32，不会作为格式化目标列出。`wiithon_autodetectar_fat32.sh` 只按
  `/proc/partitions` 枚举，容器/无 `/proc/partitions` 时依赖挂载表回退；未挂载且
  sysfs 不可用（无 `removable` 标志）的设备无法确认是否可移动，会被跳过。
- `Juego`/`Particion` 构造器依赖 `;@;` 分隔的 3/7 字段，字段缺失靠异常兜底；
  上游工具输出格式变化会静默跳过。
- `wiitdb_schema` 使用 SQLAlchemy 2.0 的 legacy `session.query` API；升级需评估。
- ~~`util.py` 顶层 `from gi_compat import gtk`~~ 已修复：GTK 改为懒加载，
  `import util` / `qt_app.repository` 在无 PyGObject 的主机上可用，
  `tests/test_no_gtk_in_qt.py` 已验证（不再 xfail）。
- Qt 层刻意不导入 `core.py`，写操作落地时需把相关逻辑重写到 `repository`
  或拆分 `core` 的 GTK 依赖，避免直接复用。
- 跨线程数据库访问依赖“每线程独立 session”约定；CI 只跑无头测试，真实 USB
  热插拔、I/O 失败与格式化破坏性场景仍需按 `docs/ACCEPTANCE-hardware.md`
  人工验收。
- ~~`packaging/arch/.SRCINFO` 仍是旧 GTK 版本的元数据（未含 `pyside6`）~~ 已同步：
  现在与 PKGBUILD 一致（`pyside6`、`systemd`、新 `url`/`pkgdesc`、`install`、
  `options`；`source`/`sha256sums` 仍为空）。没有 `makepkg` 的环境用
  `python3 packaging/arch/make-srcinfo.py --write` 重新生成，Arch 上仍以
  `makepkg --printsrcinfo > .SRCINFO` 为准；`tests/test_srcinfo.py` 校验两者
  同步，并在 `makepkg` 可用时比对其真实输出。
- 安装布局测试只模拟 `install` 规则，不等于 `makepkg` 实体安装；发布前仍需在
  Arch 环境实际安装包，并确认 `QTranslator` 能加载安装后的
  `/usr/share/wiithon/qt_app/translations/*.qm`。
