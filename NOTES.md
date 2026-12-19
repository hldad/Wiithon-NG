# Code review notes

本文件记录每次提交前的代码审查结果。审查范围为该次提交包含的代码变更，
重点关注代码结构与可维护性、性能、正确性与潜在缺陷，以及设计是否合理简洁。
优先保证代码易读；性能优化应有测试或测量依据，不记录未经验证的性能提升。

提交前按以下格式追加记录；没有发现问题时也应明确写明。问题应包含严重程度、
文件及行号；修复后重新验证，并记录实际执行的测试或构建结果。

## 审查记录

### 初始化审查记录规范

- **范围：** 新增仓库级提交审查约定与本记录文件；未修改程序代码。
- **结果：** 本次没有需要审查的程序代码变更，未发现代码问题。
- **验证：** 文档内容与格式已检查，`git diff --cached --check` 通过；仅文档变更，不适用程序测试。

### `docs: make the public documentation bilingual` 审查

- **Scope:** Replace `README.md` with the English edition, add `README_CN.md`
  as the Chinese edition and cross-link both; split `CHANGELOG.md` into
  `### English` / `### 中文` sections per version and add `0.3`; put complete
  English versions ahead of the Chinese text in `docs/TODO-pyside6.md`,
  `docs/TESTING.md` and `docs/ACCEPTANCE-hardware.md`. Documentation only, no
  code changes.
- **范围：** README 拆分为英文 `README.md` 与中文 `README_CN.md` 并加互跳链接；
  CHANGELOG 每个版本分 `### English` / `### 中文` 并新增 `0.3`；`docs/` 三篇
  在中文正文前给出完整英文版本。仅文档变更，未修改程序代码。
- **结果：** 未发现代码问题，也未发现文档事实错误。核对项：README 的命令与
  路径与原文档逐条一致；CHANGELOG `0.3` 与 `0.2` 的 English/中文内容对应；
  docs 三篇英文部分可独立读懂且中文细节保留；相对链接与语言导航锚点全部可
  解析（脚本校验 0 处失效）。保持项：`.bzr` 未触碰，未翻译内部历史文档
  （`NOTES.md` 旧记录）。
- **验证：** `make qt-check`（compileall + 无头冒烟，2 passed）、
  `QT_QPA_PLATFORM=offscreen pytest -q`（488 passed, 1 skipped）、
  文档链接与锚点校验脚本、`git diff --check` 均通过。
- **未解决：** 无。

### `chore(release): bump version to 0.3` 审查

- **Scope:** `doc/VERSION` gains the `("0.3", 2)` mapping, `doc/REVISION`
  becomes `2`, `packaging/arch/PKGBUILD` sets `pkgver=0.3` and
  `packaging/arch/.SRCINFO` is regenerated with `make-srcinfo.py --write`.
  Version metadata only, no code changes.
- **范围：** `doc/VERSION` 增加 `("0.3", 2)` 映射，`doc/REVISION` 改为 `2`，
  `packaging/arch/PKGBUILD` 设 `pkgver=0.3`，并用 `make-srcinfo.py --write`
  重新生成 `.SRCINFO`。仅版本元数据，未修改程序代码。
- **结果：** 未发现问题。`python3 doc/VERSION 2` 输出 `0.3`、`1` 输出 `0.2`
  （旧修订不受影响）；PKGBUILD 与 `.SRCINFO` 的 `pkgver` 一致，
  `make-srcinfo.py --check` 通过；README/CHANGELOG 中的版本描述与修订号一致。
- **验证：** 版本命令、`make-srcinfo.py --check`、`git diff --check`、
  `QT_QPA_PLATFORM=offscreen pytest -q`（488 passed, 1 skipped）。
- **未解决：** 无。发布 tag `v0.3` 需在推送 `main` 后单独创建，本次不推送。

<!-- 后续记录按时间倒序或顺序追加；勿覆盖既有记录。 -->

### XDG 基础目录与 SQLite 路径（rewrite/xdg-config）

- **范围：** `xdg_paths.py`、`config.py`、`util.py`、封面缓存与数据库路径消费者、
  `Makefile`、测试隔离及 XDG 文档；基线 `5e055a6`。
- **发现并修复：**
  - 中：直接拼接 `sqlite:///` 时，数据路径中的 `?`/`#` 会被解释为 URL 语法，
    导致实际数据库截断。已在 `config.py` 使用 SQLAlchemy `URL.create()`，
    `util.getBDD()` 通过 URL 对象设置连接参数；`tests/test_config_paths.py`
    增加特殊字符路径并断言 `engine.url.database` 保留完整路径。
  - 低：`make purge` 经 `config`/`util` 导入 SQLAlchemy，缺少数据库依赖时无法
    清理。已将纯标准库解析移至 `xdg_paths.py`，purge 直接调用该模块，并以
    Python `-S` 验证无第三方包时可删除五类应用目录。
  - 低：新建 HOME 缺少 `~/.config` 等父目录时，原 `os.mkdir` 无法创建应用根。
    `util.try_mkdir()` 已改为 `os.makedirs(..., exist_ok=True)`，并有隔离子进程
    覆盖。
- **复审结果：** 独立审查指出的上述两项问题均已修复；最终差异中未发现其它
  阻断提交的问题。未做性能基准或性能提升声明。
- **验证：** `tests/test_config_paths.py` 43 passed；完整
  `QT_QPA_PLATFORM=offscreen python -m pytest -q` → **531 passed, 1 skipped**
  （仅 `test_srcinfo.py` 因无 `makepkg` 跳过）；`compileall`、
  `git diff --check`、应用覆盖与纯 XDG 两种无头启动冒烟均通过；
  Python `-S` 下 purge 路径清理验证通过。禁止修改的
  README/README_CN/CHANGELOG/AGENTS 与版本文件未变化。

### docs: add the directory refactor plan

- **范围：** 新增 `docs/REFACTOR-PLAN.md`（根目录 Python/脚本/Makefile 盘点与分阶段重构方案，英文 + 中文），并在本文件补记审查。
- **结果：** 仅文档变更，未修改代码、打包脚本、`docs/TODO-pyside6.md`、`README.md`、`CHANGELOG.md`、`AGENTS.md` 与版本号。审查发现并在提交前修正的文档缺陷：
  - 初稿把 `Makefile` 的 `python2_pkgs` 行号写成 78-82，实际为 63-67（`Makefile:63-67`，复制规则在 `Makefile:170`）；
  - `wiithon_ng/__init__.py` 的 `AUTOINIT` 关闭逻辑实际位于第 15-19 行，初稿写 12-17；
  - `config`/`util`/`wiitdb_schema` 的引用计数混用了"旧模块"与"根模块"口径，改为标明 15/13/7 个根模块（含阶段 1 将删除的 `test.py`）；
  - 目录锚点一节补充了 `config.WIITHON_FILES`（`config.py:26`）对 `recursos/`、`doc/`、原生工具与检测脚本的影响，避免读者按"直接移动文件"执行；
  - 删除清单原先写"每个 `legacy/` 模块都被 `gui.py` 导入"，实际只有 12 个控件/辅助模块由 `gui.py` 导入，其余经 `wiithon_ng_gtk.py` 到达，已改写。
- **未解决：** 无。方案本身列出 10 项风险与待决问题（`docs/REFACTOR-PLAN.md` §9），需维护者确认。
- **验证：**
  - `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` → **488 passed, 1 skipped**（跳过项：无 `makepkg`）；
  - `python3 -m compileall -q wiithon_ng wiithon_ng.py`、`python3 -m compileall -q .` → 退出码 0；
  - `python3 packaging/arch/make-srcinfo.py --check` → 退出码 0；
  - 6 个根目录 `.sh` 全部 `bash -n` 通过；
  - 文档链接检查脚本（`docs/REFACTOR-PLAN.md` §8）→ `doc links ok`；
  - `git diff --cached --check` 通过。

### `docs: finish the 0.3 release notes` 审查

- **范围：** 0.3 合并后的文档收尾：在 `docs/TODO-pyside6.md` 增加
  `docs/REFACTOR-PLAN.md` §10 的英文 + 中文入口；`README.md` / `README_CN.md`
  统一 XDG 数据目录映射并说明不迁移旧 `~/.wiithon-ng`；`CHANGELOG.md` 的 0.3
  英文/中文段落补入双语文档、`AGENTS.md`、XDG 数据目录与目录重构方案，删除
  “no functional changes” 并更新验证结果；`AGENTS.md` 改为当前 0.3、下一版
  0.4 并核对 XDG 描述；同步 `docs/TODO-pyside6.md`、`docs/TESTING.md`、
  `docs/ACCEPTANCE-hardware.md` 的测试数（531 passed, 1 skipped）与旧路径；
  更新 `docs/REFACTOR-PLAN.md` 中的旧数据路径引用。仅文档变更，未修改程序代码。
- **结果：** 未发现代码问题。核对项：§10 双语入口与方案原文一致且相对链接可解析；
  三篇文档英文/中文测试数与 XDG 描述一致；README 两篇均列出 config/data/cache/
  state/runtime 五类映射与不迁移说明；CHANGELOG 0.3 不再声称“无功能变更”；
  `AGENTS.md` 版本段与数据目录描述和实现一致；目标文档无残留旧 `~/.wiithon-ng`
  路径（仅保留“不读取/不迁移”说明）与旧测试数。
- **验证：**
  - `QT_QPA_PLATFORM=offscreen python -m pytest -q` → **531 passed, 1 skipped**
    （跳过项为 `tests/test_srcinfo.py`，环境无 `makepkg`）；
  - `python -m compileall -q wiithon_ng wiithon_ng.py config.py util.py xdg_paths.py tests` → 通过；
  - 无头启动冒烟（`WIITHON_NG_HOME` 临时目录）→ 显示
    `No WBFS partition found | 0 partitions · 0 games · DB v7`，`smoke ok`；
  - `python3 packaging/arch/make-srcinfo.py --check` → 通过；
  - 6 个根目录 `.sh` 与 `packaging/debian/build-deb.sh` 全部 `bash -n` 通过；
  - 文档相对链接检查 → 无失效链接；`git diff --check` → 通过；
  - 版本：`python3 doc/VERSION 2` → `0.3`，`doc/REVISION` 为 `2`，
    `PKGBUILD` 与 `.SRCINFO` 的 `pkgver` 均为 `0.3`。
- **未解决：** 无。

### `refactor(layout): drop proven-dead files` 审查

- **范围：** 目录重构第一阶段（`docs/REFACTOR-PLAN.md` §7.1）的删除项：
  `test.py`（草稿，`pytest.ini` 的 `testpaths = tests` 不会收集它，且会遮蔽
  标准库 `test` 包）、`publish.sh`（`bzr push`，`.bzr` 已不存在）、
  `recursos/bazaar-plugins/gnulog.py`（Bazaar 日志插件）与根 `TODO`（西语草稿）。
  无代码、`Makefile`、打包或 CI 引用，因此不涉及导入与构建改动。
- **结果：** 未发现代码问题。核对项：`git grep -nE 'test\.py|publish\.sh|
  bazaar-plugins' -- '*.py' Makefile packaging .github tests` 只剩 `conftest.py`
  子串误匹配；三个打包入口的复制清单未包含被删文件（`test.py` 只通过
  `./*.py` 被顺手打包，`gnulog.py` 只通过 `cp -a recursos`）。
- **验证：** `QT_QPA_PLATFORM=offscreen pytest -q` → 531 passed, 1 skipped；
  `compileall`、`make-srcinfo.py --check`、`.sh` 的 `bash -n` 全部通过。
- **未解决：** 无。

### `refactor(layout): move the legacy GTK cluster into legacy/` 审查

