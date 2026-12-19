#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Per-partition lock tests.'''

import threading

import pytest

from wiithon_ng.services.device import PartitionBusy, PartitionLocks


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
