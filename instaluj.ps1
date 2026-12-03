# StudyFlow - pobiera najnowszy instalator (StudyFlow-Setup.exe) z GitHuba, sprawdza jego sume SHA-256 i go uruchamia.
#
# Uzycie (PowerShell):
#   irm https://raw.githubusercontent.com/stasiron/StudyFlow/main/instaluj.ps1 | iex
#
# Dalej wszystko robi kreator: licencja, folder, skroty, opcje, pobranie Pythona i bibliotek, deinstalator
# w Ustawienia -> Aplikacje. Ponowne uruchomienie = aktualizacja. Bez uprawnien administratora.
# Kopia z ZIP-a / git clone (bez instalatora): Zainstaluj.bat.
#
# Zmienne do testow (opcjonalne): STUDYFLOW_REPO, STUDYFLOW_SETUP_ARGS (np. "/SILENT").

& {
    $ErrorActionPreference = "Stop"
    $ProgressPreference = "SilentlyContinue"   # Invoke-WebRequest z paskiem postepu jest w PS 5.1 bardzo wolny
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

    $repo = if ($env:STUDYFLOW_REPO) { $env:STUDYFLOW_REPO } else { "stasiron/StudyFlow" }
    $headers = @{ "User-Agent" = "StudyFlow-installer" }

    Write-Host ""
    Write-Host "=== StudyFlow ===" -ForegroundColor Cyan

    try {
        $rel = Invoke-RestMethod "https://api.github.com/repos/$repo/releases/latest" -Headers $headers
    } catch {
        throw "Nie udalo sie odczytac najnowszego wydania z GitHuba (sprawdz internet). $($_.Exception.Message)"
    }
    $setup = $rel.assets | Where-Object { $_.name -eq "StudyFlow-Setup.exe" } | Select-Object -First 1
    $sums = $rel.assets | Where-Object { $_.name -eq "SHA256SUMS.txt" } | Select-Object -First 1
    if (-not $setup -or -not $sums) {
        throw "Wydanie $($rel.tag_name) nie ma instalatora. Pobierz StudyFlow recznie: https://github.com/$repo/releases"
    }

    $tmp = Join-Path $env:TEMP ("studyflow-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Force $tmp | Out-Null
    $exe = Join-Path $tmp "StudyFlow-Setup.exe"
    Write-Host "Pobieram StudyFlow $($rel.tag_name)..."
    Invoke-WebRequest $setup.browser_download_url -OutFile $exe -UseBasicParsing -Headers $headers
    $sumText = (Invoke-WebRequest $sums.browser_download_url -UseBasicParsing -Headers $headers).Content
    if ($sumText -is [byte[]]) { $sumText = [Text.Encoding]::ASCII.GetString($sumText) }
    $line = ($sumText -split "`r?`n") | Where-Object { $_ -match '^\s*([0-9a-fA-F]{64})\s+\*?StudyFlow-Setup\.exe\s*$' } | Select-Object -First 1
    if (-not $line) { throw "W SHA256SUMS.txt brak sumy dla StudyFlow-Setup.exe." }
    $expected = ([regex]::Match($line, '[0-9a-fA-F]{64}')).Value.ToLower()
    $actual = (Get-FileHash $exe -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $expected) {
        Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
        throw "Pobrany instalator ma zla sume kontrolna - nie uruchamiam go. Sprobuj ponownie."
    }
    Write-Host "Suma SHA-256 sie zgadza. Otwieram kreator instalacji..." -ForegroundColor Green

    $setupArgs = @()
    if ($env:STUDYFLOW_SETUP_ARGS) { $setupArgs = $env:STUDYFLOW_SETUP_ARGS -split " " }
    $p = if ($setupArgs) { Start-Process $exe -ArgumentList $setupArgs -PassThru } else { Start-Process $exe -PassThru }
    $p.WaitForExit()
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
