@echo off
chcp 65001 >nul
echo МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): откат floor_hold - возвращает прежние drone.py, bumblebee.launch.py ×2 и CMakeLists.txt из резерва ~/bb_backup/floor_hold_метка и переносит floor_frame.py ×2 в ~/bb_backup/floor_hold_rollback_метка (ничего не удаляет). Дрон на земле, не взведён, винты СНЯТЫ.
rem 72_otkat_floor_e6b1.cmd (Claude, 26.11.2026, пакет drone_pkg_floor_hold_e6b1_20261126; по образцу 52 пакета drone_pkg_posefix_v11m3_e6b1_20261124). Разрешение не нужно (откат). Службу bumblebee останавливает владелец. Claude сам не запускает.
cd /d "%~dp0"
set "MSG="
if /i not "%COMPUTERNAME%"=="DESKTOP-PC" (set "MSG=это не тот компьютер, нужен DESKTOP-PC. Ничего не сделано." & goto die)
for %%F in (run_floor.ps1 lib\bb_common.ps1 lib\target_check.ps1 target.conf pi\floor_rollback.sh files\drone.py files\bumblebee.launch.py files\floor_frame.py files\CMakeLists.txt) do if not exist "%%F" (set "MSG=нет файла %%F рядом." & goto die)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0lib\target_check.ps1"
if not "%ERRORLEVEL%"=="0" (set "MSG=цель в target.conf не задана или не годится, причина выше. Ничего не сделано." & goto die)
echo.
echo Правила: Claude к дрону не подключается, пароль и sudo вводите только вы. Дрон на земле и не взведён, моторы в этом шаге не нужны, винты должны быть сняты.
echo ПЕРЕД ЗАПУСКОМ посмотрите в QGC: дрон показан DISARMED (не взведён). Только смотреть, ничего не нажимать. Если не DISARMED - закройте это окно и ничего не нажимайте.
set "A1="
set /p "A1=1 из 2. Службу bumblebee на третьем дроне (имя - выше) вы остановили сами (sudo systemctl stop bumblebee, пароль вводите вы). Наберите SERVICE и Enter: "
if /i not "%A1%"=="SERVICE" (set "MSG=остановлено, ничего не сделано." & goto die)
set "A2="
set /p "A2=2 из 2. Откатить floor_hold на третьем дроне (около 20 секунд). Наберите OTKAT и Enter: "
if /i not "%A2%"=="OTKAT" (set "MSG=остановлено, ничего не сделано." & goto die)
if not defined BB_KIT_OUT set "BB_KIT_OUT=%~dp0out"
title 72_otkat_floor_e6b1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_floor.ps1" -Mode rollback -SafetyConfirmed SERVICE-OTKAT
set RC=%ERRORLEVEL%
echo.
if "%RC%"=="0" (echo Готово: прежние файлы возвращены. Дальше: запустить службу или перезагрузить дрон, потом 70. Скажите Claude.) else if "%RC%"=="3" (echo Ничего не сделано: уже прежние файлы. Скажите Claude.) else if "%RC%"=="4" (echo Отказ до изменений, файлы на дроне не менялись. Скажите Claude.) else (echo СТОП: возврат начат и не закончен или итог неизвестен. Службу не запускать. Скажите Claude. Код %RC%.)
if not defined BB_NO_PAUSE pause
exit /b %RC%
:die
echo.
echo СТОП: %MSG%
if not defined BB_NO_PAUSE pause
exit /b 4