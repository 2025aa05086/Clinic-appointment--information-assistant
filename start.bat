@echo off
rem Windows launcher; the logic lives in start.py. Usage: start.bat [port]
cd /d "%~dp0"
where py >nul 2>nul && (py -3 start.py %* & exit /b %errorlevel%)
where python >nul 2>nul && (python start.py %* & exit /b %errorlevel%)
echo [start] Python 3 was not found. Install it from https://www.python.org/downloads/ and retry.
exit /b 1
