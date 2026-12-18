EMAIL="makiolo@gmail.com"
PREFIX=/usr
PYTHON ?= python3
REV_ACTUAL=${shell bzr revno}
REV_NEXT=$(shell python -c "print $(REV_ACTUAL)+1")
VERSION_ACTUAL=${shell python doc/VERSION $(REV_ACTUAL)}
VERSION_NEXT=${shell python doc/VERSION $(REV_NEXT)}
ARCH=${shell uname -m}
INSTALL_PKG=apt-get install

all: compile

ayuda: help
help:
	@echo
	@echo ==================================================================
	@echo "Step 0: \"sudo make dependencies\" (only debian distributions)"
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

runEN:
	LANGUAGE=en wiithon-ng

# --- PySide6 front-end ------------------------------------------------------
# The Qt shell only needs PySide6, SQLAlchemy and the GTK-free modules; the
# legacy GTK entry point above is left untouched until feature parity.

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

install_auto: dependencies compile install permisos

dependencies:
	$(INSTALL_PKG) libcanberra-gtk-module libcanberra-gtk0
	$(INSTALL_PKG) python-libxml2 devscripts
	$(INSTALL_PKG) libc6 libc6-dev intltool imagemagick python python-sqlalchemy gnome-icon-theme g++
	-@$(INSTALL_PKG) libc6-dev-i386 libc6-i386
	dpkg -i python2_pkgs/multiarch-support_2.27-3ubuntu1.2_amd64.deb
	dpkg -i python2_pkgs/python-cairo_1.16.2-2ubuntu2_amd64.deb
	dpkg -i python2_pkgs/python-gobject-2_2.28.6-14ubuntu1_amd64.deb
	dpkg -i python2_pkgs/python-gtk2_2.24.0-5.1ubuntu2_amd64.deb
	dpkg -i python2_pkgs/python-glade2_2.24.0-5.1ubuntu2_amd64.deb
	@echo "=================================================================="
	@echo "Install depends OK"
	@echo "=================================================================="

dependencies_extra: dependencies
	$(INSTALL_PKG) devscripts	
	@echo "=================================================================="
	@echo "Install extra depends OK"
	@echo "=================================================================="


