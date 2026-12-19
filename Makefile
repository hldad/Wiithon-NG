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
# Wiithon-NG ships a single front-end: the Qt shell in wiithon_ng/ui/, the
# service modules in wiithon_ng/services/ and the shared, GTK-free modules in
# wiithon_ng/core/.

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

compile:
	@echo "=================================================================="
	@echo "Nothing to compile: the Wii tooling comes from the distribution"
	@echo "(wit provides wwt/wit/wdf, libarchive provides bsdtar)."
	@echo "=================================================================="

making_directories:
	@mkdir -p $(DESTDIR)/usr/share/pixmaps
	@mkdir -p $(DESTDIR)/usr/share/applications
	@mkdir -p $(DESTDIR)/usr/share/doc/wiithon-ng
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/accesorio
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/caratulas
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/discos
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/caratulas/3d
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/caratulas/total
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/discos/custom

copy_archives: making_directories

	install -m755 wiithon_ng.py $(DESTDIR)$(PREFIX)/share/wiithon-ng/
	cp -a wiithon_ng $(DESTDIR)$(PREFIX)/share/wiithon-ng/
	cp -a scripts $(DESTDIR)$(PREFIX)/share/wiithon-ng/

	cp resources/icons/wiithon-ng.png $(DESTDIR)/usr/share/pixmaps
	cp resources/icons/wiithon-ng.svg $(DESTDIR)/usr/share/pixmaps
	cp resources/icons/wiithon-ng.xpm $(DESTDIR)/usr/share/pixmaps
	@# config.ICONO reads <root>/resources/icons, like the Arch and deb packages
	cp -a resources/icons $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/

	cp resources/imagenes/*.png $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes
	cp resources/imagenes/*.gif $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes
	cp resources/imagenes/accesorio/*.jpg $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/accesorio
	cp resources/donate.html $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources

	cp resources/caratulas_fix/*.png $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/caratulas
	cp resources/discos_fix/*.png $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/discos

	cp LICENSE $(DESTDIR)/usr/share/doc/wiithon-ng
	cp doc/LICENCIA $(DESTDIR)/usr/share/doc/wiithon-ng
	cp doc/VERSION $(DESTDIR)/usr/share/doc/wiithon-ng
	cp doc/REVISION $(DESTDIR)/usr/share/doc/wiithon-ng
	cp docs/history/TRANSLATORS $(DESTDIR)/usr/share/doc/wiithon-ng

	cp wiithon-ng.desktop $(DESTDIR)/usr/share/applications/

	@echo "=================================================================="
	@echo "Copy archives OK"
	@echo "=================================================================="

set_permisses:
	chmod 755 $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_ng.py
	chmod 755 $(DESTDIR)$(PREFIX)/share/wiithon-ng/scripts/wiithon_autodetectar*.sh
	chmod 755 $(DESTDIR)$(PREFIX)/share/wiithon-ng/scripts/wiithon_debug.sh

	chmod 644 $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/*.png
	chmod 644 $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/icons/*
	chmod 644 $(DESTDIR)/usr/share/applications/wiithon-ng.desktop

	chmod 777 $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/caratulas
	chmod 777 $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/discos
	chmod 777 $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/caratulas/3d
	chmod 777 $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/caratulas/total
	chmod 777 $(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/imagenes/discos/custom

	@echo "=================================================================="
	@echo "Permisses OK"
	@echo "=================================================================="

postinst: set_permisses
	-ln -sf $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_ng.py $(DESTDIR)$(PREFIX)/games/wiithon-ng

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

	-$(RM) $(PREFIX)/share/wiithon-ng/wiithon_ng.py
	-$(RM) $(PREFIX)/share/wiithon-ng/config.py
	-$(RM) $(PREFIX)/share/wiithon-ng/util.py
	-$(RM) $(PREFIX)/share/wiithon-ng/wiitdb_schema.py
	-$(RM) $(PREFIX)/share/wiithon-ng/xdg_paths.py
	-$(RM) $(PREFIX)/share/wiithon-ng/*.pyc
	-$(RM) -R $(PREFIX)/share/wiithon-ng/wiithon_ng
	-$(RM) -R $(PREFIX)/share/wiithon-ng/scripts
	-$(RM) $(PREFIX)/share/wiithon-ng/resources/imagenes/*.png
	-$(RM) $(PREFIX)/share/wiithon-ng/resources/imagenes/*.gif
	-$(RM) $(PREFIX)/share/wiithon-ng/resources/imagenes/accesorio/*.jpg
	-$(RM) $(PREFIX)/share/wiithon-ng/resources/donate.html
	-$(RM) -R $(PREFIX)/share/wiithon-ng/resources/icons
	-rmdir $(PREFIX)/share/wiithon-ng/resources/imagenes/accesorio/

	-$(RM) /usr/share/applications/wiithon-ng.desktop

	-$(RM) /usr/share/pixmaps/wiithon-ng.png
	-$(RM) /usr/share/pixmaps/wiithon-ng.svg
	-$(RM) /usr/share/pixmaps/wiithon-ng.xpm

postrm:
	-$(RM) /usr/share/doc/wiithon-ng/*
	-rmdir /usr/share/doc/wiithon-ng

	-$(RM) $(PREFIX)/games/wiithon-ng

uninstall: delete_archives_installation postrm
	@echo "=================================================================="
	@echo "Wiithon-NG Uninstall OK"
	@echo "=================================================================="

purge: uninstall
	@WIITHON_NG_CONFIG_AUTOINIT=0 $(PYTHON) -c 'import shutil; from wiithon_ng.core import xdg_paths as paths; [shutil.rmtree(paths.resolve_xdg_dir(kind), ignore_errors=True) for kind in ("config", "data", "cache", "state", "runtime")]'
	-$(RM) $(PREFIX)/share/wiithon-ng/resources/imagenes/caratulas/*.png
	-$(RM) $(PREFIX)/share/wiithon-ng/resources/imagenes/discos/*.png
	-$(RM) $(PREFIX)/share/wiithon-ng/resources/imagenes/caratulas/3d/*.png
	-$(RM) $(PREFIX)/share/wiithon-ng/resources/imagenes/caratulas/total/*.png
	-$(RM) $(PREFIX)/share/wiithon-ng/resources/imagenes/discos/custom/*.png
	-rmdir $(PREFIX)/share/wiithon-ng/resources/imagenes/caratulas
	-rmdir $(PREFIX)/share/wiithon-ng/resources/imagenes/discos
	-rmdir $(PREFIX)/share/wiithon-ng/resources/imagenes
	-rmdir $(PREFIX)/share/wiithon-ng/resources
	-rmdir $(PREFIX)/share/wiithon-ng
	@echo "=================================================================="
	@echo "Uninstall OK & all clean (purge covers & disc-art ...)"
	@echo "=================================================================="

clean:
	$(RM) *.pyc
	$(RM) *~
