#!/bin/bash
# opis.sh (Claude, 04.12.2026, пускачи Мака, шаг diag_opis; переписан по независимой проверке review_pg1f_step_20261204, часть C) - ТОЛЬКО ЧТЕНИЕ.
# Опись карты Pi для «золотого» образа. ЧТО ПЕЧАТАЕТ: ИМЕНА файлов и папок (домашняя папка, ~/.ssh, ~/bb_backup, /opt, /var/lib/bb_mission, /var/backups,
# /etc/systemd/system, /etc/sudoers.d, /etc/netplan, /etc/NetworkManager/system-connections, /etc/cron.d, /boot/firmware, /var/lib/cloud, /etc/bumblebee,
# /etc/ssh/ssh_host_*), ИМЕНА профилей сети (nmcli NAME,TYPE - это обычно имена сетей Wi-Fi), имена, папки и оболочки пользователей, размеры, число строк,
# а ещё первую строку /etc/bumblebee_version и имя из /etc/hostname. Имя само может выдавать лишнее - вывод описи считать ЛИЧНЫМ, наружу не отдавать.
# СОДЕРЖИМОЕ файлов (ключи, пароли, настройки Wi-Fi) не печатает никогда; открывает файлы только чтобы посчитать строки в ~/.ssh и строки crontab.
# Без sudo: куда нет доступа - пишет no_access или need_sudo, а не «пусто». /root и /etc/shadow не читает. Ничего не меняет и не создаёт
# (здесь-документов нет - временных файлов тоже). ROS не трогает.
# У КАЖДОГО РАЗДЕЛА: OP_STATUS <раздел> ok|partial|absent|not_dir|no_access|no_answer|timeout|skipped  и  OP_COUNT <раздел> total=<n|?> shown=<m>;
# если список обрезан - ещё OP_TRUNC <раздел> total=<n> shown=<m>. «Нет» (absent, total=0) и «не прочитал» (остальное, total=?) не смешиваются.
# РАЗМЕРЫ (du): число МБ и ok | partial (часть папок не читается без sudo: число - нижняя граница) | «?» и timeout или no_answer | «-» и skipped
# (кончился общий предел времени LIMIT) | «-» и absent. Общий предел проверяется перед каждым du; тяжёлые команды идут под nice и ionice, если они есть.
# ИМЕНА печатаются без управляющих знаков (каждый заменён на ?), а каждая строка данных начинается со своей метки «OP_...| » - имя с переводом строки
# не подделает строку OP_DONE. Знаки C1 и разворота текста (UTF-8) убирает Мак.
# BB_TEST_ROOT и BB_TEST_LIMIT_S - ТОЛЬКО для тестов на Маке (подставной корень вместо /, короткий предел): по ssh они не задаются никогда;
# если BB_TEST_ROOT задан, печатается строка OP_TEST_ROOT, и Мак такую опись за настоящую не примет.
main() {
set -u
exec < /dev/null
case "$(hostname)" in bumblebee-20ec|bumblebee-2503) echo "STOP: hostname is $(hostname), this is not the third drone" >&2; exit 1;; esac; [ "$(hostname)" = "__BB_TARGET_HOST__" ] || { echo "STOP: hostname is $(hostname), expected __BB_TARGET_HOST__" >&2; exit 1; }
export LC_ALL=C
R="${BB_TEST_ROOT:-}"
H="$HOME"
T0=$SECONDS
LIMIT=240
SKIPPED=0
echo "OP_FORMAT 2"
if [ -n "$R" ]; then
  echo "OP_TEST_ROOT set"
  case "${BB_TEST_LIMIT_S:-}" in ''|*[!0-9]*) ;; *) LIMIT=$BB_TEST_LIMIT_S;; esac
fi
NICE=""
if command -v nice > /dev/null 2>&1; then NICE="nice -n 19"; fi
if command -v ionice > /dev/null 2>&1; then NICE="$NICE ionice -c3"; fi

