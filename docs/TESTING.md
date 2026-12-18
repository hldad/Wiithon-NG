# 测试与冒烟运行说明

面向 Wiithon-NG 开发与打包：如何在本地跑 pytest、无头启动 Qt 界面，以及各场景
对应的用例。相关约定见 [TODO-pyside6.md](TODO-pyside6.md) §6。

## 1. 环境准备

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -U pip
pip install PySide6 SQLAlchemy pytest
```

- Python 3.10+；本轮集成验证环境为 Python 3.13 + PySide6 6.11.3 + SQLAlchemy 2.0。
- **GTK3 不是运行前提**：`util.py` 已改为懒加载 GTK，`wiithon_ng.py`、
  `wiithon_ng.repository` 与整个 pytest 套件都能在未安装 PyGObject/GTK3 的主机上
  运行。`python -c "import util"` 后 `gi` 不会出现在 `sys.modules` 中。
- **系统图形库**：PySide6 需要 `libEGL.so.1` / `libGL.so.1`（无头模式同样会加载）。
  Debian/Ubuntu：`sudo apt install libegl1 libgl1`；Arch：`mesa`。
- 无需 `make compile`，也不需要 `wwt`/`wbfs_file` 等二进制：测试用假脚本替代
  detector 与 wrapper。
- `.venv/`、`.pytest_cache/` 已在 `.gitignore` 中，不要提交。

## 2. 运行测试

全部测试统一放在仓库根目录的 `tests/`（`pytest.ini` 中 `testpaths = tests`），
一次 `pytest` 即可收集数据层、任务层、模型、设置与无头 UI 用例。

```bash
# 全量（QT_QPA_PLATFORM=offscreen 由 tests/conftest.py 设置）
python -m pytest -q

# 只跑数据层（读写与四类同步场景）
python -m pytest -q tests/test_data_layer.py tests/test_repository_sync.py

# 只跑无头 UI 冒烟
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_smoke_offscreen.py

