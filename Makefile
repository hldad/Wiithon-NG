PREFIX=/usr
PYTHON ?= python3

all: compile

ayuda: help
help:
	@echo
	@echo ==================================================================
	@echo "step 1: \"make\""
	@echo "step 2: \"sudo make install\""
	@echo ""
	@echo "Other options:"
	@echo ""
	@echo "Type: \"sudo make uninstall\" for uninstall"
	@echo "Type: \"sudo make purge\" for full uninstall (covers, disc-art ...)"
	@echo ""
	@echo "PySide6 front-end (needs PySide6 + SQLAlchemy, see docs/TESTING.md):"
	@echo "  \"make run-qt\"    start the Qt interface (wiithon_ng.py)"
	@echo "  \"make qt-check\"  compileall + headless smoke tests"
	@echo "  \"make test\"      run the pytest suite"
	@echo ==================================================================

# --- PySide6 front-end ------------------------------------------------------
# Wiithon-NG ships a single front-end: the Qt shell in wiithon_ng/ plus the
# shared, GTK-free modules in wiithon_ng/core/.

run-qt:
	$(PYTHON) wiithon_ng.py

qt-compile:
	$(PYTHON) -m compileall -q wiithon_ng wiithon_ng.py

qt-smoke:
	QT_QPA_PLATFORM=offscreen $(PYTHON) -m pytest -q tests/test_smoke_offscreen.py

qt-check: qt-compile qt-smoke
	@echo "=================================================================="
	@echo "Qt front-end checks OK"
	@echo "=================================================================="

test:
	$(PYTHON) -m pytest -q

compile: wiimms-wbfs-tool/wdf2iso wiimms-wbfs-tool/iso2wdf wiimms-wbfs-tool/wwt unrar-nonfree/wiithon_unrar wbfs_file_2.9/wiithon_wbfs_file libwbfs_binding/wiithon_wrapper
	@echo "=================================================================="
	@echo "100% Compile OK"
	@echo "=================================================================="

making_directories:
	@mkdir -p $(DESTDIR)/usr/share/pixmaps
	@mkdir -p $(DESTDIR)/usr/share/applications
	@mkdir -p $(DESTDIR)/usr/share/doc/wiithon-ng
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/accesorio
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/discos
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas/3d
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas/total
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/discos/custom

