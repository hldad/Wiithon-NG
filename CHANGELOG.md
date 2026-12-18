## [0.2] - 2026-12-18

### Added

- 全量更名为 **Wiithon-NG**：产品名、窗口标题、About、菜单、状态栏、错误文案、
  简体中文翻译与 README/docs 统一使用新名称。
- 新增 GNU GPL v3 许可证全文 [LICENSE](LICENSE)，并在 README 增加
  Acknowledgements，说明项目基于 Wiithon（<https://launchpad.net/wiithon>）并感谢
  原作者与贡献者。
- 版本重置为 `0.2`（`doc/REVISION` = `1`），`doc/VERSION` 仅保留 `0.2` 映射。

### Changed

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

### Removed

- 移除旧目录、旧数据库与旧配置的迁移/清理逻辑，不保留旧路径兼容。
- 移除 CHANGELOG 中旧的 1.x 条目（旧发布已删除）。

### 能力摘要

- PySide6 三栏主界面：分区栏、游戏列表（搜索/排序/多选/封面缩略图）、详情面板、
  状态栏与空状态；后台刷新与任务进度/取消。
- WBFS 与 FAT32 `wbfs/` 库读写：添加、删除、重命名标题/IDGAME、提取、格式化、
  1:1 克隆、克隆全部、ISO ↔ WBFS/WDF 转换、RAR/7z 压缩包与目录递归导入。
- 元数据与封面：GameTDB 封面/光盘图、WIITDB 在线下载与本地导入、设置对话框、
  简体中文界面与翻译。
- 测试：`QT_QPA_PLATFORM=offscreen pytest -q` 预期 488 passed, 1 skipped。
