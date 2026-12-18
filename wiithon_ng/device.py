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
    '''A registry of one lock per device path.'''

    def __init__(self):
        self._guard = threading.Lock()
        self._locks = {}
        self._holders = {}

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
        if not self._lock_for(device).acquire(False):
            return False
        self._remember(device)
        return True

    def acquire(self, device, timeout=-1):
        '''Take the lock, waiting up to ``timeout`` seconds (-1 = forever).'''
        if not device:
            return True
        if not self._lock_for(device).acquire(True, timeout):
            return False
        self._remember(device)
        return True

    def release(self, device):
        if not device:
            return
        with self._guard:
            self._holders.pop(device, None)
            # The lock object stays cached, only its state changes.
            lock = self._locks.get(device)
        if lock is not None:
            lock.release()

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
            return bool(device) and device in self._holders

    def holder(self, device):
        '''Thread identifier currently holding the device, for diagnostics.'''
        with self._guard:
            return self._holders.get(device)

    def _remember(self, device):
        with self._guard:
            self._holders[device] = threading.get_ident()
