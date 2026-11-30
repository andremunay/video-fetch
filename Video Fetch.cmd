@echo off
setlocal
title Video Fetch
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"

py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 goto run_py
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 goto run_python

echo Video Fetch requires Python 3.10 or newer.
echo Install Python from https://www.python.org/downloads/windows/ and open this launcher again.
set "result=1"
goto finish

:run_py
py -3 "%~dp0video_fetch.py"
set "result=%errorlevel%"
goto finish

:run_python
python "%~dp0video_fetch.py"
set "result=%errorlevel%"

:finish
echo.
pause
exit /b %result%
