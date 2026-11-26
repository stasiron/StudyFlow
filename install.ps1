# StudyFlow - instalacja na Windows (uruchamiane przez Zainstaluj.bat)
$ErrorActionPreference = "Stop"
$App = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $App
Write-Host ""
Write-Host "=== StudyFlow - instalacja ===" -ForegroundColor Cyan

# 1. uv (menedzer Pythona od Astral) - instaluje Pythona i biblioteki bez uprawnien administratora
$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) {
    $local = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
    if (Test-Path $local) { $uv = $local }
}
if (-not $uv) {
    Write-Host "Instaluje uv (https://astral.sh/uv)..."
    powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    $uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
    if (-not (Test-Path $uv)) { throw "Nie udalo sie zainstalowac uv." }
}
Write-Host "uv: $uv"

# 2. Srodowisko aplikacji (lekkie - bez silnika transkrypcji)
Write-Host "Instaluje StudyFlow..."
& $uv sync --no-dev
if ($LASTEXITCODE -ne 0) { throw "uv sync nie powiodl sie." }

# 3. Skrot na pulpicie
$desktop = [Environment]::GetFolderPath("Desktop")
$lnk = Join-Path $desktop "StudyFlow.lnk"
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut($lnk)
# okno aplikacji bez konsoli (pythonw), z wlasna ikona
$s.TargetPath = Join-Path $App ".venv\Scripts\pythonw.exe"
$s.Arguments = "-m studyflow"
$s.WorkingDirectory = $App
$s.IconLocation = (Join-Path $App "studyflow\resources\icon\studyflow.ico") + ",0"
$s.Description = "StudyFlow - nauka z nagran zajec"
$s.Save()
Write-Host "Skrot: $lnk"

# 4. Claude Code
if (Get-Command claude -ErrorAction SilentlyContinue) {
    Write-Host "Claude Code: znaleziony." -ForegroundColor Green
} else {
    Write-Host ""
    Write-Host "Nie znaleziono Claude Code. Do lekcji i rozmow z telefonu zainstaluj go:" -ForegroundColor Yellow
    Write-Host "  https://claude.com/claude-code   (i zaloguj sie swoim kontem Claude)"
}

Write-Host ""
Write-Host "Gotowe! Uruchom StudyFlow skrotem na pulpicie." -ForegroundColor Green
Write-Host "Silnik transkrypcji (WhisperX) zainstalujesz w aplikacji: Ustawienia -> Silnik transkrypcji."