- **范围：** 按 `docs/REFACTOR-PLAN.md` §6 阶段 2，把 18 个 GTK/CLI/演示模块
  （`gui`、`cli`、`core`、`trabajo`、`preferencias`、`wiitdb_xml`、`gi_compat`、
  `animar`、`builder_wrapper`、`conversor`、`extraer`、`estadistica`、
  `fila_treeview`、`informacion_gui`、`loading`、`pool`、`selector_ficheros`、
  `textview_custom`）移入 `legacy/`，新增 `legacy/__init__.py` 与
  `legacy/README.md`；`wiithon_ng_gtk.py` 按方案留在根目录作为启动器契约。
  同级导入改为 `legacy.<模块>`；`config.LOADING_APP` 指向
  `<root>/legacy/loading.py`；`util.py` 的懒加载代理与
  `legacy/loading.py` 的 `recursos/` 相对路径同步修正；三个打包入口补
  `legacy/` 与 `legacy/loading.py` 权限，`po/plantilla.pot` 依赖补
  `legacy/*.py`。
- **结果：** 未发现代码问题。核对项：`legacy/` 内无未限定的同级导入（脚本扫描
  为 0）；所有 `legacy.*` 与 `config`/`util`/`wiitdb_schema` 导入目标文件存在；
  Qt 侧（`wiithon_ng/`、`wiithon_ng.py`、`config.py`、`util.py`）未新增对
  `legacy` 的顶层导入（`util` 仅在 `_GtkLazy.__getattr__` 内懒加载）；
  `wiithon_ng_gtk.py` 仍在根目录，`/usr/bin/wiithon-ng-gtk` 启动器无需改动。
- **验证：** `compileall -q legacy wiithon_ng wiithon_ng.py` 通过；
  `pytest -q tests/test_no_gtk_in_qt.py tests/test_data_layer.py
  tests/test_smoke_offscreen.py` → 34 passed。
- **未解决：** 本沙箱无 PyGObject/`libxml2` 绑定，GTK 窗口与 CLI 的人工启动
  仍需在 GTK 主机上按 `docs/REFACTOR-PLAN.md` §8 阶段 2 执行。

### `refactor(layout): move the detector scripts into scripts/` 审查

- **范围：** 按方案 §6 阶段 3 把 4 个检测/调试脚本
  （`wiithon_autodetectar.sh`、`wiithon_autodetectar_lector.sh`、
  `wiithon_autodetectar_fat32.sh`、`wiithon_debug.sh`）移入 `scripts/`；
  `wiithon_extract.sh` 在方案中标注“需维护者确认”，故留在根目录未动。
  `config.py` 新增 `SCRIPTS_DIR` 解析（`WIITHON_NG_SCRIPTS_DIR` →
  `<root>/scripts` → `<root>` 兜底）并让 `DETECTOR_*` 指向它；
  `wiithon_debug.sh` 的安装路径改为 `.../scripts/`，`wiithon_autodetectar.sh`
  的 wrapper 查找补上 `$(dirname "$0")/../wiithon_wrapper`（保持源码树内运行）；
  三个打包入口、`tests/test_fat32_detect.py` 的脚本路径同步更新，并新增
  布局/GTK 隔离断言。
- **结果：** 未发现代码问题。核对项：`config` 兜底顺序在未安装脚本目录时仍指回
  根目录，未重新打包的工作副本继续可用；`tests/test_packaging_layout.py` 新增
  用例断言 PKGBUILD/Makefile/build-deb.sh 的 `legacy/`+`scripts/` 安装规则与
  `config.DETECTOR_*`、`config.LOADING_APP` 一致；`tests/test_no_gtk_in_qt.py`
  新增 Qt 源码不得导入 `legacy` 的静态断言；脚本仍为可执行位（`git mv` 保留）。
- **验证：**
  - `pytest -q tests/test_packaging_layout.py tests/test_no_gtk_in_qt.py
    tests/test_fat32_detect.py` → 60 passed；
  - `bash -n scripts/*.sh` 通过，`bash scripts/wiithon_autodetectar_fat32.sh`
    退出码 0（本沙箱无 FAT 分区，故无 `;@;` 记录输出）；
  - `compileall` 与 `make-srcinfo.py --check` 通过。
- **未解决：** `wiithon_extract.sh` 的去留仍待维护者确认（未移动）。

### `docs: document the phase-1 layout` 审查

- **范围：** 目录整理第一阶段的文档同步：`README.md` / `README_CN.md` 的目录表
  增加 `legacy/`、`scripts/` 并修正共享层与旧入口行；`AGENTS.md` 的仓库地图、
  脚本语法检查命令、架构规则（Qt 源码不得导入 `legacy`）与边界段；
  `docs/REFACTOR-PLAN.md` 顶部状态与阶段 1-3 的完成标记（英文 + 中文）；
  `docs/TODO-pyside6.md` §10 阶段状态、§9 脚本路径说明与测试数；
  `docs/TESTING.md` 的预期用例数与打包布局说明。仅文档变更。
- **结果：** 未发现文档事实错误。核对项：两篇 README 的目录行一一对应；
  `AGENTS.md` 的命令与仓库实际路径一致（`scripts/*.sh`、`wiithon_extract.sh`
  仍在根目录）；`REFACTOR-PLAN.md` 的英文/中文状态段内容一致，且与
  `git log`/`git diff --stat` 的实际变更相符；`docs/TODO-pyside6.md` 的状态段
  明确标注阶段 4、5 未开始与待确认项；文档内相对链接全部可解析。
- **验证：** 文档链接检查脚本（`docs/REFACTOR-PLAN.md` §8）→ `doc links ok`；
  `QT_QPA_PLATFORM=offscreen pytest -q` → 552 passed, 1 skipped；
  `git diff --check` 通过。
- **未解决：** 无。

### `chore(release): bump version to 0.4` 审查

- **范围：** 版本与发布记录：`CHANGELOG.md` 新增 `## [0.4] - 2026-12-18`
  （English / 中文，含变更、删除与验证），`doc/VERSION` 增加 `("0.4", 3)`，
  `doc/REVISION` 提升到 `3`，`packaging/arch/PKGBUILD` 的 `pkgver=0.4` 与
  `packaging/arch/.SRCINFO` 同步，`AGENTS.md` 的版本段与
  `docs/TODO-pyside6.md` §0 的版本/状态同步。未创建 tag、未推送。
- **结果：** 未发现代码问题。核对项：`python3 doc/VERSION 2` → `0.3`、
  `python3 doc/VERSION 3` → `0.4`（旧映射保持可读）；`make-srcinfo.py --check`
  与 `--write` 结果一致；CHANGELOG 0.4 与 0.3 段落格式一致且英文/中文内容对应；
  0.3 段落与其历史验证数据未被改写（仅追加新版本段）。
- **验证：** `python3 packaging/arch/make-srcinfo.py --check` → 通过；
  `python3 doc/VERSION 3` → `0.4`；`git diff --check` 通过；
  完整 `pytest`/`compileall`/无头冒烟结果见上一节与提交说明。
- **未解决：** 未按发布流程创建 `v0.4` tag 与推送（任务要求不推送、不改 `main`）。

### `docs: finish the 0.4 release notes` 审查

- **范围：** 合并目录整理第一阶段后的发布文档收尾：`README.md` /
  `README_CN.md` 的版本号、安装布局说明与打包示例，`AGENTS.md` 的 tag 示例，
  `docs/ACCEPTANCE-hardware.md` 的原生 helper 构建说明。仅文档变更。
- **结果：** 发现并修正 `README.md:10`、`README.md:191`、`README_CN.md:9`、
  `README_CN.md:169` 仍写 `0.3`/revision `2`（实际为 `0.4`/revision `3`）；
  `README.md:108`、`README_CN.md:97` 的安装布局补充 `legacy/`、`scripts/`
  （`/usr/share/wiithon-ng/scripts/`）与根目录 `wiithon_extract.sh`；
  `AGENTS.md:168` 的示例 tag 改为 `v0.4`；`docs/ACCEPTANCE-hardware.md:22`、
  `docs/ACCEPTANCE-hardware.md:185` 不再推荐含 `.bzr`/gettext 步骤的
  `make compile`，改为引用 README 的显式 `make` 目标集。核对 CHANGELOG
  0.4 英/中段落、`docs/TODO-pyside6.md` §10 阶段状态、`docs/REFACTOR-PLAN.md`
  阶段 1-3 完成标记与 `docs/TESTING.md` 的 `552 passed, 1 skipped` 均一致；
  文档中无根目录 `test.py`/`publish.sh`/`wiithon_autodetectar*.sh` 的可执行旧路径。
- **验证：** `QT_QPA_PLATFORM=offscreen pytest -q` → **552 passed, 1 skipped**
  （skip 为无 `makepkg`）；`compileall` 退出码 0；无头启动冒烟输出
  `No WBFS partition found | 0 partitions · 0 games · DB v7` / `smoke ok`；
  `packaging/arch/make-srcinfo.py --check` 通过；`bash -n scripts/*.sh
  wiithon_extract.sh packaging/debian/build-deb.sh` 通过；PKGBUILD 与
  `build-deb.sh` 安装布局模拟确认 `legacy/`（19 文件，`loading.py` 755）、
  `scripts/`（4 个 755 脚本）与根目录 `wiithon_ng_gtk.py`/`wiithon_extract.sh`
  路径及权限正确；文档相对链接 10 个文件全部可解析；`git diff --check` 通过。
- **未解决：** GTK 主机人工启动与真机 WBFS/FAT32 验收仍未执行（本沙箱无
  PyGObject/libxml2 与硬件）；待确认删除项（`wiithon_extract.sh`、`debian/`、
  `doc/`、`po/`、`python2_pkgs/`、`recursos/glade/`、C 源码目录）保持未动。

### `refactor(qt): retire the GTK/CLI tree and its shared-layer hooks` 审查

- **范围：** 删除 `legacy/`（18 个 GTK/CLI 模块 + `__init__.py` + README）、
  `wiithon_ng_gtk.py`、`recursos/glade/`、`po/`、根 `debian/`、`python2_pkgs/`
  与 `wiithon_extract.sh`；`config.py` 去掉 `LOADING_APP`、`recursos/glade`
  路径、`WIITHON_DONATE_HTML`、`LOCALE` 与仅 CLI 使用的显示常量；`util.py`
  去掉 `_GtkLazy`/`gtk`、PEP 562 的 `Entry`、`setLanguage()` 与
  `configurarLenguaje()`（同时删除只有它们用到的 `gettext`/`locale` 模块导入）。
- **代码/打包改动：** `Makefile` 去掉 Bazaar/deb/PPA/gettext/Py2 目标，安装项只
  保留 Qt 代码、`scripts/` 与 `recursos/`；`packaging/arch/PKGBUILD` 去掉
  `wiithon-ng-gtk`、`legacy/`、gettext 翻译、man 手册与 GTK 依赖
  （`python-gobject`、`gtk3`、`python-cairo`、`libxml2`），`makedepends` 去掉
  `gettext`；`.SRCINFO` 由 `make-srcinfo.py --write` 重新生成；
  `packaging/debian/build-deb.sh` 去掉 `python3-gi`、`gir1.2-gtk-3.0`、GTK
  启动器、`legacy/` 与 gettext 翻译；`.github/workflows/build-packages.yml` 的
  Arch 容器不再安装 GTK/PyGObject/Pycairo，两个 job 也不再安装 gettext。
