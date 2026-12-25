#!/bin/bash
# МЕНЯЕТ ДРОН (Claude, 17.12.2026 по шагу pg1h от 15.12, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1i_drone; собран из шага pg1h_drone (а тот из pg1g_drone, pg1f_drone и pg1_drone/pi/pg1_rollback.sh) сборщиком make_pg1i_step.py: pg1i -> pg1g, резерв pg1i_guard).
# Откат pg1i на третьем дроне bumblebee-e6b1: drone.py edc2c854 (pg1i) -> 6972e3c1 (pg1g) из самого нового целого резерва ~/bb_backup/pg1i_guard_<метка>.
# Остальные места floor_hold и файлы служб не трогает. Текущий drone.py сначала копируется в ~/bb_backup/pg1i_guard_rollback_<метка>/cur (ничего не удаляется). После отката нужна перезагрузка дрона.
# stdout: PF_HOST, PF_STACK, PF_FILE, PF_STATE, PF_SOURCE(_SKIP), PF_SAVED, PF_BEGIN_REPLACE, PF_DONE, PF_CHECK, последняя: BB_PG1_ROLLBACK_DONE | BB_PG1_ALREADY_OLD | BB_PG1_STOP | BB_PG1_PARTIAL.
# BB_PG1_ROLLBACK_MARK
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
RB="$H/bb_backup/pg1i_guard_rollback_$STAMP"
PROC="${BB_TEST_PROC:-/proc}"   # BB_TEST_PROC - только для тестов в WSL; по ssh не задаётся
# ---- 1. только чтение ----
svc=$(systemctl is-active bumblebee 2>/dev/null); case "$svc" in inactive|failed) ;; *) stop "служба bumblebee запущена или не остановлена (состояние: ${svc:-нет ответа}): файлы нельзя менять под работающим стеком. Остановите службу сами (sudo systemctl stop bumblebee) и запустите снова. Ничего не сделано.";; esac
run=""; for c in "$PROC"/[0-9]*/cmdline; do [ -r "$c" ] || continue; l=$(tr '\0' ' ' < "$c" 2>/dev/null); case "$l" in *mavros_node*|*aruco_detect*|*vpe_fix*|*floor_frame*) run="$run $(basename "$(dirname "$c")")";; esac; done
[ -z "$run" ] || stop "стек полёта работает (процессы mavros_node / aruco_detect / vpe_fix / floor_frame, pid:$run), хотя служба не активна. Остановите стек и запустите 93i снова. Ничего не сделано."
echo "PF_STACK not_running"
n=0; nold=0; nnew=0; nbad=0
while read -r key rel old new fid mode; do
  case "$key" in ''|\#*) continue;; esac
  case "$key$fid" in *[!a-z0-9_]*) stop "плохой ключ в таблице: $key $fid";; esac
  case "$rel" in /*|*..*) stop "плохой путь в таблице: $rel";; esac
  case "$old" in -|[0-9a-f]*) ;; *) stop "плохая сумма в таблице: $old";; esac
  n=$((n+1)); f="$H/$rel"
  if [ -L "$f" ]; then echo "PF_FILE $key $rel SYMLINK"; nbad=$((nbad+1)); continue; fi
  if [ ! -e "$f" ]; then
    if [ "$old" = "-" ]; then echo "PF_FILE $key $rel ABSENT"; nold=$((nold+1)); else echo "PF_FILE $key $rel MISSING"; nbad=$((nbad+1)); fi
  elif [ ! -f "$f" ]; then echo "PF_FILE $key $rel OTHER notafile"; nbad=$((nbad+1))
  else
    got=$(sha256sum "$f" | cut -c1-64)
    if [ "$old" != "-" ] && [ "$got" = "$old" ]; then echo "PF_FILE $key $rel OLD"; nold=$((nold+1))
    elif [ "$got" = "$new" ]; then echo "PF_FILE $key $rel TARGET"; nnew=$((nnew+1))
    else echo "PF_FILE $key $rel OTHER got=$got"; nbad=$((nbad+1)); fi
  fi
  [ -d "$(dirname "$f")" ] && [ -w "$(dirname "$f")" ] || { echo "PF_FILE $key $rel DIR_NOT_WRITABLE"; nbad=$((nbad+1)); }
done <<< "$TABLE"
echo "PF_STATE files=$n old=$nold target=$nnew other=$nbad"
[ "$n" -ge 1 ] || stop "таблица пуста"
[ "$nbad" -eq 0 ] || stop "есть файлы ни «до», ни «после» (строки PF_FILE выше): их ставил не этот пакет или кто-то менял. Ничего не сделано. Скажите Claude."
if [ "$nold" -eq "$n" ]; then echo "BB_PG1_ALREADY_OLD drone.py уже 6972e3c1 (pg1g), ничего не сделано"; exit 0; fi
SRC=""
for d in $(ls -1d "$H"/bb_backup/pg1i_guard_[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]_[0-9][0-9][0-9][0-9][0-9][0-9] 2>/dev/null | LC_ALL=C sort -r); do
  ok=1
  while read -r key rel old new fid mode; do
    case "$key" in ''|\#*) continue;; esac
    [ "$old" != "-" ] || continue
    if [ -L "$d/old/$rel" ] || [ ! -f "$d/old/$rel" ] || [ "$(sha256sum "$d/old/$rel" | cut -c1-64)" != "$old" ]; then ok=0; fi
  done <<< "$TABLE"
  if [ "$ok" -eq 1 ]; then SRC="$d"; break; fi
  echo "PF_SOURCE_SKIP $d (не все прежние файлы целы)"
done
[ -n "$SRC" ] || stop "нет папки резерва ~/bb_backup/pg1i_guard_<метка> с целым drone.py 6972e3c1 (pg1g) (резервы pg1_guard, floor_hold и других пакетов этот откат не берёт). Ничего не сделано. Скажите Claude."
echo "PF_SOURCE $SRC"
[ ! -e "$RB" ] || stop "уже есть $RB, не перезаписываю. Ничего не сделано."
# ---- 2. копии текущих файлов «после» ----
mkdir -p "$H/bb_backup" && mkdir "$RB" "$RB/cur" || stop "не создать $RB. Файлы не менялись."
while read -r key rel old new fid mode; do
  case "$key" in ''|\#*) continue;; esac
  f="$H/$rel"; [ -f "$f" ] || continue
  got=$(sha256sum "$f" | cut -c1-64)
  [ "$got" = "$new" ] || continue
  mkdir -p "$RB/cur/$(dirname "$rel")" && cp -p "$f" "$RB/cur/$rel" || stop "не скопировать $rel в $RB. Файлы не менялись."
  [ "$(sha256sum "$RB/cur/$rel" | cut -c1-64)" = "$got" ] || stop "копия $rel в $RB не равна текущему файлу. Файлы не менялись."
done <<< "$TABLE"
echo "PF_SAVED $RB"
# ---- 3. замена ----
echo "PF_BEGIN_REPLACE"
done_n=0
partial() { echo "BB_PG1_PARTIAL $* Возвращено $done_n. Источник: $SRC, копии файлов пакета: $RB. Службу не запускать, сказать Claude."; exit 2; }
while read -r key rel old new fid mode; do
  case "$key" in ''|\#*) continue;; esac
  f="$H/$rel"
  if [ "$old" = "-" ]; then
    [ -e "$f" ] || continue
    mkdir -p "$RB/cur/$(dirname "$rel")" 2>/dev/null
    [ -f "$RB/cur/$rel" ] || partial "нет копии $rel в $RB/cur (файл не убираю)."
    mv "$f" "$RB/moved_$key" || partial "не перенести $rel."
    done_n=$((done_n+1)); echo "PF_DONE $key $rel (убран, перенесён в $RB/moved_$key)"
    continue
  fi
  [ "$(sha256sum "$f" | cut -c1-64)" != "$old" ] || continue
  tmp="$(dirname "$f")/.pg1_tmp_${STAMP}_$key"
  [ ! -e "$tmp" ] || partial "уже есть временный файл $tmp."
  cp "$SRC/old/$rel" "$tmp" || partial "не скопировать $tmp."
  chmod --reference="$f" "$tmp" || { mv "$tmp" "$RB/" 2>/dev/null; partial "не выставить права $tmp."; }
  [ "$(sha256sum "$tmp" | cut -c1-64)" = "$old" ] || { mv "$tmp" "$RB/" 2>/dev/null; partial "временный файл $tmp не равен прежнему."; }
  mv -f "$tmp" "$f" || { mv "$tmp" "$RB/" 2>/dev/null; partial "не заменить $rel."; }
  done_n=$((done_n+1)); echo "PF_DONE $key $rel"
done <<< "$TABLE"
# ---- 4. сверка ----
bad=0
while read -r key rel old new fid mode; do
  case "$key" in ''|\#*) continue;; esac
  if [ "$old" = "-" ]; then
    if [ ! -e "$H/$rel" ] && [ ! -L "$H/$rel" ]; then echo "PF_CHECK $key $rel OK"; else echo "PF_CHECK $key $rel BAD (файл ещё есть)"; bad=$((bad+1)); fi
    continue
  fi
  got=$(sha256sum "$H/$rel" | cut -c1-64)
  if [ "$got" = "$old" ] && [ ! -L "$H/$rel" ]; then echo "PF_CHECK $key $rel OK"; else echo "PF_CHECK $key $rel BAD got=$got"; bad=$((bad+1)); fi
done <<< "$TABLE"
[ "$bad" -eq 0 ] || partial "сверка после возврата: $bad не совпало."
sync 2>/dev/null || true
echo "BB_PG1_ROLLBACK_DONE restored=$done_n source=$SRC saved_pg1i=$RB"
}
main "$@"
