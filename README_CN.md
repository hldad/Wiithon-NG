# Wiithon-NG

[English](README.md) | **中文**

Wiithon-NG 是 GNU/Linux 上的 Wii 备份管理工具：把 ISO/WBFS/WDF 镜像写入 WBFS 分区或
FAT32 分区的 `wbfs/` 目录，并管理其中的游戏（重命名、删除、提取、克隆、封面与
元数据）。

当前版本 **0.12.0**。项目已是单一的 **PySide6** 桌面程序：`wiithon_ng.py` 是唯一
入口，整个项目不再依赖 GTK。旧 GTK3 界面与命令行在 0.5 中退役；共享业务层在
0.6 迁入 `wiithon_ng/core/`。自 0.9.0 起 Wii 工具链不再随源码附带：
`wiithon_ng/services/toolchain.py` 统一驱动发行版包 `wit`（`wwt`/`wit`/`wdf`）与
`libarchive`（`bsdtar`）。0.9.3 把 Qt 外壳迁入 `wiithon_ng/ui/`；0.9.4 把服务组
（`repository`、`tasks`、`toolchain`、`archive`、`covers`、`device`、`progress`、
`wiitdb_import`）迁入 `wiithon_ng/services/`，不建兼容 shim 也不改变行为。
0.10.0 落地阶段 7 的 T0-T5：可选基准脚本（0.12.1 清理时已删除）、任务队列与
repository 共用的分区锁注册表、按字节上报进度且可取消的 FAT32 分块复制、移入可
取消 worker 的目录扫描与添加预检、10 Hz 进度合并并保证最终 100%，以及写入 XDG
state 目录的轮转 `proceso.log`。0.11.0 增加显式的跨设备并行开关（默认关闭、
单 worker，同分区任务仍串行）以及每个任务一行的结构化摘要日志（状态、耗时、
退出码，作业报告字节数时附吞吐）。跨设备并行代码就绪，但在真机双盘验收通过前
不启用。0.9.5 是文档与规划补丁：对照通用优化清单完成
审计，把真实缺口（T0-T7）与性能/可观测性阶段写入
[TODO-pyside6.md](TODO-pyside6.md) 与
[REFACTOR-PLAN.md](REFACTOR-PLAN.md)，不改业务代码。
0.9.2 把随包的只读资源目录从 `recursos/` 重命名为
`resources/`（安装后位于 `/usr/share/wiithon-ng/resources/`）；0.9.1 让 `doc/`
只保留发布元数据，把历史西语文档移到 `docs/history/`（0.12.1 删除该目录，仅保留
译者 credit `docs/TRANSLATORS`），并新增供 Python 工具使用的
`pyproject.toml`（pytest 配置与项目元数据；Arch/Debian 打包方式不变）。0.12.1
把仅维护者使用的本地文档与过期资源移出公开仓库，详见 `CHANGELOG.md`。版本号遵循
语义化版本（`X.Y.Z`）。路线图与剩余工作见
[TODO-pyside6.md](TODO-pyside6.md)。

## 功能

- **分区识别**：WBFS 分区、FAT32 的 `wbfs/` 库、空 FAT32 与未挂载设备；
  侧栏区分状态并提供“格式化为 WBFS”。
- **游戏管理**：添加 ISO/WBFS/WDF、RAR/7z 压缩包、目录递归导入；在 WBFS 分区与
  FAT32 `wbfs/` 库上均可重命名标题与 IDGAME、删除、提取、格式化（两次确认）。
- **输入与主题**：键盘导航与快捷键（Delete、F2、Ctrl+E、Ctrl+O、Ctrl+F）、
  镜像/压缩包/目录拖放导入，以及跟随桌面深浅色的内置浅/深色主题。
- **批量与迁移**：列表多选、批量删除/提取、批量下载封面、1:1 克隆、克隆全部、
  ISO ↔ WBFS/WDF 转换。
- **元数据与封面**：GameTDB 封面/光盘图（含 3D 与自定义）、WIITDB 在线下载与
  本地 zip/XML 导入。
- **界面体验**：搜索过滤、列排序、列宽与筛选记忆、右键菜单、状态栏空间统计、
  后台任务进度与取消、简体中文界面（跟随系统 / English / 简体中文）。

