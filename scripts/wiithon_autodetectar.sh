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

# wwt puede estar en la ruta que nos pasa wiithon-ng (WIITHON_NG_WWT), en el
# PATH del sistema (paquete wit) o en el directorio del script o su padre
# (ejecucion desde el repositorio, wiithon_wwt compilado con make compile).
function localizarWwt()
{
	local candidato
	if [ -n "$WIITHON_NG_WWT" ] && [ -x "$WIITHON_NG_WWT" ]; then
		echo "$WIITHON_NG_WWT"
		return 0
	fi
	if command -v wwt > /dev/null 2>&1; then
		command -v wwt
		return 0
	fi
	for candidato in "$(dirname "$0")/wiithon_wwt" \
			"$(dirname "$0")/../wiithon_wwt" \
			/usr/share/wiithon-ng/wiithon_wwt \
			/usr/games/wiithon_wwt; do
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

# wwt SPACE imprime "total used NN% free used/total path" con tamanos en MiB;
# aqui se convierte a los tres campos en GB que espera wiithon-ng.
function espacioWbfs()
{
	"$1" -p "$2" -H df 2> /dev/null | awk -v sep="$SEPARADOR" \
		'NF >= 6 && $1 ~ /^[0-9]+$/ { printf "%.2f%s%.2f%s%.2f", $2/1024, sep, $4/1024, sep, $1/1024; exit }'
}

WWT=$(localizarWwt)

awk 'NR>2 {print "/dev/" $4}' /proc/partitions | while IFS= read -r PARTICION; do
	[ -n "$PARTICION" ] || continue

	MAGICO=$(head --bytes=4 "$PARTICION" 2> /dev/null)
	# Si hay 5 caracteres = WBFS\n
	[ "$MAGICO" = "WBFS" ] || continue

	# El df puede fallar (wwt ausente, particion ilegible...). En ese caso
	# se informa igualmente de la particion con espacios a cero para que no se
	# confunda "particion presente pero no legible" con "no hay particion".
	USADO_LIBRE_TOTAL="$SIN_DATOS"
	if [ -n "$WWT" ]; then
		SALIDA=$(espacioWbfs "$WWT" "$PARTICION")
		case "$SALIDA" in
			*"$SEPARADOR"*"$SEPARADOR"*) USADO_LIBRE_TOTAL="$SALIDA" ;;
		esac
	fi

	NOMBRE=$(nombreDeParticion "$PARTICION")

	printf '%s%s%s%s%s%s%s%s\n' \
		"$PARTICION" "$SEPARADOR" "wbfs" "$SEPARADOR" \
		"$USADO_LIBRE_TOTAL" "$SEPARADOR" "$NOMBRE" "$SEPARADOR"
done
