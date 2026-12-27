@echo off
rem setlocal: the cd must not move the caller's prompt.
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Rewind is not set up: .venv is missing. See README.md.
  exit /b 1
)
.venv\Scripts\python.exe -m rewind %*
