@echo off
cd /d "%~dp0"
python -m pip install --quiet tzdata
python run.py
pause
