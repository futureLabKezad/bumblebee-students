#!/bin/bash
# МЕНЯЕТ ДРОН (Claude, 17.12.2026 по шагу pg1h от 15.12, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1i_drone; собран из шага pg1h_drone (а тот из pg1g_drone, pg1f_drone и pg1_drone/pi/pg1_install.sh) сборщиком make_pg1i_step.py: pg1g -> pg1i, CTX 7 мест, резерв pg1i_guard).
# Третий дрон bumblebee-e6b1 (имя подставляет Мак из target.conf): ОДНА замена ~/ros2_ws/src/bumblebee/examples/drone.py 6972e3c1 (pg1g) -> edc2c854 (pg1i: правки pg1h по аудиту 12-15.12 + A-02, спуск > 0,6 м одной командой; пульт по-прежнему из /mavros/mavros/in).
# Только если служба bumblebee остановлена, стек не работает, оверлей r2j в start_bumblebee.sh, все 5 остальных мест floor_hold ровно «после» и 2 файла служб (notify_manager.py, wifi_manager.py) как в проекте (CTX, 7 мест).
# Резерв: ~/bb_backup/pg1i_guard_<метка> (свой; резервы floor_hold и pg1_guard не трогает). После установки нужна перезагрузка дрона: службы держат прежний drone.py в памяти (С2). Замена через временный файл и mv, затем сверка sha256.
# stdout: PF_HOST, PF_STACK, PF_BBM, PF_OVERLAY, PF_CTX, PF_FILE, PF_STATE, PF_BACKUP, PF_BEGIN_REPLACE, PF_DONE, PF_CHECK, последняя: BB_PG1_INSTALL_DONE | BB_PG1_ALREADY | BB_PG1_STOP | BB_PG1_PARTIAL.
# BB_PG1_INSTALL_MARK
main() {
set -u
exec < /dev/null
stop() { echo "BB_PG1_STOP $*"; exit 1; }
case "$(hostname)" in bumblebee-20ec|bumblebee-2503) stop "hostname $(hostname) - это не третий дрон. Ничего не сделано.";; esac; [ "$(hostname)" = "__BB_TARGET_HOST__" ] || stop "hostname $(hostname), нужен __BB_TARGET_HOST__. Ничего не сделано."
echo "PF_HOST $(hostname)"
#@@STAMP@@
case "${STAMP:-}" in [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]_[0-9][0-9][0-9][0-9][0-9][0-9]) ;; *) stop "нет метки времени. Ничего не сделано.";; esac
TABLE='
#@@TABLE@@
'
#@@FILES@@
H="$HOME"
BK="$H/bb_backup/pg1i_guard_$STAMP"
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
CTX='
#@@CTX@@
'
# ---- floor_hold должен стоять целиком (5 мест «после» floor_hold v2, 27.11), файлы двух служб - как в проекте (С1; ключи nm и wm): этот шаг меняет только drone.py ----
nctx=0; nc=0; nsvc=0; ns=0
while read -r key rel want; do
  case "$key" in ''|\#*) continue;; esac
  case "$want" in [0-9a-f]*) ;; *) stop "плохая сумма в CTX: $want";; esac
  nc=$((nc+1)); f="$H/$rel"
  case "$key" in nm|wm) ns=$((ns+1));; esac
  if [ -f "$f" ] && [ ! -L "$f" ] && [ "$(sha256sum "$f" | cut -c1-64)" = "$want" ]; then echo "PF_CTX $key $rel OK"; else echo "PF_CTX $key $rel BAD"; case "$key" in nm|wm) nsvc=$((nsvc+1));; *) nctx=$((nctx+1));; esac; fi
done <<< "$CTX"
[ "$nc" -eq 7 ] && [ "$ns" -eq 2 ] || stop "в CTX не 7 мест (5 мест floor_hold и 2 файла служб): всего $nc, файлов служб $ns. Ничего не сделано."
[ "$nctx" -eq 0 ] || stop "floor_hold на дроне стоит не целиком ($nctx из 5 мест не «после» floor_hold; строки PF_CTX выше). pg1i ставится только поверх floor_hold v2. Ничего не сделано. Скажите Claude."
[ "$nsvc" -eq 0 ] || stop "файл службы на дроне другой: разбор у Claude ($nsvc из 2 файлов notify_manager.py / wifi_manager.py не как в проекте; строки PF_CTX выше). Ничего не сделано. Скажите Claude."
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
if [ "$nnew" -eq "$n" ] && [ "$nbad" -eq 0 ]; then echo "BB_PG1_ALREADY drone.py pg1i уже стоит, ничего не сделано"; exit 0; fi
[ "$nold" -eq "$n" ] && [ "$nbad" -eq 0 ] || stop "drone.py на дроне не 6972e3c1 (pg1g) и не pg1i (строка PF_FILE выше): этот шаг ставит pg1i только поверх drone.py pg1g 6972e3c1. Ничего не сделано. Скажите Claude."
[ -d "$H/bb_backup" ] || mkdir "$H/bb_backup" || stop "не создать ~/bb_backup. Ничего не сделано."
[ ! -e "$BK" ] || stop "уже есть $BK, не перезаписываю. Ничего не сделано."
# ---- 2. резерв ----
mkdir "$BK" && mkdir "$BK/new" "$BK/old" || stop "не создать $BK. Файлы не менялись."
echo "PF_BACKUP $BK"
printf '# pg1i_guard (drone.py pg1g -> pg1i) резерв %s, дрон %s: ключ путь_от_HOME sha_было(-=нет файла) sha_станет файл права\n' "$STAMP" "$(hostname)" > "$BK/MANIFEST.tsv" || stop "не записать MANIFEST. Файлы не менялись."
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
partial() { echo "BB_PG1_PARTIAL $* Заменено $done_n. Резерв: $BK. Службу не запускать, сказать Claude; вернуть всё: 93i_otkat_pg1i_e6b1.command."; exit 2; }
while read -r key rel old new fid mode; do
  case "$key" in ''|\#*) continue;; esac
  f="$H/$rel"
  tmp="$(dirname "$f")/.pg1_tmp_${STAMP}_$key"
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
echo "BB_PG1_INSTALL_DONE replaced=$done_n backup=$BK"
}
main "$@"