sec() { echo "OP_SEC $1"; }
st() { echo "OP_STATUS $1 $2"; }
# cnt РАЗДЕЛ ВСЕГО ПОКАЗАНО: строка счёта и, если показано меньше, строка OP_TRUNC
cnt() { echo "OP_COUNT $1 total=$2 shown=$3"; if [ "$2" != "?" ] && [ "$2" -gt "$3" ]; then echo "OP_TRUNC $1 total=$2 shown=$3"; fi; }
# q ИМЯ -> Q: имя без управляющих знаков (перевод строки, табуляция, ESC и другие - каждый заменён на ?)
q() { Q=${1//[[:cntrl:]]/?}; }
# kind ПУТЬ -> T: l ссылка, d папка, f файл, o другое
kind() { if [ -L "$1" ]; then T=l; elif [ -d "$1" ]; then T=d; elif [ -f "$1" ]; then T=f; else T=o; fi; }
# fsize ПУТЬ -> S: размер в байтах из ls (файл не открывается) или ?
fsize() { local a; S='?'; a=$(ls -ldn -- "$1" 2> /dev/null) || return 0; set -f; set -- $a; set +f; case "${5:-}" in ''|*[!0-9]*) ;; *) S=$5;; esac; }
over() { [ $((SECONDS - T0)) -ge "$LIMIT" ]; }
# dusz ПУТЬ СЕКУНД -> S (МБ | ? | -) и D (ok | partial | timeout | no_answer | skipped)
dusz() {
  local o rc
  if over; then S=-; D=skipped; SKIPPED=$((SKIPPED + 1)); return 0; fi
  o=$(timeout "$2" $NICE du -sm -- "$1" 2> /dev/null); rc=$?
  o=${o%%[!0-9]*}
  if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then S='?'; D=timeout
  elif [ -n "$o" ]; then S=$o; if [ "$rc" -eq 0 ]; then D=ok; else D=partial; fi
  else S='?'; D=no_answer; fi
}
# dirok РАЗДЕЛ ПАПКА: 0, если папку можно перечислить; иначе печатает, почему нет (и счёт), и отвечает 1
dirok() {
  if [ ! -e "$2" ] && [ ! -L "$2" ]; then st "$1" absent; cnt "$1" 0 0; return 1; fi
  if [ ! -d "$2" ]; then st "$1" not_dir; cnt "$1" '?' 0; return 1; fi
  if [ ! -r "$2" ] || [ ! -x "$2" ]; then st "$1" no_access; cnt "$1" '?' 0; return 1; fi
  return 0
}
# names РАЗДЕЛ МЕТКА ПАПКА ПРЕДЕЛ n|s: верхний уровень папки, скрытые имена первыми; n - тип и имя, s - тип, байты (у файлов) и имя
names() {
  local sec=$1 tag=$2 dir=$3 cap=$4 mode=$5 e n=0 m=0
  dirok "$sec" "$dir" || return 0
  for e in "$dir"/.[!.]* "$dir"/..?* "$dir"/*; do
    [ -e "$e" ] || [ -L "$e" ] || continue
    n=$((n + 1)); [ "$m" -lt "$cap" ] || continue; m=$((m + 1))
    kind "$e"; q "${e##*/}"
    if [ "$mode" = s ]; then
      S=-; if [ "$T" = f ]; then fsize "$e"; fi
      printf '%s| %s %s %s\n' "$tag" "$T" "$S" "$Q"
    else
      printf '%s| %s %s\n' "$tag" "$T" "$Q"
    fi
  done
  st "$sec" ok; cnt "$sec" "$n" "$m"
}
# walk РАЗДЕЛ МЕТКА КОРЕНЬ ПАПКА ГЛУБИНА ПРЕДЕЛ n|s: дерево на ГЛУБИНА уровней; счёт в WN (всего) и WM (показано); WP=1, если в подпапку нет доступа
walk() {
  local sec=$1 tag=$2 base=$3 dir=$4 depth=$5 cap=$6 mode=$7 e
  for e in "$dir"/.[!.]* "$dir"/..?* "$dir"/*; do
    [ -e "$e" ] || [ -L "$e" ] || continue
    WN=$((WN + 1)); kind "$e"
    if [ "$WM" -lt "$cap" ]; then
      WM=$((WM + 1)); q "${e#"$base"/}"
      if [ "$mode" = s ]; then
        S=-; if [ "$T" = f ]; then fsize "$e"; fi
        printf '%s| %s %s %s\n' "$tag" "$T" "$S" "$Q"
      else
        printf '%s| %s %s\n' "$tag" "$T" "$Q"
      fi
    fi
    if [ "$T" = d ] && [ "$depth" -gt 1 ]; then
      if [ -r "$e" ] && [ -x "$e" ]; then walk "$sec" "$tag" "$base" "$e" $((depth - 1)) "$cap" "$mode"
      else WP=1; q "${e#"$base"/}"; printf 'OP_NOACCESS| %s %s\n' "$sec" "$Q"; fi
    fi
  done
}
# tag_lines РАЗДЕЛ МЕТКА ПРЕДЕЛ: строки со входа -> «МЕТКА| строка» без управляющих знаков, потом счёт
tag_lines() {
  LC_ALL=C tr '\001-\011\013-\037\177' '[?*]' | awk -v sec="$1" -v tag="$2" -v cap="$3" '
    length($0) > 0 { n++; if (n <= cap + 0) print tag "| " $0 }
    END { printf "OP_COUNT %s total=%d shown=%d\n", sec, n, (n < cap + 0 ? n : cap); if (n > cap + 0) printf "OP_TRUNC %s total=%d shown=%d\n", sec, n, cap }'
}

# ---------- быстрые разделы (имена и счёт) ----------
q "$(hostname)"; echo "OP_HOST $Q"
f="$R/etc/bumblebee_version"
if [ ! -e "$f" ]; then st version absent
elif [ ! -f "$f" ] || [ ! -r "$f" ]; then st version no_access
else v=""; IFS= read -r v < "$f" || true; q "${v:0:160}"; echo "OP_VERSION $Q"; st version ok; fi
o=$(timeout 20 df -Pm "$R/" 2> /dev/null); rc=$?
d=$(printf '%s\n' "$o" | awk 'NR == 2 && $2 ~ /^[0-9]+$/ && $3 ~ /^[0-9]+$/ && $4 ~ /^[0-9]+$/ { print $2 "M " $3 "M " $4 "M" }')
if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then st df timeout
elif [ -n "$d" ]; then echo "OP_DF $d"; st df ok
else st df no_answer; fi

sec home
names home OP_HOME "$H" 2000 n

sec ssh
d="$H/.ssh"
if dirok ssh "$d"; then
  n=0; m=0
  for f in "$d"/.[!.]* "$d"/..?* "$d"/*; do
    [ -e "$f" ] || [ -L "$f" ] || continue
    n=$((n + 1)); [ "$m" -lt 300 ] || continue; m=$((m + 1))
    kind "$f"; q "${f##*/}"; S=-; L=-
    if [ "$T" = f ]; then
      fsize "$f"
      if [ -r "$f" ]; then L=$(wc -l < "$f" 2> /dev/null); L=${L//[!0-9]/}; [ -n "$L" ] || L='?'; else L='?'; fi
    fi
    printf 'OP_SSH| %s lines=%s bytes=%s %s\n' "$T" "$L" "$S" "$Q"
  done
  st ssh ok; cnt ssh "$n" "$m"
fi

sec secretfiles
n=0; part=0; seen=""
for f in .gitconfig .git-credentials .netrc .config/gh/hosts.yml .pypirc .npmrc .docker/config.json .aws/credentials .kube/config .config/rclone/rclone.conf .wget-hsts .bash_history .python_history .lesshst .viminfo .gnupg .local/share/keyrings; do
  a="$f"; blocked=""
  while [ "${a%/*}" != "$a" ]; do
    a="${a%/*}"
    if [ -d "$H/$a" ] && { [ ! -r "$H/$a" ] || [ ! -x "$H/$a" ]; }; then blocked="$a"; fi
  done
  if [ -n "$blocked" ]; then
    part=1
    case " $seen " in *" $blocked "*) ;; *) seen="$seen $blocked"; echo "OP_NOACCESS| secretfiles $blocked";; esac
    continue
  fi
  p="$H/$f"
  [ -e "$p" ] || [ -L "$p" ] || continue
  n=$((n + 1)); kind "$p"; S=-; if [ "$T" = f ]; then fsize "$p"; fi
  printf 'OP_SECRETFILE| %s bytes=%s %s\n' "$T" "$S" "$f"