## 目录结构

| 路径 | 说明 |
| --- | --- |
| `wiithon_ng.py` | PySide6 入口（开发期直接运行） |
| `wiithon_ng/ui/` | Qt 外壳：`app.py`、主窗口、模型、设置对话框、主题、i18n、封面/WIITDB 桥与 `task_qt.py` |
| `wiithon_ng/services/` | 无 GTK 服务层：数据访问、任务队列、toolchain、压缩包、封面、锁、进度与 WIITDB 导入 |
| `wiithon_ng/core/` | 共享的无 GTK `config`、`util`、`wiitdb_schema`、XDG 与资源路径模块 |
| `wiithon_ng/translations/` | Qt 翻译源与编译目录，仍位于包根 |
| `scripts/` | 由 `config.DETECTOR_*` 解析的检测脚本 |
| `tests/` | pytest 套件（数据层、任务层、无头 UI） |
| `packaging/arch/` | Arch `PKGBUILD` 与 `.SRCINFO` |
| `packaging/debian/build-deb.sh` | Debian/Ubuntu `.deb` 构建脚本 |
| `docs/` | 测试指南、真机验收清单、库使用指南与译者 credit（`TRANSLATORS`） |
| `doc/` | 运行时版本元数据（`VERSION`、`REVISION`） |
| `pyproject.toml` | Python 项目元数据、运行/测试依赖与 pytest 配置 |

## 环境要求

- Python 3.10+（CI 使用 3.13）。
- Python 依赖：`PySide6`、`SQLAlchemy`。
- Qt 运行库：`libEGL.so.1`、`libGL.so.1`
  （Debian/Ubuntu：`libegl1 libgl1`；Arch：`mesa`）。
- Wii 工具链由发行版提供：`wwt`/`wit`/`wdf`（Arch/Debian 包名 `wit`）与
  `bsdtar`（Arch：`libarchive`，Debian/Ubuntu：`libarchive-tools`）。项目不再
  附带或编译任何原生辅助程序。
- 其他运行时工具：`wget`、`unzip`、`file`、`util-linux`、`imagemagick`、
  `xdg-utils`、`systemd`。
- 访问磁盘设备需要当前用户在 `disk` 组：`sudo gpasswd -a $USER disk`（重新登录生效）。
- 不再需要 GTK/PyGObject：旧 GTK3 界面与命令行已在 0.5 移除，应用与测试套件都不
  导入 `gi`。

## 安装与运行

### 源码运行（推荐用于开发）

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -U pip
pip install PySide6 SQLAlchemy pytest

# 安装提供 Wii 工具链的发行版包（任选其一）
sudo apt install wit libarchive-tools     # Debian/Ubuntu
sudo pacman -S wit libarchive             # Arch

# 启动 PySide6 界面
python3 wiithon_ng.py
# 或 make run-qt
```

没有这些工具也能启动界面与跑测试（测试通过
`WIITHON_NG_WWT`/`WIITHON_NG_WIT`/`WIITHON_NG_WDF`/`WIITHON_NG_BSDTAR` 注入假
实现），但添加/提取/格式化需要 `wwt`、镜像转换需要 `wit`、RAR/7z 导入需要
`bsdtar`。工具缺失时会提示当前发行版对应的包名。

已不再提供命令行界面：所有操作都在 Qt 窗口中完成。

### 作为核心库使用

自 **0.12.0** 起，`core/` + `services/` 可作为无 Qt 的
`wiithon-ng-core` 分发安装，唯一必需 Python 依赖是 SQLAlchemy。导入
`wiithon_ng.api` 不会创建 XDG 目录、打开数据库或安装日志；数据库读写前需显式
初始化：

```python
import wiithon_ng.api as api

