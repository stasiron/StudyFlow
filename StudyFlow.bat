@echo off
rem StudyFlow - uruchamia aplikacje w jej wlasnym oknie (bez konsoli).
rem Problemy? Log jest w %LOCALAPPDATA%\StudyFlow\studyflow.log
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  where uv >nul 2>nul && uv sync --no-dev
  if not exist ".venv\Scripts\pythonw.exe" if exist "%USERPROFILE%\.local\bin\uv.exe" "%USERPROFILE%\.local\bin\uv.exe" sync --no-dev
)
if not exist ".venv\Scripts\pythonw.exe" (
  powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [void][System.Windows.MessageBox]::Show('Najpierw uruchom Zainstaluj.bat w folderze StudyFlow.','StudyFlow')"
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m studyflow %*