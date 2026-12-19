#!/usr/bin/python3
# -*- coding: utf-8 -*-

"""Convenience façade for the Wiithon-NG core library.

.. versionadded:: 0.12.0

The objects below are the common, documented library entry points.  Their
compatibility note records the façade version; existing ``wiithon_ng.core`` and
``wiithon_ng.services`` module paths remain available for advanced callers.  This façade does not imply a 1.0 API freeze: incompatible
changes follow the project's 0.x SemVer policy and will be called out in the
changelog.  Importing this module never initialises storage; call
:func:`initialize` before database-backed operations.
"""

from wiithon_ng.core.util import StorageNotInitialized
from wiithon_ng.services import (
    covers, repository, tasks, toolchain, wiitdb_import,
)
from wiithon_ng.services.progress import Progress

__all__ = [
    # Lifecycle and errors
    'initialize', 'reset_storage', 'StorageInfo', 'StorageNotInitialized',
    'RepositoryError', 'RepositoryCancelled',
    # Read models and metadata
    'PartitionInfo', 'GameInfo', 'GameDetails',
    'ImageCheck', 'Fat32AddTarget', 'ExtractTarget', 'CloneTarget',
    'ConvertTarget', 'ConvertResult', 'CloneResult',
    'CloneAllTarget', 'CloneAllProgress', 'CloneAllResult',
    'DirectoryScan', 'ArchiveAddResult', 'DiscHeader',
    'load_partitions', 'load_games', 'load_details', 'sync_library',
    'get_preference', 'set_preference',
    # Image validation, reads and writes
    'detect_format', 'probe_image', 'check_add_image',
    'fat32_add_target', 'extract_target', 'scan_add_directory',
    'add_game', 'add_archive', 'extract_game', 'delete_game',
    'rename_title', 'rename_idgame', 'format_partition',
    # Cloning and conversion
    'clone_target', 'clone_game', 'clone_all_target', 'clone_all',
    'read_disc_header', 'convert_target', 'convert_image',
    # Covers
    'CoverCache', 'CoverRequest', 'CoverResult', 'FetchError',
    # WIITDB
    'WiiTdbInfo', 'ImportStats', 'WiiTdbError', 'WiiTdbDownloadError',
    'WiiTdbValidationError', 'WiiTdbImportError', 'WiiTdbCancelled',
    'download_wiitdb', 'validate_wiitdb', 'import_wiitdb', 'update_wiitdb',
    # Background work and progress
    'Progress', 'TaskManager', 'Task', 'TaskEvent', 'TaskEventType',
    'TaskStatus', 'JobKind', 'Priority', 'CommandRunner', 'Toolchain',
]

# Avoid an accidental duplicate in __all__ (also asserted by tests).
__all__ = list(dict.fromkeys(__all__))

initialize = repository.initialize
reset_storage = repository.reset_storage
StorageInfo = repository.StorageInfo
RepositoryError = repository.RepositoryError
RepositoryCancelled = repository.RepositoryCancelled

PartitionInfo = repository.PartitionInfo
GameInfo = repository.GameInfo
GameDetails = repository.GameDetails
ImageCheck = repository.ImageCheck
Fat32AddTarget = repository.Fat32AddTarget
ExtractTarget = repository.ExtractTarget
CloneTarget = repository.CloneTarget
ConvertTarget = repository.ConvertTarget
ConvertResult = repository.ConvertResult
CloneResult = repository.CloneResult
CloneAllTarget = repository.CloneAllTarget
CloneAllProgress = repository.CloneAllProgress
CloneAllResult = repository.CloneAllResult
DirectoryScan = repository.DirectoryScan
ArchiveAddResult = repository.ArchiveAddResult
DiscHeader = repository.DiscHeader

load_partitions = repository.load_partitions
load_games = repository.load_games
load_details = repository.load_details
sync_library = repository.sync_library
get_preference = repository.get_preference
set_preference = repository.set_preference

detect_format = repository.detect_format
probe_image = repository.probe_image
check_add_image = repository.check_add_image
fat32_add_target = repository.fat32_add_target
extract_target = repository.extract_target
scan_add_directory = repository.scan_add_directory
add_game = repository.add_game
add_archive = repository.add_archive
extract_game = repository.extract_game
delete_game = repository.delete_game
rename_title = repository.rename_title
rename_idgame = repository.rename_idgame
format_partition = repository.format_partition

clone_target = repository.clone_target
clone_game = repository.clone_game
clone_all_target = repository.clone_all_target
clone_all = repository.clone_all
read_disc_header = repository.read_disc_header
convert_target = repository.convert_target
convert_image = repository.convert_image

CoverCache = covers.CoverCache
CoverRequest = covers.CoverRequest
CoverResult = covers.CoverResult
FetchError = covers.FetchError

WiiTdbInfo = wiitdb_import.WiiTdbInfo
ImportStats = wiitdb_import.ImportStats
WiiTdbError = wiitdb_import.WiiTdbError
WiiTdbDownloadError = wiitdb_import.WiiTdbDownloadError
WiiTdbValidationError = wiitdb_import.WiiTdbValidationError
WiiTdbImportError = wiitdb_import.WiiTdbImportError
WiiTdbCancelled = wiitdb_import.WiiTdbCancelled
download_wiitdb = wiitdb_import.download_wiitdb
validate_wiitdb = wiitdb_import.validate_wiitdb
import_wiitdb = wiitdb_import.import_wiitdb
update_wiitdb = wiitdb_import.update_wiitdb

TaskManager = tasks.TaskManager
Task = tasks.Task
TaskEvent = tasks.TaskEvent
TaskEventType = tasks.TaskEventType
TaskStatus = tasks.TaskStatus
JobKind = tasks.JobKind
Priority = tasks.Priority
CommandRunner = tasks.CommandRunner
Toolchain = toolchain.Toolchain

_COMPATIBILITY_NOTE = (
    '\n\nCompatibility: exposed through ``wiithon_ng.api`` since 0.12.0; '
    'the underlying service/core module remains importable.  The common '
    'façade is not a frozen 1.0 API.'
)


def _annotate_public_api():
    for name in __all__:
        value = globals()[name]
        doc = (getattr(value, '__doc__', None) or 'Public API object.').strip()
        if 'Compatibility: exposed through ``wiithon_ng.api``' in doc:
            continue
        try:
            value.__doc__ = doc + _COMPATIBILITY_NOTE
        except (AttributeError, TypeError):
            # Every current export supports docstring assignment.  Keep this
            # guard so an exotic future callable cannot break ``import api``.
            pass


_annotate_public_api()
