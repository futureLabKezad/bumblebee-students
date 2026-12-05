@echo off
chcp 65001 >nul
echo ТОЛЬКО ЧТЕНИЕ (READ ONLY), третий дрон bumblebee-e6b1: стоит ли на дроне сервер заданий bb_mission 0.3.0 (приложение GCS, раздел Flight, порт 8766) и равен ли он этому пакету по sha256 каждого файла; его службы, порт, последние строки журнала, проверка песочницы; что за детектор и drone.py стоят. Файлы и службы дрона не меняет: без sudo, один запрос состояния к самому серверу. Что остаётся на дроне: чтение «взведён» идёт командой ros2 topic echo - она запускает вспомогательный процесс ros2 (daemon), если его нет, и пишет файл журнала в ~/.ros/log (как другие пускачи «только чтение» проекта). Моторы не нужны.
rem 60_sverka_bb_mission.cmd (Claude, чат GCS, 23.11.2026, пакет drone_pkg_bb_mission_20261123). Журнал: out\bb_mission_check_метка.log. Claude к дрону не подключается: запускает владелец.
cd /d "%~dp0"
set "MSG="
if /i not "%COMPUTERNAME%"=="DESKTOP-PC" (set "MSG=это не тот компьютер, нужен DESKTOP-PC. Ничего не сделано." & goto die)
for %%F in (run_bb_mission.ps1 lib\bb_common_e6b1.ps1 lib\bb_mission_verdicts.ps1 pi\bbm_check.sh payload\MANIFEST SHA256SUMS.txt gates\BB_MISSION_PACKAGE.txt) do if not exist "%%F" (set "MSG=нет файла %%F рядом." & goto die)
if not defined BB_KIT_OUT set "BB_KIT_OUT=%~dp0out"
title 60_sverka_bb_mission
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_bb_mission.ps1" -Mode check
set RC=%ERRORLEVEL%
echo.
if "%RC%"=="0" (echo Готово. Скажите Claude - он прочитает журнал сам.) else (echo СТОП: код %RC% - строки выше. На дроне ничего не менялось. Скажите Claude.)
if not defined BB_NO_PAUSE pause
exit /b %RC%
:die
echo.
echo СТОП: %MSG%
if not defined BB_NO_PAUSE pause
exit /b 4