- **测试：** `tests/test_no_gtk_in_qt.py` 改为全仓 Python 源码扫描（Qt 外壳、
  共享层、测试、构建脚本；只排除 `recursos/nautilus-wiithon-ng-extension` 这个
  不属于应用的 GNOME 集成），新增“退役路径必须不存在”和“打包/构建文件不得提及
  退役入口”的断言；`tests/test_packaging_layout.py` 改为纯 Qt 布局，校验
  `PKGBUILD`/`.SRCINFO` 无 GTK 依赖、`Makefile`/`build-deb.sh` 无 legacy 条目，
  以及 `config` 不再有 `LOADING_APP`。
- **结果：** 未发现代码问题。核对项：`grep -rn "config\.\(LOADING_APP\|
  WIITHON_FILES_RECURSOS_GLADE\|NUM_LINEAS_PAUSA\|SIZE_IMAGE_ACCESORIOS\|
  MAX_LISTA_COPIA_1on1\)"` 无结果（`ICONO`、`WIITHON_FILES_RECURSOS_IMAGENES`
  仍被 `wiithon_ng/main_window.py:296`、`wiithon_ng/models.py:20` 使用，保留）；
  `util.py` 仅剩 `from gettext import gettext as _`（第 821-833 行仍使用
  `_()`）；三个打包入口的脚本安装路径与 `config.DETECTOR_*` 一致。
- **验证：** `QT_QPA_PLATFORM=offscreen pytest -q` → **658 passed, 1 skipped**
  （skip 为无 `makepkg`）；`compileall` 退出码 0；无头启动冒烟输出
  `No WBFS partition found | 0 partitions · 0 games · DB v7` / `smoke ok`；
  `make-srcinfo.py --check` 通过；`bash -n scripts/*.sh
  packaging/debian/build-deb.sh` 通过；PKGBUILD `package()` 模拟安装 103 个文件、
  `build-deb.sh` 实体产出 `.deb`（`dpkg-deb -c` 无 legacy/GTK/gettext/man/
  python2_pkgs 条目，`Depends` 无 `python3-gi`/`gir1.2-gtk-3.0`）。
- **未解决：** 未推送、未改 `main`；`makepkg` 实体安装与真机验收未执行；
  `recursos/nautilus-wiithon-ng-extension/nautilus.py` 仍导入 PyGObject（独立的
  GNOME 文件管理器扩展，未被应用导入，未在本次删除范围），因此它仍在源码树与
  包的 `recursos/` 中，但不在 GTK 扫描与运行时依赖范围内。

### `docs: document the GTK/CLI retirement` 审查

- **范围：** `README.md` / `README_CN.md` 改为纯 Qt 的安装/运行说明（删除 GTK
  入口、`legacy/`、`po/`、旧 `debian/` 与 CLI 段落，依赖去掉 GTK，用例数更新为
  `658 passed, 1 skipped`，`debian/copyright` 链接改为 `doc/LICENCIA`）；
  `AGENTS.md` 的仓库地图/环境/命令/架构规则/边界改为 0.5 与“全仓无 GTK”；
  `docs/TODO-pyside6.md` §0/§1/§2/§3/§4/§5 P2/§6/§8/§9/§10 与中文镜像同步；
  `docs/REFACTOR-PLAN.md` 头部状态、阶段 5、验证矩阵补充记录；
  `docs/TESTING.md` 去掉“`util.py` 懒加载 GTK”等说明并更新打包段落；
  `doc/MANUAL`、`doc/CARACTERISTICAS`、`doc/INSTALAR`、`doc/PROCESO_NUEVO_IDIOMA`
  各加一句“GTK/CLI 已退役，当前仅 Qt 界面”，不重写历史正文。
- **结果：** 未发现内容错误。核对项：README 与 README_CN 版本号/用例数/安装布局
  一致；`docs/TODO-pyside6.md` P2 中 GTK 翻译与 CLI 对齐改为“已随退役完成”；
  `docs/ACCEPTANCE-hardware.md` 全文无 GTK 步骤（无需改动）；历史文档仅追加提示。
- **验证：** 文档相对链接检查（README、README_CN、AGENTS、CHANGELOG 与
  `docs/*.md`）全部可解析；`git diff --check` 通过。
- **未解决：** 无。

### `chore(release): bump version to 0.5` 审查

- **范围：** `CHANGELOG.md` 新增 `## [0.5] - 2026-12-19`（English / 中文，含变更、
  删除与验证）；`doc/VERSION` 增加 `("0.5", 4)`，`doc/REVISION` 提升到 `4`；
  `packaging/arch/PKGBUILD` 的 `pkgver=0.5` 与 `.SRCINFO` 已在前一提交同步。
- **结果：** 未发现代码问题。核对项：`python3 doc/VERSION 3` → `0.4`、
  `python3 doc/VERSION 4` → `0.5`（旧映射仍可读）；`make-srcinfo.py --check`
  通过；CHANGELOG 0.5 英/中段落内容对应，0.4 及更早段落未被改写。
- **验证：** 完整 `QT_QPA_PLATFORM=offscreen pytest -q` → `658 passed, 1 skipped`；
  `compileall` 退出码 0；无头启动冒烟通过；`make-srcinfo.py --check` 通过；
  `bash -n` 通过；`git diff --check` 通过。
- **未解决：** 未创建 `v0.5` tag、未推送、未改 `main`（任务要求）。

### `refactor(core): move shared modules into wiithon_ng.core` 审查

- **范围：** 基线 `63070d6`（0.5）；将 `config.py`、`util.py`、
  `wiitdb_schema.py`、`xdg_paths.py` 移入 `wiithon_ng/core/`，新增 `paths.py`
  与包初始化，更新 Qt/测试导入、资源根与版本解析、Makefile、Arch/deb 安装规则。
- **发现并修复：**
  - **Important**：独立审查发现 `wiithon_ng/__init__.py` 使用 `setdefault`，
    外部预置 `WIITHON_NG_CONFIG_AUTOINIT=1` 时仍会触发旧库删除。先新增
    `preset=1` 回归并复现失败，再改为强制 `0`；`tests/test_core_paths.py`
    同时验证预置 unset/1 时旧 `db_ver-6` 文件均保留。
  - **Minor**：`Makefile` 卸载只删除新入口，会遗留 0.5 安装在应用根的四个共享
    模块；已定向删除这四个历史文件，并由 `tests/test_packaging_layout.py`
    固定规则。
  - **Minor**：`core/__init__.py` 对“导入 `core.paths` 不建目录”的说明忽略了父包
    `wiithon_ng` 初始化；已改为说明父包只显式创建 Qt 目录、不迁移/复制旧数据。
  - **路径审查**：`config.py` 原以自身目录为 `WIITHON_FILES`，移动后会错误指向
    `core/`；已由 `paths.resolve_resource_root()` 处理环境覆盖、源码/应用安装根
    与 site-packages 的 `sys.prefix` 回退。版本读取改为资源根 `doc/` 优先，
    `sys.prefix/share/doc` 与 `/usr/share/doc` 回退，避免源码树误读系统旧版本。
    原 `config` ↔ `util` 循环通过下沉版本原语及直接 `os.makedirs` 消除。
- **验证：** 迁移后全量 `QT_QPA_PLATFORM=offscreen pytest -q` 为
  `676 passed, 1 skipped`；审查修复后定向测试 `26 passed`，最终全量结果见紧随
  其后的发布提交记录。`compileall`、AST 全仓旧导入扫描（70 个 Python 文件）、
  `git diff --check`、`make-srcinfo.py --check`、`bash -n scripts/*.sh
  packaging/debian/build-deb.sh` 通过。真实 Arch `package()` 在临时 pkgdir 执行、
  `build-deb.sh` 实际构建并解包 `.deb`，两者均从暂存应用根解析资源/脚本/版本；
  原生工具为占位文件，仅验证布局。真实 `wiithon_ng.py` 入口在 offscreen 下完成
  首次刷新并以退出码 0 关闭，输出 `0 partitions · 0 games · DB v7`。
- **未解决/未验证：** 环境无 `makepkg`，`.SRCINFO` 的真实 makepkg 比对仍 skip；
  无 `make`，未执行 `make install/uninstall` 实体或 dry-run；未做系统级安装、
  完整 C 编译、真实助手操作及 WBFS/FAT32 硬件验收。未推送、未改 `main`、未打 tag。

### `chore(release): bump version to 0.6` 审查

- **范围：** `README.md`/`README_CN.md`、`AGENTS.md`、`docs/TODO-pyside6.md`、
  `docs/REFACTOR-PLAN.md`、`docs/TESTING.md`、`docs/ACCEPTANCE-hardware.md`、
  `CHANGELOG.md` 的 0.6 路径/状态/测试数量；`doc/VERSION` 增加 `("0.6", 5)`，
  `doc/REVISION` 提升到 `5`；`packaging/arch/PKGBUILD` 与 `.SRCINFO` 同步 0.6。
- **结果：** 文档中的当前模块表、导入约定、资源根优先级、XDG 路径、安装布局与
  版本号一致；历史方案盘点和旧 CHANGELOG/NOTES 中的根文件名作为当时记录保留，
  未改写历史。阶段 4 标记为按纯 Qt 修订范围完成，旧 GTK/shim 方案明确标为过时；
  HW-00 保持未勾选，未虚构真机结果。
- **验证：** `python3 doc/VERSION 5` → `0.6`；`make-srcinfo.py --check` 通过；
  最终全量 `QT_QPA_PLATFORM=offscreen pytest -q` → **677 passed, 1 skipped**；
  `compileall`、`git diff --check` 通过；shell 语法检查通过；入口冒烟通过。
- **未解决：** 未创建 `v0.6` tag、未推送、未改 `main`（任务要求）；真机、
  `makepkg`、完整原生构建与系统级安装仍按上一条记录为未验证。

### `fix(core): read version beside custom prefix share` 审查

- **范围：** `wiithon_ng/core/paths.py` 的版本目录回退与
  `tests/test_core_paths.py` 的自定义 PREFIX 场景。
- **发现：** 报告整理时发现 `make PREFIX=/usr/local` 把 `VERSION`/`REVISION`
  装到 `/usr/local/share/doc/wiithon-ng`，但 Python 的 `sys.prefix` 可能是
  `/usr`，导致 `getVersionRevision()` 返回 `?`。先在测试中把 `sys.prefix`
  固定为 `/usr` 并复现 `('?', '')`，再从 `<resource-root>/../doc/wiithon-ng`
  （仅当资源根父目录名为 `share`）增加回退。
- **结果：** 修复后该场景与全部 `test_core_paths.py`/`test_config_paths.py`
  共 **56 passed**；`compileall` 与 `git diff --check` 通过。未改变测试数量、
  XDG 路径或 `/usr` 包布局。
- **未解决：** 无新增 Critical/Important；自定义 PREFIX 的实体 `make install`
  仍因环境没有 `make` 而未执行，仅由该目录级测试覆盖版本读取。

### `fix(repository): cancel WBFS archive writes and reject partial scans` 审查

- **范围：** `wiithon_ng/repository.py` 的 `add_game()`、`add_archive()`、
  FAT32 库发现/扫描与 `sync_library()`；`tests/test_archive_add.py`、
  `tests/test_repository_sync.py`、`tests/test_smoke_offscreen.py`。
- **发现与处理：** 审查所述两处问题均可复现。`add_game()` 调
  `_run_checked()` 未传 `cancel`/`on_progress`，归档逐层丢失同一事件；
  `RepositoryCancelled` 还会被 `_add_archive_image()` 当普通单图错误吞掉。
  已接通事件/进度并让取消异常终止后续镜像。归档写入进度按图片序号映射，
  保留 `Adding <image>` 文案；取消后不再发送 100% 完成事件。
