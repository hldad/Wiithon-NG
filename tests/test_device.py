#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Per-partition lock tests.'''

import threading

import pytest

from wiithon_ng.services.device import (
    PartitionBusy, PartitionLocks, shared_locks,
)


def test_lock_roundtrip():
    candados = PartitionLocks()
    assert candados.try_acquire('/dev/sdb1')
    assert candados.is_busy('/dev/sdb1')
    candados.release('/dev/sdb1')
    assert not candados.is_busy('/dev/sdb1')


def test_lock_is_exclusive_between_threads():
    candados = PartitionLocks()
    liberar = threading.Event()
    tomado = threading.Event()

    def trabajador():
        with candados.hold('/dev/sdb1'):
            tomado.set()
            liberar.wait(5)

    hilo = threading.Thread(target=trabajador)
    hilo.start()
    assert tomado.wait(5)

    assert not candados.try_acquire('/dev/sdb1')
    with pytest.raises(PartitionBusy):
        with candados.hold('/dev/sdb1', timeout=0.1):
            pass

    liberar.set()
    hilo.join(5)
    assert candados.try_acquire('/dev/sdb1')


def test_different_devices_do_not_block_each_other():
    candados = PartitionLocks()
    with candados.hold('/dev/sdb1'):
        assert candados.try_acquire('/dev/sdc1')
        assert candados.is_busy('/dev/sdc1')


def test_empty_device_is_never_locked():
    candados = PartitionLocks()
    assert candados.try_acquire('')
    assert not candados.is_busy('')
    candados.release('')


def test_holder_can_be_inspected():
    candados = PartitionLocks()
    candados.try_acquire('/dev/sdb1')
    assert candados.holder('/dev/sdb1') == threading.get_ident()
    candados.release('/dev/sdb1')
    assert candados.holder('/dev/sdb1') is None


def test_nested_acquisition_by_the_owner_is_reentrant():
    candados = PartitionLocks()
    assert candados.try_acquire('/dev/sdb1')
    assert candados.try_acquire('/dev/sdb1')
    candados.release('/dev/sdb1')
    assert candados.is_busy('/dev/sdb1')
    candados.release('/dev/sdb1')
    assert not candados.is_busy('/dev/sdb1')
    assert candados.try_acquire('/dev/sdb1')
    candados.release('/dev/sdb1')


def test_reown_hands_the_lock_to_the_worker_thread():
    candados = PartitionLocks()
    iniciar = threading.Event()
    listo = threading.Event()
    hecho = threading.Event()
    ident = []

    def trabajador():
        ident.append(threading.get_ident())
        iniciar.set()
        listo.wait(5)
        # The scheduler took the lock; the worker that will run the job
        # releases it, so ownership moves to this thread.
        candados.reown(('/dev/sdb1',))
        hecho.set()

    assert candados.try_acquire('/dev/sdb1')
    hilo = threading.Thread(target=trabajador)
    hilo.start()
    assert iniciar.wait(5)
    listo.set()
    assert hecho.wait(5)
    assert candados.holder('/dev/sdb1') == ident[0]
    assert not candados.try_acquire('/dev/sdb1')
    hilo.join(5)
    candados.release('/dev/sdb1')
    assert not candados.is_busy('/dev/sdb1')


def test_detach_keeps_the_lock_but_stops_reentrancy():
    candados = PartitionLocks()

    assert candados.try_acquire('/dev/sdb1')
    # The scheduler hands the lock to a worker later; until then it must not
    # treat the device as free for the next job.
    candados.detach(('/dev/sdb1',))
    assert candados.is_busy('/dev/sdb1')
    assert candados.try_acquire('/dev/sdb1') is False
    candados.release('/dev/sdb1')
    assert not candados.is_busy('/dev/sdb1')


def test_shared_registry_is_a_process_singleton():
    assert shared_locks() is shared_locks()
