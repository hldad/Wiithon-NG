# legacy/ — legacy GTK3 front-end (reference only)

**English** | [中文](#legacy--旧-gtk3-前端仅作参考)

These modules are the pre-PySide6 interface: the GTK3 window, the command line
and the small GTK helpers they use. They are kept only as a behavioural
reference for the Qt rewrite and are removed once feature parity is reached
(`docs/REFACTOR-PLAN.md` phase 5).

- Do not add features or behaviour here. Bug fixes are accepted only when they
  keep the reference usable.
- The Qt shell (`wiithon_ng/`, `wiithon_ng.py`) must never import this package;
  `tests/test_no_gtk_in_qt.py` enforces that rule.
- The entry point stays at the repository root: `python3 wiithon_ng_gtk.py`
  (installed as `/usr/bin/wiithon-ng-gtk`). It puts the repository root on
  `sys.path`, so the shared modules (`config`, `util`, `wiitdb_schema`) are
  still imported as top-level modules and `import legacy.<module>` resolves.
- These modules need PyGObject/GTK3 and the Python `libxml2` binding. CI has
  neither, so this package is verified by `compileall` only; the GTK window
  itself needs a manual start on a GTK host.

---

# legacy/ — 旧 GTK3 前端（仅作参考）

[English](#legacy--legacy-gtk3-front-end-reference-only) | **中文**

本目录是被 PySide6 取代的旧界面：GTK3 窗口、命令行入口以及它们用到的小型 GTK
组件。它们仅作为 Qt 重写的行为参考保留，功能对齐后随
`docs/REFACTOR-PLAN.md` 的第 5 阶段一起删除。

- 不再新增任何功能或行为；只有在保持参考可用时才接受缺陷修复。
- Qt 侧（`wiithon_ng/`、`wiithon_ng.py`）不得导入本包，由
  `tests/test_no_gtk_in_qt.py` 强制校验。
- 入口仍在仓库根目录：`python3 wiithon_ng_gtk.py`（安装为
  `/usr/bin/wiithon-ng-gtk`）。它把仓库根目录放进 `sys.path`，因此共享层
  （`config`、`util`、`wiitdb_schema`）仍以顶层模块导入，`import legacy.<模块>`
  也能解析。
- 这些模块依赖 PyGObject/GTK3 与 Python 的 `libxml2` 绑定；CI 两者都没有，
  因此本包只做 `compileall` 校验，GTK 窗口仍需在 GTK 主机上人工启动验证。