copy_archives: making_directories

	cp libwbfs_binding/wiithon_wrapper $(DESTDIR)$(PREFIX)/games/
	cp unrar-nonfree/wiithon_unrar $(DESTDIR)$(PREFIX)/games/
	cp wbfs_file_2.9/wiithon_wbfs_file $(DESTDIR)$(PREFIX)/games/
	cp wiimms-wbfs-tool/wdf2iso $(DESTDIR)$(PREFIX)/games/wiithon_wdf2iso
	cp wiimms-wbfs-tool/iso2wdf $(DESTDIR)$(PREFIX)/games/wiithon_iso2wdf
	cp wiimms-wbfs-tool/wwt $(DESTDIR)$(PREFIX)/games/wiithon_wwt

	install -m755 wiithon_ng.py $(DESTDIR)$(PREFIX)/share/wiithon-ng/
	cp -a wiithon_ng $(DESTDIR)$(PREFIX)/share/wiithon-ng/
	cp -a scripts $(DESTDIR)$(PREFIX)/share/wiithon-ng/

	cp recursos/icons/wiithon-ng.png $(DESTDIR)/usr/share/pixmaps
	cp recursos/icons/wiithon-ng.svg $(DESTDIR)/usr/share/pixmaps
	cp recursos/icons/wiithon-ng.xpm $(DESTDIR)/usr/share/pixmaps

	cp recursos/imagenes/*.png $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes
	cp recursos/imagenes/*.gif $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes
	cp recursos/imagenes/accesorio/*.jpg $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/accesorio
	cp recursos/donate.html $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos

	cp recursos/caratulas_fix/*.png $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas
	cp recursos/discos_fix/*.png $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/discos

	cp LICENSE $(DESTDIR)/usr/share/doc/wiithon-ng
	cp doc/LICENCIA $(DESTDIR)/usr/share/doc/wiithon-ng
	cp doc/VERSION $(DESTDIR)/usr/share/doc/wiithon-ng
	cp doc/REVISION $(DESTDIR)/usr/share/doc/wiithon-ng
	cp doc/TRANSLATORS $(DESTDIR)/usr/share/doc/wiithon-ng

	cp wiithon-ng.desktop $(DESTDIR)/usr/share/applications/

	@echo "=================================================================="
	@echo "Copy archives OK"
	@echo "=================================================================="

set_permisses:
	chmod 755 $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_ng.py
	chmod 755 $(DESTDIR)$(PREFIX)/share/wiithon-ng/scripts/wiithon_autodetectar*.sh
	chmod 755 $(DESTDIR)$(PREFIX)/share/wiithon-ng/scripts/wiithon_debug.sh
	chmod 755 $(DESTDIR)$(PREFIX)/games/wiithon_wrapper
	chmod 755 $(DESTDIR)$(PREFIX)/games/wiithon_unrar
	chmod 755 $(DESTDIR)$(PREFIX)/games/wiithon_wbfs_file
	chmod 755 $(DESTDIR)$(PREFIX)/games/wiithon_wdf2iso
	chmod 755 $(DESTDIR)$(PREFIX)/games/wiithon_iso2wdf
	chmod 755 $(DESTDIR)$(PREFIX)/games/wiithon_wwt

	chmod 644 $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/*.png
	chmod 644 $(DESTDIR)/usr/share/applications/wiithon-ng.desktop

	chmod 777 $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas
	chmod 777 $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/discos
	chmod 777 $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas/3d
	chmod 777 $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas/total
	chmod 777 $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/discos/custom

	@echo "=================================================================="
	@echo "Permisses OK"
	@echo "=================================================================="

postinst: set_permisses
	-ln -sf $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_ng.py $(DESTDIR)$(PREFIX)/games/wiithon-ng
	-ln -sf $(DESTDIR)$(PREFIX)/games/wiithon_wrapper $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_wrapper
	-ln -sf $(DESTDIR)$(PREFIX)/games/wiithon_unrar $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_unrar
	-ln -sf $(DESTDIR)$(PREFIX)/games/wiithon_wbfs_file $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_wbfs_file
	-ln -sf $(DESTDIR)$(PREFIX)/games/wiithon_wdf2iso $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_wdf2iso
	-ln -sf $(DESTDIR)$(PREFIX)/games/wiithon_iso2wdf $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_iso2wdf
	-ln -sf $(DESTDIR)$(PREFIX)/games/wiithon_wwt $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_wwt

	if [ -x /usr/bin/update-menus ] ; then update-menus ; fi

	@echo "=================================================================="
	@echo "If you want run Wiithon-NG as normal user you must add it to 'disk' group."
	@echo "Type: \"sudo gpasswd -a <user> disk\" and restart your GNOME/KDE session."
	@echo "=================================================================="

preinst: making_directories

install: preinst copy_archives postinst
	@echo "=================================================================="
	@echo "Wiithon-NG Install OK"
	@echo "=================================================================="

permisos:
	gpasswd -a ${SUDO_USER} disk
	@echo "=================================================================="
	@echo "Restart GNOME / KDE for it has effect."
	@echo "=================================================================="

install_auto: compile install permisos

delete_archives_installation:

	-$(RM) $(PREFIX)/games/wiithon_wrapper
	-$(RM) $(PREFIX)/games/wiithon_unrar
	-$(RM) $(PREFIX)/games/wiithon_wbfs_file
	-$(RM) $(PREFIX)/games/wiithon_wdf2iso
	-$(RM) $(PREFIX)/games/wiithon_iso2wdf
	-$(RM) $(PREFIX)/games/wiithon_wwt

	-$(RM) $(PREFIX)/share/wiithon-ng/wiithon_ng.py
	-$(RM) $(PREFIX)/share/wiithon-ng/config.py
	-$(RM) $(PREFIX)/share/wiithon-ng/util.py
	-$(RM) $(PREFIX)/share/wiithon-ng/wiitdb_schema.py
	-$(RM) $(PREFIX)/share/wiithon-ng/xdg_paths.py
	-$(RM) $(PREFIX)/share/wiithon-ng/*.pyc
	-$(RM) -R $(PREFIX)/share/wiithon-ng/wiithon_ng
	-$(RM) -R $(PREFIX)/share/wiithon-ng/scripts
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/imagenes/*.png
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/imagenes/*.gif
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/imagenes/accesorio/*.jpg
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/donate.html
	-rmdir $(PREFIX)/share/wiithon-ng/recursos/imagenes/accesorio/

	-$(RM) /usr/share/applications/wiithon-ng.desktop

	-$(RM) /usr/share/pixmaps/wiithon-ng.png
	-$(RM) /usr/share/pixmaps/wiithon-ng.svg
	-$(RM) /usr/share/pixmaps/wiithon-ng.xpm

postrm:
	-$(RM) /usr/share/doc/wiithon-ng/*
	-rmdir /usr/share/doc/wiithon-ng

	-$(RM) $(PREFIX)/games/wiithon-ng
	-$(RM) $(PREFIX)/share/wiithon-ng/wiithon_wrapper
	-$(RM) $(PREFIX)/share/wiithon-ng/wiithon_unrar
	-$(RM) $(PREFIX)/share/wiithon-ng/wiithon_wbfs_file
	-$(RM) $(PREFIX)/share/wiithon-ng/wiithon_wdf2iso
	-$(RM) $(PREFIX)/share/wiithon-ng/wiithon_iso2wdf
	-$(RM) $(PREFIX)/share/wiithon-ng/wiithon_wwt

uninstall: delete_archives_installation postrm
	@echo "=================================================================="
	@echo "Wiithon-NG Uninstall OK"
	@echo "=================================================================="

purge: uninstall
	@WIITHON_NG_CONFIG_AUTOINIT=0 $(PYTHON) -c 'import shutil; from wiithon_ng.core import xdg_paths as paths; [shutil.rmtree(paths.resolve_xdg_dir(kind), ignore_errors=True) for kind in ("config", "data", "cache", "state", "runtime")]'
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas/*.png
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/imagenes/discos/*.png
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas/3d/*.png
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas/total/*.png
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/imagenes/discos/custom/*.png
	-rmdir $(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas
	-rmdir $(PREFIX)/share/wiithon-ng/recursos/imagenes/discos
	-rmdir $(PREFIX)/share/wiithon-ng/recursos/imagenes
	-rmdir $(PREFIX)/share/wiithon-ng/recursos
	-rmdir $(PREFIX)/share/wiithon-ng
	@echo "=================================================================="
	@echo "Uninstall OK & all clean (purge covers & disc-art ...)"
	@echo "=================================================================="

clean: clean_wbfs_file_2.9 clean_libwbfs_binding clean_unrar clean_wdf2iso_and_iso2wdf_and_wwt
	$(RM) *.pyc
	$(RM) *~

clean_unrar:
	$(MAKE) -C unrar-nonfree clean

clean_libwbfs_binding:
	$(MAKE) -C libwbfs_binding clean

clean_wbfs_file_2.9:
	$(MAKE) -C wbfs_file_2.9 clean

clean_wdf2iso_and_iso2wdf_and_wwt:
	$(MAKE) -C wiimms-wbfs-tool clean

wbfs_file_2.9/wiithon_wbfs_file: wbfs_file_2.9/*.c wbfs_file_2.9/*.h wbfs_file_2.9/libwbfs/*.c wbfs_file_2.9/libwbfs/*.h
	$(MAKE) -C wbfs_file_2.9
	@echo "=================================================================="
	@echo "wbfs_file for fat32 support compile OK!"
	@echo "=================================================================="

libwbfs_binding/wiithon_wrapper: libwbfs_binding/*.c libwbfs_binding/libwbfs/*.c libwbfs_binding/libwbfs/*.h
	$(MAKE) -C libwbfs_binding
	@echo "=================================================================="
	@echo "Wiithon-NG wrapper compile OK"
	@echo "=================================================================="

unrar-nonfree/wiithon_unrar: unrar-nonfree/*.cpp unrar-nonfree/*.hpp
	$(MAKE) -C unrar-nonfree
	@echo "=================================================================="
	@echo "UNRAR modified for wiithon-ng compile OK"
	@echo "=================================================================="

wiimms-wbfs-tool/wdf2iso: wiimms-wbfs-tool/*.c wiimms-wbfs-tool/*.h wiimms-wbfs-tool/libwbfs/*.c wiimms-wbfs-tool/libwbfs/*.h
	$(MAKE) -C wiimms-wbfs-tool wdf2iso
	@echo "=================================================================="
	@echo "wdf2iso compile OK"
	@echo "=================================================================="

wiimms-wbfs-tool/iso2wdf: wiimms-wbfs-tool/*.c wiimms-wbfs-tool/*.h wiimms-wbfs-tool/libwbfs/*.c wiimms-wbfs-tool/libwbfs/*.h
	$(MAKE) -C wiimms-wbfs-tool iso2wdf
	@echo "=================================================================="
	@echo "iso2wdf compile OK"
	@echo "=================================================================="

wiimms-wbfs-tool/wwt: wiimms-wbfs-tool/*.c wiimms-wbfs-tool/*.h wiimms-wbfs-tool/libwbfs/*.c wiimms-wbfs-tool/libwbfs/*.h
	$(MAKE) -C wiimms-wbfs-tool wwt
	@echo "=================================================================="
	@echo "wwt compile OK"
	@echo "=================================================================="
