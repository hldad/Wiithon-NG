# Wiithon-NG — Repository Guidelines

This file is the entry point for AI coding agents and human contributors. Read it
before changing code, docs, or packaging. For detailed status and procedures see
[`docs/TODO-pyside6.md`](docs/TODO-pyside6.md),
[`docs/TESTING.md`](docs/TESTING.md), and
[`docs/ACCEPTANCE-hardware.md`](docs/ACCEPTANCE-hardware.md). Library consumers
and core-only packaging rules are documented in
[`docs/LIBRARY.md`](docs/LIBRARY.md).

## Project

Wiithon-NG is a GNU/Linux Wii backup manager, a PySide6 rewrite of the original
Wiithon project (<https://launchpad.net/wiithon>). It writes ISO/WBFS/WDF images
to WBFS partitions or to a FAT32 `wbfs/` library and manages the games stored
there (rename, delete, extract, clone, covers, metadata).

- License: GNU General Public License v3 (GPLv3); see [`LICENSE`](LICENSE).
- Single entry point: `wiithon_ng.py` (PySide6). The GTK3 interface and the old
  command line were retired in 0.5, so the project no longer depends on GTK.
- User directories follow the XDG Base Directory specification: config in
  `$XDG_CONFIG_HOME/wiithon-ng` (default `~/.config/wiithon-ng`), data/DB in
  `$XDG_DATA_HOME/wiithon-ng` (default `~/.local/share/wiithon-ng`), cache/covers
  in `$XDG_CACHE_HOME/wiithon-ng` (default `~/.cache/wiithon-ng`), state/logs in
  `$XDG_STATE_HOME/wiithon-ng` (default `~/.local/state/wiithon-ng`), runtime in
  `$XDG_RUNTIME_DIR/wiithon-ng` (only when set; otherwise lock files live in
  cache/runtime). Legacy `~/.wiithon` and the old `~/.wiithon-ng` are neither
  read nor migrated.

## Repository map

| Path | Purpose |
| --- | --- |
| `wiithon_ng.py` | PySide6 entry point; calls `wiithon_ng.ui.app.main()`. |
| `wiithon_ng/api.py` | Since 0.12.0, documented common core-library façade and `__all__`; it imports no Qt and is not a frozen 1.0 API. |
| `wiithon_ng/ui/` | Qt shell: `app.py`, `main_window.py`, `models.py`, `settings_dialog.py`, `theme.py`, `i18n.py`, `cover_ui.py`, `wiitdb_ui.py`, `task_qt.py`. |
| `wiithon_ng/services/` | GTK-free services: `repository.py`, `tasks.py`, `toolchain.py`, `device.py`, `progress.py`, `covers.py`, `archive.py`, `wiitdb_import.py`. They may import `core` and each other, never `ui`. |
| `wiithon_ng/translations/` | Qt translation source and compiled catalogue; stays at the package root. |
| `wiithon_ng/core/` | Shared, GTK-free business layer: `config.py`, `xdg_paths.py`, `util.py`, `wiitdb_schema.py`, `logging_setup.py`, plus `paths.py` for resource-root/version resolution. Import these as `wiithon_ng.core.*`; no root-level compatibility modules are provided. |
| `scripts/` | Detection/debug shell scripts resolved by `config.SCRIPTS_DIR` (`DETECTOR_*`) and `benchmark.py`, the opt-in performance harness. |
| `docs/` | Rewrite TODO (`TODO-pyside6.md`), test guide (`TESTING.md`), hardware acceptance checklist (`ACCEPTANCE-hardware.md`), directory refactor plan (`REFACTOR-PLAN.md`) and the historical Spanish documents in `history/`. |
| `tests/` | Unified pytest suite: data layer, task queue, models, settings, headless UI. |
| `packaging/` | `arch/PKGBUILD`, `.SRCINFO`, `make-srcinfo.py`; `debian/build-deb.sh`. |
| `Makefile`, `.github/workflows/` | Build helpers (`run-qt`, `qt-check`, `test`) and CI/release workflows. |
| `CHANGELOG.md`, `doc/VERSION`, `doc/REVISION`, `NOTES.md`, `pyproject.toml` | Release notes, version mapping, the append-only code review log, and the Python project metadata/pytest configuration. |
| `doc/`, `docs/history/`, `resources/` | `doc/` only holds the runtime `VERSION`/`REVISION` metadata and `LICENCIA`; the historical Spanish documents live in `docs/history/`; `resources/` has the bundled images, icons and GNOME Files extension (renamed from `recursos/` in 0.9.2). |

The vendored C/C++ helper sources (`libwbfs_binding/`, `wbfs_file_2.9/`,
`unrar-nonfree/`, `wiimms-wbfs-tool/`) were removed in 0.9.0. Never re-add them:
the Wii tooling comes from the distribution (`wit` for `wwt`/`wit`/`wdf`,
`libarchive` for `bsdtar`) and is driven only by
`wiithon_ng/services/toolchain.py`.

## Environment

- Python 3.13 in CI (minimum supported is Python 3.10). Use a local virtual
  environment; never install Python dependencies system-wide with `sudo`.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -U pip
pip install PySide6 SQLAlchemy pytest
```

- Qt runtime libraries: `libegl1 libgl1` on Debian/Ubuntu (`mesa` on Arch).
  They are required even for headless Qt runs. GTK3/PyGObject is **not** required
  and is no longer shipped or imported anywhere.
- The Wii tooling comes from the distribution: `wit` (Arch/Debian) provides
  `wwt`/`wit`/`wdf`, and `libarchive` (`libarchive-tools` on Debian/Ubuntu)
  provides `bsdtar`. Nothing is compiled from this repository any more;
  `make compile` is kept as a no-op for old scripts. Tests fake the tools
  through the `WIITHON_NG_*` overrides, and real add/extract/format and
  conversion operations need the packages installed:

```bash
sudo pacman -S wit libarchive                 # Arch
sudo apt install wit libarchive-tools         # Debian/Ubuntu
```

- Tests do not require the system tools (they install fake
  `wwt`/`wit`/`bsdtar` executables through the `WIITHON_NG_*` overrides).
  Real add/extract/format operations need `wwt` for WBFS partitions, `wit` for
  image conversions and FAT32 `wbfs/` files, and `bsdtar` for RAR/7z unpacking.
- Accessing raw block devices requires membership in the `disk` group.

## Commands

Run these from the repository root unless noted.

```bash
# Full test suite (conftest also forces offscreen Qt and isolates HOME)
QT_QPA_PLATFORM=offscreen python3 -m pytest -q

# Headless UI smoke only
QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_smoke_offscreen.py

# Syntax check
python3 -m compileall -q wiithon_ng wiithon_ng.py

# Makefile helpers
make test        # full pytest suite
make run-qt      # start the PySide6 UI (python3 wiithon_ng.py)
make qt-compile  # compileall on wiithon_ng and wiithon_ng.py
make qt-smoke    # headless smoke test
make qt-check    # qt-compile + qt-smoke

# Arch package metadata consistency (use --write after editing PKGBUILD)
python3 packaging/arch/make-srcinfo.py --check

# Shell syntax check for maintained scripts
for f in scripts/*.sh packaging/debian/build-deb.sh; do
  bash -n "$f"
done
```

- Expected result (0.12.0): `897 passed, 1 skipped` (the skip is the real
  `.SRCINFO` check when `makepkg` is unavailable; 898 tests collected).
- Known flaky test: `tests/test_tasks_runtime.py::test_cancelled_pending_task_never_runs`
  may fail under heavy load; rerun in isolation before investigating.
- The manual headless smoke snippet and scenario matrix are in
  [`docs/TESTING.md`](docs/TESTING.md).
- Real USB/WBFS/FAT32 writes, cancellation, and failure recovery must be checked
  manually against [`docs/ACCEPTANCE-hardware.md`](docs/ACCEPTANCE-hardware.md).

## Architecture rules

- **Core imports stay inert.** `import wiithon_ng`, `wiithon_ng.api`,
  `wiithon_ng.core.*` and `wiithon_ng.services.*` must not create XDG
  directories, open/create the default database, configure logging, migrate or
  delete old databases, copy assets or import Qt. Database consumers call
  `repository.initialize(...)`; the Qt application does so explicitly in
  `ui/app.py`. Do not restore module-level engines/sessions or the old
  `AUTOINIT` import hook. The `wiithon-ng-core` wheel contains only the root,
  `core` and `services` packages; do not add UI/resources/translations to it.
  `PySide6` belongs to the `gui` extra/source application, not core dependencies.
- **No GTK anywhere.** Every Python source in the repository (Qt shell, shared
  layer, tests, build scripts) must never import `gi`, `gtk`, `gobject`, `pango`
  or `gi_compat`, and the retired `legacy` package must not come back. This is
  enforced by the whole-tree scan in `tests/test_no_gtk_in_qt.py`.
- **One-way UI → services → core dependency.** The Qt modules live in
  `wiithon_ng/ui/` and may import `wiithon_ng.services.*` and
  `wiithon_ng.core.*`; services must never import `wiithon_ng.ui`, and
  `core/` must not import either upper layer.
  `tests/test_import_layout.py` enforces the boundary and the public import
  surface.
- **GTK-free data layer.** `wiithon_ng/services/repository.py` may reuse
  `wiithon_ng.core.config`, `wiithon_ng.core.util`, and
  `wiithon_ng.core.wiitdb_schema`; keep the business layer free of UI toolkits and
  implement new behavior in the data/task layer instead of the widgets.
- **Writes go through the repository.** Database and filesystem mutations are
  wrapped in repository transactions and per-partition locks
  (`wiithon_ng/services/device.py`, `PartitionLocks`). The UI must never write the
  database or device files directly; it calls repository functions and renders
  returned dataclasses.
- **Tasks own external tools.** `wiithon_ng/services/tasks.py` (with `ui/task_qt.py` as the
  Qt signal bridge) owns command construction (argv lists, no `shell=True`),
  priorities, progress parsing, cancellation, and partition locking. Long
  operations run in background threads; the UI thread must not block.
- **Threading.** Database access follows the one-session-per-thread convention.
  Refresh and write operations must converge cleanly so no QThread warnings are
  emitted when windows close.
- **UI scope.** Keep business logic out of widgets; reuse the shared `config` /
  `util` / `wiitdb_schema` modules and the repository API rather than duplicating
  logic in the interface.

## Boundaries

- The vendored C/C++ helper directories (`libwbfs_binding/`, `wbfs_file_2.9/`,
  `unrar-nonfree/`, `wiimms-wbfs-tool/`) were deleted in 0.9.0; do not restore
  them. `resources/` and the historical documents in `docs/history/` must not be
  modified unless the task explicitly asks for it.
- `resources/` is the read-only install asset tree that `wiithon_ng.core.paths`
  resolves (`WIITHON_NG_FILES` → package-adjacent root →
  `<prefix>/share/wiithon-ng` → `/usr/share/wiithon-ng`). Never move user data
  (covers, database, logs) into it and never migrate the XDG directories into
  the source tree.
- Do not delete user data: never remove the XDG user directories (`~/.config`,
  `~/.local/share`, `~/.cache`, `~/.local/state` entries for `wiithon-ng`) or
  device contents as a side effect, and keep confirmation prompts for
  destructive operations such as delete and format.
- Do not commit virtualenvs, `__pycache__`, build outputs, native binaries,
  packaging artifacts, secrets, or tokens. `.gitignore` already covers
  these paths.
- `.bzr/` is gone; do not recreate Bazaar metadata or attempt bzr-to-git history
  conversion. The root `.bzrignore` was deleted in 0.7 and is not referenced
  anywhere; `.gitignore` is the only ignore file.
- Coordinate before changing shared entry points, CI workflows, or packaging
  files; keep changes scoped to the task.

## Version and release

- Current version: `0.12.0` (`doc/VERSION` maps revision `17` to `0.12.0`; see
  `doc/REVISION`). Versions use Semantic Versioning (`X.Y.Z`); a
  backward-compatible feature release raises the minor number.
- `doc/VERSION` + `doc/REVISION` are the single source of truth for the version;
  the copy in `pyproject.toml` only feeds Python tooling and must be bumped in
  the same release commit (`tests/test_core_paths.py` fails when they diverge).
- Every push to `main` must ship a release. On top of the latest `main`:
  1. Add the new `## [X.Y.Z] - YYYY-MM-DD` section at the top of `CHANGELOG.md`.
  2. Update the revision mapping in `doc/VERSION` and bump `doc/REVISION`, then
     keep `pyproject.toml` (and `packaging/arch/PKGBUILD`/`.SRCINFO`) aligned.
  3. Commit with `chore(release): bump version to X.Y.Z`.
  4. Create an annotated tag: `git tag -a vX.Y.Z -m "Wiithon-NG X.Y.Z"` (for
     example `v0.9.3`). Push `main` first, then push the tag.
  5. Never move or reuse an existing tag.
- The `build-packages.yml` workflow extracts the GitHub Release body from the
  matching `## [X.Y.Z]` section of `CHANGELOG.md`; update the changelog before
  tagging. The release job requires `contents: write` permission.
- Fast-forward pushes only. Never force-push, and never commit directly to
  `main`; use a branch and merge back.
- Keep the remote clean: only `main` and official `vX.Y.Z` tags remain after a
  release; delete temporary feature branches once merged.
- Before pushing, run the full offscreen pytest suite, `compileall`, and the
  headless smoke check.

## Documentation conventions

- User-facing documentation is bilingual with English as the primary language:
  `README.md` is English and `README_CN.md` is Chinese, and the two files link to
  each other at the top.
- `CHANGELOG.md` separates each version into English and Chinese sections.
- Keep internal docs current with code changes: update
  `docs/TODO-pyside6.md` checkboxes/status, `docs/TESTING.md` expected results,
  and `docs/ACCEPTANCE-hardware.md` when behavior changes.
- `NOTES.md` is the append-only code review log. Add new entries; never remove
  or rewrite earlier review history.

## Commit and PR rules

- Use Conventional Commits with a scope where useful: `feat(qt):`, `fix(qt):`,
  `test(qt):`, `docs:`, `ci(pkg):`, and `chore(release): bump version to X`.
- Make small, focused commits. Never edit `main` directly; branch from the latest
  `main` (for example `rewrite/<area>` or a task-specific branch) and rebase
  before merging. Parallel work may use `git worktree`.
- Code changes must include tests (or a reproducible smoke procedure when a test
  is not feasible).
- PR descriptions must state the validation commands run and their actual
  results, plus known limitations or unverified items.
- Before creating a commit, review all code changes included in that commit for
  code structure and maintainability, performance, correctness and bug risks,
  and whether the design is appropriately simple. Prioritize readable code and
  measurable performance improvements; do not claim performance gains without
  evidence.
- Record that review in the root `NOTES.md` before committing: commit scope,
  actionable findings with file and line references (or explicitly state that no
  findings were identified), and the tests or build checks run with their
  results. Fix in-scope findings before committing and record any unresolved
  findings. Keep entries concise and append-only.

## Agent checklist

- Before starting, read `docs/TODO-pyside6.md`, `docs/TESTING.md`, and
  `docs/ACCEPTANCE-hardware.md`, plus the modules relevant to the task.
- Do not fabricate hardware results. Automated tests use a fake detector and
  fake `wwt`/`wit`/`bsdtar` executables and cannot replace the real-device
  checklist in `docs/ACCEPTANCE-hardware.md`; mark any unverified item
  explicitly.
- Confirm destructive operations (delete, format, overwrite) with the user or
  the existing UI confirmation flow before proceeding.
- Keep edits minimal and scoped; do not add unrelated refactors or
  documentation files.
- After changes, run the relevant checks and report the actual results,
  including failures or skips:
  - `QT_QPA_PLATFORM=offscreen python3 -m pytest -q`
  - `python3 -m compileall -q wiithon_ng wiithon_ng.py`
  - `python3 packaging/arch/make-srcinfo.py --check` when packaging changes
  - `bash -n <script>` when shell scripts change

## Attribution

Wiithon-NG is distributed under the GNU General Public License v3 (GPLv3); the
full text is in [`LICENSE`](LICENSE). It is based on the original **Wiithon**
project (<https://launchpad.net/wiithon>); original copyright and license notices
are preserved in [`doc/LICENCIA`](doc/LICENCIA). Contributions are accepted
under GPLv3.
