@echo off
title Parts Drawer
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python is needed. Get it from python.org, tick "Add to PATH", then try again.
  pause
  exit /b 1
)
python app\server.py %*
if errorlevel 1 pause
