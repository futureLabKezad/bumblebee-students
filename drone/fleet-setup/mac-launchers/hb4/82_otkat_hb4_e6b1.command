#!/bin/zsh
echo "МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1, ПОЛЁТНИК PX4: откат пакета HEARTBEAT 4 Гц - файл /fs/microsd/etc/extras.txt (только если в нём ровно строка пакета) переносится в /fs/microsd/etc/x<ДДЧЧММ>.hb4 (не удаляется), частота HEARTBEAT сразу 1 Гц. Вернуть обратно: 81. Дрон не взведён."
# 82_otkat_hb4_e6b1.command (Claude, 30.11.2026, пускачи Мака mac_puskachi_e6b1_20261130; = 82_otkat_hb4_e6b1.cmd). Разрешение не нужно (откат). Запускает ТОЛЬКО владелец двойным щелчком.
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_hb4.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf SHA256SUMS_ПК.txt pi/hb4.sh pi/hb_shell.py; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
[[ -t 0 && -t 1 ]] || die "этот пускач МЕНЯЕТ ДРОН: только двойным щелчком владельца в окне Терминала. Ничего не сделано."
print -r -- "Правила: Claude к дрону не подключается. Дрон на земле и НЕ взведён, винты сняты. Моторы в этом шаге не нужны. Служба bumblebee должна РАБОТАТЬ (через неё идёт связь с полётником)."
print -r -- "ПЕРЕД ЗАПУСКОМ посмотрите в QGC или в GCS: дрон показан DISARMED. Только смотреть, ничего не нажимать. Если не DISARMED - закройте это окно."
A1=""
read -r "A1?1 из 2. Дрон на земле, НЕ взведён (DISARMED), винты сняты. Наберите DISARMED и Enter: "
[[ "${A1:u}" == "DISARMED" ]] || die "остановлено, ничего не сделано."
A2=""
read -r "A2?2 из 2. Откатить HEARTBEAT 4 Гц (около 40 секунд). Наберите OTKAT и Enter: "
[[ "${A2:u}" == "OTKAT" ]] || die "остановлено, ничего не сделано."
/usr/bin/python3 -I run_hb4.py rollback --safety DISARMED-OTKAT
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: extras.txt перенесён, HEARTBEAT 1 Гц. Перезагрузите полётник и проверьте 80. Скажите Claude."
elif [[ $RC == 3 ]]; then print -r -- "Ничего не сделано: extras.txt нет. Скажите Claude."
elif [[ $RC == 6 ]]; then print -r -- "СТОП: откат начат, итог не тот. Ничего не трогайте, скажите Claude."
else print -r -- "Ничего не сделано, причина выше. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