api.initialize(database_path="/tmp/wiithon/library.db", create_schema=True)
print(api.load_partitions())
print(api.load_games())
```

`paths=...` 可指定独立的 config/data/cache/state/runtime profile；不传参数则
使用正常 XDG profile。façade 提供类型化 dataclass、仓库读写、克隆/转换/封面/
WIITDB、进度与任务管理器，原内部模块路径仍可使用。
`pip install 'wiithon-ng-core[gui]'` 只增加 PySide6，**不会**把已从核心 wheel
排除的桌面 UI 装回来。安装、外部 `wwt`/`wit`/`wdf`/`bsdtar` 与检测脚本要求、
取消/进度契约以及线程/进程锁边界见 [docs/LIBRARY.md](docs/LIBRARY.md)（英文）。
该核心分发包未上传 PyPI；2026-12-19 查询名称 `wiithon-ng-core` 尚未被占用。

### Arch Linux

```bash
cd packaging/arch
makepkg -si
```

包会安装 `/usr/bin/wiithon-ng`，以及 `/usr/share/wiithon-ng/` 下的 Qt 入口、
`wiithon_ng/ui/`、`wiithon_ng/services/`、`wiithon_ng/core/` 与 `.qm` 翻译、
`scripts/`（检测/调试脚本，位于
`/usr/share/wiithon-ng/scripts/`）与 `resources/`。包依赖 `wit` 与 `libarchive`
提供 Wii 工具链，不再编译或安装任何原生辅助程序。PKGBUILD 里的
`pkgver` 是静态占位值，CI 会按 tag 覆盖；本地打包需要时先手动改
`pkgver`/`pkgrel`。`.SRCINFO` 需与 PKGBUILD 保持同步：

```bash
makepkg --printsrcinfo > .SRCINFO          # Arch 上
python3 packaging/arch/make-srcinfo.py --write   # 无 makepkg 时
```

### Debian/Ubuntu

`packaging/debian/build-deb.sh` 只打包 Qt 应用（不含 GTK、不含 Python 2、不含
随源码附带的原生工具）；生成的包依赖 `wit` 与 `libarchive-tools` 提供 Wii
工具链：

```bash
bash packaging/debian/build-deb.sh \
  --distro debian --suite trixie --version 0.12.0 --output dist
```

## 只读资源路径

`config.WIITHON_FILES` 是 `resources/`、`doc/` 与检测脚本的根锚点。
`wiithon_ng.core.paths` 依次解析：非空 `WIITHON_NG_FILES`；包含 `wiithon_ng`
包的目录（源码树或 `/usr/share/wiithon-ng`）；site-packages 安装时的
`$sys.prefix/share/wiithon-ng` 与 `/usr/share/wiithon-ng`。
`config.SCRIPTS_DIR` 还支持 `WIITHON_NG_SCRIPTS_DIR`，随后尝试
`<WIITHON_FILES>/scripts` 与 `WIITHON_FILES`。版本数据优先读取
`<WIITHON_FILES>/doc`，找不到时依次回退到资源根对应的同级
`share/doc/wiithon-ng`、`sys.prefix` 与 `/usr` 下的文档目录。`resources/` 只存放
只读安装资源（图标、图片、随包的示例封面与 GNOME Files 扩展）；下载或自定义封面
仍在 XDG cache，数据库仍在 XDG data 根，安装资源目录从不作为用户数据位置，也不会
有任何用户数据被迁移进去。

## 数据目录

Wiithon-NG 遵循 XDG Base Directory 规范。每个 `XDG_*_HOME` 仅在非空且为绝对
路径时生效，否则使用下表默认值；显式设置绝对路径的 `WIITHON_NG_HOME` 优先级
最高，在其下分别使用 `config/`、`data/`、`cache/`、`state/`、`runtime/`。

| 用途 | 环境变量 | 应用目录 |
| --- | --- | --- |
| config | `XDG_CONFIG_HOME` | `$XDG_CONFIG_HOME/wiithon-ng`（默认 `~/.config/wiithon-ng`） |
| data/DB | `XDG_DATA_HOME` | `$XDG_DATA_HOME/wiithon-ng`（默认 `~/.local/share/wiithon-ng`） |
| cache/covers | `XDG_CACHE_HOME` | `$XDG_CACHE_HOME/wiithon-ng`（默认 `~/.cache/wiithon-ng`） |
| state/logs | `XDG_STATE_HOME` | `$XDG_STATE_HOME/wiithon-ng`（默认 `~/.local/state/wiithon-ng`） |
| runtime | `XDG_RUNTIME_DIR` | `$XDG_RUNTIME_DIR/wiithon-ng`（仅设置时使用；未设置时锁文件位于 `$XDG_CACHE_HOME/wiithon-ng/runtime`，默认 `~/.cache/wiithon-ng/runtime`） |

数据库位于 data 目录的 `bdd/`，`proceso.log` 位于 state 目录的 `logs/`，封面与
光盘图位于 cache 目录的 `covers/`、`caratulas/`、`discos/`。不读取、不迁移旧
`~/.wiithon-ng`。

## 测试

```bash
# 全量（conftest 会设置 QT_QPA_PLATFORM=offscreen 并隔离 HOME）
python3 -m pytest -q

