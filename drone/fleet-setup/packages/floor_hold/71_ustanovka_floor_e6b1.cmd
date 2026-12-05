@echo off
chcp 65001 >nul
echo МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): ставит floor_hold - высоту над полом по дальномеру (drone.py, bumblebee.launch.py ×2, CMakeLists.txt заменяются, floor_frame.py ×2 добавляется). Резерв на дроне: ~/bb_backup/floor_hold_метка. Откат: 72. Дрон на земле, не взведён, винты СНЯТЫ, моторы не нужны.
rem 71_ustanovka_floor_e6b1.cmd (Claude, 26.11.2026, пакет drone_pkg_floor_hold_e6b1_20261126; по образцу 51 пакета drone_pkg_posefix_v11m3_e6b1_20261124). Нужен gates\FLOOR_HOLD_E6B1_APPROVED.txt (пишет чат 1 после «да» владельца и независимой проверки пакета). Claude сам не запускает.
cd /d "%~dp0"
set "MSG="
if /i not "%COMPUTERNAME%"=="DESKTOP-PC" (set "MSG=это не тот компьютер, нужен DESKTOP-PC. Ничего не сделано." & goto die)
for %%F in (run_floor.ps1 lib\bb_common.ps1 lib\target_check.ps1 target.conf pi\floor_install.sh files\drone.py files\bumblebee.launch.py files\floor_frame.py files\CMakeLists.txt) do if not exist "%%F" (set "MSG=нет файла %%F рядом." & goto die)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0lib\target_check.ps1"
if not "%ERRORLEVEL%"=="0" (set "MSG=цель в target.conf не задана или не годится, причина выше. Ничего не сделано." & goto die)
if not exist "gates\FLOOR_HOLD_E6B1_APPROVED.txt" (set "MSG=нет разрешения gates\FLOOR_HOLD_E6B1_APPROVED.txt: нет «да» владельца на установку floor_hold на третий дрон. Ничего не сделано." & goto die)
echo.
echo Правила: Claude к дрону не подключается, пароль и sudo вводите только вы. Дрон на земле и не взведён, моторы в этом шаге не нужны, винты должны быть сняты.
echo ПЕРЕД ЗАПУСКОМ посмотрите в QGC: дрон показан DISARMED (не взведён). Только смотреть, ничего не нажимать. Если не DISARMED - закройте это окно и ничего не нажимайте.
set "A1="
set /p "A1=1 из 2. Службу bumblebee на третьем дроне (имя - выше) вы остановили сами (sudo systemctl stop bumblebee, пароль вводите вы). Наберите SERVICE и Enter: "
if /i not "%A1%"=="SERVICE" (set "MSG=остановлено, ничего не сделано." & goto die)
set "A2="
set /p "A2=2 из 2. Ставить floor_hold на третий дрон (около 20 секунд). Наберите FLOOR и Enter: "
if /i not "%A2%"=="FLOOR" (set "MSG=остановлено, ничего не сделано." & goto die)
if not defined BB_KIT_OUT set "BB_KIT_OUT=%~dp0out"
title 71_ustanovka_floor_e6b1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_floor.ps1" -Mode install -SafetyConfirmed SERVICE-FLOOR
set RC=%ERRORLEVEL%
echo.
if "%RC%"=="0" (echo Готово: floor_hold стоит. Дальше: запустить службу или перезагрузить дрон, он не взведён и винты сняты, потом 73. Скажите Claude.) else if "%RC%"=="3" (echo Ничего не сделано: floor_hold уже стоит. Скажите Claude.) else if "%RC%"=="4" (echo Отказ до изменений, файлы на дроне не менялись. Скажите Claude.) else (echo СТОП: изменения начаты и не закончены или итог неизвестен. Службу не запускать. Откат: 72. Скажите Claude. Код %RC%.)
if not defined BB_NO_PAUSE pause
exit /b %RC%
:die
echo.
echo СТОП: %MSG%
if not defined BB_NO_PAUSE pause
exit /b 4