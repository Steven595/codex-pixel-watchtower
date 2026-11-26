@echo off
setlocal
where pythonw.exe >nul 2>nul
if not errorlevel 1 (
    start "" pythonw.exe "%~dp0app.py" %*
    exit /b
)
where py.exe >nul 2>nul
if not errorlevel 1 (
    py -3 "%~dp0app.py" %*
    exit /b
)
where python.exe >nul 2>nul
if not errorlevel 1 (
    python.exe "%~dp0app.py" %*
    exit /b
)
echo Python 3.10+ with Tkinter is required.
pause
