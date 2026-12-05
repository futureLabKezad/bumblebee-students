@echo off
chcp 65001 >nul
echo МЕНЯЕТ ДРОН (CHANGES DRONE), третий дрон bumblebee-e6b1. ЧТО: откат установки 61 - останавливает и выключает службы bb-mission.service и bb-mission-student.socket, ПЕРЕНОСИТ (не удаляет) /opt/bb_mission и три файла служб в /var/backups/bb_mission_rollback_метка на дроне. Данные (карты, журналы заданий) остаются в /var/lib/bb_mission. Работает и после установки, оборванной на середине. ЗАЧЕМ: вернуть дрон в состояние до установки сервера заданий. Файлы стека, PX4, Wi-Fi не трогает. КАК ВЕРНУТЬ СЕРВЕР: снова 61_ustanovka_bb_mission.cmd. Если нельзя прочитать, что дрон НЕ взведён (для этого должен работать стек), - откажет. Нужен пароль sudo - вводите только вы. Claude его не запускает.
rem 62_otkat_bb_mission.cmd (Claude, чат GCS, 23.11.2026, пакет drone_pkg_bb_mission_20261123). Разрешение не нужно. Журнал: out\bb_mission_rollback_метка.log.
cd /d "%~dp0"
set "MSG="
if /i not "%COMPUTERNAME%"=="DESKTOP-PC" (set "MSG=это не тот компьютер, нужен DESKTOP-PC. Ничего не сделано." & goto die)
for %%F in (run_bb_mission.ps1 lib\bb_common_e6b1.ps1 lib\bb_mission_verdicts.ps1 SHA256SUMS.txt pi\bbm_check.sh pi\bbm_rollback.sh payload\MANIFEST gates\BB_MISSION_PACKAGE.txt) do if not exist "%%F" (set "MSG=нет файла %%F рядом." & goto die)
echo.
echo Правила: Claude к дрону не подключается, пароль и sudo вводите только вы. Моторы в этом шаге не нужны.
set "A1="
set /p "A1=1 из 2. Третий дрон стоит на столе или на полу, НЕ взведён, винты СНЯТЫ, программа из приложения не запущена. Наберите STOIT и Enter: "
if /i not "%A1%"=="STOIT" (set "MSG=остановлено, ничего не сделано." & goto die)
set "A2="
set /p "A2=2 из 2. Снять сервер заданий с bumblebee-e6b1 (до двух минут, спросит пароль sudo). Наберите OTKAT и Enter: "
if /i not "%A2%"=="OTKAT" (set "MSG=остановлено, ничего не сделано." & goto die)
if not defined BB_KIT_OUT set "BB_KIT_OUT=%~dp0out"
title 62_otkat_bb_mission
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_bb_mission.ps1" -Mode rollback -SafetyConfirmed STOIT-OTKAT
set RC=%ERRORLEVEL%
echo.
if "%RC%"=="0" (echo Готово: сервер заданий снят. Скажите Claude.) else if "%RC%"=="3" (echo Ничего не сделано: сервера заданий на дроне нет. Скажите Claude.) else if "%RC%"=="4" (echo Отказ до изменений - строки выше. Скажите Claude.) else (echo СТОП: код %RC%, итог неизвестен - строки выше. Скажите Claude.)
if not defined BB_NO_PAUSE pause
exit /b %RC%
:die
echo.
echo СТОП: %MSG%
if not defined BB_NO_PAUSE pause
exit /b 4
