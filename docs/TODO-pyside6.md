# Wiithon-NG — PySide6 重写交接 TODO

> 决策：放弃 Rust/GTK4 方案，改用 Python 3 + PySide6 重写**界面层**；
> 业务层（`config` / `core` / `trabajo` / `util` / `wiitdb_schema`）尽量复用。
> 旧 GTK3 界面（`gui.py`）保留作行为参考，不再新增功能。
> `wiithon_ng.py` 是默认入口，主流程不依赖 GTK。

## 0. 当前状态（0.2）

- 基线：`main` `59c021b`，版本 `0.2`（`doc/REVISION` 1）；全量更名为 Wiithon-NG。
- 测试：`QT_QPA_PLATFORM=offscreen python3 -m pytest -q`
  → **488 passed, 1 skipped**（跳过项为环境无 `makepkg`）。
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

## 3. 模块拆分（0.2）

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

- 测试基座：所有用例集中在仓库根目录 `tests/`（`pytest.ini` 的
  `testpaths = tests`）。`tests/conftest.py` 把 `HOME` 指向临时目录，避免读写
  开发者真实数据库；`util.py` 懒加载 GTK，因此测试不需要 `gi` stub，也不依赖
  系统 GTK3。缺 `libEGL.so.1` 时安装 `libegl1 libgl1`（Arch：`mesa`）。
- 当前预期：**488 passed, 1 skipped**（无 `makepkg`）。`tests/test_srcinfo.py`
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
- 检测脚本 `wiithon_autodetectar*.sh` 优先用 `WIITHON_NG_WRAPPER`（Qt 侧传
  `config.WBFS_APP`），其次脚本同目录，最后才是系统安装路径；`df` 失败时空间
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
