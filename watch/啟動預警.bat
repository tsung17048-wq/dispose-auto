@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Dispose Watch
where py >nul 2>nul && (py -3 app.py) || (python app.py)
pause
