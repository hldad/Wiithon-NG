#!/bin/bash

LOG_FILE=/tmp/wiithon_debug.log

/usr/bin/wiithon-ng --version > $LOG_FILE
lsb_release -a >> $LOG_FILE 2>/dev/null
echo "kernel: $(uname -r)" >> $LOG_FILE
$(command -v locale) >> $LOG_FILE
/usr/share/wiithon-ng/scripts/wiithon_autodetectar.sh >> $LOG_FILE
echo "================================================================" >> $LOG_FILE
export WIITHON_NG_DEBUG=True
/usr/bin/wiithon-ng >> $LOG_FILE 2>&1

echo -e "\nPlease attach file /tmp/wiithon_debug.log to open a bug\n"

