@echo off
title Jarvis
cd /d "%~dp0"
where py >nul 2>nul && (py -3 -m jarvis_pc gui & goto :done)
where python >nul 2>nul && (python -m jarvis_pc gui & goto :done)
echo Python is not installed. Get it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
:done
pause