- **独立复审追加：** `os.walk(onerror=...)` 不报告 `DirEntry.is_dir()` 的
  元数据错误，且检测前的 `os.path.isdir()` 会吞 `EACCES`。已用故障注入复现
  “子目录 stat 失败仍返回部分列表/空列表”，改为显式 `scandir` 递归，统一
  报告迭代、符号链接目标/目录元数据和 `getsize()` 错误；只有库根本身
  `ENOENT`/`ENOTDIR` 在严格检测中表示无库，子目录消失仍使同步失败。
  `sync_library()` 的既有事务保证失败时不提交删行；UI 刷新错误路径保留旧
  列表并显示 `Refresh failed`。
- **验证：** 修复前新增取消/扫描测试按预期失败；最终全量
  `QT_QPA_PLATFORM=offscreen pytest -q` 为 **687 passed, 1 skipped**
  （无 `makepkg`）。`compileall`、`make-srcinfo.py --check`、`bash -n` 与
  `git diff --check` 通过；入口 offscreen 冒烟另行记录。
- **复审保留项（未扩大修改）：** 原生审查报告 `review-41a782e0-99ed-44b1-
  989a-92600b8a8e97` 记录两项 1/2 低严重度观察：`_wbfs_folder()` 在
  `repository.py:1132-1134` 找到首个 `.wbfs` 后提前返回，检测阶段不会遍历
  后续坏目录，但 `_scan_wbfs_dir()` 的完整扫描与事务仍防止误删；
  `repository.py:1122-1135` 的非严格展示探测在零 DB 游戏且读取失败时可能
  把侧栏状态显示为空 FAT32，但 `load_partitions()` 不回流到同步，未证实
  数据丢失。二者均无当前可证实的数据损坏，留作后续“扫描状态/错误展示”
  改进，不在本次审查修复中扩大范围。
- **未解决/未验证：** WBFS 写入工具不是设备事务性的，取消后仍可能有设备侧
  残片，需刷新/真机 HW-19 检查；目录读取故障由 monkeypatch 注入，未在真实
  权限/坏盘/热拔插硬件上执行 HW-05a。未做完整原生编译、系统安装或真机验收。

### `chore(repo): drop obsolete .bzrignore` 审查

- **范围：** 删除根目录 `.bzrignore`；更新 `AGENTS.md:150-152`、
  `docs/TODO-pyside6.md`（英文/中文 Bazaar 说明）、
  `docs/REFACTOR-PLAN.md`（§3.4、§4、阶段 6、§7.3 及中文对应段落）中的
  残留引用；在 `CHANGELOG.md` 的 0.7 中英文章节补充本次变更。
- **发现：** 未发现代码变更；`CHANGELOG.md`、`NOTES.md` 与
  `docs/REFACTOR-PLAN.md` 的历史记录（含 `.bzrignore` 的基线清单）保持原样，
  仅更新描述“当前保留”或目标状态的表述，避免与删除后的事实冲突。
  `Makefile`、`scripts/`、`packaging/` 与 `tests/` 无 `.bzrignore` 引用，
  `packaging/arch/PKGBUILD` 中的 `.bzr` 目录排除规则与实际目录无关，未改动。
- **结果：** 全仓（除历史记录外）不再引用 `.bzrignore`；
  `git diff --check` 通过；文档变更不影响测试数量。
- **验证：** 详见本次发布验证记录（全量 `pytest -q`、`compileall`、
  `make-srcinfo.py --check`、无头冒烟）。
- **未解决：** 无。

### `fix(repository): skip unreadable mounts when detecting wbfs folders` 审查

- **范围：** `wiithon_ng/repository.py` 的 `detect_wbfs_folders()` /
  `detect_fat32_partitions()` 与新增 `_readable_mount()`；
  `tests/test_detect_paths.py` 的不可读挂载点回归测试。
- **发现：** 0.7 的严格扫描回归：检测阶段对每个候选挂载点直接调用
  `_wbfs_folder(punto, strict=True)`。GitHub runner 把 ESP 挂在 `/boot/efi`
  （0700，仅 root 可读），`/boot/efi/wbfs` 探测抛 `PermissionError`，被
  `_raise_wbfs_scan_error()` 转成 `RepositoryError`，整个分区列表丢失，
  导致 0.7 的 CI `pytest (offscreen)` 6 个用例失败。
- **修复：** 读取前先做权限检查（`os.access(punto, R_OK | X_OK)`）：不可读的
  挂载点跳过并写 `INFO` 日志（`Skipping unreadable mount point <path>`），
  其余磁盘继续参与检测；可读挂载点上的真实读取错误仍按原严格语义抛
  `RepositoryError` 并回滚事务。其他位置的 `_is_system_mount()` 用法未改动。
- **验证：** 新增测试在去掉修复后精确复现 CI 报错（`RepositoryError: ... wbfs:
  [Errno 13] Permission denied`），修复后全部通过；全量
  `QT_QPA_PLATFORM=offscreen pytest -q` 为 **688 passed, 1 skipped**，
  `compileall`、`make-srcinfo.py --check`、`bash -n`、`git diff --check`
  与无头冒烟通过。
- **未解决/未验证：** 挂载点权限由目录模式模拟，未在真实 0700 ESP 上执行；
  真机 WBFS/FAT32 验收仍待按 `docs/ACCEPTANCE-hardware.md` 完成。

### `feat(qt): complete FAT32 writes, dark mode and keyboard/drop UI` 审查

- **范围：** `wiithon_ng/main_window.py`（FAT32 库可写与任务 handler、
  `fat32_add_target` 预检、搜索框移至列表标题栏、键盘 Home/End 行导航与
  快捷键、窗口/列表拖放导入及 `add_drop` 汇总）、`wiithon_ng/theme.py`
  （内置浅/深样式表、`colorScheme()` 与 `QPalette` 兜底、`colorSchemeChanged`
  监听、KDE/GNOME 桌面主题提示与强调色微调）、
  `wiithon_ng/translations/wiithon_ng_zh_CN.ts/.qm`、新增
  `tests/test_fat32_ui_write.py`、`tests/test_theme.py`、
  `tests/test_keyboard_dnd.py` 与既有 FAT32/写操作测试预期更新。
- **发现：**
  - FAT32 添加/提取/批量删除的 `Task.handler` 捕获 `RepositoryCancelled`
    后返回 `None`，由 `_finish_handler` 依据 `cancel_event` 标记为取消，避免
    被误报为失败；`_finish_handler` 对无 `ok` 属性的返回值按失败处理，因此
    handler 不直接返回 `GameInfo`/路径，已由取消与成功用例覆盖。
  - 搜索框从工具栏移到列表标题栏，修复默认 1180px 宽度下工具栏
    sizeHint(1239px) 溢出导致搜索框隐藏、`Ctrl+F` 无法聚焦的问题；标题栏
    布局同时保证空状态/列表两种页面都能访问搜索。
  - `eventFilter` 仅在无 Shift 修饰时拦截 Home/End 以选中首/末行，保留
    Shift 扩展选择；`QShortcut`/QAction 监听通过 `colorSchemeChanged` 重连前
    先断开旧 handler，重复 `apply_theme()` 不会累积连接。
  - 桌面主题提示只在存在明确配置时用于强调色微调；GNOME 先读
    `org.gnome.desktop.interface` 的 `color-scheme`，失败时回退
    `org.freedesktop.portal.Settings.ReadOne`，`QT_QPA_PLATFORMTHEME` 不参与
    启用自定义样式的判定。
  - 保留项：已挂载的 FAT32 库仍可触发“格式化为 WBFS”（沿用既有行为与二次
    确认，属破坏性操作）；拖放确认框在扫描目录前展示，目录扫描与镜像预检
    随后以警告列出跳过项。真实 FAT32 设备写操作与拖放/深色主题的真机桌面
    表现仍需按 `docs/ACCEPTANCE-hardware.md` 人工验收。
- **验证：** 全量 `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` 为
  **736 passed, 1 skipped**（跳过项为无 `makepkg` 的 `.SRCINFO` 检查）；
  `python3 -m compileall -q wiithon_ng wiithon_ng.py`、
  `python3 packaging/arch/make-srcinfo.py --check`、`bash -n` 维护脚本、
  `git diff --check`、翻译重新生成/编译（345 finished, 0 unfinished）与隔离
  HOME 的无头冒烟均通过。
- **未解决/未验证：** 真机 WBFS/FAT32 验收、PKGBUILD 实体安装与真实桌面
  深色模式切换（GNOME/KDE/GTK 平台主题）未在本环境执行；`pyside6-lupdate`
  仍保留一条历史 `vanished` 条目（`One URL per line...`），不影响
  `.qm`/测试。

### `feat(tools): migrate native helpers to wwt/wit/wdf/bsdtar` 审查

- **Scope:** Replace the bundled helper ABI with the system Wiimms tools and
  libarchive while keeping the Python business logic and the UI:
  new `wiithon_ng/toolchain.py` (discovery, capability check, diagnostics,
  parsers, exit-code table, argv builders); `tasks.py` builds one or two
  commands per job (`CLONE` = extract WDF + add) and treats exit codes 1..3 as
  finished jobs; `repository.py` resolves `wwt`/`wit` per call, maps failures
  through `toolchain.describe_exit` and keeps `RepositoryCancelled`; FAT32
  `wbfs/` writes and conversions use `wit copy` with an explicit output path;
  `archive.py` gains a `bsdtar` backend with `unrar`/7z as explicit fallbacks;
  `scripts/wiithon_autodetectar.sh` speaks `wwt`; tests use
  `WIITHON_NG_WWT/WIT/WDF/BSDTAR` fakes (autouse isolation fixture) and a new
  `tests/test_toolchain.py`. `packaging/` and the vendored C sources are
  untouched.
- **范围：** 用系统 Wiimms 工具与 libarchive 替换内置 helper ABI，保留 Python
  业务逻辑与界面：新增 `wiithon_ng/toolchain.py`（发现、能力检查、诊断、解析、
  退出码表、argv 构造）；`tasks.py` 每个任务构造一或两条命令（`CLONE` = 提取
  WDF + 添加），退出码 1..3 视为完成；`repository.py` 每次调用解析
  `wwt`/`wit`，用 `toolchain.describe_exit` 映射失败并保留
  `RepositoryCancelled`；FAT32 `wbfs/` 写入与转换改用带显式输出名的
  `wit copy`；`archive.py` 新增 `bsdtar` 后端，`unrar`/7z 作为显式回退；
  `scripts/wiithon_autodetectar.sh` 改用 `wwt`；测试通过
  `WIITHON_NG_WWT/WIT/WDF/BSDTAR` 假工具（autouse 隔离夹具）并新增
  `tests/test_toolchain.py`。`packaging/` 与 vendored C 源码未改动。
- **发现：**
  - `wiithon_ng/tasks.py:968` `_execute` 的多步计划若返回空序列会引用未赋值的
    `result`；当前所有 builder 恒返回 1 或 2 条命令，故未加分支，避免无意义
    的防御代码。
  - `wiithon_ng/repository.py:788` 分区列表改用 `wwt -H -l ls`；`wwt` 缺失或
    失败时保持“不清空游戏、只更新空间”的既有行为，由
    `tests/test_repository_sync.py` 的失败用例覆盖。
  - `wiithon_ng/repository.py:3625` 转换现在由 Python 创建 `d2` 布局的游戏
    目录（`wit copy` 不创建显式输出名的父目录），失败/取消时沿用
    `_discard_partial_output` 清理，语义与旧 `wbfs_file` 一致。
  - `wiithon_ng/toolchain.py:725` 的 `format_command` 要求显式 `force=True`，
    拒绝相对路径、`/dev` 特殊节点与不存在的非设备文件；界面二次确认保持
    不变（`format_partition` 固定传 `force=True`）。
  - `wiithon_ng/toolchain.py:597` 列表解析兼容 `wwt` 长格式与旧 wrapper 的
    `id;@;title;@;size`，并把“只有地区码没有标题”的行丢弃；地区为大写 2-4
    字母的启发式已在注释中说明。
  - `wiithon_ng/archive.py:137` 按可执行文件名判定 `bsdtar`/`unrar`/7z 家族
    （`tar` 归入 libarchive），自定义命名需遵循该约定。
  - 保留项：`config.WBFS_APP/WBFS_FILE/WDF_TO_ISO/ISO_TO_WDF` 仍定义给打包
    脚本与 `tests/test_core_paths.py` 使用，应用代码已不再读取。
