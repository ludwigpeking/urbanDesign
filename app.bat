@echo off
rem Starts the station design app (sketch board, 3D view, scale comparison) and opens it in the browser.
cd /d "%~dp0"
python app\serve.py
pause
