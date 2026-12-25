@echo off
:: openhop standalone builder - builds openhop.exe from source.
:: Double-click, or run:  build.bat [--no-pause] [dist-folder]  (any build.ps1 args are passed through)
setlocal EnableExtensions

set "SCRIPT_DIR=%~dp0"
set "NOPAUSE=0"
set "PSARGS="

:parse_args
if "%~1"=="" goto find_python
if /i "%~1"=="--no-pause" (
    set "NOPAUSE=1"
    shift
    goto parse_args
)
if /i "%~1"=="--help" goto usage
if /i "%~1"=="-h" goto usage
if /i "%~1"=="/?" goto usage
set "PSARGS=%PSARGS% %1"
shift
goto parse_args

:find_python
set "READY_PY="
set "FALLBACK_PY="
:: Prefer a Python that already has every build dependency (newest supported first).
call :probe py -3.14
if defined READY_PY goto run_build
call :probe py -3.13
if defined READY_PY goto run_build
call :probe py -3.12
if defined READY_PY goto run_build
call :probe py -3.11
if defined READY_PY goto run_build
call :probe py -3.10
if defined READY_PY goto run_build
call :probe py -3
if defined READY_PY goto run_build
call :probe python
if defined READY_PY goto run_build
call :probe python3
if defined READY_PY goto run_build
goto install_deps

:install_deps
if not defined FALLBACK_PY goto no_python
echo.
echo No Python with openhop's build dependencies was found.
echo Installing requirements.txt into: "%FALLBACK_PY%"
"%FALLBACK_PY%" -m pip --version >nul 2>&1
if errorlevel 1 "%FALLBACK_PY%" -m ensurepip --upgrade
"%FALLBACK_PY%" -m pip install --disable-pip-version-check -r "%SCRIPT_DIR%requirements.txt"
if errorlevel 1 goto deps_failed
"%FALLBACK_PY%" -c "import webview, pythonnet, clr_loader, psutil, PyInstaller, pystray, PIL" >nul 2>&1
if errorlevel 1 goto deps_failed
set "READY_PY=%FALLBACK_PY%"
goto run_build

:run_build
if exist "%SCRIPT_DIR%build.ps1" goto do_build
echo.
echo [X] build.ps1 not found next to build.bat ("%SCRIPT_DIR%").
set "RC=1"
goto done

:do_build
echo Using Python: "%READY_PY%"
pushd "%SCRIPT_DIR%"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%build.ps1" -Python "%READY_PY%" %PSARGS%
set "RC=%ERRORLEVEL%"
popd
if not "%RC%"=="0" goto build_failed
echo.
echo [OK] Build finished.
goto done

:build_failed
echo.
echo [X] Build failed with exit code %RC%.
goto done

:no_python
echo.
echo [X] Python 3.10+ was not found. Install Python from https://www.python.org/downloads/ (tick "Add python.exe to PATH") and run build.bat again.
set "RC=9009"
goto done

:deps_failed
echo.
echo [X] Could not install the build dependencies. Check your internet connection and run build.bat again.
set "RC=1"
goto done

:usage
echo Usage: build.bat [--no-pause] [dist-folder]
echo   Builds openhop.exe (standalone Windows app) with build.ps1.
echo   By default the exe lands in this folder. Pass a folder, or -Dist "C:\out", to put it elsewhere.
echo   Uses an installed Python 3.10+ with requirements.txt; installs the requirements if needed.
set "RC=0"
goto done

:done
if "%NOPAUSE%"=="0" pause
exit /b %RC%

:: ---- helpers --------------------------------------------------------------------------------------------
:probe
if defined READY_PY goto :eof
set "CAND="
for /f "usebackq delims=" %%i in (`%* -c "import sys; print(sys.executable)" 2^>nul`) do set "CAND=%%i"
if not defined CAND goto :eof
if not defined FALLBACK_PY set "FALLBACK_PY=%CAND%"
"%CAND%" -c "import webview, pythonnet, clr_loader, psutil, PyInstaller, pystray, PIL" >nul 2>&1
if not errorlevel 1 set "READY_PY=%CAND%"
goto :eof