# 或者用 Makefile
make test        # 全量
make qt-check    # compileall + 无头冒烟
```

当前 0.2 的预期结果：

```text
488 passed, 1 skipped
```

- `tests/conftest.py` 会把 `HOME` 重定向到临时目录，避免污染 `~/.wiithon-ng`
  以及 `config` 导入时的删库/建目录副作用。
- `tests/test_no_gtk_in_qt.py` 在屏蔽 `gi`/`gi_compat` 的子进程里导入
  `wiithon_ng.repository`，并静态扫描 Qt 源码的 import；`util` 懒加载 GTK 落地后
  该用例正常通过（不再有 xfail）。
- 不依赖 GTK3，因此没有 skip；缺少 PySide6 时只有 UI 用例会带原因跳过。
  唯一的跳过项是 `tests/test_srcinfo.py` 在无 `makepkg` 环境下跳过真实
  `.SRCINFO` 比对。
- 已知偶发：`tests/test_tasks_runtime.py::test_cancelled_pending_task_never_runs`
  在满载/慢机器上会因取消与 worker 出队的竞争偶发失败，单独运行稳定
  （见 [TODO-pyside6.md](TODO-pyside6.md) §8）。

CI 由独立的 `.github/workflows/ci.yml` 承担：push/PR 到 `main` 时安装
Python 3.13、PySide6、SQLAlchemy、pytest 以及 Qt 运行库 `libegl1`/`libgl1`，
然后执行与本地一致的 `QT_QPA_PLATFORM=offscreen python -m pytest -q`。发布
workflow `build-packages.yml` 保持独立，不在 CI 中构建包。

## 3. 场景矩阵（假 detector / wrapper）

| 场景 | 用例 | 断言要点 |
| --- | --- | --- |
| 无硬件 | `test_no_hardware_keeps_existing_library` | `refreshed == False`，原有分区与游戏保留 |
| 仅 WBFS | `test_wbfs_only_populates_library` | 分区 `kind == wbfs`，游戏数/标题/ID 写入 |
| FAT32 + WBFS | `test_fat32_and_wbfs_partitions_are_listed_separately` | 两个分区各自列表，按设备过滤正确 |
| FAT32 + `wbfs/` 目录 | `test_reported_layout_is_detected_and_listed` | 路径含两个连续空格、中文、单引号、括号、方括号时分区与游戏仍入库 |
| `ls` 失败 | `test_ls_failure_does_not_wipe_games` | 空间数据更新，已有游戏不被清空（TODO §9 回归） |

外加：

- `tests/test_data_layer.py`：写操作（重命名标题/IDGAME、删除、添加、提取、
  格式化）与假 wrapper 的端到端行为。
- `tests/test_models.py`、`tests/test_game_model.py`：搜索/分区过滤（大小写
  不敏感、标题与 IDGAME）与列排序。
- `tests/test_no_gtk_in_qt.py`：静态扫描 `wiithon_ng/*.py` 与 `wiithon_ng.py`，
  禁止 `gi` / `gtk` / `gi_compat` 等导入，并在子进程验证无 GTK 导入。
- `tests/test_settings_dialog.py`、`tests/test_window_state.py`、
  `tests/test_details_panel.py`：设置对话框、列宽/分区记忆、详情空态。
- `tests/test_smoke_offscreen.py`：主窗口构建、刷新线程收敛、空状态、
  有数据时的列表与详情（无 WIITDB 元数据、无封面降级）。
- `tests/test_write_actions.py`：主窗口写操作集成——按选择/分区启用动作、
  删除与格式化确认框取消、添加/提取的任务进度与取消、成功后刷新并恢复选择、
  失败错误回显；重命名/删除/格式化的忙碌进度框与 Cancel 按钮（点击后置取消
  事件、进度框关闭）、`RepositoryCancelled` 只提示“Operation cancelled”而不
  弹错误框、取消后强制刷新（格式化取消依赖 `sync_library` 重新检测分区类型）
  与动作状态恢复。
- `tests/test_ui_precheck.py`：主窗口 P0 预检接线——添加前汇总并跳过重复游戏、
  同一批次重复文件、坏镜像/非 Wii 与缺失文件；提取前按
  `FORMATO_WBFS_SALIDA` 计算目标，阻止不可写、空间不足、FAT 4 GiB 与不可预测
  布局，成功后状态栏显示实际目标路径。
- `tests/test_clone_convert_ui.py`：主窗口克隆/转换接线——克隆按 WBFS 源/目标
  分区与 wrapper 可用性启用，目标选择、确认/取消、进度与取消、成功后刷新
  目标分区并恢复克隆游戏选中；转换只提供受支持的格式对，覆盖确认与取消、
  预检/执行失败提示、成功显示实际输出路径。
- `tests/test_fat32_ui.py`：空 FAT32 界面接线——侧栏区分空 FAT32、已有
  `wbfs/` 只读库与未挂载设备（未挂载条目不可选）；空 FAT32 上添加/删除/
  重命名/提取/克隆与详情按钮保持禁用而格式化启用；格式化两次确认均可取消，
  确认后调用 `repository.format_partition`、显示进度框、Cancel 停止工具，
  成功后刷新并把侧栏切到新的 WBFS 分区；zh_CN 关键文案有翻译。
- `tests/test_detect_paths.py`：检测链路回归——`wbfs/` 目录布局、含空格/引号
  的挂载点与检测脚本路径、缺空间数据的分区记录、`WIITHON_NG_WRAPPER` 传递。
- `tests/test_tasks_*.py`、`tests/test_progress.py`、`tests/test_device.py`：
  任务队列、进度解析、取消与分区锁。

## 4. 手工无头冒烟

不依赖 pytest 的最小验证（等价于 TODO §6 的 snippet）：

```bash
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
```

真实 detector 下当前输出：

```text
No WBFS partition found | 0 partitions · 0 games · DB v7
smoke ok
```

## 5. 打包相关

```bash
make run-qt      # 启动 PySide6 界面：python3 wiithon_ng.py
make qt-compile  # python3 -m compileall -q wiithon_ng wiithon_ng.py
```

- Arch：`packaging/arch/PKGBUILD` 依赖已加 `pyside6`，会安装 `wiithon_ng/`、
  `wiithon_ng.py` 与 `wiithon_ng/translations/*.qm`，并提供 `/usr/bin/wiithon-ng`
  启动器（旧 GTK 入口为 `/usr/bin/wiithon-ng-gtk`）。
  `tests/test_packaging_layout.py` 解析安装规则并模拟 `install` 布局，
  防止“源码有 `.qm`、装好的包却没有”的回归。
- Debian：`debian/control` 仅保留旧的 GTK3 入口，已标注不再积极维护；
  Qt 成果请走 Arch 打包或直接 `python3 wiithon_ng.py`。

## 6. 发布前真机验收

自动化测试使用假 detector/wrapper，无法覆盖真实 USB、分区格式与失败恢复。
发布前按 [ACCEPTANCE-hardware.md](ACCEPTANCE-hardware.md) 在 WBFS 与 FAT32
介质上人工执行添加、删除、重命名、提取、格式化，以及取消、失败、空间不足
场景，并保留记录作为发布依据。
