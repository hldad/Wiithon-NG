#!/bin/bash

SEPARADOR=";@;"
SIN_DATOS="0.0${SEPARADOR}0.0${SEPARADOR}0.0"

# Rutas sobreescribibles: permiten probar el script con tablas falsas, sin
# hardware, y por defecto son las del sistema.
PARTICIONES="${WIITHON_NG_PROC_PARTITIONS:-/proc/partitions}"
MONTURAS="${WIITHON_NG_PROC_MOUNTS:-/proc/mounts}"

# = 1 --> SI tienes udevadm
# = 0 --> NO tienes udevadm
function comprobarTienesUDEV()
{
	command -v udevadm > /dev/null 2>&1
	return $?
}

function nombreDeParticion()
{
	if comprobarTienesUDEV; then
		udevadm info -a -n "$1" 2> /dev/null | awk -F "==" 'BEGIN {n=0} $1 ~ /ATTRS{vendor}|ATTRS{model}/ {gsub(/\"/,"",$2);row[n++]=$2} END {print row[0]row[1]}'
	else
		echo ""
	fi
}

# blkid es mas fiable que `file` y no siempre esta instalado; se aceptan ambos
# y, si ninguno da una respuesta definitiva, se consulta la tabla de montajes
# (una particion FAT montada declara vfat/msdos/fat).  Asi la falta de las
# herramientas no se confunde con "no hay particiones FAT".
function esFAT()
{
	local tipo
	if command -v blkid > /dev/null 2>&1; then
		tipo=$(blkid -o value -s TYPE "$1" 2> /dev/null)
		case "$tipo" in
			vfat|msdos|fat*) return 0 ;;
			'') : ;;                 # sin datos: probar los otros metodos
			*) return 1 ;;
		esac
	fi
	if command -v file > /dev/null 2>&1; then
		if file -sL "$1" 2> /dev/null | grep -q FAT; then
			return 0
		fi
	fi
	awk -v dev="$1" '
		$1 == dev {
			for (i = 3; i <= NF; i++)
				if ($i == "vfat" || $i == "msdos" || $i ~ /^fat/)
					found = 1
		}
		END { exit found ? 0 : 1 }' "$MONTURAS"
}

awk 'NR>2 {print "/dev/" $4}' "$PARTICIONES" | while IFS= read -r PARTICION; do
	[ -n "$PARTICION" ] || continue

	# Los dispositivos de bucle/ram nunca son un disco Wii extraible.
	case "$PARTICION" in
		/dev/loop*|/dev/ram*|/dev/zram*) continue ;;
	esac

	esFAT "$PARTICION" || continue

	# Comparacion exacta del dispositivo (no un grep que confunda /dev/sda1
	# con /dev/sda10); si df no da datos se informa de la particion a cero
	# para que el llamador sepa que existe aunque no pueda leer su uso.
	USADO_LIBRE_TOTAL=$(LC_ALL=C df -P -- "$PARTICION" 2> /dev/null | awk -v part="$PARTICION" -v sep="$SEPARADOR" '$1 == part { printf "%.2f%s%.2f%s%.2f", $3/1048576, sep, $4/1048576, sep, $2/1048576 }')
	[ -n "$USADO_LIBRE_TOTAL" ] || USADO_LIBRE_TOTAL="$SIN_DATOS"

	NOMBRE=$(nombreDeParticion "$PARTICION")

	# Formato de 6 campos compartido con wiithon_autodetectar.sh y con
	# wiitdb_schema.Particion; el punto de montaje lo resuelve el nivel Python
	# desde /proc/mounts para no cambiar el contrato.
	printf '%s%s%s%s%s%s%s%s\n' \
		"$PARTICION" "$SEPARADOR" "fat32" "$SEPARADOR" \
		"$USADO_LIBRE_TOTAL" "$SEPARADOR" "$NOMBRE" "$SEPARADOR"
done
