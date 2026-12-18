# Changelog

本文件记录 Wiithon 自 PySide6 重写以来的版本变更，最新版本在最上面。
1.31 之前的历史见 [`doc/CHANGELOG`](doc/CHANGELOG)（西语，0.95–1.1）。

## 格式约定

- 版本号与 Git tag 对应：tag `v1.36` ↔ 本文件 `## [1.36]`。
- 每个版本固定使用四个小节，没有内容就省略该小节：
  - `Added`（新增）
  - `Changed`（变更）
  - `Fixed`（修复）
  - `Removed`（移除）
- 条目以动词开头、面向使用者描述结果；内部重构归入 `Changed`。
- 日期使用 `YYYY-MM-DD`，取该版本 tag 的提交日期。
- 发布时 GitHub Release 正文由 `.github/workflows/build-packages.yml` 从本文件
  对应版本段落自动提取，因此**发版前必须先补好本节**。

## [1.36] - 2026-12-18

### Added

- FAT32 `wbfs/` 库写操作（数据层）：`add_game()` 按分区类型分派，ISO 经
  `wbfs_file` 转 `.wbfs`、WBFS 校验后复制、WDF 先 `wdf2iso` 再转，统一写入
  `<mount>/wbfs/<title> [IDGAME]/<IDGAME>.wbfs`。
- FAT32 库的删除、重命名标题/IDGAME、提取改走文件系统并同步数据库，路径用
  `realpath` 限制在 `<mount>/wbfs/` 内；失败或取消会清理暂存目录并回滚数据库。
- 新增 `tests/test_fat32_write.py`（33 项），用假 `wbfs_file`/`wdf2iso` 覆盖
  添加、删除、重命名、提取、重复、空间不足、坏文件、目标冲突、取消与越界。

### Changed

- 写前预检扩展到 FAT32：重复 IDGAME（数据库与磁盘）、目标目录冲突、剩余空间、
  `.wbf1` 分卷与 4 GiB 单文件限制。

### Fixed

- 修正 FAT32 目录标题：转换后取盘内头标题并做 FAT 安全化，保证重扫结果稳定。

## [1.35] - 2026-12-18

### Added

- 界面接入 RAR/7z 压缩包添加、目录递归添加与“克隆全部游戏”：菜单/工具栏动作、
  写入可用性规则、解包/扫描/复制进度、取消与成功/跳过/失败汇总。
- 克隆结束后自动刷新并切换到目标分区；任务层保留
  `ArchiveAddResult`/`CloneAllResult` 供汇总使用。
- 新增 `tests/test_archive_clone_ui.py`（14 项）。
- zh_CN 目录补充压缩包与克隆全部相关文案。

## [1.34] - 2026-12-18

### Added

- WIITDB 下载/本地导入接入界面：菜单项、语言与区域筛选、`download`/`retry`/
  `extract`/`validate`/`import`/`commit` 阶段进度、取消、导入统计与失败提示。
- RAR/7z 压缩包导入与“克隆全部”批量 API（`repository.rar_add_task()`、
  `clone_all_task()`），并预检目标分区、已有 IDGAME 与剩余空间。
- 设置页新增 HTTP 代理（`PROXY_WIITDB`）。
- 新增 `tests/test_wiitdb_ui.py`（14 项）与 `tests/wbfs_stub.py`。
- zh_CN 目录补充 WIITDB 导入界面文案。

## [1.33] - 2026-12-18

### Added

- 空 FAT32 分区识别：`detect_fat32_partitions()` 合并检测脚本与挂载表，返回
  设备、挂载点、已用/剩余/总量与 `has_wbfs_library`；侧栏区分空 FAT32、
  FAT32 `wbfs/` 只读库与未挂载设备。
- 添加/提取预检：重复游戏、同批次重复文件、坏镜像/非 Wii、缺失文件，以及
  提取目标的已存在、空间不足、不可写与 FAT 4 GiB 限制。
- 列表多选（Ctrl/Shift）与批量删除/提取：一次确认、逐条执行、当前/总数进度、
  整体取消与成功/失败/取消汇总。