# 只跑无头冒烟
QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_smoke_offscreen.py

# 语法检查 + 冒烟
make qt-check
```

预期结果见 [docs/TESTING.md](docs/TESTING.md)（当前
`QT_QPA_PLATFORM=offscreen python3 -m pytest -q` 为 `898 passed, 1 skipped`）。
测试会隔离 `HOME` 与 XDG 目录（config/data/cache/state/runtime），不读写真实
用户目录或旧 `~/.wiithon-ng`，也不依赖 GTK/PyGObject。真实 USB/WBFS/FAT32
介质上的写操作、取消与失败恢复按
[docs/ACCEPTANCE-hardware.md](docs/ACCEPTANCE-hardware.md) 人工验收。

## 打包与 CI

- `.github/workflows/ci.yml`：push/PR 到 `main` 时安装 Python 3.13、PySide6、
  SQLAlchemy、pytest 与 `libegl1 libgl1`，执行无头 pytest。
- `.github/workflows/build-packages.yml`：push 到 `main`/`rewrite-qt`、推送
  `v*` tag 或手动触发时，构建 Debian（trixie）与 Ubuntu（resolute）的 `.deb`、
  Arch 包并上传 artifact；tag 触发时额外创建 GitHub Release、上传全部产物与
  `SHA256SUMS`。Release 正文取自 `CHANGELOG.md` 对应版本段落。

## 版本与发布

- 版本号由 `doc/VERSION`（按 `doc/REVISION` 的修订号映射到版本）与
  `doc/REVISION` 共同决定，当前为 `0.12.1`（revision `18`）。这两个文件是源码/
  应用版本的唯一事实来源；已安装核心分发优先使用 `importlib.metadata`，见
  [docs/LIBRARY.md](docs/LIBRARY.md)。`pyproject.toml` 的 `version` 只供 Python
  工具使用，在同一次发布
  提交中同步（两者不一致时测试会失败）。版本号遵循语义化版本（`X.Y.Z`）：
  向后兼容的新功能提升次版本号。
- 版本变更记录在 [CHANGELOG.md](CHANGELOG.md)，格式为 Added / Changed / Fixed /
  Removed，最新版本在最上面。
- 发版步骤：
  1. 在 `CHANGELOG.md` 顶部新增 `## [X.Y.Z] - YYYY-MM-DD` 段落；
  2. 更新 `doc/VERSION` 的修订映射与 `doc/REVISION`，并同步 `pyproject.toml`
     与 `packaging/arch/PKGBUILD`/`.SRCINFO`；
  3. 提交：`chore(release): bump version to X.Y.Z`；
  4. 在 `main` 最新提交上打 annotated tag：
     `git tag -a vX.Y.Z -m "Wiithon-NG X.Y.Z"`，先推 `main` 再推 tag；
  5. tag 触发 `build-packages.yml` 构建并发布，Release 正文自动取
     `CHANGELOG.md` 的 `## [X.Y.Z]` 段落。
- tag 命名统一为 `vX.Y.Z`（如 `v0.8`、`v0.9.3`）。已有 tag 不要复用或移动。
- 仓库 Actions 需要 Read and write 权限，`release` job 依赖
  `permissions: contents: write`。

## 许可证

本项目采用 GNU General Public License v3（GPLv3），全文见 [LICENSE](LICENSE)。

## 致谢

Wiithon-NG 基于原 **Wiithon** 项目（<https://launchpad.net/wiithon>）的代码与设计，
感谢原项目作者及所有贡献者的工作。本项目是独立延续的全新版本，采用
GNU General Public License v3（GPLv3）发布；原项目的版权与许可信息保留在
[LICENSE](LICENSE) 中，译者 credit 保留在 [docs/TRANSLATORS](docs/TRANSLATORS)。
