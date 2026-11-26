@echo off
rem Double-click to create the ner role, the ner_logistics database and the PostGIS/pgRouting extensions.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0create-database.ps1" %*
pause
