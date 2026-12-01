@echo off
setlocal
title Video Fetch
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"

py -3 -c "import sys, tkinter; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
    set "python=py -3"
    goto launch
)
python -c "import sys, tkinter; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
    set "python=python"
    goto launch
)
echo Video Fetch requires Python 3.10 or newer with Tcl/Tk.
echo Install Python from https://www.python.org/downloads/windows/ and open this launcher again.
goto failed

:launch
%python% "%~dp0launch_window.py"
if not errorlevel 1 exit /b 0
echo Video Fetch could not start its window. Check that all application files are present
echo and repair the Tcl/Tk component of your Python installation if needed.

:failed
pause
exit /b 1