- **验证：** `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` 为
  **779 passed, 1 skipped**（跳过项为无 `makepkg` 的 `.SRCINFO` 检查）；
  `python3 -m compileall -q wiithon_ng wiithon_ng.py`、`bash -n
  scripts/wiithon_autodetectar.sh`、`git diff --check` 均通过；无头启动冒烟
  由 `tests/test_smoke_offscreen.py` 覆盖。
- **未解决/未验证：** 本环境没有 `wwt`/`wit`/`wdf`/`bsdtar`，未执行真实工具
  集成测试；格式化与真机 WBFS/FAT32 写操作仍需按
  `docs/ACCEPTANCE-hardware.md` 人工验收。`packaging/`、`README` 的安装说明
  与 vendored C 目录的清理留给后续打包任务。

### `chore(release): bump version to 0.9.0` 审查

- **Scope:** Merge the system-toolchain migration, delete the vendored helpers and
  ship 0.9.0: `packaging/arch/PKGBUILD` (+ `.SRCINFO`) and
  `packaging/debian/build-deb.sh` depend on `wit`/`libarchive(-tools)` and stop
  compiling helpers, `build-packages.yml` drops the native build step,
  `libwbfs_binding/`, `wbfs_file_2.9/`, `unrar-nonfree/` and
  `wiimms-wbfs-tool/` plus their Makefile rules are removed, the legacy
  `config` helper constants and both bundled fallbacks (`toolchain.find`,
  `archive.available_tools`) are gone, docs/README/AGENTS/TODO/TESTING/
  REFACTOR-PLAN/ACCEPTANCE are resynchronised, and the version moves to
  `0.9.0` (revision `9`, SemVer `X.Y.Z`).
- **范围：** 合并系统工具链迁移、删除 vendored helper 并发布 0.9.0：
  `packaging/arch/PKGBUILD`（含 `.SRCINFO`）与 `packaging/debian/build-deb.sh`
  改为依赖 `wit`/`libarchive(-tools)` 且不再编译辅助程序，
  `build-packages.yml` 删除原生构建步骤，删除 `libwbfs_binding/`、
  `wbfs_file_2.9/`、`unrar-nonfree/`、`wiimms-wbfs-tool/` 及其 Makefile 规则，
  移除 `config` 旧路径常量与两处随包回退（`toolchain.find`、
  `archive.available_tools`），同步 docs/README/AGENTS/TODO/TESTING/
  REFACTOR-PLAN/ACCEPTANCE，版本升到 `0.9.0`（revision `9`，SemVer `X.Y.Z`）。
- **发现：**
  - `wiithon_ng/toolchain.py:341` 原先在 `PATH` 之后回退 `config.WWT`
    （`wiithon_wwt`）。被引用的二进制不再编译/安装，若保留会让
    “缺包”被空路径掩盖，故一并删除 `_BUNDLED_ATTRIBUTE`、`_config_value`、
    `_is_bundled`、`ToolInfo.bundled` 与诊断里的 `bundled` 标记；
    `tests/test_toolchain.py` 的对应用例改为验证“环境变量 → PATH”两段解析。
  - `wiithon_ng/archive.py:122` 的 `_configured_unrar()` 依赖
    `config.UNRAR_APP`，其目标 `wiithon_unrar` 已随 `unrar-nonfree/` 删除；
    保留会留下指向不存在文件的死回退，故删除该函数与 `config.UNRAR_APP`，
    `bsdtar` 默认后端与 `PATH` 上的 `unrar`/7z 回退不变。
  - `wiithon_ng/tasks.py:134` 的“build the bundled tools with make compile”
    提示在 0.9.0 已无意义，改为 “check the installation of <tool>”；未知工具名
    仍走该分支，`tests/test_clone_convert_ui.py` 的错误文案断言同步更新。
  - `packaging/debian/build-deb.sh:70` 只为 debian/ubuntu 声明
    `wit`/`libarchive-tools`；UOS 20（Debian 10 基础）没有这两个包，若声明会让
    安装直接失败，故保留 uos 的 `Recommends: python3-pyside6` 并在注释与
    报告中标注该组合未经实体安装验证。
  - `scripts/wiithon_autodetectar.sh:17` 删除 `wiithon_wwt` 的四个查找路径后，
    仍保留 `WIITHON_NG_WWT` → `PATH` 两段解析，与 `toolchain.find()` 一致。
  - `config.SEPARADOR` 注释改为只提检测脚本（`repository` 仍解析
    `;@;` 记录），避免继续暗示 `wiithon_wrapper` 存在。
- **验证：** `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` 为
  **781 passed, 1 skipped**（跳过项为无 `makepkg` 的 `.SRCINFO` 检查）；
  `python3 -m compileall -q wiithon_ng wiithon_ng.py`、
  `python3 packaging/arch/make-srcinfo.py --check`、`git diff --check` 与
  `bash -n`（`scripts/*.sh`、`packaging/debian/build-deb.sh`）均通过。
- **未解决/未验证：** 本机没有 `wwt`/`wit`/`wdf`/`bsdtar`，未执行真实工具
  集成测试；Arch `makepkg` 实体构建/安装、deb 实体安装、安装后 `.qm` 加载与
  真机 USB/WBFS/FAT32 写操作仍待按 `docs/ACCEPTANCE-hardware.md` 验收。

### `chore(release): bump version to 0.9.1` 审查

- **Scope:** 第一批渐进整理并发布 0.9.1：`doc/` 只保留
  `VERSION`/`REVISION`/`LICENCIA`，11 个历史西语文档移入 `docs/history/`；
  新增 `pyproject.toml`（元数据、运行/测试依赖、pytest 配置）并删除
  `pytest.ini`；三个打包入口的 `TRANSLATORS` 来源改为 `docs/history/`；
  `docs/REFACTOR-PLAN.md` 新增阶段 6（四项状态与风险）；版本升到 `0.9.1`
  （revision `10`）。
- **范围：** 同上；`recursos/` 重命名与 `wiithon_ng/` 的 `ui/`/`services/` 拆分
  **本批未做**，按用户要求只在文档中记录风险与前置条件。
- **发现：**
  - `Makefile:86`、`packaging/arch/PKGBUILD:83`、
    `packaging/debian/build-deb.sh:125-126` 原先安装 `doc/TRANSLATORS`；文件
    移动后必须改到 `docs/history/TRANSLATORS`，否则打包会在 `install` 阶段
    失败。已同步，并由 `tests/test_packaging_layout.py:95-103` 固定。
  - `wiithon_ng/core/paths.py` 只读 `<root>/doc/VERSION`/`REVISION`，
    `doc/LICENCIA` 只被 deb 脚本作为 `copyright` 来源；两者都不需要修改，
    已用运行时调用与一次临时 deb 构建（解包确认 `copyright` 为 34786 字节、
    `TRANSLATORS` 已安装、应用目录 `doc/` 仅三个文件）核实。
  - `.github/workflows/build-packages.yml:32` 只读 `doc/VERSION`/`REVISION`，
    无需改动；`packaging/arch/make-srcinfo.py --check` 在版本更新后仍通过。
  - `pyproject.toml` 的 `[project].version` 是第二处版本声明；为避免漂移，
    `tests/test_core_paths.py::test_pyproject_version_matches_doc_version`
    在它与 `doc/VERSION` 输出不一致时失败，并在 `AGENTS.md` 发版步骤中写明
    同步要求。
  - `pytest.ini` 删除后配置移入 `pyproject.toml`，`testpaths` 仍为
    `tests`，收集数与 0.9.0 基线一致（781）再加 4 个新用例；没有发现其他
    代码或脚本读取 `pytest.ini`。
  - 历史文档正文中仍有 `doc/TRANSLATORS`、`recursos/glade/...` 等旧路径，
    它们是历史记录（`docs/history/`），按仓库规则不改写原文；引用说明已在
    `docs/REFACTOR-PLAN.md` 阶段 6 中交代。
- **验证：** `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` 为
  **785 passed, 1 skipped**（跳过项为无 `makepkg` 的 `.SRCINFO` 检查）；
  `python3 -m compileall -q wiithon_ng wiithon_ng.py`、
  `python3 packaging/arch/make-srcinfo.py --check`、`bash -n`
  （`scripts/*.sh`、`packaging/debian/build-deb.sh`）、`git diff --check`、
  隔离无头冒烟（3 passed）与 `util.getVersionRevision()` → `('0.9.1', '')`
  均通过。
- **未解决/未验证：** Arch `makepkg` 实体构建/安装、deb 实体安装、安装后
  `.qm` 加载与真机 USB/WBFS/FAT32 写操作仍待验收；本环境没有
  `wwt`/`wit`/`wdf`/`bsdtar`，未执行真实工具集成测试。

### `chore(release): bump version to 0.9.2` 审查

- **Scope:** 第二批小幅整理并发布 0.9.2：`recursos/` 用 `git mv` 改名为
  `resources/`（`icons`、`imagenes`、`caratulas_fix`、`discos_fix`、
  `donate.html`、`nautilus-wiithon-ng-extension` 内容与历史不变）；
  `wiithon_ng/core/paths.py` 以 `RESOURCES_DIR = 'resources'` 判定资源根；
  `config.WIITHON_FILES_RECURSOS*` 更名为 `WIITHON_FILES_RESOURCES*`；
  `Makefile`、`PKGBUILD`、`build-deb.sh` 安装到
  `/usr/share/wiithon-ng/resources/`；测试、README/README_CN/AGENTS/TODO/
  TESTING/REFACTOR-PLAN/ACCEPTANCE-hardware 同步；版本升到 `0.9.2`
  （revision `11`）。`wiithon_ng/` 模块未拆分（按用户要求留待后续批次）。
- **范围：** 未触碰 `docs/history/` 历史文档正文、`doc/VERSION`、
  `doc/REVISION`（仅按发版需要 +1 修订号）、`doc/LICENCIA` 与任何 XDG 用户
  目录；`recursos/` 下文件内容零改动。
- **发现：**
  - `Makefile` 原有安装规则只把 `resources/imagenes`、`donate.html` 与随包
    封面复制到资源根，图标只进 `/usr/share/pixmaps`；而 `config.ICONO`
    （`wiithon_ng/core/config.py:28`）读取 `<root>/resources/icons`。改名后
    该缺口会让 `make install` 的安装树缺少图标（`main_window.py:300` 只能回退
    到 `windowIcon()`）。已在 `Makefile:73-74` 补
    `cp -a resources/icons $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/`
    与 `chmod 644`，并在卸载目标中删除该目录；由
    `tests/test_packaging_layout.py::test_packagers_install_the_renamed_resources_tree`
    固定。
  - `resolve_resource_root()` 现在只认 `resources/`；已安装的 0.9.1 目录仍是
    `recursos/`，升级必须重装包（或 `make install`），不存在混用两棵树的路径。
    该结论写入 `docs/REFACTOR-PLAN.md` 阶段 6 第 3 项的风险说明。
  - `.github/workflows/` 与 `scripts/` 未引用资源目录（`grep recursos` 无命中），
    因此没有为改名改动 CI 或检测脚本。
  - `tests/test_no_gtk_in_qt.py` 的排除树与退役路径改为 `resources`/
    `resources/glade`，避免 `resources/nautilus-wiithon-ng-extension` 的
    PyGObject 代码被误判为应用 GTK 依赖。
  - `config.copiar_elementos_incluidos()` 仍从资源根复制随包封面到 XDG cache，
    方向不变（只读安装资源 → 用户缓存），没有把任何用户数据复制回源码树。
