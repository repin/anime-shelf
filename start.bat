@echo off
setlocal
set "PYTHONUTF8=1"
rem pushd also works for UNC paths like \\server\share\anime-list:
rem it temporarily maps the network folder to a drive letter.
pushd "%~dp0" >nul
if not exist "main.py" goto path_failed
title Anime Shelf

rem Keep the browser auto-open behavior from main.py.
rem The environment variables HOST, PORT, NO_BROWSER and ANIME_DATA_DIR are inherited.

if exist ".venv\Scripts\python.exe" goto check_venv

rem ---- Choose a Python 3.10+ interpreter and create the virtual environment ----

where py >nul 2>nul
if errorlevel 1 goto try_python

py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 goto try_python

echo [1/3] Creating the virtual environment with py -3...
py -3 -m venv .venv
if exist ".venv\Scripts\python.exe" goto venv_ready

:try_python
where python >nul 2>nul
if errorlevel 1 goto no_python

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 goto no_python

echo [1/3] Creating the virtual environment with python...
python -m venv .venv
if not exist ".venv\Scripts\python.exe" goto venv_failed
goto venv_ready

:no_python
echo.
echo Python 3.10 or newer was not found.
echo Install Python from https://www.python.org/downloads/ and enable "Add Python to PATH".
echo Then run start.bat again.
goto fail

:venv_failed
echo.
echo Could not create the virtual environment in the project folder.
echo Check that the folder is writable and try again.
goto fail

:check_venv
".venv\Scripts\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 goto old_venv

:venv_ready
rem ---- Install dependencies only when they are missing ----

".venv\Scripts\python.exe" -c "import fastapi, uvicorn, requests" >nul 2>nul
if not errorlevel 1 goto deps_ready

echo [2/3] Installing dependencies. This needs internet only once and usually takes under a minute...
".venv\Scripts\python.exe" -m pip install --no-cache-dir --disable-pip-version-check --no-input --timeout 30 --retries 2 -r requirements.txt
if errorlevel 1 goto pip_failed

".venv\Scripts\python.exe" -c "import fastapi, uvicorn, requests" >nul 2>nul
if errorlevel 1 goto pip_failed

:deps_ready
rem ---- Start the app. main.py opens the browser automatically ----

echo [3/3] Starting Anime Shelf at http://localhost:8000 ...
echo The browser will open automatically. Keep this window open while using the app.
echo Press Ctrl+C in this window to stop the app.
echo.
".venv\Scripts\python.exe" main.py
set "APP_EXIT=%ERRORLEVEL%"
if not "%APP_EXIT%"=="0" (
    echo.
    echo The app stopped with exit code %APP_EXIT%.
    pause
)
popd
exit /b %APP_EXIT%

:old_venv
echo.
echo The existing .venv uses a Python older than 3.10.
echo Delete the .venv folder and run start.bat again.
goto fail

:pip_failed
echo.
echo Could not install dependencies.
echo Check the internet connection and try again.
goto fail

:path_failed
echo.
echo Could not open the project folder.
echo If the project is on a network share, check that the share is available.
echo.
pause
endlocal
exit /b 1

:fail
echo.
pause
popd
endlocal
exit /b 1
