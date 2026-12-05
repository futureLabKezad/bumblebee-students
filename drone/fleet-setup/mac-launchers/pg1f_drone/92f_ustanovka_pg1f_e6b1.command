#!/bin/zsh
echo "МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): ставит drone.py pg1f - ОДНА замена drone.py dab1b608 (pg1e) на cead4e98 (pg1f), чтобы службы notify-manager и wifi-manager не разбирали поток полётника и не грузили Pi; сторож «пилот» остаётся. floor_hold и файлы служб не трогает. Резерв на дроне: ~/bb_backup/pg1f_guard_метка. Откат: 93f. После установки нужна ПОЛНАЯ ПЕРЕЗАГРУЗКА дрона. Дрон на земле, не взведён, винты СНЯТЫ, моторы не нужны."
# 92f_ustanovka_pg1f_e6b1.command (Claude, 04.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1f_drone; собран из pg1_drone/92 сборщиком make_pg1f_step.py). Нужен gates/PG1F_E6B1_APPROVED.txt (пишет чат 1 после «да» владельца). Claude сам не запускает.
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_pg1f.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf pi/pg1f_check.sh pi/pg1f_install.sh pi/pg1f_rollback.sh pi/pg1f_node.sh files/drone.py SHA256SUMS.txt; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
[[ -t 0 && -t 1 ]] || die "этот пускач МЕНЯЕТ ДРОН: только двойным щелчком владельца в окне Терминала. Ничего не сделано."
[[ -f gates/PG1F_E6B1_APPROVED.txt ]] || die "нет разрешения gates/PG1F_E6B1_APPROVED.txt: нет «да» владельца на установку pg1f на третий дрон. Ничего не сделано."
print -r -- "Правила: Claude к дрону не подключается, пароль и sudo вводите только вы. Дрон на земле и не взведён, моторы в этом шаге не нужны, винты должны быть сняты."
print -r -- "ПЕРЕД ЗАПУСКОМ посмотрите в QGC или в GCS: дрон показан DISARMED (не взведён). Только смотреть, ничего не нажимать. Если не DISARMED - закройте это окно и ничего не нажимайте."
A1=""
read -r "A1?1 из 2. Службу bumblebee на третьем дроне вы остановили сами (пускач 01 в корне папки, пароль sudo вводите вы). Наберите SERVICE и Enter: "
[[ "${A1:u}" == "SERVICE" ]] || die "остановлено, ничего не сделано."
A2=""
read -r "A2?2 из 2. Ставить drone.py pg1f на третий дрон (около 20 секунд). Наберите PG1F и Enter: "
[[ "${A2:u}" == "PG1F" ]] || die "остановлено, ничего не сделано."
/usr/bin/python3 -I run_pg1f.py install --safety SERVICE-PG1F
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: pg1f стоит. ВАЖНО: исправление заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона (службы держат прежний drone.py в памяти). Перезагрузите дрон целиком, он не взведён и винты сняты; потом проверки главного чата (99, 95). Скажите Claude."
elif [[ $RC == 3 ]]; then print -r -- "Ничего не сделано: pg1f уже стоит. Скажите Claude."
elif [[ $RC == 4 ]]; then print -r -- "Отказ до изменений, файлы на дроне не менялись. Скажите Claude."
else print -r -- "СТОП: изменения начаты и не закончены или итог неизвестен. Службу не запускать. Откат: 93f. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
