@echo off
setlocal
title Arad Homeward - Save check
echo Close the game, trainer and local services before repairing the save.
if not exist "%~dp0runtime\python\python.exe" goto wrongFolder
if not exist "%~dp0trainer\save_recovery.py" goto wrongFolder
if not exist "%~dp0trainer\save_bootstrap.py" goto wrongFolder
"%~dp0runtime\python\python.exe" -I -B "%~dp0trainer\save_recovery.py" --repair-save
set "result=%ERRORLEVEL%"
if not "%result%"=="0" echo Save check failed. Keep the entire saves folder and its journal files.
goto done
:wrongFolder
echo Extract both RepairSave.cmd and the trainer folder to the original game folder first.
set "result=2"
:done
pause
exit /b %result%
