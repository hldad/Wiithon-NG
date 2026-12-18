# Wiithon — PySide6 重写 TODO

> 放弃 Rust/GTK4 方案。目标是用 Python 3 + PySide6 重写界面层，
> 业务层（`config` / `core` / `trabajo` / `util` / `wiitdb_schema`）尽量原样复用。
> 旧 GTK3 界面（`gui.py`）保留作参考，不再新增功能。

## 目标

- 一个能启动、能浏览 WBFS 分区与游戏库的现代桌面应用外壳。
- 新界面代码与旧 GTK 代码解耦：Qt 层只依赖业务层，不 `import` GTK。
- 保持可增量交付：每一步都可运行、可回滚。
- 无 WBFS 硬件时必须有清晰空状态，绝不崩溃、不误删数据库内容。

## 现代 UI 方向

- 三栏布局：左侧分区导航，中间游戏列表 + 搜索，右侧详情面板。
- 克制的浅色主题（indigo 强调色、圆角、细边框、留白），等宽数字对齐。
- 列表即主视图：表头可排序、行密度适中、封面缩略图作为行图标。
- 所有耗时操作（扫描分区、读游戏列表）走后台线程，UI 不阻塞。
- 状态栏常驻：分区数 / 游戏数 / 数据库版本 / 当前操作。
- 文案用英文 msgid，后续接 gettext；中文/西语翻译属于 M5。

## 里程碑

### M1 界面外壳（PySide6）

- [x] 新建 `rewrite-qt` 分支，删除 Rust 计划与脚手架
- [x] `docs/TODO-pyside6.md`
- [ ] `qt_app/` 包：`app.py` 入口、`main_window.py`、`repository.py`、`models.py`、`theme.py`
- [ ] 主窗口：工具栏 + 搜索框、左分区栏、中列表、右详情、状态栏
- [ ] 从 `wiitdb_schema` / `config` 读分区与游戏；封面路径复用 `core` 的目录规则
- [ ] 无分区空状态页 + 重新扫描按钮
- [ ] 后台线程刷新，期间显示忙碌指示
- [ ] `compileall` + `QT_QPA_PLATFORM=offscreen` 启动冒烟测试

### M2 游戏列表能力

- [ ] 搜索过滤（标题 / IDGAME，大小写不敏感）
- [ ] 排序、列宽记忆、按分区过滤
- [ ] 选中项联动详情面板（含 WIITDB 元数据：地区、厂商、发售日、人数）
- [ ] 列表封面缩略图缓存，缺失时用占位图
- [ ] 多选与批量操作入口

### M3 核心游戏操作

- [ ] 重命名标题 / IDGAME（`core.renombrarNOMBRE` / `renombrarIDGAME`）
- [ ] 删除游戏（带确认对话框）
- [ ] 提取为 ISO / WBFS / WDF（进度反馈，走 `core.extraerJuego`）
- [ ] 添加 ISO/WBFS/WDF（文件选择器 + `core.anadirISO`）
- [ ] 分区格式化（危险操作，二次确认）

### M4 封面、磁盘图与 WIITDB

- [ ] 单张/批量下载封面与磁盘图
- [ ] 自定义封面/磁盘图导入与删除
- [ ] WIITDB XML 导入界面与进度
- [ ] 封面缺失占位与加载失败降级

### M5 设置、国际化与兼容

- [ ] 设置对话框覆盖 `preferencias.py` 的常用项（语言、颜色、封面尺寸、提供商）
- [ ] gettext 接入，补中文与西语翻译
- [ ] 命令行参数与旧 `cli.py` 行为对齐
- [ ] 迁移/兼容旧 `~/.wiithon` 配置

### M6 打包与发布

- [ ] `Makefile` 增加 Qt 入口目标
- [ ] debian / Arch 包依赖改为 PySide6
- [ ] 桌面文件、图标、AppStream 元数据
- [ ] 回归测试清单（无硬件 / WBFS / FAT32 三种场景）

## 技术约定

- 入口：`./wiithon_qt.py`（开发期可直接运行；安装版由打包脚本处理）。
- Qt 层禁止 `from gi_compat import ...`；需要 GTK 的逻辑留在旧界面。
- 数据库访问统一走 `qt_app/repository.py`，每线程独立 session，返回纯 dataclass。
- 写操作前先确认；批量写操作必须可取消、可回滚。
- 冒烟测试命令：

```bash
python3 -m compileall -q qt_app wiithon_qt.py
QT_QPA_PLATFORM=offscreen python3 - <<'PY'
from PySide6.QtWidgets import QApplication
from qt_app.main_window import MainWindow
app = QApplication([])
w = MainWindow()
w.show()
app.processEvents()
print("smoke ok:", w.windowTitle())
PY
```
