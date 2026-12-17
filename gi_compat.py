#!/usr/bin/python3
# -*- coding: utf-8 -*-
# vim: set fileencoding=utf-8 :

'''
Capa de compatibilidad entre la API de pyGTK2 (usada por el codigo original)
y GTK3 / PyGObject.

Los modulos antiguos hacian:

    import gtk
    import gobject
    import pango

Ahora hacen:

    from gi_compat import gtk, gobject, pango

y pueden seguir usando los nombres historicos (gtk.WINDOW_TOPLEVEL,
gtk.gdk.pixbuf_new_from_file_at_size, pango.WEIGHT_BOLD, ...).
'''

import gettext
import warnings

import gi

gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('Pango', '1.0')

from gi.repository import Gdk, GdkPixbuf, GLib, GObject, Gtk, Pango

# Los constructores estilo pyGTK siguen funcionando pero emiten avisos.
warnings.filterwarnings('ignore', category=DeprecationWarning)


class _Proxy(object):
    '''Objeto que se comporta como un modulo: primero busca en el diccionario
    de compatibilidad y si no, delega en el modulo real de PyGObject.
    '''

    def __init__(self, module, extra=None):
        object.__setattr__(self, '_module', module)
        object.__setattr__(self, '_extra', extra or {})

    def __getattr__(self, name):
        extra = object.__getattribute__(self, '_extra')
        if name in extra:
            return extra[name]
        return getattr(object.__getattribute__(self, '_module'), name)


def _noop(*args, **kwargs):
    return None


def _pixbuf_new_from_file(ruta):
    return GdkPixbuf.Pixbuf.new_from_file(ruta)


def _pixbuf_new_from_file_at_size(ruta, ancho=-1, alto=-1):
    return GdkPixbuf.Pixbuf.new_from_file_at_size(ruta, ancho, alto)


# ---------------------------------------------------------------- gdk

gdk = _Proxy(Gdk, {
    'ACTION_COPY': Gdk.DragAction.COPY,
    'ACTION_MOVE': Gdk.DragAction.MOVE,
    'ACTION_DEFAULT': Gdk.DragAction.DEFAULT,
    'threads_enter': _noop,
    'threads_leave': _noop,
    'Pixbuf': GdkPixbuf.Pixbuf,
    'pixbuf_new_from_file': _pixbuf_new_from_file,
    'pixbuf_new_from_file_at_size': _pixbuf_new_from_file_at_size,
})


# ---------------------------------------------------------------- gtk

class _Glade(object):
    '''Sustituto minimo de gtk.glade (solo se usaba para gettext).'''

    @staticmethod
    def bindtextdomain(dominio, directorio=None):
        gettext.bindtextdomain(dominio, directorio)

    @staticmethod
    def textdomain(dominio=None):
        gettext.textdomain(dominio)