done
if [ "$part" -eq 0 ]; then st secretfiles ok; else st secretfiles partial; fi
cnt secretfiles "$n" "$n"

sec bb_backup
names bb_backup OP_BACKUP "$H/bb_backup" 500 n
sec opt
names opt OP_OPT "$R/opt" 200 n
sec var_backups
names var_backups OP_VARBACKUP "$R/var/backups" 500 n

sec units
d="$R/etc/systemd/system"
if dirok units "$d"; then
  n=0; m=0
  for e in "$d"/.[!.]* "$d"/..?* "$d"/*; do
    [ -e "$e" ] || [ -L "$e" ] || continue
    case "${e##*/}" in *.service|*.timer|*.socket|*.path|*.d) ;; *) continue;; esac
    n=$((n + 1)); [ "$m" -lt 500 ] || continue; m=$((m + 1))
    kind "$e"; q "${e##*/}"; printf 'OP_UNIT| %s %s\n' "$T" "$Q"
  done
  st units ok; cnt units "$n" "$m"
fi

sec users
f="$R/etc/passwd"
if [ ! -e "$f" ]; then st users absent; cnt users 0 0
elif [ ! -r "$f" ]; then st users no_access; cnt users '?' 0
else
  awk -F: '$3 >= 1000 && $3 < 65000 { print "uid=" $3 " home=" $6 " shell=" $7 " name=" $1 }' "$f" 2> /dev/null | tag_lines users OP_USER 500
  st users ok
