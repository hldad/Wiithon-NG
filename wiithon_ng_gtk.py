#!/usr/bin/python3
# -*- coding: utf-8 -*-
# vim: set fileencoding=utf-8 :
# 
# :: Mantenedor: Ricardo Marmolejo García <makiolo@gmail.com>
# :: Web : http://blogricardo.wordpress.com/2009/11/20/wiithon-1-1-publicado/
# :: Ver doc/LICENCIA

import sys
import os
import getopt
import subprocess

from legacy.gi_compat import gtk, gobject

import config
import util
from legacy.preferencias import Preferencias
from legacy.cli import WiithonCLI
from legacy.gui import WiithonGUI
from legacy.core import WiithonCORE

# Para desactivar algun warning de GTK
import warnings
warnings.filterwarnings('ignore')

def App():
       
    try:
        gobject.threads_init()
        
        prefs = Preferencias()
        prefs.cargarPreferenciasPorDefecto()
        util.configurarLenguaje(prefs.APPLICATION_LANGUAGE)
        
        try:
            # cuenta otras instancias de wiithon-ng (excluyendo este proceso)
            comando = "ps -eo pid=,args="
            num_wiithonActivo = 0
            for linea in util.getSTDOUT_iterador(comando):
                campos = linea.strip().split(None, 1)
                if len(campos) < 2 or not campos[0].isdigit():
                    continue
                if int(campos[0]) == os.getpid():
                    continue
                tokens = campos[1].split()
                if not tokens:
                    continue
                programa = os.path.basename(tokens[0])
                if programa == 'wiithon-ng':
                    num_wiithonActivo += 1
                elif programa.startswith('python'):
                    argumentos = [os.path.basename(t) for t in tokens[1:3]]
                    if 'wiithon_ng_gtk.py' in argumentos or 'wiithon-ng' in argumentos:
                        num_wiithonActivo += 1
        except: # Possible side effects -> let multiple instances
            num_wiithonActivo = 0

        if num_wiithonActivo > 0:
            window = gtk.Window(gtk.WINDOW_TOPLEVEL)
            window.set_title(_("WARNING:"))
            window.set_position(gtk.WIN_POS_CENTER)
            window.connect("destroy", lambda x: gtk.main_quit())
            window.set_border_width(10)
            etiqueta = gtk.Label()
            etiqueta.set_text("<b>%s.</b>" % _("Ya tienes Wiithon-NG abierto"))
            etiqueta.set_use_markup(True)
            etiqueta.set_alignment(0.5 , 0.5)
            etiqueta.set_margin_start(40)
            etiqueta.set_margin_end(40)
            window.add(etiqueta)
            etiqueta.show()
            window.show()
            gtk.main()
            sys.exit(1)

        if os.path.exists(os.path.join(config.WIITHON_FILES , ".bzr")):
            print(_("Instala wiithon-ng, no lo ejecute desde ./wiithon_ng_gtk.py"))
            sys.exit(1)

        options, arguments = getopt.getopt(sys.argv[1:],
                                'hlferdimvp:g:a:w:',
                                [
                                    'pause',
                                    'work',
                                    'help',
                                    'ls',
                                    'format',
                                    'add',
                                    'extract',
                                    'rename',
                                    'delete',
                                    'install',
                                    'covers',
                                    'discs',
                                    'massive',
                                    'partition',
                                    'game',
                                    'version'
                                ])

        num_parms_cli = 0
        for option, value in options:

            if(util.getExtension(option)=="iso"):
                pass
            elif(util.getExtension(option)=="rar"):
                pass
            elif(util.getExtension(option)=="wbfs"):
                pass
            elif(util.getExtension(option)=="wdf"):
                pass
            elif( os.path.isdir(option) ):
                pass
            else:
                num_parms_cli += 1


        GUI = num_parms_cli == 0
        if GUI:
            loading = subprocess.Popen(config.LOADING_APP , shell=False)
        
        core = WiithonCORE(prefs)
        if GUI:
            interfaz = WiithonGUI(core, loading)
        else:
            interfaz = WiithonCLI(core)

        interfaz.main(options, arguments)

    except getopt.GetoptError:
        print(_("Programa ejecutado con las opciones incorrectas."))
    except AssertionError as mensaje:
        print(str(mensaje))
    except KeyboardInterrupt:
        print(_("Interrumpido por el usuario"))

    sys.exit(0)

if __name__ == '__main__':
    App()