- 1:1 克隆与镜像转换（ISO ↔ WBFS/WDF）：目标选择、预检、进度、取消与结果路径回显。
- 封面/光盘图：front/back/disc/3D/自定义类型缓存、列表缩略图与占位图、详情面板
  下载/替换/删除、批量下载与失败汇总。
- GTK-free 的 WIITDB 下载与导入模块（`qt_app/wiitdb_import.py`）。
- P1 界面：状态栏空间与最近同步时间、游戏右键菜单（复制标题/IDGAME、打开分区、
  WiiTDB 查看、常用搜索）、设置项扩展（封面尺寸/provider、WIITDB、搜索模板、
  颜色、RAR 选项）、启动按 `ORDEN_INICIAL` 排序并恢复上次选择。
- 重命名/删除/格式化支持取消，取消后强制刷新并恢复动作状态。
- Qt 简体中文翻译（`qt_app/translations/` 的 `.ts` 与 `.qm`，跟随系统/English/简体中文）。
- 打包回归测试：PKGBUILD 翻译安装布局、`.SRCINFO` 与 PKGBUILD 漂移校验，
  以及独立 CI workflow 在 push/PR 到 `main` 时跑无头 pytest。
- `docs/ACCEPTANCE-hardware.md` 发布前真机验收清单。

### Changed

- `packaging/arch/.SRCINFO` 按当前 PKGBUILD 重新生成（补 `pyside6`、`systemd`，
  去掉 `udev`，更新 `pkgdesc`/`url`）。

### Fixed

- 检测脚本不再写死 wrapper 路径：优先 `WIITHON_WRAPPER`，其次脚本同目录，
  最后才是系统安装路径，并对所有路径加引号。
- 修正把游戏放在 FAT32 `wbfs/` 目录的分区识别。
- 拒绝输出目录以目标扩展名结尾的镜像转换。

## [1.32] - 2026-12-18

### Changed

- `upload-artifact` 升到 v6、`download-artifact` 升到 v7，release job 增加
  `permissions: contents: write`。

### Fixed

- 发布 job 先 checkout 仓库再调用 `gh release`，修复 tag 发布失败。

> 说明：仓库同时存在未加 `v` 前缀的历史 tag `1.32`，发布以 `v1.32` 为准。

## [1.31] - 2026-12-18

### Added

- 首个可发布的 PySide6 界面：三栏布局（分区栏、游戏列表 + 搜索、详情）、
  状态栏、空状态、后台刷新线程、封面缩略图与 WIITDB 元数据展示。
- 列表排序、列宽与分区筛选持久化，设置对话框读写共享 `preferencias` 表。
- GTK-free 数据层 `qt_app/repository.py`：分区/游戏读取、检测与同步、事务化写操作
  （重命名标题/IDGAME、删除、添加、提取、格式化）。
- GTK-free 任务队列 `qt_app/tasks.py`：命令构建、优先级、分区锁、进度解析与取消。
- 简体中文界面目录（`.ts`/`.qm`）与 `QTranslator` 装载逻辑。
- pytest 测试体系与 `QT_QPA_PLATFORM=offscreen` 无头冒烟测试。
- 打包：Arch `PKGBUILD` 安装 `qt_app/`、`wiithon_qt.py`、`*.qm` 与 `wiithon-qt`
  启动器；Debian 打包脚本 `packaging/debian/build-deb.sh`。
- CI：`.github/workflows/build-packages.yml` 构建 deb/Arch 包并在 tag 上发布；
  `Makefile` 新增 `run-qt` / `qt-compile` / `qt-check` / `test`。
- `docs/TESTING.md` 测试指南与 `docs/TODO-pyside6.md` 重写路线图。

### Changed

- `util.py` 改为懒加载 GTK，Qt 进程与 pytest 不再需要 PyGObject/GTK3。
- `config` 导入期的存储副作用改由 `WIITHON_CONFIG_AUTOINIT` 开关控制。
- 旧 GTK3 界面保留为行为参考；`debian/control` 标注仅维护旧入口。

### Fixed

- 刷新线程运行期间关闭窗口改为延迟关闭，避免销毁仍在运行的 `QThread`。

### Removed

- 放弃的 Rust/GTK4 重写计划及其 `.gitignore` 规则。
