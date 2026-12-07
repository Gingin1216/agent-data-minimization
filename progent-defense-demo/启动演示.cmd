@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" (
    python -m venv "%~dp0.venv" || goto :failed
)
"%PYTHON_EXE%" -c "import fastapi, uvicorn, docstring_parser, jsonschema, pydantic, openai, anthropic, sqlglot, z3" >nul 2>&1
if errorlevel 1 (
    "%PYTHON_EXE%" -m pip install --disable-pip-version-check -r requirements.txt || goto :failed
)
"%PYTHON_EXE%" app.py %*
if errorlevel 1 goto :failed
exit /b 0

:failed
echo The local demo could not start. See the message above.
pause
exit /b 1
