@echo off
rem StudyFlow - instalator: pobiera najnowsza wersje z GitHuba i instaluje (albo aktualizuje).
rem Nie potrzebuje uprawnien administratora. Dane i ustawienia zostaja nietkniete.
chcp 65001 >nul
title StudyFlow - instalator
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; try { irm 'https://raw.githubusercontent.com/stasiron/StudyFlow/main/instaluj.ps1' | iex } catch { Write-Host ''; Write-Host ('Blad: ' + $_.Exception.Message) -ForegroundColor Red; exit 1 }"
echo.
pause
