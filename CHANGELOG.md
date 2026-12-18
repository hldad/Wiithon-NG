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