- **验证：**
  - `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` → **789 passed,
    1 skipped**（跳过项为无 `makepkg` 的 `.SRCINFO` 检查）；新增 4 个用例：
    `test_resource_tree_lives_under_resources`、
    `test_prefix_candidates_keep_the_usr_share_fallback`、
    `test_installed_application_layout_resolves_the_bundled_assets`、
    `test_packagers_install_the_renamed_resources_tree`。
  - `python3 -m compileall -q wiithon_ng wiithon_ng.py`、
    `python3 packaging/arch/make-srcinfo.py --check`、`git diff --check`、
    `bash -n scripts/*.sh packaging/debian/build-deb.sh` 均通过。
  - 隔离无头冒烟（文档片段）通过：空状态「No WBFS partition found」、
    刷新线程收敛、`windowIcon()` 非空。
  - 临时 `build-deb.sh --distro debian --suite trixie` 生成
    `wiithon-ng_0.9.2+trixie_amd64.deb`，`dpkg-deb -x` 解包确认
    `/usr/share/wiithon-ng/resources/` 下 47 个文件（含 `icons`、
    `imagenes`、`caratulas_fix`、`discos_fix`、`donate.html`、
    `nautilus-wiithon-ng-extension`），`PYTHONPATH` 指向该根时
    `config.WIITHON_FILES`、`ICONO`、`PLACEHOLDER_IMAGE`、`SCRIPTS_DIR`
    全部命中，`util.getVersionRevision()` → `('0.9.2', '')`。
  - `make install DESTDIR=/tmp/stage PREFIX=/usr`（本地临时 `make` 二进制）
    后检查安装树：`resources/` 44 个文件、`resources/icons/wiithon-ng.png`
    存在，运行时解析同样全部命中；`/usr/share/pixmaps` 图标仍随包安装。
- **未解决/未验证：** Arch `makepkg` 实体构建/安装（本环境无 `makepkg`，
  `tests/test_srcinfo.py` 按预期 skip）、deb 实体安装、安装后 `.qm` 加载与真机
  USB/WBFS/FAT32 写操作仍待按 `docs/ACCEPTANCE-hardware.md` 验收；本环境没有
  `wwt`/`wit`/`wdf`/`bsdtar`。`make`、`libegl1`/`libgl1` 不在镜像内，验证时用
  解包的临时二进制/库（`LD_LIBRARY_PATH`）完成，未安装到系统。

### `chore(release): bump version to 0.9.3` 审查

- **Scope:** 第三批模块拆分第一小批并发布 0.9.3（revision `12`）。先新增
  `tests/test_import_layout.py`（移动前 20 passed）覆盖入口与
  `app`/`main_window`/`models`/`settings_dialog`/`theme`/`i18n`/`cover_ui`/
  `wiitdb_ui`/`task_qt` 的导入和关键行为；随后用 `git mv` 将 `app.py` 与上述
  UI 模块移入 `wiithon_ng/ui/`（新增 `wiithon_ng/ui/__init__.py`），
  `wiithon_ng.py` 改为调用 `wiithon_ng.ui.app.main()`。
  `repository`/`tasks`/`toolchain`/`archive`/`covers`/`device`/`progress`/
  `wiitdb_import` 暂留包根（下一批服务组），`core/` 未动；未创建兼容 shim，
  未改业务逻辑或 UI 行为。同步更新测试导入与 mock 路径、`PKGBUILD`
  （安装 `wiithon_ng/ui/*.py`）、`pyproject.toml`（`wiithon_ng.ui` 包）、
  Makefile/build-deb 注释与 README/AGENTS/TODO/TESTING/REFACTOR-PLAN/
  ACCEPTANCE-hardware，`doc/VERSION`/`REVISION`、`pyproject.toml`、`PKGBUILD`/
  `.SRCINFO` 与 CHANGELOG 升到 `0.9.3`。
- **发现：**
  - 导入方向检查未发现服务层反向依赖 UI（`repository`/`tasks`/`toolchain`/
    `archive`/`covers`/`device`/`progress`/`wiitdb_import` 只导入 `core`、
    彼此或标准库），因此可以安全移动 UI 组；`tests/test_import_layout.py`
    新增 AST 检查固定该单向边界。
  - `wiithon_ng/ui/i18n.py` 原先把 `TRANSLATIONS_DIR` 解析为模块同级的
    `translations/`；移动后改为解析父包 `wiithon_ng/translations/`，保持安装后
    `/usr/share/wiithon-ng/wiithon_ng/translations/*.qm` 不变，避免打包布局漂移。
  - `PKGBUILD` 只显式安装 `wiithon_ng/*.py`、`core/*.py` 与翻译，若不增加
    `wiithon_ng/ui/*.py` 规则，安装包会缺少整个 UI；已补目录与文件安装规则，
    并由 `tests/test_packaging_layout.py` 固定；Makefile/build-deb 复制整包不受影响。
  - `pyproject.toml` 的 setuptools 包列表需加入 `wiithon_ng.ui`，否则源码安装
    会漏掉 UI 包；`translations/*.qm` 的 package-data 仍以 `wiithon_ng` 为键，
    路径未变。
  - `app.py` 一并移入 `wiithon_ng/ui/`：它是 Qt 启动引导，测试/文档均改用
    `wiithon_ng.ui.app`，`wiithon_ng.py` 入口保持不变。
- **验证：**
  - 移动前 `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
    tests/test_import_layout.py` → 20 passed；移动后全量
    `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q` → **825 passed,
    1 skipped**（跳过项为无 `makepkg` 的 `.SRCINFO` 检查）。
  - `python3 -m compileall -q wiithon_ng wiithon_ng.py`、
    `packaging/arch/make-srcinfo.py --check`、`bash -n scripts/*.sh
    packaging/debian/build-deb.sh` 与 `git diff --check` 均通过；隔离无头冒烟
    输出 `No WBFS partition found | 0 partitions · 0 games · DB v7` / `smoke ok`。
  - 构建 `build-deb.sh --distro debian --suite trixie` 生成
    `wiithon-ng_0.9.3+trixie_amd64.deb`，解包后在独立工作目录以
    `PYTHONPATH=<pkgroot>` 导入 `wiithon_ng.ui.i18n` 与 `core`：
    `WIITHON_FILES` 指向解包安装根 `<prefix>/share/wiithon-ng`、`catalogue` 位于
    `wiithon_ng/translations/wiithon_ng_zh_CN.qm` 且 `QTranslator.load()` 成功、
    `ICONO` 存在、`util.getVersionRevision()` → `('0.9.3', '')`。
- **未解决/未验证：** Arch `makepkg` 实体构建/安装（本环境无 `makepkg`，
  `tests/test_srcinfo.py` 按预期 skip）、deb 实体安装与真机 USB/WBFS/FAT32 写操作
  仍待按 `docs/ACCEPTANCE-hardware.md` 验收；本环境没有 `wwt`/`wit`/`wdf`/`bsdtar`。
  第二批服务组模块（`repository` 等）是否移入 `services/` 以及是否调整
  `translations/` 位置留待后续批次决定。

### `refactor(services): move service group into wiithon_ng/services` / 0.9.4 审查

- **Scope:** 第三批模块拆分第二小批并发布 0.9.4（revision `13`）。移动前扩展
  `tests/test_import_layout.py`，实际导入 `repository`、`tasks`、`toolchain`、
  `archive`、`covers`、`device`、`progress`、`wiitdb_import` 并覆盖提取路径、
  任务设备/刷新语义、列表解析、镜像递归发现、封面 URL/图片签名、分区锁、进度
  解析与 WIITDB XML 校验；固定 `ui → services → core`，新增 `core` 不得反向依赖
  检查。随后 `git mv` 八个模块到 `wiithon_ng/services/`，新增
  `services/__init__.py`，更新服务内部/UI/延迟导入、测试与 mock/动态目标、
  `PKGBUILD`、`pyproject.toml` 和当前文档；无旧路径 shim，`core/`、`ui/`、
  `translations/`、`wiithon_ng.py` 位置不变。发布元数据、CHANGELOG 中英文章节
  与 README/AGENTS/TODO/TESTING/REFACTOR-PLAN/ACCEPTANCE-hardware 同步。
- **发现：**
  - 移动前静态扫描确认服务组不导入 UI；`repository` 依赖 `archive`/`toolchain`/
    `progress`/`tasks`，`tasks` 依赖 `toolchain`/`device`/`progress`，无反向
    依赖 UI 的阻塞，因此未停止迁移。最终守卫遍历 `services/*.py` 与
    `core/*.py`（含未来新增模块），并解析绝对/相对导入；合成
    `from .. import ui` 片段已验证会被识别。
  - `PKGBUILD` 显式列举 Python 文件，必须新增 `services` 目录及
    `wiithon_ng/services/*.py`；`pyproject.toml` 必须加入
    `wiithon_ng.services`，否则安装/构建会漏包。两者均由打包测试固定。
  - Debian `build-deb.sh` 与 Makefile 复制整包，不需要新增文件 glob；仅更新
    Debian 布局注释。`translations/` 未移动，`ui/i18n.py` 的父包路径无需变化。
  - 全量收集数由基线 826 项增至 845 项：导入布局 31 → 48（净增 17），
    `test_no_gtk_in_qt.py` 因新增 `services/__init__.py` 多两个按文件参数化的
    GTK/legacy 扫描（162 → 164），所以结果为 844 passed + 1 skipped；不是用例
    随机波动。
  - 初步行为测试曾误把默认 `f1` 提取布局写成 `d2`；按现有
    `DEFAULT_WBFS_OUTPUT='-l f1'` 修正表征断言，并显式覆盖 `d2`，未改生产代码。
  - 入口自动关闭冒烟的首个驱动在 `QApplication` 创建前注册定时器，导致一次
    超时；改为在 `qt_app.QApplication` 创建后注册并限制 30 秒，最终真实
    `wiithon_ng.ui.app.main()` 入口正常退出。该失败属于验证脚本，不是应用缺陷。
  - 独立只读代码审查未发现 Critical；指出发布前 README 顶部/版本段/deb 示例、
    ACCEPTANCE HW-00 与 REFACTOR 英文当前状态仍有 0.9.3 残留，已全部更新为
    0.9.4/完成状态。历史 0.9.3 叙述、旧验证数字和 tag 示例保留。
  - 同一审查指出依赖守卫不识别相对导入、只遍历八个具名服务文件；最终测试已
    改为遍历 `services/*.py` 与 `core/*.py`，按包和 `level` 解析相对导入，
    并用合成 `from .. import ui` 片段验证。`TESTING.md` 中 `services/` 布局
    断言的归属改为 `test_import_layout.py`；`pyproject.toml` 注释里不存在的
    `test_release_metadata.py` 改为实际的 `test_core_paths.py`（既有错误引用）。
  - 对 58 个迁移文件做 AST 规范化比较：忽略导入路径与模块 docstring 后，其余
    可执行语法结构与 `052a875` 一致；两个按设计增强的测试文件除外。
