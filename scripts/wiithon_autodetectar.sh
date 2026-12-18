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

# El wrapper de libwbfs puede estar en la ruta que nos pasa wiithon-ng
# (WIITHON_NG_WRAPPER = config.WBFS_APP), en el directorio del script o en su
# padre (ejecucion desde el repositorio) o en la instalacion del sistema.
function localizarWrapper()
{
	local candidato
	if [ -n "$WIITHON_NG_WRAPPER" ] && [ -x "$WIITHON_NG_WRAPPER" ]; then
		echo "$WIITHON_NG_WRAPPER"
		return 0
	fi
	for candidato in "$(dirname "$0")/wiithon_wrapper" \
			"$(dirname "$0")/../wiithon_wrapper" \
			/usr/share/wiithon-ng/wiithon_wrapper \
			/usr/games/wiithon_wrapper; do
		if [ -x "$candidato" ]; then
			echo "$candidato"
			return 0
		fi
	done
	return 1
}

function nombreDeParticion()
{
	if comprobarTienesUDEV; then
		udevadm info -a -n "$1" 2> /dev/null | awk -F "==" 'BEGIN {n=0} $1 ~ /ATTRS{vendor}|ATTRS{model}/ {gsub(/\"/,"",$2);row[n++]=$2} END {print row[0]row[1]}'
	else
		echo ""
	fi
}

WRAPPER=$(localizarWrapper)

awk 'NR>2 {print "/dev/" $4}' /proc/partitions | while IFS= read -r PARTICION; do
	[ -n "$PARTICION" ] || continue

	MAGICO=$(head --bytes=4 "$PARTICION" 2> /dev/null)
	# Si hay 5 caracteres = WBFS\n
	[ "$MAGICO" = "WBFS" ] || continue

	# El df puede fallar (wrapper ausente, particion ilegible...). En ese caso
	# se informa igualmente de la particion con espacios a cero para que no se
	# confunda "particion presente pero no legible" con "no hay particion".
	USADO_LIBRE_TOTAL="$SIN_DATOS"
	if [ -n "$WRAPPER" ]; then
		SALIDA=$("$WRAPPER" -p "$PARTICION" df 2> /dev/null)
		case "$SALIDA" in
			*"$SEPARADOR"*"$SEPARADOR"*) USADO_LIBRE_TOTAL="$SALIDA" ;;
		esac
	fi

	NOMBRE=$(nombreDeParticion "$PARTICION")

	printf '%s%s%s%s%s%s%s%s\n' \
		"$PARTICION" "$SEPARADOR" "wbfs" "$SEPARADOR" \
		"$USADO_LIBRE_TOTAL" "$SEPARADOR" "$NOMBRE" "$SEPARADOR"
done
