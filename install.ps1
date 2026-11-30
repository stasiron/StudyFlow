# StudyFlow - instalacja na Windows (uruchamiane przez Zainstaluj.bat albo instaluj.ps1 z GitHuba)
param([switch]$NoShortcuts)   # bez skrotow i wpisu w Aplikacjach (testy)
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

# 3. Skroty (menu Start + pulpit) i wpis w Ustawienia -> Aplikacje
#    Skroty maja AppUserModelID "StudyFlow.App" - dzieki temu okno ma ikone StudyFlow na pasku zadan
#    i da sie je przypiac (przypieta ikona uruchamia StudyFlow).
if (-not $NoShortcuts) {
    & (Join-Path $App ".venv\Scripts\python.exe") -m studyflow --install
    if ($LASTEXITCODE -ne 0) { throw "Nie udalo sie utworzyc skrotow StudyFlow." }
}

# 4. Claude Code
if (Get-Command claude -ErrorAction SilentlyContinue) {
    Write-Host "Claude Code: znaleziony." -ForegroundColor Green
} else {
    Write-Host ""
    Write-Host "Nie znaleziono Claude Code. Do lekcji i rozmow z telefonu zainstaluj go:" -ForegroundColor Yellow
    Write-Host "  https://claude.com/claude-code   (i zaloguj sie swoim kontem Claude)"
}

Write-Host ""
if ($NoShortcuts) {
    Write-Host "Gotowe (bez skrotow)." -ForegroundColor Green
} else {
    Write-Host "Gotowe! StudyFlow jest w menu Start i na pulpicie." -ForegroundColor Green
    Write-Host "Przypiecie: uruchom StudyFlow, kliknij prawym jego ikone na pasku zadan -> Przypnij do paska zadan."
}
Write-Host "Rozpoznawanie mowy (Whisper) i Claude wlaczysz w aplikacji: Ustawienia - przycisk ? pokazuje jak."
