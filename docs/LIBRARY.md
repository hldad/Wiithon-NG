# Wiithon-NG core library usage

**English**

`wiithon-ng-core` is the Qt-free data and device-services layer extracted from
the Wiithon-NG desktop application. It provides partition/game dataclasses,
SQLite preferences and WIITDB metadata, image validation, repository operations,
cover caching, external-tool command construction, progress parsing,
cancellation and the in-process task queue. It does **not** include the PySide6
windows, translations, image resources, desktop entry or a new command-line
interface.

- Distribution name: `wiithon-ng-core` (not uploaded to PyPI by this task).
- Python: 3.10 or newer; verified on Python 3.13.
- Platform: GNU/Linux. Device discovery and writes depend on Linux mount
  tables, removable-media paths, `udev`/distribution scripts and the external
  Wii tools.
- Required Python dependency: `SQLAlchemy>=1.4` (the current suite uses
  SQLAlchemy 2.0). No Qt, GTK or PyGObject import is required.
- API status: the common façade was added in **0.12.0**. The project follows
  0.x Semantic Versioning; this is not a frozen 1.0 API. The existing
  `wiithon_ng.core` and `wiithon_ng.services` import paths remain available for
  advanced callers.

## Installation

From a built wheel in this repository:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install dist/wiithon_ng_core-0.12.0-py3-none-any.whl
```

From a source checkout:

```bash
pip install .
```

`pip install build twine` provides the release verification tools:

```bash
python -m build
python -m twine check dist/*
```

The `gui` extra (`pip install 'wiithon-ng-core[gui]'`) installs `PySide6` for
running or developing the **source-tree desktop application**. The core wheel
intentionally does not contain `wiithon_ng/ui/`, so this extra alone does not
turn the installed core distribution into the full desktop application.
Arch/Debian/Makefile application packages remain the supported GUI delivery
mechanism.

## Explicit initialization and XDG isolation

Importing `wiithon_ng`, `wiithon_ng.api`, `wiithon_ng.core.*` or
`wiithon_ng.services.*` has no storage side effects: it does not create XDG
directories, open or create a database, install log handlers, migrate/delete
old databases or copy bundled covers. Importing `wiithon_ng.api` also does not
import Qt.

The XDG paths are resolved when `wiithon_ng.core.config` is imported. Set the
environment before importing Wiithon-NG when embedding it in an isolated
service or test:

```bash
export HOME=/srv/wiithon/home
export XDG_CONFIG_HOME=/srv/wiithon/config-base
export XDG_DATA_HOME=/srv/wiithon/data-base
export XDG_CACHE_HOME=/srv/wiithon/cache-base
export XDG_STATE_HOME=/srv/wiithon/state-base
export XDG_RUNTIME_DIR=/run/wiithon
```

An absolute `WIITHON_NG_HOME` root can instead provide `config/`, `data/`,
`cache/`, `state/` and `runtime/` children. The legacy `~/.wiithon` and
`~/.wiithon-ng` directories are neither read nor migrated.

Database-backed calls require one explicit initialization per process:

```python
import wiithon_ng.api as api

storage = api.initialize(
    paths="/srv/wiithon/profile",  # optional; see below
    create_schema=True,
)
print(storage.database_path)
```

`paths=` accepts either a profile root with the five child directories or a
mapping such as `{"data": "...", "cache": "..."}`. It rebinds the derived
`config` path constants and creates the selected profile directories. Calling
`initialize()` with no arguments prepares the normal XDG profile and uses its
default SQLite database, matching desktop startup.

For a completely independent temporary database, pass only
`database_path=...`:

```python
storage = api.initialize(
    database_path="/tmp/wiithon-test/library.db",
    create_schema=True,
)
```

This creates only the database parent directory; it does not create unrelated
XDG profile directories. `create_schema=True` uses SQLAlchemy `create_all`
with check-first behaviour for a new or compatible database. It is **not** a
schema migration, and an older/incompatible schema must be handled separately
after a reviewed backup and migration plan. Initialization never calls the
destructive old-version database remover and never copies covers.

For embedding with an existing SQLAlchemy engine, pass `engine=engine`.
`api.reset_storage()` disposes and detaches the process engine without deleting
files; it is primarily useful for tests and process shutdown. Reconfiguration
should happen before worker threads start.

Logging is likewise explicit. If desired, call:

```python
from wiithon_ng.core.logging_setup import configure_logging

configure_logging()  # XDG state/logs/proceso.log; or pass an explicit path
```

## Minimal read example

The following reads only the configured database and does not detect hardware
or modify a device:

```python
import wiithon_ng.api as api

api.initialize(database_path="/tmp/wiithon-demo/library.db",
               create_schema=True)

partitions = api.load_partitions()
games = api.load_games()                 # all partitions
wii_sports = api.load_games("/dev/sdb1") # one stored device
if games:
    details = api.load_details(games[0])
    print(games[0].title, details.genres, details.synopsis)

api.set_preference("example-key", "example-value")
assert api.get_preference("example-key") == "example-value"
```

Returned partition, game, detail, validation and result objects are frozen
dataclasses; ORM instances and sessions do not cross the public boundary.
`api.sync_library()` performs hardware detection and updates stored rows.
Read operations still require initialization because they open a session.

## Images, writes and destructive operations

The façade exposes validation and the existing repository operations,
including `check_add_image`, `add_game`, `add_archive`, `scan_add_directory`,
`extract_game`, `delete_game`, `rename_title`, `rename_idgame`,
`format_partition`, `clone_game`, `clone_all`, `convert_image` and their target
pre-checks. These are not dry-run wrappers around the write functions:

- `add_game`, `delete_game`, `format_partition`, cloning and conversion can
  modify real files, filesystems or partition contents.
- Call the corresponding `*_target`/`check_*` function first and show its
  `errors` and `warnings` to the user. `ok` is true only when `errors` is empty.
- The library has no GUI confirmation dialogs. An embedding application must
  obtain explicit user confirmation for delete, overwrite and format.
- Formatting is limited by the existing command builder to explicit force
  mode and rejects dangerous `/dev` targets, but that does not make a real
  device write safe. Verify the device path and back up important data.

Example validation flow:

```python
check = api.check_add_image("/dev/sdb1", "/images/game.iso")
if not check.ok:
    raise RuntimeError(check.message)

game = api.add_game("/dev/sdb1", "/images/game.iso")
```

## External tools and hardware detection

The Python distribution contains no native Wii helper and does not compile
one. Install these distribution packages:

| Executable | Provided by | Used for |
| --- | --- | --- |
| `wwt` | `wit` (Arch/Debian/Ubuntu) | WBFS listing/space and partition add/remove/rename/extract/format/clone flows |
| `wit` | `wit` | ISO/WBFS/WDF conversion and FAT32 image operations |
| `wdf` | `wit` | WDF capability/container support |
| `bsdtar` | `libarchive` on Arch, `libarchive-tools` on Debian/Ubuntu | RAR/7z extraction |

Resolution checks `WIITHON_NG_WWT`, `WIITHON_NG_WIT`, `WIITHON_NG_WDF` and
`WIITHON_NG_BSDTAR` first, then `PATH`. The overrides may be absolute paths and
are also the supported way to inject test doubles. Missing tools raise a
repository/task error that names the package to install; basic database reads,
cover-cache path handling and WIITDB XML validation do not require them.

Automatic partition discovery additionally uses the shell scripts
`wiithon_autodetectar.sh`, `wiithon_autodetectar_fat32.sh` and, for some
layouts, `wiithon_autodetectar_lector.sh`. Those scripts belong to the desktop
application/source tree and are not installed by the core wheel. Set
`WIITHON_NG_SCRIPTS_DIR` **before importing** Wiithon-NG to point at the
application's `scripts/` directory (for example
`/usr/share/wiithon-ng/scripts`), or set `WIITHON_NG_FILES` to the application
resource root. Without them, direct DB reads and explicitly supplied device
operations can still be used, but automatic detection cannot enumerate
hardware. Raw block-device access generally requires membership in the `disk`
group and the appropriate mount permissions.

## Cancellation and progress

Long repository operations accept `cancel_event=threading.Event()` and many
accept `on_progress=...`:

```python
import threading
import wiithon_ng.api as api

cancel = threading.Event()

def show_progress(progress):
    print(progress.percent, progress.message)

game = api.add_game(
    "/dev/sdb1", "/images/game.iso",
    cancel_event=cancel,
    on_progress=show_progress,
)
```

- `add_game`, `extract_game`, `clone_game` and `convert_image` emit
  `wiithon_ng.services.progress.Progress` values when the tool reports progress.
- `clone_all` emits `CloneAllProgress`, including the current game, total count
  and `clone`/`skipped`/`failed` stage.
- `add_archive` reports its existing archive stages through its own callback
  contract; see its function docstring.
- WIITDB `download_wiitdb`, `validate_wiitdb`, `import_wiitdb` and
  `update_wiitdb` accept `cancel=` and `on_progress=callback(stage, current,
  total)`. Stages include `download`, `retry`, `extract`, `validate`, `import`
  and `commit`; cancellation may be an event, a zero-argument callable or a
  truthy value depending on the existing helper.

Cancellation stops/reaps the child process where supported and rolls back the
database transaction. **It cannot roll back a filesystem or WBFS partition.**
A cancelled add/delete/extract/format/clone may leave a partial file or device
change, so call `sync_library()` and treat affected rows as stale. A cancelled
WIITDB import is one transaction and is rolled back.

For queued work, use `TaskManager`, `Task`, `JobKind`, `Priority` and
`Toolchain` from `wiithon_ng.api` (also available in their original service
modules); the Qt bridge is intentionally excluded from the core distribution.

## Thread, session and process-lock boundaries

- Each repository call opens and closes its own SQLAlchemy session. Do not
  share ORM objects or sessions between threads; use the returned dataclasses.
- Database transactions are serialised by an in-process reentrant write lock.
  Device operations use the process-wide `PartitionLocks` registry shared by
  direct repository calls and `TaskManager`. Same-device jobs are serialised;
  different devices may overlap when the queue has parallel workers enabled.
- These are **thread locks, not cross-process file locks**. Running two
  independent Python processes against the same SQLite database or the same
  block device is not supported by this layer. Use one library process for a
  device, and do not run `wwt`/`wit` manually against a device while a library
  write is in progress.
- The task queue is in-process too. Creating a second `TaskManager` in the same
  process shares the repository device registry, but separate processes have
  separate registries.

## WIITDB and covers

`validate_wiitdb()` reads a local ZIP/XML without opening a database session.
`import_wiitdb()` and `update_wiitdb()` require initialized storage and perform
the catalogue import in one transaction:

```python
info = api.validate_wiitdb("/downloads/wiitdb.zip")
stats = api.import_wiitdb(
    "/downloads/wiitdb.zip",
    languages=("EN",),
    primary_language="EN",
)
print(info.game_count, stats.added, stats.updated)
```

Cover downloads are independent of the database. `CoverCache` defaults to the
XDG cache directory resolved at import time and accepts an explicit `root`,
proxy and fetcher. `CoverRequest`/`CoverResult` are plain dataclasses; network
and invalid-image failures are reported per result rather than requiring Qt.

## Version resolution

`wiithon_ng.__version__` and `core.paths.get_version()` first use
`importlib.metadata` for `wiithon-ng-core` (falling back to the legacy
`wiithon-ng` distribution name). In an uninstalled source checkout they fall
back to `doc/VERSION` plus `doc/REVISION`. Wheel installs therefore do not need
the source tree, `doc/` or `resources/`.

## Verification scope

The automated suite uses fake detectors and fake `wwt`/`wit`/`wdf`/`bsdtar`
executables. It proves command construction, parsing, data contracts,
transactions and cancellation behaviour only under those doubles. It does not
replace real USB/WBFS/FAT32 acceptance testing in
[ACCEPTANCE-hardware.md](ACCEPTANCE-hardware.md). No real-device result should
be inferred from a green unit suite.
