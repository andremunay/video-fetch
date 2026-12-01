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
%python% -c "import pathlib,subprocess,sys; subprocess.Popen([pathlib.Path(sys.executable).with_name('pythonw.exe'), sys.argv[1]], close_fds=True)" "%~dp0progress_window.py"
if not errorlevel 1 exit /b 0

:failed
pause
exit /b 1
