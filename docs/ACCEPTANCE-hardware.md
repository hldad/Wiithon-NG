# Hardware acceptance checklist (pre-release)

**English** | [中文](#真机验收清单发布前)

This checklist is executed manually on real USB storage before a release. It
covers the core write operations on WBFS and FAT32 partitions, plus failure,
cancellation and out-of-space scenarios. The automated cases under `tests/` use
a fake detector and fake `wwt`/`wit`/`bsdtar` executables: they only prove that
the logic and the UI wiring are correct and **cannot replace this checklist**.

System tools are required for a real run
(`wiithon_ng/services/toolchain.py`):
`wwt` for WBFS partitions, `wit` for image conversions and the FAT32 `wbfs/`
files, `bsdtar` for RAR/7z unpacking. Arch: `pacman -S wit libarchive`;
Debian/Ubuntu: `apt install wit libarchive-tools`. Wiithon-NG no longer ships or
builds any helper, so those packages are the only providers and a missing one
is reported with its install hint. Check the resolved
paths and versions before starting with
`python3 -c "from wiithon_ng.services.toolchain import diagnostics; print(diagnostics())"`.
Formatting an image file instead of a drive is the isolated way to exercise
`wwt format` without hardware; destructive drive cases stay on media C only.

Automated coverage is described in [TESTING.md](TESTING.md); the packaging
layout of `wiithon_ng/translations/*.qm` is regression-checked by
`tests/test_packaging_layout.py`.

## 1. Prerequisites

### 1.1 Candidate version and environment

- Candidate version (tag/commit): `________________`
- Installation method: run from source with `python3 wiithon_ng.py` / install the
  Arch package — cover at least the real shipping method
- Dependencies: PySide6, SQLAlchemy, system Wii tools (`wit` for
  `wwt`/`wit`/`wdf`, `libarchive`/`libarchive-tools` for `bsdtar`), system
  graphics libraries `libegl1`, `libgl1`
- Record: tester, date, distribution and kernel, PySide6/SQLAlchemy versions,
  USB device model
- Keep the full startup log in the terminal; any Python traceback or warning
  such as `QThread: Destroyed while thread is still running` is logged as a
  defect

### 1.2 Test media

Prepare and label the following media; **all data must be disposable**:

| Label | Medium | Purpose |
| --- | --- | --- |
| A | WBFS partition, ≥ 8 GB, two pre-installed deletable games, ≥ 2 GB free | Add, delete, rename, extract |
| B | FAT32 partition with `<mountpoint>/wbfs/<game>/*.wbfs` (USB Loader layout), at least one game | FAT32 library detection and write operations (add/delete/rename/extract), destructive format check |
| C | FAT32 partition with at least one disposable `.wbfs` file under `wbfs/`, ≥ 8 GB | Destructive case for successful formatting |
| D | Writable directory/partition, ≥ 4.48 GiB free (4693504 KiB) | Successful ISO extraction case |
| E | Writable directory/partition, < 4.48 GiB free | ISO extraction out-of-space case |

Notes:

- A FAT32 partition is only detected when `wbfs/` exists under the mount point
  and contains at least one `.wbfs` file; a plain empty FAT32 volume does not
  appear in the sidebar, so it cannot be formatted from this UI.
- Formatting wipes **all** files on the partition, including files outside the
  Wiithon-NG library; medium C must be a dedicated test device.
- The FAT32 `wbfs/` layout is a writable library: add, delete, rename and
  extract are enabled and go through the FAT32 repository helpers; the format
  button can convert FAT32 to WBFS but destroys that directory, so keep the
  double confirmation.
- Prepare one valid ISO (with at least one large file), one WBFS and one WDF
  image, plus a file with an `.iso`/`.wbfs` extension but invalid content.
- Snapshot the database file (default
  `~/.local/share/wiithon-ng/bdd/wiithon-ng_db_ver-7.db`; if `XDG_DATA_HOME` or
  `WIITHON_NG_HOME` is set, use the actual path) and the partition contents
  before every destructive round, so ghost records or data loss can be
  identified. Cover cache defaults to `~/.cache/wiithon-ng/` and process logs
  default to `~/.local/state/wiithon-ng/logs/`; the old `~/.wiithon-ng` is not
  migrated automatically.

## 2. Startup, detection and action state

| ID | Step | Expected result | Result |
| --- | --- | --- | --- |
| HW-00 | From the installed package (Arch/deb or `make install`), unset `WIITHON_NG_FILES` and start the UI; optionally inspect `config.WIITHON_FILES`, `config.SCRIPTS_DIR` and `util.getVersionRevision()` with `PYTHONPATH` pointing at the installed app | `WIITHON_FILES` is `/usr/share/wiithon-ng` (or the chosen prefix), scripts resolve under `scripts/`, the bundled icons/images are read from `<root>/resources/`, bundled covers/version data load, and the version helper reports 0.12.2; no import of a removed root `config.py` occurs | ☐ |
| HW-01 | Insert A and B, start `python3 wiithon_ng.py` | Main window shows; sidebar lists both partitions with capacity; A shows its games, B shows the games inside `wbfs/`; status bar counts are correct; no abnormal log | ☐ |
| HW-02 | Start with no Wii partition, then rescan | Empty state "No WBFS partition found"; no crash; the existing library is not wiped | ☐ |
| HW-03 | Select A, check menu/toolbar/details buttons | Add, extract, rename, delete enabled; format disabled (not supported for WBFS) | ☐ |
| HW-04 | Select B, check menu/toolbar/details buttons | Add (image/archive/folder), extract, rename and delete enabled; clone/clone-all disabled (WBFS source only); format enabled; sidebar label shows `FAT32 (wbfs library)` without "read-only" | ☐ |
| HW-05 | Unplug A and refresh (B still inserted) | No crash; A records are pruned per the current sync policy while B is kept; after reinserting A and refreshing the games return. Unplug everything and refresh: existing library records are not wiped | ☐ |
| HW-05a | On disposable test media, make the FAT32 `wbfs/` root or one game subdirectory unreadable (permissions/removal during scan), then refresh | Refresh fails with the directory path; the previous game rows and current list remain, with no partial deletion; restore access and refresh successfully | ☐ |
| HW-06 | Restart the application | Partition selection, game list, rename and delete results persist; no duplicates after refresh | ☐ |

## 3. WBFS partition A: add

| ID | Step | Expected result | Result |
| --- | --- | --- | --- |
| HW-10 | Select A and add a valid ISO | Progress dialog shows; after success the list shows the correct title/IDGAME/size; free space decreases; still present after restart | ☐ |
| HW-11 | Add one WBFS and one WDF image | Both formats are stored with correct title/IDGAME; a failure leaves no half record | ☐ |
| HW-12 | Add two images selected at once | A single progress dialog processes them in order; both games appear; the status bar reports the added count | ☐ |
| HW-13 | Add the same image again | An "already exists" error appears; no duplicate row; partition contents unchanged | ☐ |
| HW-14 | Add an image with a valid extension but invalid content | Reports unsupported/not a Wii image; no new record; the application stays usable | ☐ |
| HW-15 | Add a large ISO and press "Cancel" during progress | "Cancelling" shows; the operation finally reports cancellation; after refresh there is no corrupt/half record; the source image is untouched | ☐ |
| HW-16 | Make free space on A smaller than the image and add again | The operation fails with an error; no new record; no crash; existing library/games are kept | ☐ |
| HW-17 | Unplug A during an add (only on test devices safe to power off) | A failure message instead of a crash; the failed transaction rolls back with no ghost record; reinsert and refresh to recover | ☐ |
| HW-18 | Try rename/delete/add while an add is running | Other write operations are disabled; a message asks to wait for the current operation; no concurrent writes to the same partition | ☐ |
| HW-19 | Add a multi-image RAR/7z archive, wait until extraction finishes and the first WBFS write is active, then cancel | The writer stops promptly, the task ends as cancelled, no later image is added, temporary extraction files are removed and existing database rows remain; refresh and inspect the device for partial WBFS state and record any leftover for manual cleanup | ☐ |

## 4. WBFS partition A: rename (title / IDGAME)

| ID | Step | Expected result | Result |
| --- | --- | --- | --- |
| HW-20 | Select a game and rename the title (with Chinese, spaces, quotes, brackets) | After the busy indicator the list and details title update; IDGAME unchanged; the new title persists after restart | ☐ |
| HW-21 | Change only IDGAME to 6 uppercase letters/digits | The list ID updates and the row is reselected; the partition-level ID is synced; kept after restart | ☐ |
| HW-22 | Change title and IDGAME together | Both take effect with a single refresh; details and list agree | ☐ |
| HW-23 | Confirm with an empty title | The dialog shows "Title cannot be empty", stays open and does not write to the partition | ☐ |
| HW-24 | Enter an IDGAME shorter/longer than 6 characters or with symbols | Input is restricted or a 6-character letter/digit requirement is shown; nothing is written | ☐ |
| HW-25 | Set IDGAME to the ID of an existing game on the same partition | An "already exists" error shows; the ID is unchanged; the title stays changed if it was modified in the same operation (not atomic today — record the actual behaviour) | ☐ |
| HW-26 | Open the rename dialog and cancel | Title and IDGAME unchanged; no database/partition write | ☐ |

## 5. WBFS partition A: delete

| ID | Step | Expected result | Result |
| --- | --- | --- | --- |
| HW-30 | Delete a game and choose "No" in the confirmation | List, partition and database unchanged | ☐ |
| HW-31 | Delete a game and confirm "Yes" | Delete progress shows; on success the row disappears and free space increases; it does not come back after restart | ☐ |
| HW-32 | Delete the last game on the partition | The partition empty state shows; status bar counts and space update | ☐ |
| HW-33 | Make deletion fail (read-only mount, unplug, ...) | The failure reason shows; the database transaction rolls back and the row remains; no crash and refresh recovers | ☐ |

## 6. Extract

| ID | Step | Expected result | Result |
| --- | --- | --- | --- |
| HW-40 | Extract an ISO from A to D | After progress the status bar reports "Extraction complete"; an `.iso` named after the game title is created; the file is non-empty and recognised by image tools; the game stays in the library | ☐ |
| HW-41 | Extract a WBFS from A to D | A `.wbfs` file is created; the source game stays in the library; if the output name differs from `IDGAME.wbfs`, record the actual wrapper output | ☐ |
| HW-42 | Extract a WDF from A to D | `Title [IDGAME].wdf` is created; the file is non-empty; the source game is unaffected | ☐ |
| HW-43 | Extract again onto an existing output file, first "No" then "Yes" | "No" neither overwrites nor starts a task; "Yes" overwrites the old file and only the new result remains | ☐ |
| HW-44 | Extract an ISO to E (< 4.48 GiB free) | Immediately reports "Not enough space to extract the ISO"; no progress dialog; no file created | ☐ |
| HW-45 | Press "Cancel" during extraction | Cancellation state shows; no crash; the source game remains; check whether partial files were left in the target directory and log leftovers as a defect, then clean up manually | ☐ |
| HW-46 | Extract into a read-only directory or remove the target medium during extraction | A failure message shows; no crash; the source game and library records are unaffected | ☐ |
| HW-47 | Select a FAT32 game on B and extract ISO/WBFS | Extraction runs with progress and cancellation; the output file is created and the source game/database remain consistent; WDF is refused by the pre-check | ☐ |

## 7. Formatting

| ID | Step | Expected result | Result |
| --- | --- | --- | --- |
| HW-50 | Select C, run "Format as WBFS" and answer "No" to the first confirmation | Partition contents, game list and database unchanged | ☐ |
| HW-51 | Run again, answer "Yes" to the first confirmation and "No" to the second | No formatting; partition and library unchanged | ☐ |
| HW-52 | Format C (with files outside the library) after both confirmations | Format progress shows; afterwards the partition appears as WBFS in the sidebar with an empty game list; all old files are gone; still WBFS after restart | ☐ |
| HW-53 | Unplug the medium or make the wrapper fail during formatting | A failure message shows; no crash; the database does not mark the partition as formatted; refresh recovers | ☐ |
| HW-54 | Select A (WBFS) and check the format entry | Formatting is unavailable; there is no "format WBFS to another format" entry | ☐ |
| HW-55 | Select B (FAT32 with `wbfs/` games) | The format button is enabled and the warning says all data is deleted; do not actually run it without a dedicated backup | ☐ |

Note: the Qt interface currently supports FAT32 → WBFS only; re-formatting a
WBFS partition is out of scope for this version. If a release requires WBFS
formatting, raise a separate requirement with automated and hardware cases.

## 8. Cancellation, failure and exit

| ID | Step | Expected result | Result |
| --- | --- | --- | --- |
| HW-60 | Close the main window while an add/extract runs | The window waits for the task to settle or offers cancellation; no QThread warning; after reopening, library and partition agree | ☐ |
| HW-61 | Run another write operation after a failed task | The write lock is released and the buttons are re-enabled; no restart needed | ☐ |
| HW-62 | Compare database and partition before and after any failed operation | No ghost records; a failure does not delete existing games; error messages are readable | ☐ |
| HW-63 | Refresh immediately after a write/format and restart again | List, space, partition type agree with external tools/`df` (capacity may be rounded) | ☐ |
| HW-64 | Insert then remove the medium, repeat refresh and selection | No crash, no abnormal exit; a refresh without hardware does not wipe the existing library | ☐ |
| HW-65 | Run the whole flow with Chinese/spaced/single-quoted/bracketed mount points and game names | Add, rename, extract and delete do not fail because of path characters | ☐ |
| HW-66 | Extract a ≥ 4 GiB game from a FAT32 `wbfs/` library and cancel mid-copy | Copy stops within ~1 s, no partial `.wbfs`/`.wbf1` file is left, the source game and database rows are unchanged, and the list matches the folder after refresh | ☐ |
| HW-67 | Add a ≥ 4 GiB ISO to a FAT32 `wbfs/` library, watch the progress, then repeat and cancel mid-copy | Progress advances by copied bytes up to 100 %; a completed add leaves no staging folder; a cancelled add leaves no game folder or database row | ☐ |
| HW-68 | Interrupt a real `wwt`/`wit` write (kill the helper or unplug the medium) | The task ends as failed/cancelled and never reports success; device locks are released for the next operation; after refresh compare database and partition and record any partial write for manual repair | ☐ |
| HW-69 | Queue jobs on two USB devices and, while one runs, start a direct FAT32 write on the other | Same-device jobs stay serialised, the queue job and the direct write never touch the same partition, and unrelated devices are not blocked by the global database lock. Run it with the default single worker; cross-device job overlap is HW-70 | ☐ |
| HW-70 | Start with `WIITHON_NG_PARALLEL_DEVICES=1` and run queued jobs on two USB drives at once, then repeat with a cancel and with a helper failure | The two jobs really overlap (wall clock), jobs on the same drive still serialise, cancelling or failing one does not disturb the other, every lock is released afterwards, and closing the window converges without QThread warnings. **This is the gate for enabling cross-device parallelism by default; until it passes the switch stays off** | ☐ |

## 9. Records and conclusion

Record for every case: result (pass/fail/blocked), actual output, screenshots or
terminal logs, defect link.

| Summary item | Value |
| --- | --- |
| Pass / fail / blocked | `____ / ____ / ____` |
| Data loss or corruption | Yes / No (if yes, release must be blocked) |
| Unhandled exceptions, crashes, QThread warnings | Yes / No |
| Known limitations acknowledged | Yes / No |
| Conclusion | Release allowed / re-test after fixes |

Release gate: all P0 write-operation cases pass; failure/cancellation/
out-of-space scenarios cause no crash and no loss of existing data; known
limitations are explicitly accepted by the maintainer.

---

# 真机验收清单（发布前）

[English](#hardware-acceptance-checklist-pre-release) | **中文**

本清单用于发布前在真实 USB 存储上人工执行，覆盖 WBFS 与 FAT32 两类分区上的
核心写操作，以及失败、取消、空间不足场景。`tests/` 下的自动化用例使用假
detector 与假 `wwt`/`wit`/`bsdtar`，只能证明逻辑与界面接线正确，**不能替代本清单**。

真机运行需要系统工具（见 `wiithon_ng/services/toolchain.py`）：WBFS 分区用 `wwt`，镜像
转换与 FAT32 `wbfs/` 文件用 `wit`，RAR/7z 解包用 `bsdtar`。Arch：
`pacman -S wit libarchive`；Debian/Ubuntu：`apt install wit libarchive-tools`。
项目不再附带或编译任何辅助程序，这两个包是唯一来源，缺失时会直接给出安装提示。
开始前先确认路径与版本：
`python3 -c "from wiithon_ng.services.toolchain import diagnostics; print(diagnostics())"`。
无硬件时可用临时镜像文件演练 `wwt format`；破坏性整盘用例只允许在介质 C 上执行。

自动化覆盖情况见 [TESTING.md](TESTING.md)；`wiithon_ng/translations/*.qm` 的打包
布局由 `tests/test_packaging_layout.py` 回归校验。

## 1. 前置条件

### 1.1 候选版本与环境

- 候选版本（tag/commit）：`________________`
- 安装方式：源码运行 `python3 wiithon_ng.py` / Arch 包安装，至少覆盖实际发布方式
- 依赖：PySide6、SQLAlchemy、系统 Wii 工具（`wit` 提供 `wwt`/`wit`/`wdf`，
  `libarchive`/`libarchive-tools` 提供 `bsdtar`）、
  系统图形库 `libegl1`、`libgl1`
- 记录：执行人、日期、发行版与内核、PySide6/SQLAlchemy 版本、USB 设备型号
- 终端中保留完整启动日志，出现 Python traceback、`QThread: Destroyed while
  thread is still running` 等警告即记为缺陷

### 1.2 测试介质

准备并标记以下介质，**所有数据必须可丢弃**：

| 标记 | 介质 | 用途 |
| --- | --- | --- |
| A | WBFS 分区，≥ 8 GB，预置 2 个可删除游戏，剩余空间 ≥ 2 GB | 添加、删除、重命名、提取 |
| B | FAT32 分区，含 `<挂载点>/wbfs/<游戏>/*.wbfs`（USB Loader 布局），至少 1 个游戏 | FAT32 库识别与写操作（添加/删除/重命名/提取）、破坏性格式化验证 |
| C | FAT32 分区，含 `wbfs/` 下至少 1 个可丢弃 `.wbfs` 文件，≥ 8 GB | 格式化成功的破坏性用例 |
| D | 可写目录/分区，剩余空间 ≥ 4.48 GiB（4693504 KiB） | 提取 ISO 成功用例 |
| E | 可写目录/分区，剩余空间 < 4.48 GiB | 提取 ISO 空间不足用例 |

说明：

- 只有挂载点下存在 `wbfs/` 且其中至少有一个 `.wbfs` 文件的 FAT32 分区才会被
  识别为分区；普通空 FAT32 不会出现在侧栏，也就无法从本界面格式化。
- 格式化会清空分区内**所有**文件，包括不在 Wiithon-NG 库里的文件；C 号介质必须是
  专用测试盘。
- FAT32 的 `wbfs/` 目录布局是可写库：添加、删除、重命名、提取已启用并走
  FAT32 repository 辅助函数；格式化按钮可把 FAT32 转成 WBFS，但会销毁该目录，
  因此必须保留二次确认。
- 准备合法 ISO（至少一个较大文件）、WBFS、WDF 镜像各一份，以及一个扩展名为
  `.iso`/`.wbfs` 但内容非法的文件。
- 每轮破坏性操作前记录数据库文件（默认
  `~/.local/share/wiithon-ng/bdd/wiithon-ng_db_ver-7.db`；若设置了
  `XDG_DATA_HOME` 或 `WIITHON_NG_HOME`，以实际路径为准）与分区内容快照，便于
  判断是否出现幽灵记录或数据丢失。封面缓存默认位于
  `~/.cache/wiithon-ng/`，进程日志默认位于
  `~/.local/state/wiithon-ng/logs/`；旧 `~/.wiithon-ng` 不会自动迁移。

## 2. 启动、识别与动作状态

| ID | 步骤 | 期望结果 | 结果 |
| --- | --- | --- | --- |
| HW-00 | 从安装包（Arch/deb 或 `make install`）启动，先取消 `WIITHON_NG_FILES`；也可将 `PYTHONPATH` 指向安装后的应用，检查 `config.WIITHON_FILES`、`config.SCRIPTS_DIR` 与 `util.getVersionRevision()` | `WIITHON_FILES` 为 `/usr/share/wiithon-ng`（或所选前缀），脚本位于 `scripts/`，随包图标/图片从 `<root>/resources/` 读取，封面与版本数据可读取，版本辅助函数返回 0.12.2（或已安装分发的元数据版本）；不会导入已删除的根目录 `config.py` | ☐ |
| HW-01 | 插入 A、B 后启动 `python3 wiithon_ng.py` | 主窗口正常显示；侧栏列出两个分区及容量；A 显示游戏，B 显示 `wbfs/` 内游戏；状态栏计数正确；无异常日志 | ☐ |
| HW-02 | 在无任何 Wii 分区时启动，随后重新扫描 | 显示空状态“未找到 WBFS 分区”；不崩溃；已有库不被清空 | ☐ |
| HW-03 | 选中 A，检查菜单/工具栏/详情按钮 | 添加、提取、重命名、删除可用；格式化为不可用（WBFS 不支持此操作） | ☐ |
| HW-04 | 选中 B，检查菜单/工具栏/详情按钮 | 添加（镜像/压缩包/目录）、提取、重命名、删除启用；克隆/克隆全部禁用（仅 WBFS 源）；格式化启用；侧栏显示 `FAT32 (wbfs library)` 且不带“只读” | ☐ |
| HW-05 | 拔掉 A 后点击刷新（B 仍插着） | 不崩溃；A 的记录按当前同步策略被裁剪，B 保持；重新插入 A 并刷新后游戏恢复。再全部拔出后刷新，已有库记录不被清空 | ☐ |
| HW-05a | 在专用测试介质上令 FAT32 `wbfs/` 根目录或某个游戏子目录不可读（权限/扫描中移除），然后刷新 | 刷新失败并显示目录路径；旧游戏记录和当前列表保留，不发生部分删除。恢复访问后可成功刷新 | ☐ |
| HW-06 | 重启应用 | 分区选择、游戏列表、重命名结果、删除结果等状态持久；刷新后无重复条目 | ☐ |

## 3. WBFS 分区 A：添加

| ID | 步骤 | 期望结果 | 结果 |
| --- | --- | --- | --- |
| HW-10 | 选中 A，添加一个合法 ISO | 进度对话框显示；成功后列表出现正确标题/IDGAME/大小；分区剩余空间减少；重启后仍在 | ☐ |
| HW-11 | 分别添加一个 WBFS、一个 WDF 镜像 | 两种格式都能入库，标题/IDGAME 正确；失败时不留下半条记录 | ☐ |
| HW-12 | 一次多选两个镜像添加 | 一个进度对话框依次处理；两只游戏都出现；状态栏提示添加数量 | ☐ |
| HW-13 | 重复添加已在库中的同一镜像 | 弹出“已存在”错误；列表不出现重复行；分区内容不变 | ☐ |
| HW-14 | 选择扩展名合法但内容非法的镜像添加 | 提示不支持/不是 Wii 镜像；不新增记录；应用可继续操作 | ☐ |
| HW-15 | 添加较大 ISO，在进度中点击“取消” | 显示“正在取消”；最终提示操作已取消；列表刷新后无损坏/半条记录；源镜像不受影响 | ☐ |
| HW-16 | 让 A 剩余空间小于待添加镜像，再执行添加 | 操作失败并显示错误；无新增记录；应用不崩溃；已有库/游戏保留 | ☐ |
| HW-17 | 添加过程中拔掉 A（仅在可安全断电的测试设备上执行） | 显示失败错误而非崩溃；失败事务回滚，无幽灵记录；重新插入后可刷新恢复 | ☐ |
| HW-18 | 添加进行中尝试重命名/删除/再次添加 | 其他写操作被禁用；提示等待当前操作完成；不会并发写同一分区 | ☐ |
| HW-19 | 添加含多个镜像的 RAR/7z，等解压完成且首个 WBFS 写入开始后取消 | 写入进程及时终止，任务以取消结束，不再添加后续镜像；临时解压目录清理，已有数据库记录保留。随后刷新并检查设备上的部分 WBFS 状态，如有残留记录并人工清理 | ☐ |

## 4. WBFS 分区 A：重命名（标题 / IDGAME）

| ID | 步骤 | 期望结果 | 结果 |
| --- | --- | --- | --- |
| HW-20 | 选中游戏，重命名标题（含中文、空格、引号、括号等） | 忙碌提示后列表与详情标题更新；IDGAME 不变；重启后仍为新标题 | ☐ |
| HW-21 | 只改 IDGAME 为 6 位大写字母/数字 | 列表 ID 更新并恢复选中该行；分区层 ID 同步；重启后保持 | ☐ |
| HW-22 | 同时修改标题与 IDGAME | 两项都生效，只刷新一次；详情与列表一致 | ☐ |
| HW-23 | 标题留空后确定 | 对话框内提示“标题不能为空”，对话框不关闭，不写分区 | ☐ |
| HW-24 | IDGAME 少于/多于 6 位或含符号 | 输入被限制或提示必须为 6 位字母/数字；不写分区 | ☐ |
| HW-25 | 把 IDGAME 改成同分区已有游戏的 ID | 显示“已存在”错误；ID 不变；标题若已在同一次操作中改过则保持已改（当前非原子操作，记录实际行为） | ☐ |
| HW-26 | 打开重命名对话框后取消 | 标题与 IDGAME 均不变；无数据库/分区写入 | ☐ |

## 5. WBFS 分区 A：删除

| ID | 步骤 | 期望结果 | 结果 |
| --- | --- | --- | --- |
| HW-30 | 删除游戏，在确认框选择“否” | 列表、分区、数据库均不变 | ☐ |
| HW-31 | 删除游戏，确认“是” | 显示删除进度；成功后行消失、分区剩余空间增加；重启后不复活 | ☐ |
| HW-32 | 删除分区内最后一个游戏 | 显示该分区空状态；状态栏计数与空间更新 | ☐ |
| HW-33 | 用只读挂载/拔盘等方式让删除失败 | 显示失败原因；数据库事务回滚，行保留；应用不崩溃，可刷新恢复 | ☐ |

## 6. 提取

| ID | 步骤 | 期望结果 | 结果 |
| --- | --- | --- | --- |
| HW-40 | 从 A 提取 ISO 到 D | 进度完成后状态栏提示“提取完成”；生成以游戏标题命名的 `.iso`；文件非空且可被镜像工具识别；库内游戏仍在 | ☐ |
| HW-41 | 从 A 提取 WBFS 到 D | 生成 `.wbfs` 文件；源游戏仍在库；若输出名与 `IDGAME.wbfs` 不同，以实际 wrapper 输出为准并记录 | ☐ |
| HW-42 | 从 A 提取 WDF 到 D | 生成 `标题 [IDGAME].wdf`；文件非空；源游戏不受影响 | ☐ |
| HW-43 | 对已存在的输出文件再次提取，先选“否”再选“是” | 选“否”不覆盖且不启动任务；选“是”覆盖旧文件且只保留新结果 | ☐ |
| HW-44 | 选 E（剩余空间 < 4.48 GiB）提取 ISO | 立即提示“空间不足，无法提取 ISO”；不出现进度对话框；不生成文件 | ☐ |
| HW-45 | 提取过程中点击“取消” | 显示取消状态；不崩溃；源游戏仍在；检查目标目录是否留下部分文件，残留记为问题并手工清理 | ☐ |
| HW-46 | 提取到只读目录或在提取中移除目标介质 | 显示失败错误；不崩溃；源游戏与库记录不受影响 | ☐ |
| HW-47 | 选中 B 中 FAT32 游戏，提取 ISO/WBFS | 提取带进度并可取消；输出文件生成且源游戏/数据库一致；WDF 会被预检拒绝 | ☐ |

## 7. 格式化

| ID | 步骤 | 期望结果 | 结果 |
| --- | --- | --- | --- |
| HW-50 | 选中 C，执行“格式化为 WBFS”，第一次确认选“否” | 分区内容、游戏列表、数据库均不变 | ☐ |
| HW-51 | 再次执行，第一次选“是”，第二次确认选“否” | 不执行格式化；分区与库不变 | ☐ |
| HW-52 | 对 C（含库外文件）两次确认执行格式化 | 显示格式化进度；完成后分区以 WBFS 出现在侧栏、游戏列表为空；所有旧文件消失；重启后仍为 WBFS | ☐ |
| HW-53 | 格式化过程中拔盘/让 wrapper 失败 | 显示失败错误；不崩溃；数据库不把分区误标为已格式化；可刷新恢复 | ☐ |
| HW-54 | 选中 A（WBFS），检查格式化入口 | 格式化不可用；不存在“格式化 WBFS 为其他格式”的入口 | ☐ |
| HW-55 | 选中 B（含 `wbfs/` 游戏的 FAT32） | 格式化按钮可用且警告会删除全部数据；如无专用备份，不实际执行 | ☐ |

说明：当前 Qt 界面只支持 FAT32 → WBFS；WBFS 重新格式化不在本版本范围。若
发布要求支持 WBFS 格式化，需另立需求并补自动化与真机用例。

## 8. 取消、失败与退出

| ID | 步骤 | 期望结果 | 结果 |
| --- | --- | --- | --- |
| HW-60 | 添加/提取进行中关闭主窗口 | 窗口等待任务收敛或提示取消；不出现 QThread 警告；重开后库与分区一致 | ☐ |
| HW-61 | 任务失败后继续执行其他写操作 | 写操作互斥解除，按钮恢复；无需重启即可继续 | ☐ |
| HW-62 | 任一失败操作前后对比数据库与分区 | 不出现幽灵记录；失败不删除已有游戏；错误信息可读 | ☐ |
| HW-63 | 写入/格式化后立即刷新并再次重启 | 列表、空间、分区类型与外部工具/`df` 结果一致（容量允许四舍五入） | ☐ |
| HW-64 | 插入后再拔出介质，重复刷新与选择操作 | 无崩溃、无异常退出；不因无硬件刷新清空已有库 | ☐ |
| HW-65 | 中文/含空格/单引号/括号的挂载点与游戏名走完整流程 | 添加、重命名、提取、删除均不因路径字符失败 | ☐ |
| HW-66 | 从 FAT32 `wbfs/` 库提取 ≥ 4 GiB 游戏并在复制中取消 | 复制在约 1 秒内停止，不残留半成品 `.wbfs`/`.wbf1`，源游戏与数据库记录不变，刷新后列表与目录一致 | ☐ |
| HW-67 | 向 FAT32 `wbfs/` 库添加 ≥ 4 GiB ISO 并观察进度，随后重复一次并在复制中取消 | 进度按已复制字节推进到 100%；完成的添加不残留 staging 目录；取消的添加不留下游戏目录或数据库记录 | ☐ |
| HW-68 | 中断真实 `wwt`/`wit` 写操作（结束 helper 进程或拔出介质） | 任务以失败/取消结束，绝不谎报成功；设备锁释放以便后续操作；刷新后对比数据库与分区，记录部分写入并人工修复 | ☐ |
| HW-69 | 在两块 USB 盘上排队作业，并在其中一个运行时对另一块盘发起直接 FAT32 写 | 同设备作业保持串行，队列作业与直接写不会同时触碰同一分区，不同设备不被全局数据库锁阻塞。用默认单 worker 执行；跨设备作业重叠属于 HW-70 | ☐ |
| HW-70 | 以 `WIITHON_NG_PARALLEL_DEVICES=1` 启动，在两块 USB 盘上同时运行排队作业，再分别重复一次取消与一次 helper 失败 | 两个作业真正重叠（墙钟），同一块盘的作业仍串行，一端取消或失败不影响另一端，结束后所有锁已释放，关闭窗口无线程警告地收敛。**这是把跨设备并行改为默认开启的门槛；通过前开关保持关闭** | ☐ |

## 9. 记录与结论

每个用例记录：结果（通过/失败/阻塞）、实际输出、截图或终端日志、缺陷链接。

| 汇总项 | 值 |
| --- | --- |
| 通过 / 失败 / 阻塞 | `____ / ____ / ____` |
| 数据丢失或损坏 | 有 / 无（如有，必须阻断发布） |
| 未处理异常、崩溃、QThread 警告 | 有 / 无 |
| 已知限制是否已确认 | 是 / 否 |
| 结论 | 允许发布 / 修复后复验 |

发布门槛：全部 P0 写操作用例通过；失败/取消/空间不足场景不导致崩溃或已有数据
丢失；已知限制经维护者明确接受。
