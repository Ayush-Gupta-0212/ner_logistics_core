@echo off
rem Double-click to check that PostgreSQL, PostGIS, OSGeo4W, Memurai, Python and Node are set up.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0check-setup.ps1" %*
pause
