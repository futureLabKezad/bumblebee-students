#!/bin/bash
# МЕНЯЕТ ДРОН (Claude, 26.11.2026, пакет drone_pkg_floor_hold_e6b1_20261126 - высота над полом по дальномеру, floor_hold Д7, на ТРЕТИЙ дрон bumblebee-e6b1; код по образцу
# pi/v11m3_install.sh пакета drone_pkg_posefix_v11m3_e6b1_20261124). Меняет 4 файла на новые и кладёт 2 новых (floor_frame.py), всего 6 мест:
#   drone.py, bumblebee.launch.py (в ~/ros2_ws/src и в оверлее r2j; это вариант камеры r2m_cam + блок узла floor_frame), CMakeLists.txt, floor_frame.py (в ~/ros2_ws/src и в оверлее r2j).
# Запускает только владелец через 71_ustanovka_floor_e6b1.cmd этой папки. Без sudo, без сборки (colcon не нужен): файлы копируются.
# Не трогаются: ~/ros2_ws/install, ~/bench_ws/r2j/src, simple_offboard, детектор, vpe_fix, camera_fix, start_bumblebee.sh, PX4, bb_mission, служба, моторы.
# Как вернуть: 72_otkat_floor_e6b1.cmd (pi/floor_rollback.sh) - возвращает прежние файлы из резерва ~/bb_backup/floor_hold_<метка>, который делает этот скрипт.
# Скрипт приходит на Pi через stdin ssh («bash -s»), своих файлов не оставляет, кроме папки резерва. Ничего не удаляет.
# ПК (run_floor.ps1) подставляет: #@@STAMP@@, #@@TABLE@@ («ключ путь_от_HOME sha_было|- sha_станет файл права|-»), #@@FILES@@ (F_drone, F_launch, F_floor, F_cmake в base64).
# Порядок: 1) только чтение: hostname - не 20ec и не 2503, а ровно имя из target.conf; служба bumblebee не запущена (только inactive или failed); стек не работает (в /proc нет процессов
#             mavros_node, aruco_detect, vpe_fix, floor_frame: без стека Pi не шлёт PX4 ни взвода, ни setpoint); в ~/start_bumblebee.sh строка оверлея r2j ниже строки ros2_ws;
#             все 6 мест ровно «до» (4 файла - прежние sha; 2 места floor_frame.py - нет файла), не ссылки, папки на запись; все уже «после» - «уже стоит»;
#          2) резерв ~/bb_backup/floor_hold_<метка> (если есть - отказ): new/ (файлы пакета), old/ (копии 4 прежних файлов), MANIFEST.tsv;
#          3) замена: временный файл рядом, права как у старого (для нового файла - 755), sha, mv; 4) сверка sha всех 6 мест.
# stdout: PF_HOST, PF_STACK, PF_OVERLAY, PF_BBM, PF_FILE <ключ> <путь> OLD|ABSENT|TARGET|OTHER|MISSING|SYMLINK, PF_STATE, PF_BACKUP, PF_BEGIN_REPLACE, PF_DONE, PF_CHECK,
#         последняя: BB_FLOOR_INSTALL_DONE | BB_FLOOR_ALREADY | BB_FLOOR_STOP <почему> | BB_FLOOR_PARTIAL <почему>.
# BB_FLOOR_INSTALL_MARK
main() {
set -u
exec < /dev/null
stop() { echo "BB_FLOOR_STOP $*"; exit 1; }
case "$(hostname)" in bumblebee-20ec|bumblebee-2503) stop "hostname $(hostname) - это не третий дрон. Ничего не сделано.";; esac; [ "$(hostname)" = "__BB_TARGET_HOST__" ] || stop "hostname $(hostname), нужен __BB_TARGET_HOST__. Ничего не сделано."
echo "PF_HOST $(hostname)"
#@@STAMP@@
case "${STAMP:-}" in [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]_[0-9][0-9][0-9][0-9][0-9][0-9]) ;; *) stop "нет метки времени. Ничего не сделано.";; esac
TABLE='
#@@TABLE@@
'
#@@FILES@@
H="$HOME"
BK="$H/bb_backup/floor_hold_$STAMP"
OVL_LINE="source /home/lb/bench_ws/r2j/install/local_setup.bash"
WS_LINE="source /home/lb/ros2_ws/install/setup.bash"
PROC="${BB_TEST_PROC:-/proc}"   # BB_TEST_PROC - только для тестов в WSL; по ssh не задаётся
# ---- 1. только чтение ----
svc=$(systemctl is-active bumblebee 2>/dev/null); case "$svc" in inactive|failed) ;; *) stop "служба bumblebee запущена или не остановлена (состояние: ${svc:-нет ответа}): узлы и drone.py читаются при старте, и файлы нельзя менять под работающим стеком. Остановите службу сами (sudo systemctl stop bumblebee) и запустите снова. Ничего не сделано.";; esac
run=""; for c in "$PROC"/[0-9]*/cmdline; do [ -r "$c" ] || continue; l=$(tr '\0' ' ' < "$c" 2>/dev/null); case "$l" in *mavros_node*|*aruco_detect*|*vpe_fix*|*floor_frame*) run="$run $(basename "$(dirname "$c")")";; esac; done
[ -z "$run" ] || stop "стек полёта работает (процессы mavros_node / aruco_detect / vpe_fix / floor_frame, pid:$run), хотя служба не активна: файлы нельзя менять под работающим узлом, а дрон с работающим стеком может быть взведён. Остановите стек и запустите снова. Ничего не сделано."
echo "PF_STACK not_running"
echo "PF_BBM $(systemctl is-active bb-mission 2>/dev/null || true)"
[ -f "$H/start_bumblebee.sh" ] || stop "нет ~/start_bumblebee.sh: не видно, какой install исполняет служба. Ничего не сделано."
ovl=$(grep -nxF "$OVL_LINE" "$H/start_bumblebee.sh" | head -1 | cut -d: -f1)
[ -n "$ovl" ] || stop "в ~/start_bumblebee.sh нет строки оверлея r2j ($OVL_LINE): служба исполняет не оверлей, правка легла бы не туда. Ничего не сделано."
ws=$(grep -nxF "$WS_LINE" "$H/start_bumblebee.sh" | tail -1 | cut -d: -f1)
if [ -n "$ws" ] && [ "$ws" -gt "$ovl" ]; then stop "в ~/start_bumblebee.sh строка ros2_ws ниже строки оверлея: исполняется ros2_ws, правка легла бы не туда. Ничего не сделано."; fi
echo "PF_OVERLAY line=$ovl ros2_ws_line=${ws:-none}"
n=0; nold=0; nnew=0; nbad=0
while read -r key rel old new fid mode; do
  case "$key" in ''|\#*) continue;; esac
  case "$key$fid" in *[!a-z0-9_]*) stop "плохой ключ в таблице: $key $fid";; esac
  case "$rel" in /*|*..*) stop "плохой путь в таблице: $rel";; esac
  case "$old" in -|[0-9a-f]*) ;; *) stop "плохая сумма в таблице: $old";; esac
  case "$mode" in -|[0-7][0-7][0-7]) ;; *) stop "плохие права в таблице: $mode";; esac
  [ "$old" != "-" ] || [ "$mode" != "-" ] || stop "для нового файла $rel нужны права"
  n=$((n+1)); f="$H/$rel"
  if [ -L "$f" ]; then echo "PF_FILE $key $rel SYMLINK"; nbad=$((nbad+1)); continue; fi
  if [ ! -e "$f" ]; then
    if [ "$old" = "-" ]; then echo "PF_FILE $key $rel ABSENT"; nold=$((nold+1)); else echo "PF_FILE $key $rel MISSING"; nbad=$((nbad+1)); fi
  elif [ ! -f "$f" ]; then echo "PF_FILE $key $rel OTHER notafile"; nbad=$((nbad+1))
  else
    got=$(sha256sum "$f" | cut -c1-64)
    if [ "$got" = "$new" ]; then echo "PF_FILE $key $rel TARGET"; nnew=$((nnew+1))
    elif [ "$got" = "$old" ]; then echo "PF_FILE $key $rel OLD"; nold=$((nold+1))
    else echo "PF_FILE $key $rel OTHER got=$got"; nbad=$((nbad+1)); fi
  fi
  [ -d "$(dirname "$f")" ] && [ -w "$(dirname "$f")" ] || { echo "PF_FILE $key $rel DIR_NOT_WRITABLE"; nbad=$((nbad+1)); }
done <<< "$TABLE"
echo "PF_STATE files=$n old=$nold target=$nnew other=$nbad"
[ "$n" -ge 1 ] || stop "таблица пуста"
if [ "$nnew" -eq "$n" ] && [ "$nbad" -eq 0 ]; then echo "BB_FLOOR_ALREADY floor_hold уже стоит, ничего не сделано"; exit 0; fi
[ "$nold" -eq "$n" ] && [ "$nbad" -eq 0 ] || stop "на дроне не ровно «до» (прежних $nold из $n, уже новых $nnew, другое $nbad; строки PF_FILE выше). Этот пакет ставит floor_hold только поверх ровно прежних файлов (drone.py r2j, launch r2m_cam, CMakeLists r2j, без floor_frame.py). Если часть уже стоит или кто-то менял - скажите Claude, ничего не сделано."
[ -d "$H/bb_backup" ] || mkdir "$H/bb_backup" || stop "не создать ~/bb_backup. Ничего не сделано."
[ ! -e "$BK" ] || stop "уже есть $BK, не перезаписываю. Ничего не сделано."
# ---- 2. резерв ----
mkdir "$BK" && mkdir "$BK/new" "$BK/old" || stop "не создать $BK. Файлы не менялись."
echo "PF_BACKUP $BK"
printf '# floor_hold резерв %s, дрон %s: ключ путь_от_HOME sha_было(-=нет файла) sha_станет файл права\n' "$STAMP" "$(hostname)" > "$BK/MANIFEST.tsv" || stop "не записать MANIFEST. Файлы не менялись."
while read -r key rel old new fid mode; do
  case "$key" in ''|\#*) continue;; esac
  f="$H/$rel"
  if [ ! -f "$BK/new/$fid" ]; then
    v="F_$fid"; [ -n "${!v:-}" ] || stop "нет файла $fid в пакете. Файлы не менялись."
    printf '%s' "${!v}" | base64 -d > "$BK/new/$fid" || stop "не раскрыть $fid. Файлы не менялись."
  fi
  [ "$(sha256sum "$BK/new/$fid" | cut -c1-64)" = "$new" ] || stop "файл пакета $fid не равен его sha. Файлы не менялись."
  if [ "$old" != "-" ]; then
    mkdir -p "$BK/old/$(dirname "$rel")" && cp -p "$f" "$BK/old/$rel" || stop "не скопировать в резерв $rel. Файлы не менялись."
    [ "$(sha256sum "$BK/old/$rel" | cut -c1-64)" = "$old" ] || stop "копия в резерве $rel не равна прежнему файлу. Файлы не менялись."
    om=$(stat -c %a "$f")
  else om="-"; fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$key" "$rel" "$old" "$new" "$fid" "$mode" "$om" >> "$BK/MANIFEST.tsv"
done <<< "$TABLE"
# ---- 3. замена ----
echo "PF_BEGIN_REPLACE"
done_n=0
partial() { echo "BB_FLOOR_PARTIAL $* Заменено $done_n. Резерв: $BK. Службу не запускать, сказать Claude; вернуть всё: 72_otkat_floor_e6b1.cmd."; exit 2; }
while read -r key rel old new fid mode; do
  case "$key" in ''|\#*) continue;; esac
  f="$H/$rel"
  tmp="$(dirname "$f")/.floor_hold_tmp_${STAMP}_$key"
  [ ! -e "$tmp" ] || partial "уже есть временный файл $tmp."
  cp "$BK/new/$fid" "$tmp" || partial "не скопировать $tmp."
  if [ "$old" = "-" ]; then chmod "$mode" "$tmp" || { mv "$tmp" "$BK/" 2>/dev/null; partial "не выставить права $tmp."; }
  else chmod --reference="$f" "$tmp" || { mv "$tmp" "$BK/" 2>/dev/null; partial "не выставить права $tmp."; }; fi
  [ "$(sha256sum "$tmp" | cut -c1-64)" = "$new" ] || { mv "$tmp" "$BK/" 2>/dev/null; partial "временный файл $tmp не равен sha пакета."; }
  mv -f "$tmp" "$f" || { mv "$tmp" "$BK/" 2>/dev/null; partial "не заменить $rel."; }
  done_n=$((done_n+1)); echo "PF_DONE $key $rel"
done <<< "$TABLE"
# ---- 4. сверка ----
bad=0
while read -r key rel old new fid mode; do
  case "$key" in ''|\#*) continue;; esac
  got=$(sha256sum "$H/$rel" | cut -c1-64)
  if [ "$got" = "$new" ] && [ -f "$H/$rel" ] && [ ! -L "$H/$rel" ]; then echo "PF_CHECK $key $rel OK"; else echo "PF_CHECK $key $rel BAD got=$got"; bad=$((bad+1)); fi
done <<< "$TABLE"
[ "$bad" -eq 0 ] || partial "сверка после замены: $bad не совпало."
sync 2>/dev/null || true
echo "BB_FLOOR_INSTALL_DONE replaced=$done_n backup=$BK"
}
main "$@"
