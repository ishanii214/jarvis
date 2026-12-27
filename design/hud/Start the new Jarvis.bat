@echo off
rem The new window with the reminders, keys and settings of the Jarvis in C:\jarviss. Close the old one first.
cd /d "%~dp0"
set "JARVIS_DATA_DIR=C:\jarviss"
set "JARVIS_PROGRAM_DIR=C:\jarviss"
start "" "C:\jarviss\.venv\Scripts\pythonw.exe" -m jarvis