fi

sec sudoers_d
names sudoers_d OP_SUDOERS "$R/etc/sudoers.d" 100 n
sec polkit
names polkit OP_POLKIT "$R/etc/polkit-1/rules.d" 100 n
sec netplan
names netplan OP_NETPLAN "$R/etc/netplan" 100 n
sec nm_connections
names nm_connections OP_NMFILE "$R/etc/NetworkManager/system-connections" 200 n

sec wifi_profiles
o=$(LC_ALL=C.UTF-8 timeout 20 nmcli -t -f NAME,TYPE connection show 2> /dev/null); rc=$?
case "$rc" in
  0) printf '%s\n' "$o" | tag_lines wifi_profiles OP_NM 200; st wifi_profiles ok;;
  124|137) st wifi_profiles timeout; cnt wifi_profiles '?' 0;;
  *) st wifi_profiles no_answer; cnt wifi_profiles '?' 0;;
esac

sec cron
names cron OP_CRON "$R/etc/cron.d" 100 n
sec crontab
o=$(timeout 20 crontab -l 2>&1); rc=$?
if [ "$rc" -eq 0 ]; then
  echo "OP_CRONTAB_LINES $(printf '%s\n' "$o" | grep -vc -e '^[[:space:]]*#' -e '^[[:space:]]*$')"; st crontab ok
else
  case "$o" in
    *"no crontab for"*) echo "OP_CRONTAB_LINES 0"; st crontab absent;;
    *) echo "OP_CRONTAB_LINES ?"; if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then st crontab timeout; else st crontab no_answer; fi;;
  esac
fi

sec boot_firmware
d="$R/boot/firmware"
if dirok boot_firmware "$d"; then
  n=0; m=0; fl=""
  for e in "$d"/.[!.]* "$d"/..?* "$d"/*; do
    [ -e "$e" ] || [ -L "$e" ] || continue
    n=$((n + 1)); b="${e##*/}"; mk=-
    case "$b" in network-config|user-data|meta-data) mk=CLOUDINIT; fl="$fl $b";; esac
    [ "$m" -lt 300 ] || continue; m=$((m + 1))
    kind "$e"; q "$b"; S=-; if [ "$T" = f ]; then fsize "$e"; fi
    printf 'OP_BOOT| %s %s %s %s\n' "$T" "$S" "$mk" "$Q"
  done
  st boot_firmware ok; cnt boot_firmware "$n" "$m"
  echo "OP_BOOT_FLAGS${fl:- none}"
fi

sec cloud
d="$R/var/lib/cloud"
if dirok cloud "$d"; then
  WN=0; WM=0; WP=0
  walk cloud OP_CLOUD "$d" "$d" 2 400 n
  if [ "$WP" -eq 0 ]; then st cloud ok; else st cloud partial; fi
  cnt cloud "$WN" "$WM"
fi

sec etc_bumblebee
names etc_bumblebee OP_ETCBB "$R/etc/bumblebee" 200 s

sec machine_id
f="$R/etc/machine-id"
if [ -e "$f" ] || [ -L "$f" ]; then
  kind "$f"; S=-; if [ "$T" = f ]; then fsize "$f"; fi
  echo "OP_MACHINE_ID present=yes type=$T bytes=$S"
else echo "OP_MACHINE_ID present=no type=- bytes=-"; fi

sec ssh_hostkeys
d="$R/etc/ssh"
if dirok ssh_hostkeys "$d"; then
  n=0
  for e in "$d"/ssh_host_*; do
    [ -e "$e" ] || [ -L "$e" ] || continue
    n=$((n + 1)); q "${e##*/}"; printf 'OP_HOSTKEY| %s\n' "$Q"
  done
  st ssh_hostkeys ok; cnt ssh_hostkeys "$n" "$n"
fi

sec need_sudo
for p in /root /etc/shadow; do
  if [ -e "$R$p" ] || [ -L "$R$p" ]; then echo "OP_NEEDSUDO| $p present=yes need_sudo not_read"; else echo "OP_NEEDSUDO| $p present=no"; fi
done

