@echo off
rem Double-click to start backend, Celery worker, Celery beat and the frontend, one terminal tab each.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-dev.ps1" %*
if errorlevel 1 pause