- **验证：**
  - 未修改基线：`QT_QPA_PLATFORM=offscreen ... pytest -q` → **825 passed,
    1 skipped**；移动前扩展后的 `tests/test_import_layout.py` → **48 passed**，
    在仅含测试新增的 `052a875` 临时归档上跑完整套件 → **842 passed, 1 skipped**。
  - 移动后全量 `QT_QPA_PLATFORM=offscreen ... pytest -q` → **844 passed,
    1 skipped**（跳过项为无 `makepkg` 的 `.SRCINFO` 检查）。
  - `.venv/bin/python -m compileall -q wiithon_ng wiithon_ng.py`、
    `make-srcinfo.py --check`、`bash -n scripts/*.sh
    packaging/debian/build-deb.sh`、`git diff --check`、文档 Markdown 链接检查
    均通过。Makefile 仅同步架构注释；环境没有 `make`，未执行 `make -n`/目标。
  - 隔离 HOME/XDG、假 detector、禁用封面联网的无头入口冒烟输出
    `0 partitions · 0 games · DB v7` 并以 0 退出。
  - `build-deb.sh --distro debian --suite trixie --output /tmp/...` 生成
    `wiithon-ng_0.9.4+trixie_amd64.deb`；解包后以 `PYTHONPATH=<pkgroot>` 从
    `/tmp` 运行独立导入检查，八个服务模块、`services/__init__` 与
    `ui.main_window` 均来自安装树，旧包根 `repository.py` 不存在；
    `WIITHON_FILES` 指向解包的 `<prefix>/share/wiithon-ng`，zh_CN `.qm`
    `QTranslator.load()` 成功，`ICONO` 存在，
    `util.getVersionRevision()` → `('0.9.4', '')`。
- **未解决/未验证：** Arch `makepkg` 实体构建/安装（本环境无 `makepkg`，
  `tests/test_srcinfo.py` 按预期 skip）、真实 `dpkg` 安装与真机 USB/WBFS/FAT32
  写操作仍未执行；deb 仅构建并解包验证。本环境没有 `wwt`/`wit`/`wdf`/`bsdtar`，
  自动化使用 fake detector/wrapper，不能替代
  `docs/ACCEPTANCE-hardware.md` 的真机验收。沙箱缺 `libEGL.so.1`，验证使用临时
  解包的 `libegl1` 与 `LD_LIBRARY_PATH`，未安装系统包。

### `docs(plan): audit against the generic optimisation checklist` / 0.9.5 审查

- **Scope:** 对照用户给出的通用优化建议审计本项目，只把真实缺口写入
  `docs/TODO-pyside6.md` §5A（中英双语，T0-T7，P0/P1/P2 与验收标准）与
  `docs/REFACTOR-PLAN.md` 阶段 7（性能与可观测性，按依赖排序并标注真机/大文件
  验证项）；同时发布 0.9.5（revision `14`）。未改 `wiithon_ng/`、`tests/`、
  依赖或打包逻辑，只改文档、版本元数据与 `packaging/arch/.SRCINFO` 的 `pkgver`。
- **发现（代码依据）：**
  - 解耦：`wiithon_ng/services/` 与 `wiithon_ng/core/` 无 Qt 导入，方向由
    `tests/test_import_layout.py:205-232` 与 `tests/test_no_gtk_in_qt.py` 固定；
    但 `main_window.py:2230`、`:2244` 在 GUI 线程同步执行
    `repository.scan_add_directory()`（`repository.py:2542-2577`，无取消参数）与
    `_precheck_add_images()`（`:1904-1928`），列为 T3。
  - 复制：两处 Python 复制是 `shutil.copyfile`（`repository.py:2280`、`:2480`），
    已走 CPython 的 `sendfile`/`copy_file_range` 快路径，因此**不**提缓冲区调优；
    真实缺口是复制期间无进度/取消，列为 T2。
  - 并发：`TaskManager` 按设备非阻塞取锁（`tasks.py:929-948`），但 `repository`
    用全局 `_write_lock`（`repository.py:48`），与 `device.PartitionLocks`
    （`device.py:25`）不是同一注册表；窗口又写死 `max_workers=1`
    （`main_window.py:271-272`），列为 T1（P1）与 T6（P2，依赖 T1 与真机）。
  - 进度：`tasks.py:989-992` 每行输出即发 `PROGRESS`，`main_window.py:3352-3411`
    每次回调都 `QProgressDialog.setValue()`（会驱动事件循环），列为 T4。
  - 扫描：库扫描已用 `os.scandir` + `DirEntry` 且不跟随符号链接目录
    （`repository.py:1110-1144`），挂载/权限错误已处理（`:1147-1184`、
    `:1191-1206`）；添加目录扫描仍是 `os.walk` 整份返回（`repository.py:2562`、
    `archive.py:294`）。
  - 可观测性：`config.HOME_WIITHON_LOGS_PROCESO` 已定义
    （`core/config.py:47-48`）且文档承诺 `proceso.log`，但全仓库没有任何 handler
    （`tasks.py:43`、`repository.py:40` 只建 logger，`ui/app.py` 未配置 logging），
    列为 T5；`Task.started_at`/`finished_at`（`tasks.py:186-187`）从不输出，列为 T7。
  - 判定不适用并写明原因：Python 缓冲区调优/稀疏文件（内核快路径 + `wit` 负责
    镜像分割）、跨设备 `copy+delete` 移动（无该功能，staging 建在库根
    `repository.py:2201`）、`as_completed`（调度器已负责顺序/优先级）、列表懒加载
    与日志行数上限（无应用内日志视图，单分区几十到几百游戏，待 T0 基线）、
    AppImage/Flatpak（会重复发行版 Qt 与系统 `wwt`/`wit`/`bsdtar`）。
  - 未新增任何依赖：T0 用 stdlib + 现有 pytest 开关，T5 用
    `logging.handlers.RotatingFileHandler`，T7 只用日志。
- **验证：**
  - 全量 `QT_QPA_PLATFORM=offscreen ... pytest -q` → **844 passed, 1 skipped**
    （跳过项为无 `makepkg` 的 `.SRCINFO` 检查），与 0.9.4 基线一致；本次无行为
    改动，故未新增用例。
  - `.venv/bin/python -m compileall -q wiithon_ng wiithon_ng.py`、
    `make-srcinfo.py --check`、`bash -n scripts/*.sh
    packaging/debian/build-deb.sh`、`git diff --check`、Markdown 相对链接检查
    全部通过。
  - 隔离 HOME/XDG 的无头入口冒烟输出
    `No WBFS partition found | 0 partitions · 0 games · DB v7` 并以 0 退出；
    `util.getVersionRevision()` → `('0.9.5', '')`。
  - 沙箱缺 `libEGL.so.1`：从 `deb.debian.org` 取 `libegl1` 解包到 `/tmp`，用
    `LD_LIBRARY_PATH` 运行 Qt 用例，未安装系统包。
- **未解决/未验证：** 阶段 7 中标注需要真机的项目（两块 WBFS 盘并行、4 GiB 级
  U 盘复制取消、中断真实 `wwt`/`wit` 写操作后的部分写入与刷新）全部未执行；
  Arch `makepkg` 实体安装与真实 `dpkg` 安装同样未验证。T1 需要与数据层负责人
  对齐 repository 事务与锁边界后才能实施。

### `feat(perf): implement phase 7 T0-T5` / 0.10.0 审查

- **Scope:** 按阶段 7 实施 T0-T5（T6/T7 不做）：新增 `scripts/benchmark.py`；
  `device.PartitionLocks` 增加共享注册表与 owner 重入/移交；`repository` 写操作
  改按设备取同一注册表锁、`_write_lock` 只覆盖 SQLite 事务；两处 FAT32 `.wbfs`
  复制改分块并可取消/上报字节；`repository.scan_add_directory()`、
  `archive.find_images()` 改 `os.scandir` 并支持取消/进度，添加目录扫描与预检移入
  `ScanWorker`；`TaskManager` 进度按 10 Hz 合并并保证最终 100%；新增
  `core/logging_setup.py` 轮转日志与任务生命周期日志。同步版本 0.10.0
  （revision 15）、CHANGELOG 双语、README/AGENTS/TODO/TESTING/REFACTOR-PLAN/
  ACCEPTANCE。
- **发现与处理（文件:行）：**
  - `wiithon_ng/services/device.py:25` 的 `PartitionLocks` 原用 `threading.Lock`，
    无法让“调度器取锁、worker 释放、worker 内 repository 再次取同一设备”共存。
    改为每设备 `threading.Lock` + `_owners`/`_depth` 记账：同一 owner 重入，
    `reown()` 把锁移交给执行任务的 worker；`release()` 允许跨线程释放以保留队列
    原有契约。`tests/test_device.py` 增加重入/移交/单例用例，
    `tests/test_import_layout.py` 的互斥断言改为跨线程验证。
  - `wiithon_ng/services/repository.py:48` 的全局 `_write_lock` 原先包住外部工具，
    导致不同设备串行。新增 `_device_lock()`（排序取锁、每 0.1 s 轮询取消），
    `sync_library/add_game/rename_*/delete_game/format_partition/clone_game/
    _fat32_add_game` 均在设备锁内先完成列举/测量，事务只用于写库；`_partition_usage()`
    与 `_list_partition_games()` 把 `wwt` 调用移出事务。公开函数签名与错误/刷新语义
    未变，`rename_idgame` 在锁内重新检查重复。
  - `repository.py` 原 `shutil.copyfile`（转换与提取）改为 `_copy_file()`：
    `copy_file_range` 不可用时回退 read/write，每 MiB 检查取消并按字节上报，
    取消删除半成品；多卷提取按总字节计算百分比并清理已复制文件。
  - `repository.scan_add_directory()`/`archive.find_images()` 改为 `scandir`
    DFS，保持隐藏项/`SKIP_DIRS`/符号链接目录不跟随的旧语义与确定性顺序；
    `archive.extract_archive()` 不再把 `find_images` 的 0% 扫描进度发到工具进度之后，
    避免进度回退。
  - `tasks.py` 新增 `_PROGRESS_INTERVAL=0.1`：重复百分比事件最多 10 Hz；克隆全部的
    `index/total/stage` 变化、百分比回退与最终 100% 强制送达。`_complete()` 对
    DONE 且已上报进度的任务补发最终 100%。相关既有用例改为断言最终 100% 与步骤
    事件，不再依赖可能被合并的中间百分比。
  - `tasks.py` 调度器只在 `_slots`（`max_workers` 个）可用时派发任务：原先
    `_ready` 队列可堆积多个已标记 RUNNING 且已持设备锁的任务，单 worker 时低优先级
    任务会先占住 ready 且占着分区锁，使后到的高优先级任务无法插队（既有
    flaky 用例 `test_high_priority_jumps_the_queue`、`test_cancelled_pending_task_never_runs`
    本次全量失败即由此暴露）。worker 结束时释放槽位并唤醒调度器；连续 8 次隔离
    重跑两组用例均通过。
  - `core/logging_setup.py` 用 `RotatingFileHandler`（1 MiB×3，`WIITHON_NG_LOG_LEVEL`
    覆盖），幂等安装；`tasks.py` 记录 queued/started/finished/cancelled（kind、
    devices、status、exit、error）。`ui/app.py` 在 `QApplication` 前调用。