sec identity
yn() { if [ -e "$1" ] || [ -L "$1" ]; then echo yes; else echo no; fi; }
hn=""
if [ -f "$R/etc/hostname" ] && [ -r "$R/etc/hostname" ]; then IFS= read -r hn < "$R/etc/hostname" || true; fi
q "${hn:0:40}"
hk=0
for e in "$R"/etc/ssh/ssh_host_*_key.pub; do if [ -e "$e" ]; then hk=$((hk + 1)); fi; done
echo "OP_ID hostname_file=$Q drone_name=$(yn "$H/drone_name") ros_env=$(yn "$R/etc/bumblebee/ros.env") fcu_url=$(yn "$H/.bumblebee/fcu_url") hostkeys=$hk hostkey_dropin=$(yn "$R/etc/systemd/system/ssh.service.d/10-bumblebee-hostkeys.conf")"

sec bb_mission
d="$R/var/lib/bb_mission"
if dirok bb_mission "$d"; then
  WN=0; WM=0; WP=0
  walk bb_mission OP_BBM "$d" "$d" 3 400 s
  if [ "$WP" -eq 0 ]; then st bb_mission ok; else st bb_mission partial; fi
  cnt bb_mission "$WN" "$WM"
fi

# ---------- тяжёлые разделы (du): перед каждым du - проверка общего предела времени ----------
sec home_sizes
if dirok home_sizes "$H"; then
  n=0; m=0; bad=0
  for e in "$H"/.[!.]* "$H"/..?* "$H"/*; do
    [ -e "$e" ] || [ -L "$e" ] || continue
    n=$((n + 1)); [ "$m" -lt 2000 ] || continue; m=$((m + 1))
    q "${e##*/}"; dusz "$e" 60
    if [ "$D" != ok ]; then bad=1; fi
    printf 'OP_HOMESIZE| %s %s %s\n' "$S" "$D" "$Q"
  done
  if [ "$bad" -eq 0 ]; then st home_sizes ok; else st home_sizes partial; fi
  cnt home_sizes "$n" "$m"
fi

sec bench_ws
n=0; bad=0
if [ -d "$H/bench_ws" ] && { [ ! -r "$H/bench_ws" ] || [ ! -x "$H/bench_ws" ]; }; then bad=1; echo "OP_NOACCESS| bench_ws bench_ws"; fi
for d in "$H"/bench_ws/*/ "$H"/ros2_ws/; do
  [ -d "$d" ] || continue
  for s in build install log src; do
    [ -d "$d$s" ] || continue
    n=$((n + 1)); p="$d$s"; q "${p#"$H"/}"; dusz "$p" 60
    if [ "$D" != ok ]; then bad=1; fi
    printf 'OP_WS| %s %s %s\n' "$S" "$D" "$Q"
  done
done
if [ "$bad" -eq 0 ]; then st bench_ws ok; else st bench_ws partial; fi
cnt bench_ws "$n" "$n"

sec sizes
n=0; bad=0
for p in /var/lib/bb_mission /opt/bb_mission /var/log /var/log/journal; do
  n=$((n + 1))
  if [ ! -e "$R$p" ] && [ ! -L "$R$p" ]; then S=-; D=absent; else dusz "$R$p" 60; fi
  case "$D" in ok|absent) ;; *) bad=1;; esac
  echo "OP_SIZE| $S $D $p"
done
if [ "$bad" -eq 0 ]; then st sizes ok; else st sizes partial; fi
cnt sizes "$n" "$n"

sec big
if over; then
  SKIPPED=$((SKIPPED + 1)); st big skipped; cnt big '?' 0
else
  set --
  for d in "$H" "$R/opt" "$R/var/lib" "$R/var/cache" "$R/usr/local"; do
    if [ -d "$d" ]; then set -- ${1+"$@"} "$d"; fi
  done
  if [ "$#" -eq 0 ]; then st big absent; cnt big 0 0
  else
    timeout 120 $NICE du -x -m -d 3 -- "$@" 2> /dev/null \
      | awk '{ i = index($0, "\t"); if (i > 1) print substr($0, 1, i - 1) " " substr($0, i + 1) }' \
      | sort -rn | tag_lines big OP_BIG 45
    rc=${PIPESTATUS[0]}
    case "$rc" in 0) st big ok;; 1) st big partial;; 124|137) st big timeout;; *) st big no_answer;; esac
  fi
fi

echo "OP_DEADLINE limit=$LIMIT elapsed=$((SECONDS - T0)) skipped=$SKIPPED"
echo "OP_DONE"
}
main "$@"
