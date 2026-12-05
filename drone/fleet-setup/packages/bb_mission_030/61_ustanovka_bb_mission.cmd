@echo off
chcp 65001 >nul
echo МЕНЯЕТ ДРОН (CHANGES DRONE), третий дрон bumblebee-e6b1. ЧТО: ставит сервер заданий bb_mission 0.3.0 - новая папка /opt/bb_mission, три новых файла служб в /etc/systemd/system (bb-mission.service, bb-mission-student.socket, bb-mission-student@.service), включает и запускает их; сервер слушает порт 8766 и хранит карты и журналы в /var/lib/bb_mission; перед этим кладёт файлы пакета в новую папку ~/bb_stage. ЗАЧЕМ: чтобы приложение GCS (раздел Flight) могло отправить на дрон карту меток и запустить программу полёта; сам сервер моторы не взводит - программа запускается только после проверок и подтверждения человека в приложении. Файлы стека (ros2_ws, bench_ws, start_bumblebee.sh), PX4, Wi-Fi не трогает; ничего не перезаписывает - если что-то из пакета уже стоит, откажет. КАК ВЕРНУТЬ: 62_otkat_bb_mission.cmd этой папки (службы выключит, файлы перенесёт в /var/backups на дроне). Нужен пароль sudo - вводите только вы. Claude его не запускает; запускает владелец, только после своего «да».
rem 61_ustanovka_bb_mission.cmd (Claude, чат GCS, 23.11.2026, пакет drone_pkg_bb_mission_20261123). Нужен gates\BB_MISSION_APPROVED.txt (пишет чат 1). Журнал: out\bb_mission_install_метка.log.
cd /d "%~dp0"
set "MSG="
if /i not "%COMPUTERNAME%"=="DESKTOP-PC" (set "MSG=это не тот компьютер, нужен DESKTOP-PC. Ничего не сделано." & goto die)
for %%F in (run_bb_mission.ps1 lib\bb_common_e6b1.ps1 lib\bb_mission_verdicts.ps1 SHA256SUMS.txt pi\bbm_check.sh pi\bbm_stage.sh pi\bbm_rollback.sh payload\MANIFEST payload\bbm_install.sh payload\bbm_root_install.sh) do if not exist "%%F" (set "MSG=нет файла %%F рядом." & goto die)
if not exist "gates\BB_MISSION_PACKAGE.txt" (set "MSG=нет gates\BB_MISSION_PACKAGE.txt: пакет не закреплён чатом 1 после проверки. Ничего не сделано." & goto die)
if not exist "gates\BB_MISSION_APPROVED.txt" (set "MSG=нет разрешения gates\BB_MISSION_APPROVED.txt: нет «да» владельца на установку сервера заданий. Ничего не сделано." & goto die)
echo.
echo Правила: Claude к дрону не подключается, пароль и sudo вводите только вы. Моторы в этом шаге не нужны.
set "A1="
set /p "A1=1 из 2. Третий дрон стоит на столе или на полу, НЕ взведён, винты СНЯТЫ. Наберите STOIT и Enter: "
if /i not "%A1%"=="STOIT" (set "MSG=остановлено, ничего не сделано." & goto die)
set "A2="
set /p "A2=2 из 2. Ставить сервер заданий на bumblebee-e6b1 (около двух минут, спросит пароль sudo). Наберите MISSION и Enter: "
if /i not "%A2%"=="MISSION" (set "MSG=остановлено, ничего не сделано." & goto die)
if not defined BB_KIT_OUT set "BB_KIT_OUT=%~dp0out"
title 61_ustanovka_bb_mission
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_bb_mission.ps1" -Mode install -SafetyConfirmed STOIT-MISSION
set RC=%ERRORLEVEL%
echo.
if "%RC%"=="0" (echo Готово: сервер заданий стоит. Скажите Claude.) else if "%RC%"=="3" (echo Ничего не сделано: этот пакет уже стоит. Скажите Claude.) else if "%RC%"=="4" (echo Отказ до изменений: службы и /opt на дроне не менялись - строки выше. Скажите Claude.) else if "%RC%"=="5" (echo Установка не удалась и всё возвращено как было. Скажите Claude.) else if "%RC%"=="7" (echo Сервер стоит, но песочница не прошла проверку: взлёта из приложения не будет. Скажите Claude.) else (echo СТОП: код %RC%, итог неизвестен - строки выше. Ничего не запускать, скажите Claude. Вернуть всё: 62_otkat_bb_mission.cmd.)
if not defined BB_NO_PAUSE pause
exit /b %RC%
:die
echo.
echo СТОП: %MSG%
if not defined BB_NO_PAUSE pause
exit /b 4