fuzzyies:
	-@grep -n fuzzy po/*.po

da_DK: po/locale/da_DK/LC_MESSAGES/wiithon-ng.mo
fi_FI: po/locale/fi_FI/LC_MESSAGES/wiithon-ng.mo
tr_TR: po/locale/tr_TR/LC_MESSAGES/wiithon-ng.mo
ru_RU: po/locale/ru_RU/LC_MESSAGES/wiithon-ng.mo
ko_KR: po/locale/ko_KR/LC_MESSAGES/wiithon-ng.mo
it: po/locale/it/LC_MESSAGES/wiithon-ng.mo
sv_SE: po/locale/sv_SE/LC_MESSAGES/wiithon-ng.mo
es: po/locale/es/LC_MESSAGES/wiithon-ng.mo
pt_PT: po/locale/pt_PT/LC_MESSAGES/wiithon-ng.mo
da_DK: po/locale/en/LC_MESSAGES/wiithon-ng.mo
en: po/locale/nl_NL/LC_MESSAGES/wiithon-ng.mo
nb_NO: po/locale/nb_NO/LC_MESSAGES/wiithon-ng.mo
ja_JP: po/locale/ja_JP/LC_MESSAGES/wiithon-ng.mo
fr: po/locale/fr/LC_MESSAGES/wiithon-ng.mo
de: po/locale/de/LC_MESSAGES/wiithon-ng.mo
pt_BR: po/locale/pt_BR/LC_MESSAGES/wiithon-ng.mo
ca_ES: po/locale/ca_ES/LC_MESSAGES/wiithon-ng.mo
gl_ES: po/locale/gl_ES/LC_MESSAGES/wiithon-ng.mo
eu_ES: po/locale/eu_ES/LC_MESSAGES/wiithon-ng.mo

lang_enable: it es en fr de pt_BR ca_ES gl_ES eu_ES da_DK
lang_disable: fi_FI tr_TR ru_RU ko_KR sv_SE pt_PT da_DK nb_NO ja_JP
lang: lang_enable lang_disable
	@echo "=================================================================="
	@echo "Languages updates!"
	@echo "=================================================================="

compile: gen_rev_now lang wiimms-wbfs-tool/wdf2iso wiimms-wbfs-tool/iso2wdf wiimms-wbfs-tool/wwt unrar-nonfree/wiithon_unrar wbfs_file_2.9/wiithon_wbfs_file libwbfs_binding/wiithon_wrapper
	@echo "=================================================================="
	@echo "100% Compile OK"
	@echo "=================================================================="

making_directories:
	@mkdir -p $(DESTDIR)/usr/share/pixmaps
	@mkdir -p $(DESTDIR)/usr/share/applications
	@mkdir -p $(DESTDIR)/usr/share/doc/wiithon-ng
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/glade
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/accesorio
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/discos
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas/3d
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/caratulas/total
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/imagenes/discos/custom
	@mkdir -p $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/python2_pkg

copy_archives: making_directories

	cp libwbfs_binding/wiithon_wrapper $(DESTDIR)$(PREFIX)/games/
	cp unrar-nonfree/wiithon_unrar $(DESTDIR)$(PREFIX)/games/
	cp wbfs_file_2.9/wiithon_wbfs_file $(DESTDIR)$(PREFIX)/games/
	cp wiimms-wbfs-tool/wdf2iso $(DESTDIR)$(PREFIX)/games/wiithon_wdf2iso
	cp wiimms-wbfs-tool/iso2wdf $(DESTDIR)$(PREFIX)/games/wiithon_iso2wdf
	cp wiimms-wbfs-tool/wwt $(DESTDIR)$(PREFIX)/games/wiithon_wwt
	
	cp *.py $(DESTDIR)$(PREFIX)/share/wiithon-ng
	cp -a wiithon_ng $(DESTDIR)$(PREFIX)/share/wiithon-ng/
	cp -a legacy $(DESTDIR)$(PREFIX)/share/wiithon-ng/

	cp wiithon_autodetectar.sh $(DESTDIR)$(PREFIX)/share/wiithon-ng
	cp wiithon_autodetectar_lector.sh $(DESTDIR)$(PREFIX)/share/wiithon-ng
	cp wiithon_autodetectar_fat32.sh $(DESTDIR)$(PREFIX)/share/wiithon-ng
	cp wiithon_debug.sh $(DESTDIR)$(PREFIX)/share/wiithon-ng
	cp wiithon_extract.sh $(DESTDIR)$(PREFIX)/share/wiithon-ng

	cp recursos/icons/wiithon-ng.png $(DESTDIR)/usr/share/pixmaps
	cp recursos/icons/wiithon-ng.svg $(DESTDIR)/usr/share/pixmaps
	cp recursos/icons/wiithon-ng.xpm $(DESTDIR)/usr/share/pixmaps

	cp recursos/glade/*.ui $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/glade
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
	cp -R po/locale/ $(DESTDIR)/usr/share/
	cp -R po/man/ $(DESTDIR)/usr/share/

	cp python2_pkgs/*.deb $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/python2_pkg
	
	@echo "=================================================================="
	@echo "Copy archives OK"
	@echo "=================================================================="
	
set_permisses:
	chmod 755 $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_ng_gtk.py
	chmod 755 $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_ng.py
	chmod 755 $(DESTDIR)$(PREFIX)/share/wiithon-ng/legacy/loading.py
	chmod 755 $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_autodetectar*.sh
	chmod 755 $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_debug.sh
	chmod 755 $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_extract.sh
	chmod 755 $(DESTDIR)$(PREFIX)/games/wiithon_wrapper
	chmod 755 $(DESTDIR)$(PREFIX)/games/wiithon_unrar
	chmod 755 $(DESTDIR)$(PREFIX)/games/wiithon_wbfs_file
	chmod 755 $(DESTDIR)$(PREFIX)/games/wiithon_wdf2iso
	chmod 755 $(DESTDIR)$(PREFIX)/games/wiithon_iso2wdf
	chmod 755 $(DESTDIR)$(PREFIX)/games/wiithon_wwt

	chmod 644 $(DESTDIR)$(PREFIX)/share/wiithon-ng/recursos/glade/*.ui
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
	-ln -sf $(DESTDIR)$(PREFIX)/share/wiithon-ng/wiithon_ng_gtk.py $(DESTDIR)$(PREFIX)/games/wiithon-ng-gtk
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

install4ppa: copy_archives
	@echo "=================================================================="
	@echo "Wiithon-NG Install for PPA OK"
	@echo "=================================================================="

generate_changelog:
	bzr log --gnu-changelog | sed -e "s/\(<.*@[^.]*\)>/\1\.fake>/g" > debian/changelog

deb: generate_changelog
	debuild -b -uc -us -tc --lintian-opts -Ivi

deb_sign: deb
	gpg --armor --sign --detach-sig ../wiithon-ng_$(VERSION_ACTUAL)_i386.deb

deb_and_install: deb_sign
	sudo dpkg -i ../wiithon-ng_$(VERSION_ACTUAL)_i386.deb

deb_only_install:
	sudo dpkg -i ../wiithon-ng_$(VERSION_ACTUAL)_i386.deb

delete_archives_installation:

	-$(RM) $(PREFIX)/games/wiithon_wrapper
	-$(RM) $(PREFIX)/games/wiithon_unrar
	-$(RM) $(PREFIX)/games/wiithon_wbfs_file
	-$(RM) $(PREFIX)/games/wiithon_wdf2iso
	-$(RM) $(PREFIX)/games/wiithon_iso2wdf
	-$(RM) $(PREFIX)/games/wiithon_wwt

	-$(RM) $(PREFIX)/share/wiithon-ng/*.py
	-$(RM) $(PREFIX)/share/wiithon-ng/*.pyc
	-$(RM) $(PREFIX)/share/wiithon-ng/*.sh
	-$(RM) -R $(PREFIX)/share/wiithon-ng/wiithon_ng
	-$(RM) -R $(PREFIX)/share/wiithon-ng/legacy
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/glade/*.ui
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/imagenes/*.png
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/imagenes/*.gif
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/imagenes/accesorio/*.jpg
	-$(RM) $(PREFIX)/share/wiithon-ng/recursos/donate.html
	-rmdir $(PREFIX)/share/wiithon-ng/recursos/imagenes/accesorio/
	-rmdir $(PREFIX)/share/wiithon-ng/recursos/glade/
	
	-$(RM) /usr/share/locale/en/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/es/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/da_DK/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/fi_FI/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/it/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/ko_KR/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/nl_NL/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/pt_PT/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/sv_SE/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/de/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/fr/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/ja_JP/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/nb_NO/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/pt_BR/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/ru_RU/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/tr_TR/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/ca_ES/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/gl_ES/LC_MESSAGES/wiithon-ng.mo
	-$(RM) /usr/share/locale/eu_ES/LC_MESSAGES/wiithon-ng.mo
	
	-$(RM) /usr/share/man/man1/wiithon-ng.1.gz
	-$(RM) /usr/share/man/es/man1/wiithon-ng.1.gz

	-$(RM) /usr/share/applications/wiithon-ng.desktop
	
	-$(RM) /usr/share/pixmaps/wiithon-ng.png
	-$(RM) /usr/share/pixmaps/wiithon-ng.svg
	-$(RM) /usr/share/pixmaps/wiithon-ng.xpm
	
postrm:
	-$(RM) /usr/share/doc/wiithon-ng/*
	-rmdir /usr/share/doc/wiithon-ng

	-$(RM) $(PREFIX)/games/wiithon-ng
	-$(RM) $(PREFIX)/games/wiithon-ng-gtk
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
	@$(PYTHON) -c 'import shutil; import xdg_paths as paths; [shutil.rmtree(paths.resolve_xdg_dir(kind), ignore_errors=True) for kind in ("config", "data", "cache", "state", "runtime")]'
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

clean: clean_wbfs_file_2.9 clean_libwbfs_binding clean_gettext clean_unrar clean_wdf2iso_and_iso2wdf_and_wwt
	$(RM) *.pyc
	$(RM) *~
	$(RM) po/*~
	$(RM) po/plantilla.pot

clean_gettext:
	-$(RM) po/locale/en/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/es/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/da_DK/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/fi_FI/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/it/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/ko_KR/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/nl_NL/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/pt_PT/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/sv_SE/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/de/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/fr/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/ja_JP/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/nb_NO/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/pt_BR/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/ru_RU/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/tr_TR/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/ca_ES/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/gl_ES/LC_MESSAGES/wiithon-ng.mo
	-$(RM) po/locale/eu_ES/LC_MESSAGES/wiithon-ng.mo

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

gen_rev_now:
ifeq ($(shell if [ -x .bzr ]; then echo "y"; else echo "n"; fi), y)
	echo $(REV_ACTUAL) > doc/REVISION
endif

gen_rev_next:
ifeq ($(shell if [ -x .bzr ]; then echo "y"; else echo "n"; fi), y)
	echo $(REV_NEXT) > doc/REVISION
endif

commit: clean compile gen_rev_next
	echo "\n" >> COMMIT
	bzr commit --file="COMMIT" && echo "" > COMMIT

log:
	bzr log --forward --short
	
# TRADUCCION
# http://faq.pygtk.org/index.py?req=show&file=faq22.002.htp
# http://misdocumentos.net/wiki/linux/locales
# Generar plantilla POT
# --no-location
# --omit-header
# --sort-output
po/plantilla.pot: recursos/glade/*.ui.h *.py legacy/*.py
	@echo "*** GETTEXT *** Extract strings from code"
	xgettext --language=Python --no-wrap --sort-by-file --keyword=_ --keyword=N_ --from-code=utf-8 --package-name="wiithon-ng" --package-version="$(VERSION_NEXT)" --msgid-bugs-address=$(EMAIL) -o po/plantilla.pot $^ 2> /dev/null
	@cat po/plantilla.pot | grep -v POT-Creation-Date | grep -v PO-Revision-Date > po/plantilla2.pot
	@mv po/plantilla2.pot po/plantilla.pot
	@$(RM) po/plantilla2.pot

# extraer strings del glade
recursos/glade/%.ui.h: recursos/glade/%.ui
	intltool-extract --type="gettext/glade" $<

# generar PO, si ya existe, mezcla o sincroniza
# He desactivado fuzzy con -N
# tambien he quitado los comentarios con --no-location
# --no-location
po/%.po: po/plantilla.pot
	msgmerge -U --no-wrap --sort-by-file $@ $(filter %.pot, $^)
	@touch $@

# generar MO
# FIXME: Crea po/locale/pt_BR/LC_MESSAGES/wiithon-ng
# debería crear: po/locale/pt_BR/LC_MESSAGES/
# lo parcheo con el rmdir
po/locale/%/LC_MESSAGES/wiithon-ng.mo: po/%.po
	@mkdir -p $(basename $@)
	msgfmt $< -o $@
	@rmdir $(basename $@)

# incrementos intermedios a la baseline
inc-ppa: generate_changelog
	debuild -S -sd -k0x840EA408 -I -i --lintian-opts -Ivi
	
ppa-upload-inc: inc-ppa
	dput ppa:wii.sceners.linux/wiithon-ng ../wiithon_$(VERSION_ACTUAL)_source.changes
	dput ppa:~makiolo/ubuntu/ppa/trusty ../wiithon_$(VERSION_ACTUAL)_source.changes

# Solo para avanzar la baseline
# Only need first time
# modificar doc/VERSION
new-ppa: generate_changelog
	debuild -S -sa -k0x840EA408 -I -i --lintian-opts -Ivi
	sleep 1
	mv ../wiithon_$(VERSION_ACTUAL).tar.gz ../wiithon_$(VERSION_ACTUAL).orig.tar.gz
	debuild -S -sk -k0x840EA408 -I -i --lintian-opts -Ivi

ppa-upload-new: new-ppa
	dput ppa:wii.sceners.linux/wiithon-ng ../wiithon_$(VERSION_ACTUAL)_source.changes
	dput ppa:~makiolo/ubuntu/ppa/trusty ../wiithon_$(VERSION_ACTUAL)_source.changes

