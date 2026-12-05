@echo off
chcp 65001 >nul
echo ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): сверка, что стоит на дроне: 6 мест floor_hold (drone.py, launch, CMakeLists, floor_frame.py), оверлей, пакет bumblebee, службы, стек, резервы. На дроне ничего не меняет, файлов на нём не создаёт, пароль не нужен.
rem 70_sverka_floor_e6b1.cmd (Claude, 26.11.2026, пакет drone_pkg_floor_hold_e6b1_20261126). Разрешение не нужно. Главный чат может запускать сам (по решению 24.11): cmd /c "70_sverka_floor_e6b1.cmd" < nul
cd /d "%~dp0"
set "MSG="
if /i not "%COMPUTERNAME%"=="DESKTOP-PC" (set "MSG=это не тот компьютер, нужен DESKTOP-PC. Ничего не сделано." & goto die)
for %%F in (run_floor.ps1 lib\bb_common.ps1 lib\target_check.ps1 target.conf pi\floor_check.sh) do if not exist "%%F" (set "MSG=нет файла %%F рядом." & goto die)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0lib\target_check.ps1"
if not "%ERRORLEVEL%"=="0" (set "MSG=цель в target.conf не задана или не годится, причина выше. Ничего не сделано." & goto die)
if not defined BB_KIT_OUT set "BB_KIT_OUT=%~dp0out"
title 70_sverka_floor_e6b1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_floor.ps1" -Mode check
set RC=%ERRORLEVEL%
echo.
if "%RC%"=="0" (echo Готово: сверка прочитана, итог выше. Скажите Claude.) else (echo Не получилось, на дроне ничего не менялось. Скажите Claude. Код %RC%.)
if not defined BB_NO_PAUSE pause
exit /b %RC%
:die
echo.
echo СТОП: %MSG%
if not defined BB_NO_PAUSE pause
exit /b 4