@ECHO OFF
SETLOCAL EnableExtensions EnableDelayedExpansion
CD /D "%~dp0"
SET "VENV_DIR=%~dp0.venv"
SET "VENV_PYTHON=%VENV_DIR%\Scripts\python.exe"

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
IF ERRORLEVEL 1 (
	ECHO Kepler requires python version 3.11 or newer to run properly.
	PAUSE
	EXIT /B 1
)

IF NOT EXIST "%VENV_PYTHON%" (
	ECHO Creating virtual environment...
	python -m venv "%VENV_DIR%"
	IF ERRORLEVEL 1 (
		ECHO Failed to create virtual environment.
		PAUSE
		EXIT /B 1
	)

)

SET "REQUIREMENTS_HASH="
FOR /F "skip=1 tokens=1" %%H IN ('certutil -hashfile requirements.txt SHA256') DO IF NOT DEFINED REQUIREMENTS_HASH SET "REQUIREMENTS_HASH=%%H"
SET "INSTALLED_HASH="
IF EXIST "%VENV_DIR%\requirements.sha256" SET /P "INSTALLED_HASH="<"%VENV_DIR%\requirements.sha256"

IF NOT "!REQUIREMENTS_HASH!"=="!INSTALLED_HASH!" (
	ECHO Installing dependencies...
	"%VENV_PYTHON%" -m pip install -r requirements.txt
	IF ERRORLEVEL 1 (
		ECHO Failed to install dependencies.
		PAUSE
		EXIT /B 1
	)
	>"%VENV_DIR%\requirements.sha256" ECHO !REQUIREMENTS_HASH!
)

:KEPLER
"%VENV_PYTHON%" -u main.py
SET "EXIT_CODE=%ERRORLEVEL%"

IF "%EXIT_CODE%" EQU "26" GOTO RESTART_KEPLER
ECHO.
ECHO Kepler stopped with exit code %EXIT_CODE%.
PAUSE
EXIT /B %EXIT_CODE%

:RESTART_KEPLER
ECHO Restarting Kepler...
GOTO KEPLER