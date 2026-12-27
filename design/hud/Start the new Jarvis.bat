@echo off
rem The new window with the reminders, keys and settings of the Jarvis that is installed already. Close the old one first.
rem That is the one in C:\jarviss, or else the folder two above this one.
cd /d "%~dp0"
set "INSTALLED=C:\jarviss"
if not exist "%INSTALLED%\.venv\Scripts\pythonw.exe" for %%I in ("%~dp0..\..") do set "INSTALLED=%%~fI"
if exist "%INSTALLED%\.venv\Scripts\pythonw.exe" goto start
echo There is no installed Jarvis in C:\jarviss or in %INSTALLED%: the folder .venv is missing there.
pause
exit /b 1

:start
set "JARVIS_DATA_DIR=%INSTALLED%"
set "JARVIS_PROGRAM_DIR=%INSTALLED%"
start "" "%INSTALLED%\.venv\Scripts\pythonw.exe" -m jarvis
