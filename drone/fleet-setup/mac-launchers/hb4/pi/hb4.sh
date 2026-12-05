#!/bin/bash
case "$(hostname)" in bumblebee-20ec|bumblebee-2503) echo "STOP: hostname is $(hostname), this is not the third drone" >&2; exit 1;; esac; [ "$(hostname)" = "__BB_TARGET_HOST__" ] || { echo "STOP: hostname is $(hostname), expected __BB_TARGET_HOST__" >&2; exit 1; }
# hb4.sh (Claude, 30.11.2026, пакет drone_pkg_hb4_e6b1_20261130) - скрипт для Pi третьего дрона; ПК (run_hb4.ps1) подставляет имя дрона, режим и аргументы
# (#@@ARGS@@) и код консоли (#@@PY@@ = pi\hb_shell.py) и шлёт его по ssh в «bash -s». На Pi ФАЙЛОВ НЕ СОЗДАЁТ.
# Режим read / after - ТОЛЬКО ЧТЕНИЕ. install / rollback - МЕНЯЕТ ПОЛЁТНИК: одна строка в /fs/microsd/etc/extras.txt (SD полётника) и частота HEARTBEAT сразу.
# Связь с полётником - мост MAVROS для станции (tcp 127.0.0.1:5760): служба bumblebee должна РАБОТАТЬ, MAVROS - на связи с полётником.
# Ничего на Pi не меняет: ни файлов, ни служб, ни настроек. Пароль и sudo не нужны.
set -u
#@@ARGS@@
echo "HB4_HOST $(hostname)"
echo "HB4_MODE $MODE"
command -v python3 > /dev/null 2>&1 || { echo "RESULT refused: no python3 on the Pi"; echo "HB4_DONE $MODE 4"; exit 4; }
echo "HB4_SVC bumblebee $(systemctl is-active bumblebee 2>/dev/null)"
python3 - "$MODE" "${ARGS[@]}" <<'HB4PY'
#@@PY@@
HB4PY
rc=$?
echo "HB4_EXIT $rc"
exit $rc
