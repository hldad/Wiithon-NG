#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Per-partition write locks.

Every task that talks to a partition (add, delete, rename, extract, format,
clone, and also listings) must hold that partition's lock.  The task queue
uses this registry so two jobs never touch one device at the same time, while
jobs for different devices may run concurrently.  The same registry is meant
to be shared with direct write helpers so the UI and the queue cannot collide.
'''

import threading
from contextlib import contextmanager


class PartitionBusy(RuntimeError):
    '''Raised when a non-blocking lock request finds the device in use.'''

    def __init__(self, device):
        super().__init__('partition %s is busy' % device)
        self.device = device


class PartitionLocks:
    '''A registry of one lock per device path.

    Locks are reentrant for the thread that owns them, so a task handler that
    already holds a partition (the queue locks it before running) can call a
    repository helper for the same device without deadlocking; the helper takes
    and releases the same lock.  Ownership can be handed from the scheduler
    thread to the worker that runs the job (`reown`), which keeps the queue's
    "scheduler acquires, worker releases" contract while still letting the
    worker's nested repository calls recognise the lock as its own.
    '''

    def __init__(self):
        self._guard = threading.Lock()
        self._locks = {}
        self._owners = {}
        self._depth = {}

    def _lock_for(self, device):
        with self._guard:
            lock = self._locks.get(device)
            if lock is None:
                lock = threading.Lock()
                self._locks[device] = lock
            return lock

    def try_acquire(self, device):
        '''Take the lock without waiting.  An empty device is always free.'''
        if not device:
            return True
        if self._owns(device):
            return True
        if not self._lock_for(device).acquire(False):
            return False
        self._remember(device)
        return True

    def acquire(self, device, timeout=-1):
        '''Take the lock, waiting up to ``timeout`` seconds (-1 = forever).'''
        if not device:
            return True
        if self._owns(device):
            return True
        if not self._lock_for(device).acquire(True, timeout):
            return False
        self._remember(device)
        return True

    def release(self, device):
        if not device:
            return
        with self._guard:
            depth = self._depth.get(device, 0)
            if depth <= 0:
                raise RuntimeError('cannot release un-acquired lock')
            if depth > 1:
                self._depth[device] = depth - 1
                return
            self._depth.pop(device, None)
            self._owners.pop(device, None)
            # The lock object stays cached, only its state changes.
            lock = self._locks.get(device)
        lock.release()

    def reown(self, devices):
        '''Hand the locks of *devices* to the calling thread.

        The scheduler takes a job's locks and a worker thread runs and releases
        them; after this call the worker is the logical owner, so its nested
        repository calls are reentrant instead of blocking on itself.
        '''
        ident = threading.get_ident()
        with self._guard:
            for device in devices:
                if device and self._depth.get(device, 0):
                    self._owners[device] = ident

    def detach(self, devices):
        '''Keep *devices* locked but not reentrant for the current thread.

        The scheduler must not treat the locks it just took for a queued job as
        its own: otherwise the next same-device job would look free and be
        scheduled in parallel.  The worker calls `reown()` when it starts.
        '''
        with self._guard:
            for device in devices:
                if device and self._depth.get(device, 0):
                    self._owners[device] = None

    @contextmanager
    def hold(self, device, timeout=-1):
        if not self.acquire(device, timeout):
            raise PartitionBusy(device)
        try:
            yield
        finally:
            self.release(device)

    def is_busy(self, device):
        with self._guard:
            return bool(device) and device in self._owners

    def holder(self, device):
        '''Thread identifier currently holding the device, for diagnostics.'''
        with self._guard:
            return self._owners.get(device)

    def _owns(self, device):
        '''Take a nested reference when the caller already owns *device*.'''
        ident = threading.get_ident()
        with self._guard:
            if self._owners.get(device) != ident:
                return False
            self._depth[device] = self._depth.get(device, 0) + 1
            return True

    def _remember(self, device):
        with self._guard:
            self._owners[device] = threading.get_ident()
            self._depth[device] = self._depth.get(device, 0) + 1


# One registry for the whole process: the task queue and the repository write
# helpers must observe the same per-device locks, otherwise a queued ``wwt``
# job and a direct FAT32 write can touch one device at the same time.
_SHARED_LOCKS = PartitionLocks()


def shared_locks():
    '''The process-wide `PartitionLocks` registry.'''
    return _SHARED_LOCKS
