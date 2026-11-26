@echo off
chcp 65001 >nul
title StudyFlow
cd /d "%~dp0"
set "UV=uv"
where uv >nul 2>nul || set "UV=%USERPROFILE%\.local\bin\uv.exe"
"%UV%" run --no-dev python -m studyflow %*
if errorlevel 1 pause
