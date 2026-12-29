@echo off
cd /d "%~dp0"
set OPENBLAS_NUM_THREADS=1
python server.py --preview
if errorlevel 1 pause
