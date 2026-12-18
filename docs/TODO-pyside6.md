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
| `qt_app/repository.py` | 数据访问：分区/游戏/WIITDB 元数据读取，检测与同步，返回 dataclass |
| `qt_app/theme.py` | QSS 主题与字体 |
| `qt_app/settings_dialog.py` | 设置对话框，读写共享 `preferencias` 表 |
| `qt_app/tests/` | 无头单元测试与最小 `gi` stub（仅测试使用） |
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
- [x] 游戏搜索过滤（标题 / IDGAME，大小写不敏感）——模型已支持，补测试
- [x] 选中列表项联动详情（当前已联动，验收需覆盖无元数据、无封面两种情况）
- [ ] 重命名标题 / IDGAME，删除游戏（确认框 + 错误回显）
- [ ] 提取 ISO/WBFS/WDF，结束后刷新列表
- [ ] 打包依赖补 PySide6，安装后可启动

### P1 — 重要（体验与完整性）

- [x] 列排序、列宽持久化、按分区过滤的状态记忆
- [ ] 列表封面缩略图占位图与加载失败降级
- [ ] 添加 ISO/WBFS/WDF（文件选择 + 任务进度）
- [ ] 分区格式化（二次确认，默认禁用）
- [x] 设置对话框覆盖 `preferencias.py` 常用项
- [ ] 状态栏显示空间占用与最近同步时间

### P2 — 增强（可延后）

- [ ] 批量封面/磁盘图下载与自定义封面管理
- [ ] WIITDB XML 导入界面与进度
- [ ] gettext 中文/西语翻译
- [ ] CLI 参数与旧 `cli.py` 行为对齐
- [ ] 深色主题、键盘导航、拖放导入

验收通用标准：无异常退出；无 WBFS 硬件时显示空状态；写操作有确认与失败提示；
线程结束后无 QThread 警告；`compileall` 与冒烟脚本通过。

## 6. 测试与打包要求

```bash
# 语法检查
python3 -m compileall -q qt_app wiithon_qt.py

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

# 单元测试（搜索过滤、详情空态、列宽/分区记忆、设置持久化）
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s qt_app/tests -t . -v
```

- 测试基座：`qt_app/tests/support.py` 注入最小 `gi` stub 并把 `HOME` 指向临时目录，
  避免依赖系统 GTK，也不会读写开发者真实数据库。仅测试使用，产品代码不导入 `gi`。


- 场景矩阵：无硬件 / 仅 WBFS / FAT32+WBFS / 无封面 / 空分区 / 只读介质。
- 打包：`Makefile` 增加 Qt 入口目标；debian 与 Arch 依赖加 `python3-pyside6`
  （具体包名按发行版核对），保留旧 GTK 入口直到功能对齐。
- 不在系统上 `sudo` 安装依赖；开发期使用 `python3 -m venv .venv`（当前环境
  已全局具备 PySide6 6.12.1）。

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
  详情面板补“无 WIITDB 元数据”提示与“无封面”占位；`qt_app/tests/` 24 项测试通过。
- 已知样例限制：添加/提取/重命名/删除仍为禁用占位；无写操作。

## 9. 已知风险

- `config` 导入即产生副作用：删除旧版本数据库文件、创建目录、复制内置封面。
  Qt 进程与旧 GTK 进程若同时运行，可能互相删除旧版本 DB。
- `repository.sync_library()` 只在检测到分区时裁剪数据库；但分区存在而
  `wiithon_wrapper ls` 失败时不会清空游戏，只更新空间数据——需补回归测试。
- 检测脚本 `wiithon_autodetectar*.sh` 中 wrapper 路径硬编码为
  `/usr/share/wiithon/wiithon_wrapper`，从仓库直接运行无法探测。
- `Juego`/`Particion` 构造器依赖 `;@;` 分隔的 3/7 字段，字段缺失靠异常兜底；
  上游工具输出格式变化会静默跳过。
- `wiitdb_schema` 使用 SQLAlchemy 2.0 的 legacy `session.query` API；升级需评估。
- `util.py` 顶层仍 `from gi_compat import gtk`，无 GTK 环境直接运行 `wiithon_qt.py`
  会因缺少 `gi` 失败；当前测试用最小 stub 规避，根治需业务层解耦（A 号负责）。
- Qt 层刻意不导入 `core.py`，写操作落地时需把相关逻辑重写到 `repository`
  或拆分 `core` 的 GTK 依赖，避免直接复用。
- PySide6 未纳入打包依赖与 CI；跨线程数据库访问依赖“每线程独立 session”约定。
