@echo off
setlocal
pushd "%~dp0" || exit /b 1
"%~dp0venv\Scripts\python.exe" "%~dp0main.py" --mode aggressive --max-links-per-website 50 --with-url-blacklist --with-css-selector-blacklist
set "exit_code=%errorlevel%"
popd
pause

