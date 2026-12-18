#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''GTK-free business and data-access helpers for Wiithon-NG.

This package does not import its modules eagerly.  Importing a submodule still
executes the parent ``wiithon_ng`` initialiser, which explicitly creates the
Qt profile directories but must not migrate old databases or copy covers.
``core.paths`` itself uses only the standard library and does not require
SQLAlchemy.
'''
