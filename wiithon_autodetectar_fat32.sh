#!/bin/bash

SEPARADOR=";@;"
SIN_DATOS="0.0${SEPARADOR}0.0${SEPARADOR}0.0"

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

# blkid es mas fiable que `file` y no siempre esta instalado; se aceptan ambos.
function esFAT()
{
	if command -v blkid > /dev/null 2>&1; then
		case "$(blkid -o value -s TYPE "$1" 2> /dev/null)" in
			vfat|msdos|fat*) return 0 ;;
		esac
		return 1
	fi
	if command -v file > /dev/null 2>&1; then
		file -sL "$1" 2> /dev/null | grep -q FAT
		return $?
	fi
	return 1
}

awk 'NR>2 {print "/dev/" $4}' /proc/partitions | while IFS= read -r PARTICION; do
	[ -n "$PARTICION" ] || continue
	esFAT "$PARTICION" || continue

	# Comparacion exacta del dispositivo (no un grep que confunda /dev/sda1
	# con /dev/sda10); si df falla se informa de la particion a cero.
	USADO_LIBRE_TOTAL=$(df -P "$PARTICION" 2> /dev/null | awk -v part="$PARTICION" -v sep="$SEPARADOR" '$1 == part { printf "%.2f%s%.2f%s%.2f", $3/1048576, sep, $4/1048576, sep, $2/1048576 }')
	[ -n "$USADO_LIBRE_TOTAL" ] || USADO_LIBRE_TOTAL="$SIN_DATOS"

	NOMBRE=$(nombreDeParticion "$PARTICION")

	printf '%s%s%s%s%s%s%s%s\n' \
		"$PARTICION" "$SEPARADOR" "fat32" "$SEPARADOR" \
		"$USADO_LIBRE_TOTAL" "$SEPARADOR" "$NOMBRE" "$SEPARADOR"
done