- **验证：**
  - 分项：`tests/test_device.py`、`tests/test_repository_locks.py`、
    `tests/test_fat32_write.py`、`tests/test_folder_scan.py`、
    `tests/test_logging.py`、`tests/test_tasks_runtime.py`、
    `tests/test_archive_clone_ui.py` 等均通过。
  - 全量 `QT_QPA_PLATFORM=offscreen ... pytest -q` → **876 passed, 1 skipped**
    （跳过项为无 `makepkg` 的 `.SRCINFO` 检查）。
  - `.venv/bin/python -m compileall -q wiithon_ng wiithon_ng.py`、
    `make-srcinfo.py --check`、`bash -n scripts/*.sh
    packaging/debian/build-deb.sh`、`git diff --check` 通过。
  - T0 基线（改动前，同一机器、virtiofs、`--repeat 3`）：library-scan 0.0125 s、
    add-folder-scan 0.0169 s、model-500 0.0004 s、model-2000 0.0015 s、
    copy-256MiB 1.0636 s / 240.7 MiB/s；改动后基准与说明见
    `docs/TESTING.md` §7。
- **未解决/未验证：** T6（窗口跨设备并行）与 T7（耗时/吞吐埋点）未实施；真实
  4 GiB U 盘/FAT32 复制取消、双盘并行、结束真实 `wwt`/`wit` 后的部分写入、Arch
  `makepkg`/`dpkg` 实体安装均未执行，已列入 `docs/ACCEPTANCE-hardware.md`
  HW-66..HW-69。已知偶发
  `tests/test_tasks_runtime.py::test_cancelled_pending_task_never_runs` 与
  `test_high_priority_jumps_the_queue` 本次全量曾失败一次，隔离重跑通过，
  按既有 flaky 处理，未声称修复。

### 0.11.0 — 阶段 7 T6（跨设备并行开关）与 T7（任务耗时/吞吐日志）

- **提交范围：** `wiithon_ng/services/tasks.py`（`parallel_devices` 开关、
  `PARALLEL_DEVICE_WORKERS=4`、`_task_duration()`、`_log_task_final()`，
  pending 取消与 `_complete()` 统一走该日志，`_emit_final_progress()` 保留字节
  计数）、`wiithon_ng/services/progress.py`（`Progress` 新增可选
  `bytes_done`/`bytes_total`）、`wiithon_ng/services/repository.py`
  （`_copy_file()` 填充字节计数）、`wiithon_ng/ui/main_window.py`
  （`WIITHON_NG_PARALLEL_DEVICES=1` 显式打开）、
  `tests/test_tasks_runtime.py`（5 个 T6 用例）、`tests/test_logging.py`
  （2 个 T7 用例）、`tests/test_fat32_write.py`（字节计数断言），以及
  0.11.0 版本元数据/CHANGELOG/README/AGENTS/TODO/TESTING/REFACTOR-PLAN/
  ACCEPTANCE-hardware 同步。
- **审查结论：**
  - 默认 worker 由 2 改为 1，恢复 0.10 之前的串行行为；`max_workers` 显式传入
    仍然优先，既有调用方（测试、直接构造 `TaskManager` 的代码）不受影响。
  - 同设备串行仍由 `_take_eligible()` 在派发前非阻塞 `try_acquire`
    `task.lock_devices` 的全部锁保证（`tasks.py:1018`），开关只影响 worker 数，
    没有改动调度/锁协议，克隆的多设备取锁顺序不变，未引入新死锁路径。
  - `Progress` 的新字段有默认值 `None`，旧的单参数/双参数构造（含测试与
    `ui` 层）保持可用；`_emit_final_progress()` 用 `getattr` 读取并原样传给
    最终 100% 事件，避免完成任务丢失吞吐数据（`tasks.py:1195-1206`）。
  - `_log_task_final()`（`tasks.py:753-776`）在 pending 取消路径
    （`tasks.py:1013-1016`）与运行结束路径（`tasks.py:1208-1217`）都在
    `finished_at` 赋值之后调用，耗时不会为负；pending 取消因没有 `started_at`
    记 0.000s，语义上表示「未执行」，不是错误。仅在 `bytes_done` 非空时追加
    吞吐，`wwt`/`wit` 只输出百分比的任务不会伪造 MB/s。
  - `bytes_done`/`bytes_total` 只来自分块 FAT32 复制；已核对 `_copy_file()` 的
    取消分支不会把半成品字节当作完成量上报，最终 100% 由
    `_emit_final_progress()` 补齐。
  - `MainWindow` 只读环境变量、默认 `False`，没有把开关接到设置界面，符合
    「默认不启用、待真机验收」的要求；无新增依赖，日志仍走标准库 `logging`。
  - 未发现需要在本提交内修复的缺陷；未做性能声明，日志每任务一行，
    `_progress_milestone`/节流逻辑未改。
- **验证：**
  - 分项：`tests/test_logging.py tests/test_tasks_runtime.py
    tests/test_fat32_write.py` → **61 passed**；另外单独运行
    `test_task_qt.py`、`test_clone_convert.py`、`test_clone_all.py`、
    `test_archive_add.py`、`test_repository_locks.py`、`test_startup_order.py`
    均通过（这些文件合并到一次 pytest 进程时在 `MainWindow.__init__` 崩溃，
    已在 0.10.0 基线的临时 worktree 复现同样崩溃，与本次改动无关）。
  - 全量 `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q`
    → **883 passed, 1 skipped**（跳过项为无 `makepkg` 的 `.SRCINFO` 检查；
    首轮因 `.SRCINFO` 仍写 0.10.0 失败一次，`make-srcinfo.py --write` 后重跑
    通过）。
  - `python3 -m compileall -q wiithon_ng wiithon_ng.py`、无头冒烟、
    `python3 packaging/arch/make-srcinfo.py --check`、`bash -n`（`scripts/*.sh`、
    `packaging/debian/build-deb.sh`）、`git diff --check` 通过。
- **未解决/未验证：**
  - T6 仅代码就绪且默认关闭：真实双盘重叠、热插拔、I/O 失败与部分写入恢复
    需按 `docs/ACCEPTANCE-hardware.md` HW-70 在专用介质上人工验收；未运行、
    未声称通过。
  - 真实 4 GiB FAT32 复制取消（HW-66/HW-67）、中断 `wwt`/`wit` 后的部分写入
    （HW-68）、Arch `makepkg`/`dpkg` 实体安装均未执行。
  - 已知偶发 `tests/test_tasks_runtime.py::test_cancelled_pending_task_never_runs`
    与 `test_high_priority_jumps_the_queue` 本次全量未复现失败，仍按 flaky 记录。

### 0.12.0 — L1 core library / explicit storage initialization / public façade

- **提交范围：** `wiithon_ng/__init__.py`、`api.py`（新增）、`core/config.py`、
  `core/paths.py`、`core/util.py`、`core/wiitdb_schema.py`、
  `services/repository.py`、`services/wiitdb_import.py`、`ui/app.py`、
  `scripts/benchmark.py`；`pyproject.toml`、`MANIFEST.in`（新增）、
  `tests/test_core_library.py`（新增）与受影响的 XDG/版本/布局/启动测试；
  `docs/LIBRARY.md`（新增）、README/README_CN、CHANGELOG、AGENTS、TODO、
  TESTING、REFACTOR-PLAN、ACCEPTANCE-hardware 及 0.12.0 版本元数据。
- **数据/API 契约：** 导入不再创建 XDG/DB、建表、安装日志、删除旧库、复制资源
  或导入 Qt。`repository.initialize(paths=None, database_path=None,
  create_schema=False, engine=None)` 显式发布引擎/session；仅传
  `database_path` 时只创建 DB 父目录。`reset_storage()` 只 detach/dispose，
  不删除文件。`api.__all__` 聚合现有 dataclass、异常和已实现操作，未为占位
  功能新增 API；不承诺 1.0 冻结。
- **独立审查发现与处理：**
  - 中：路径切换/建目录失败会留下新路径与旧引擎的分裂状态
    （`repository.py:94-157`）。已保存路径快照，在发布新引擎前完成目录、
    engine 与 schema 准备；失败时恢复路径/cover 配置并释放候选 engine。新增
    `test_failed_path_initialization_restores_previous_storage` 验证旧引擎和
    失败前后的游戏列表不变。
  - 低：`wiitdb_schema.session` 是普通 `Session`，旧清理代码调用不存在的
    `remove()`（`wiitdb_schema.py:30-52`）。已保留 `scoped_session` 注册表并
    通过 `remove_current_session()` 清理当前线程；新增
    `test_reset_storage_removes_scoped_session_before_dispose`。其他线程的
    session 仍须在停止 worker 后由其自身线程清理，文档明确要求先停止工作。
  - 低：源码版本测试可能被已安装 distribution 元数据干扰。相关进程内/子进程
    测试现在显式屏蔽 `_installed_version`，生产逻辑仍为 metadata 优先、
    `doc/VERSION` 回退。
  - 自查补齐 façade 的 `Task`/`TaskEvent`/`JobKind`/`Priority`/`Toolchain` 等
    构造队列作业所需类型；73 个导出名均有 docstring 和 0.12 compatibility
    note，测试逐一断言。
- **复审结果：** 最终差异未发现新的阻断问题。初始化保持进程内锁和每线程
  session 约定；未改设备锁、任务调度、外部 argv 或数据库 schema。无性能提升
  声明。版本 `0.12.0` / revision `17`、pyproject、PKGBUILD 与 `.SRCINFO` 一致。
- **实际验证：**
  - 最终冻结代码全量 `LD_LIBRARY_PATH=/tmp/wiithon-qt-libs/...
    QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q`
    → **897 passed, 1 skipped in 152.78s**；共收集 898 项，唯一 skip 为无
    `makepkg` 的 `.SRCINFO` 检查。
  - `python -m compileall -q wiithon_ng wiithon_ng.py` 通过；直接运行 Makefile
    等价无头冒烟 `pytest -q tests/test_smoke_offscreen.py` → **3 passed**。
    沙箱没有 `make`，因此 `make qt-check` 本身未执行（command not found）。
  - `packaging/arch/make-srcinfo.py --check`、`bash -n scripts/*.sh
    packaging/debian/build-deb.sh`、`git diff --check` 通过。
  - `.venv/bin/python -m build --outdir /tmp/wiithon-dist-012` 成功生成
    `wiithon_ng_core-0.12.0-py3-none-any.whl` 与 `.tar.gz`；
    `twine check` 两者均 **PASSED**。wheel 23 个文件，无 `ui/`、translations、
    resources/scripts/tests；sdist 39 个文件，仅核心源码、LICENSE/README、
    `doc/VERSION`/`REVISION` 与 `docs/LIBRARY.md` 等。
  - 新建无 PySide6 venv 安装最终 wheel：`__version__` 与 metadata 均为 0.12.0，
    导入前/后无 XDG 创建，临时 DB 建表、空分区/游戏读取、偏好写入通过；
    `import PySide6` 确认不存在。另用 SQLAlchemy **1.4.54** 验证初始化、
    建表、读取和偏好通过。
  - `bash packaging/debian/build-deb.sh --distro debian --suite trixie
    --version 0.12.0 --output /tmp/wiithon-deb-review` 成功；`dpkg-deb -c`
    确认仍含 `wiithon_ng/ui/app.py`、`api.py` 和 translations。Arch PKGBUILD
    直接复制 `ui/*.py`，不经过 core-only 包列表；未执行 `makepkg` 实体安装。
- **数据风险/未验证：** 未运行真实 USB/WBFS/FAT32 添加、删除、格式化、克隆、
  取消或故障恢复，不能由假工具测试推断硬件通过。未执行 Arch 实体安装、真机
  双盘并行或 PyPI 上传。`wiithon-ng-core` 于 2026-12-19 查询 PyPI 为 404
  （未占用），未改名、未发布。核心 wheel 不含自动检测脚本，嵌入方需提供应用
  `scripts/` 路径；`gui` extra 仅添加 PySide6，不包含被排除的桌面 UI。