gtk = _Proxy(Gtk, {
    'gdk': gdk,
    'glade': _Glade(),
    'TRUE': True,
    'FALSE': False,

    'WINDOW_TOPLEVEL': Gtk.WindowType.TOPLEVEL,
    'WINDOW_POPUP': Gtk.WindowType.POPUP,
    'WIN_POS_NONE': Gtk.WindowPosition.NONE,
    'WIN_POS_CENTER': Gtk.WindowPosition.CENTER,
    'WIN_POS_CENTER_ALWAYS': Gtk.WindowPosition.CENTER_ALWAYS,

    'POLICY_ALWAYS': Gtk.PolicyType.ALWAYS,
    'POLICY_AUTOMATIC': Gtk.PolicyType.AUTOMATIC,
    'POLICY_NEVER': Gtk.PolicyType.NEVER,

    'SORT_ASCENDING': Gtk.SortType.ASCENDING,
    'SORT_DESCENDING': Gtk.SortType.DESCENDING,

    'FILE_CHOOSER_ACTION_OPEN': Gtk.FileChooserAction.OPEN,
    'FILE_CHOOSER_ACTION_SAVE': Gtk.FileChooserAction.SAVE,
    'FILE_CHOOSER_ACTION_SELECT_FOLDER': Gtk.FileChooserAction.SELECT_FOLDER,

    'RESPONSE_NONE': Gtk.ResponseType.NONE,
    'RESPONSE_OK': Gtk.ResponseType.OK,
    'RESPONSE_CANCEL': Gtk.ResponseType.CANCEL,
    'RESPONSE_CLOSE': Gtk.ResponseType.CLOSE,
    'RESPONSE_YES': Gtk.ResponseType.YES,
    'RESPONSE_NO': Gtk.ResponseType.NO,
    'RESPONSE_ACCEPT': Gtk.ResponseType.ACCEPT,
    'RESPONSE_REJECT': Gtk.ResponseType.REJECT,
    'RESPONSE_DELETE_EVENT': Gtk.ResponseType.DELETE_EVENT,

    'DIALOG_MODAL': Gtk.DialogFlags.MODAL,
    'DIALOG_DESTROY_WITH_PARENT': Gtk.DialogFlags.DESTROY_WITH_PARENT,

    'SHADOW_NONE': Gtk.ShadowType.NONE,
    'SHADOW_IN': Gtk.ShadowType.IN,
    'SHADOW_OUT': Gtk.ShadowType.OUT,
    'SHADOW_ETCHED_IN': Gtk.ShadowType.ETCHED_IN,
    'SHADOW_ETCHED_OUT': Gtk.ShadowType.ETCHED_OUT,

    'ICON_SIZE_MENU': Gtk.IconSize.MENU,
    'ICON_SIZE_SMALL_TOOLBAR': Gtk.IconSize.SMALL_TOOLBAR,
    'ICON_SIZE_LARGE_TOOLBAR': Gtk.IconSize.LARGE_TOOLBAR,
    'ICON_SIZE_BUTTON': Gtk.IconSize.BUTTON,
    'ICON_SIZE_DND': Gtk.IconSize.DND,
    'ICON_SIZE_DIALOG': Gtk.IconSize.DIALOG,

    'JUSTIFY_LEFT': Gtk.Justification.LEFT,
    'JUSTIFY_RIGHT': Gtk.Justification.RIGHT,
    'JUSTIFY_CENTER': Gtk.Justification.CENTER,
    'JUSTIFY_FILL': Gtk.Justification.FILL,

    'WRAP_NONE': Gtk.WrapMode.NONE,
    'WRAP_CHAR': Gtk.WrapMode.CHAR,
    'WRAP_WORD': Gtk.WrapMode.WORD,
    'WRAP_WORD_CHAR': Gtk.WrapMode.WORD_CHAR,

    'TEXT_DIR_LTR': Gtk.TextDirection.LTR,
    'TEXT_DIR_RTL': Gtk.TextDirection.RTL,

    'image_new_from_stock': lambda stock, tamano: Gtk.Image.new_from_stock(stock, tamano),
})


# ---------------------------------------------------------------- pango

def _fijar_rango(atributo, inicio, fin):
    atributo.start_index = inicio
    atributo.end_index = fin if fin >= 0 else 0xFFFFFFFF
    return atributo


def _attr_size(tamano, inicio=0, fin=-1):
    return _fijar_rango(Pango.attr_size_new(int(tamano)), inicio, fin)


def _attr_weight(peso, inicio=0, fin=-1):
    return _fijar_rango(Pango.attr_weight_new(Pango.Weight(int(peso))), inicio, fin)


def _attr_foreground(rojo, verde, azul, inicio=0, fin=-1):
    return _fijar_rango(Pango.attr_foreground_new(rojo, verde, azul), inicio, fin)


pango = _Proxy(Pango, {
    'WEIGHT_BOLD': Pango.Weight.BOLD,
    'WEIGHT_NORMAL': Pango.Weight.NORMAL,
    'STYLE_ITALIC': Pango.Style.ITALIC,
    'STYLE_NORMAL': Pango.Style.NORMAL,
    'UNDERLINE_NONE': Pango.Underline.NONE,
    'UNDERLINE_SINGLE': Pango.Underline.SINGLE,
    'UNDERLINE_DOUBLE': Pango.Underline.DOUBLE,
    'SCALE_X_LARGE': int(Pango.SCALE * 1.44),
    'SCALE_X_SMALL': int(Pango.SCALE / 1.44),
    'SCALE_XX_LARGE': int(Pango.SCALE * 1.728),
    'SCALE_XX_SMALL': int(Pango.SCALE / 1.728),
    'AttrList': Pango.AttrList,
    'AttrSize': _attr_size,
    'AttrWeight': _attr_weight,
    'AttrForeground': _attr_foreground,
})


# ---------------------------------------------------------------- gobject

gobject = _Proxy(GObject, {
    'idle_add': GLib.idle_add,
    'timeout_add': GLib.timeout_add,
    'source_remove': GLib.source_remove,
    'threads_init': _noop,
})


# ------------------------------------------------- pyGTK -> GTK3 (metodos)

def _combo_append_text(self, texto):
    '''GtkComboBox.append_text() existia en pyGTK2 y desaparecio en GTK3.'''
    modelo = self.get_model()
    if modelo is not None:
        modelo.append([texto])


