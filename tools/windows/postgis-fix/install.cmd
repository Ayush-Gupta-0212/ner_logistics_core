@echo off
rem Double-click: copies the DLLs the PostGIS 3.7.0 bundle is missing into PostgreSQL's bin folder (one admin prompt).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
pause
