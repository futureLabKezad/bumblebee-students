@echo off
chcp 65001 >nul
echo ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): состояние узла floor_frame ПОСЛЕ установки (71) и запуска службы: узел, /floor_frame/status, TF, камера (full_rows), sha файлов, пакет bumblebee. Дрон НЕ взведён, служба bumblebee запущена. Ничего не меняет, пароль не нужен.
rem 73_sostoyanie_uzla_floor_e6b1.cmd (Claude, 26.11.2026, пакет drone_pkg_floor_hold_e6b1_20261126). Разрешение не нужно. Главный чат может запускать сам (по решению 24.11): cmd /c "73_sostoyanie_uzla_floor_e6b1.cmd" < nul
cd /d "%~dp0"
set "MSG="
if /i not "%COMPUTERNAME%"=="DESKTOP-PC" (set "MSG=это не тот компьютер, нужен DESKTOP-PC. Ничего не сделано." & goto die)
for %%F in (run_floor.ps1 lib\bb_common.ps1 lib\target_check.ps1 target.conf pi\floor_node.sh) do if not exist "%%F" (set "MSG=нет файла %%F рядом." & goto die)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0lib\target_check.ps1"
if not "%ERRORLEVEL%"=="0" (set "MSG=цель в target.conf не задана или не годится, причина выше. Ничего не сделано." & goto die)
if not defined BB_KIT_OUT set "BB_KIT_OUT=%~dp0out"
title 73_sostoyanie_uzla_floor_e6b1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_floor.ps1" -Mode node
set RC=%ERRORLEVEL%
echo.
if "%RC%"=="0" (echo Готово: узел floor_frame в порядке, все условия выполнены. Скажите Claude.) else if "%RC%"=="5" (echo Прочитано, но не все условия выполнены, список выше. Скажите Claude.) else (echo Не прочитано, на дроне ничего не менялось. Скажите Claude. Код %RC%.)
if not defined BB_NO_PAUSE pause
exit /b %RC%
:die
echo.
echo СТОП: %MSG%
if not defined BB_NO_PAUSE pause
exit /b 4