if not hasattr(Gtk.ComboBox, 'append_text'):
    Gtk.ComboBox.append_text = _combo_append_text


# ------------------------------------------- iconos de stock en GTK3

# GTK3 mantiene los identificadores "gtk-*" de pyGTK pero muchos temas
# modernos (p.ej. Breeze) ya no incluyen esos iconos.  Se traducen a los
# nombres estandar de freedesktop cuando el icono original no existe.
_MAPA_ICONOS = {
    'gtk-new': 'document-new',
    'gtk-open': 'document-open',
    'gtk-save': 'document-save',
    'gtk-save-as': 'document-save-as',
    'gtk-revert-to-saved': 'document-revert',
    'gtk-delete': 'edit-delete',
    'gtk-add': 'list-add',
    'gtk-remove': 'list-remove',
    'gtk-clear': 'edit-clear',
    'gtk-copy': 'edit-copy',
    'gtk-cut': 'edit-cut',
    'gtk-paste': 'edit-paste',
    'gtk-select-all': 'edit-select-all',
    'gtk-find': 'edit-find',
    'gtk-find-replace': 'edit-find-replace',
    'gtk-refresh': 'view-refresh',
    'gtk-execute': 'system-run',
    'gtk-stop': 'process-stop',
    'gtk-quit': 'application-exit',
    'gtk-preferences': 'preferences-system',
    'gtk-about': 'help-about',
    'gtk-help': 'help-browser',
    'gtk-close': 'window-close',
    'gtk-cancel': 'window-close',
    'gtk-ok': 'dialog-ok',
    'gtk-apply': 'dialog-apply',
    'gtk-cdrom': 'media-optical',
    'gtk-convert': 'document-convert',
    'gtk-edit': 'document-edit',
    'gtk-properties': 'document-properties',
    'gtk-print': 'document-print',
    'gtk-undo': 'edit-undo',
    'gtk-redo': 'edit-redo',
    'gtk-zoom-in': 'zoom-in',
    'gtk-zoom-out': 'zoom-out',
    'gtk-go-back': 'go-previous',
    'gtk-go-forward': 'go-next',
    'gtk-home': 'go-home',
    'gtk-media-play': 'media-playback-start',
    'gtk-media-stop': 'media-playback-stop',
    'gtk-media-pause': 'media-playback-pause',
    'gtk-sort-ascending': 'view-sort-ascending',
    'gtk-sort-descending': 'view-sort-descending',
    'gtk-dialog-info': 'dialog-information',
    'gtk-dialog-warning': 'dialog-warning',
    'gtk-dialog-error': 'dialog-error',
    'gtk-dialog-question': 'dialog-question',
    'gtk-dialog-authentication': 'dialog-password',
}


def _icono_disponible(tema, nombre):
    try:
        return bool(nombre) and tema.has_icon(nombre)
    except Exception:
        return False


def mejorar_iconos(objetos):
    '''Sustituye iconos de stock inexistentes por equivalentes estandar.'''
    tema = Gtk.IconTheme.get_default()
    for objeto in objetos:
        try:
            if isinstance(objeto, Gtk.Image):
                stock = objeto.get_stock()
                if stock and not _icono_disponible(tema, stock):
                    nuevo = _MAPA_ICONOS.get(stock)
                    if _icono_disponible(tema, nuevo):
                        objeto.set_from_icon_name(nuevo, objeto.get_icon_size())
            elif isinstance(objeto, Gtk.Button) and objeto.get_use_stock():
                stock = objeto.get_label()
                if stock and not _icono_disponible(tema, stock):
                    nuevo = _MAPA_ICONOS.get(stock)
                    if _icono_disponible(tema, nuevo):
                        item = Gtk.stock_lookup(stock)
                        texto = item.label if item is not None else ''
                        objeto.set_use_stock(False)
                        objeto.set_label(texto)
                        objeto.set_use_underline(True)
                        imagen = Gtk.Image.new_from_icon_name(nuevo, Gtk.IconSize.BUTTON)
                        objeto.set_image(imagen)
                        objeto.set_always_show_image(True)
        except Exception:
            pass


_box_pack_start_original = Gtk.Box.pack_start
_box_pack_end_original = Gtk.Box.pack_end


def _pack_start(self, hijo, expand=True, fill=True, padding=0):
    '''pyGTK permitia pack_start(widget); GTK3 exige los 4 argumentos.'''
    return _box_pack_start_original(self, hijo, expand, fill, padding)


def _pack_end(self, hijo, expand=True, fill=True, padding=0):
    return _box_pack_end_original(self, hijo, expand, fill, padding)


Gtk.Box.pack_start = _pack_start
Gtk.Box.pack_end = _pack_end
