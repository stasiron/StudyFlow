# StudyFlow - instalator z GitHuba: instaluje albo aktualizuje aplikacje (bez uprawnien administratora).
#
# Uzycie (PowerShell):
#   irm https://raw.githubusercontent.com/stasiron/StudyFlow/main/instaluj.ps1 | iex
# albo dwuklik w StudyFlow-Instalator.cmd (z zakladki Releases na GitHubie).
#
# Aplikacja trafia do %LOCALAPPDATA%\Programs\StudyFlow. Twoje dane (projekty w Dokumentach) i ustawienia
# (%APPDATA%\StudyFlow) nie sa ruszane - aktualizacja to po prostu ponowne uruchomienie instalatora.
#
# Zmienne do testow (opcjonalne): STUDYFLOW_REPO, STUDYFLOW_SOURCE (zip lub URL), STUDYFLOW_TARGET,
# STUDYFLOW_NO_SHORTCUTS=1, STUDYFLOW_NO_LAUNCH=1.

& {
    $ErrorActionPreference = "Stop"
    $ProgressPreference = "SilentlyContinue"   # Invoke-WebRequest z paskiem postepu jest w PS 5.1 bardzo wolny
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

    $repo = if ($env:STUDYFLOW_REPO) { $env:STUDYFLOW_REPO } else { "stasiron/StudyFlow" }
    $target = if ($env:STUDYFLOW_TARGET) { $env:STUDYFLOW_TARGET } else { Join-Path $env:LOCALAPPDATA "Programs\StudyFlow" }
    $source = $env:STUDYFLOW_SOURCE

    Write-Host ""
    Write-Host "=== StudyFlow - instalator ===" -ForegroundColor Cyan

    # 1. Skad pobrac: najnowsze wydanie (Releases), a gdy go nie ma - galaz main
    $label = $source
    if (-not $source) {
        try {
            $rel = Invoke-RestMethod "https://api.github.com/repos/$repo/releases/latest" -Headers @{ "User-Agent" = "StudyFlow-installer" }
            $source = "https://github.com/$repo/archive/refs/tags/$($rel.tag_name).zip"
            $label = "wydanie $($rel.tag_name)"
        } catch {
            $source = "https://github.com/$repo/archive/refs/heads/main.zip"
            $label = "najnowsza wersja (main)"
        }
    }
    Write-Host "Pobieram StudyFlow: $label"

    $tmp = Join-Path $env:TEMP ("studyflow-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Force $tmp | Out-Null
    try {
        $zip = Join-Path $tmp "studyflow.zip"
        if (Test-Path $source) {
            Copy-Item $source $zip
        } else {
            try {
                Invoke-WebRequest $source -OutFile $zip -UseBasicParsing -Headers @{ "User-Agent" = "StudyFlow-installer" }
            } catch {
                throw "Nie udalo sie pobrac StudyFlow z $source (sprawdz internet; repozytorium musi byc publiczne). $($_.Exception.Message)"
            }
        }
        Expand-Archive $zip -DestinationPath (Join-Path $tmp "x") -Force
        $src = Get-ChildItem (Join-Path $tmp "x") -Directory | Select-Object -First 1
        if (-not $src -or -not (Test-Path (Join-Path $src.FullName "install.ps1"))) {
            throw "Pobrane archiwum nie wyglada na StudyFlow (brak install.ps1)."
        }

        # 2. StudyFlow z tego folderu nie moze byc wlaczony w trakcie aktualizacji
        $running = Get-CimInstance Win32_Process -Filter "Name like 'python%'" -ErrorAction SilentlyContinue |
            Where-Object { $_.CommandLine -and $_.CommandLine -like "*studyflow*" -and ($_.ExecutablePath -like "$target*" -or $_.CommandLine -like "*$target*") }
        if ($running) {
            Write-Host ""
            Write-Host "StudyFlow jest wlaczony. Zamknij wszystkie jego okna i nacisnij Enter..." -ForegroundColor Yellow
            [void](Read-Host)
        }

        # 3. Pliki aplikacji (srodowisko .venv zostaje - aktualizacja jest szybsza)
        New-Item -ItemType Directory -Force $target | Out-Null
        robocopy $src.FullName $target /MIR /XD .venv __pycache__ .git /NFL /NDL /NJH /NJS /NP | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "Nie udalo sie skopiowac plikow do $target (robocopy: $LASTEXITCODE)." }
        Write-Host "Aplikacja: $target"
    } finally {
        Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }

    # 4. Srodowisko Pythona, skroty (menu Start, pulpit) i wpis w Ustawienia -> Aplikacje
    $installArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $target "install.ps1"))
    if ($env:STUDYFLOW_NO_SHORTCUTS) { $installArgs += "-NoShortcuts" }
    & powershell.exe @installArgs
    if ($LASTEXITCODE -ne 0) { throw "Instalacja nie powiodla sie - szczegoly powyzej." }

    # 5. Start
    if (-not $env:STUDYFLOW_NO_LAUNCH) {
        Start-Process (Join-Path $target ".venv\Scripts\pythonw.exe") -ArgumentList "-m", "studyflow" -WorkingDirectory $target
        Write-Host "Uruchamiam StudyFlow..." -ForegroundColor Green
    }
}
