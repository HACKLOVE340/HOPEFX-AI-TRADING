@echo off
REM HOPEFX AI Trading - development startup (Windows)
REM
REM This file used to install a hand-picked subset of dependencies into the
REM system Python. It now delegates to the supported launcher in the repository
REM root, which creates the virtual environment and installs the full
REM requirements. Arguments are passed through unchanged.
REM
REM Usage: scripts\start_dev.bat

setlocal
cd /d "%~dp0\.."

if not exist "start.bat" (
    echo [ERROR] start.bat not found in %CD%. Re-clone the repository.
    exit /b 1
)

call "start.bat" %*
exit /b %ERRORLEVEL%
