<div align="center">

<img src=".github/assets/banner.png" alt="StudyFlow — nagrywasz zajęcia, dostajesz lekcje, quizy i plan nauki" width="100%">

# StudyFlow

**Nagrania zajęć → transkrypcja → lekcje z quizami → jedna strona do nauki.**<br>
Aplikacja na Windows dla studentów. Działa na Twoim komputerze, z Twoim kontem Claude.

[![Najnowsze wydanie](https://img.shields.io/github/v/release/stasiron/StudyFlow?label=wydanie&color=6366f1)](https://github.com/stasiron/StudyFlow/releases/latest)
[![Testy](https://github.com/stasiron/StudyFlow/actions/workflows/tests.yml/badge.svg)](https://github.com/stasiron/StudyFlow/actions/workflows/tests.yml)
[![Licencja: MIT](https://img.shields.io/badge/licencja-MIT-22c55e)](LICENSE)
![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?logo=windows&logoColor=white)
![Python 3.11–3.13](https://img.shields.io/badge/Python-3.11–3.13-3776AB?logo=python&logoColor=white)

[**Pobierz instalator**](https://github.com/stasiron/StudyFlow/releases/latest) ·
[Jak to działa](#jak-to-działa) ·
[Funkcje](#funkcje) ·
[Podręcznik](docs/PODRECZNIK.md) ·
[Historia zmian](CHANGELOG.md)

</div>

---

Nagrywasz wykład telefonem. Wrzucasz plik do StudyFlow. Aplikacja sama rozpoznaje z planu, z jakich to zajęć,
zamienia nagranie na tekst z podziałem na mówców, a Claude robi z niego krótką lekcję z quizem, ściągę
i słowniczek. Wszystko ląduje na jednej stronie: **przedmiot → forma zajęć → dzień → lekcje**. O trudne fragmenty
pytasz Claude w oknie aplikacji albo z telefonu.

<p align="center">
  <img src=".github/assets/screenshots/dzis.png" alt="Ekran „Dziś”: najbliższe zajęcia, rzeczy do zrobienia, czas nauki i terminy" width="100%">
</p>

## Jak to działa

```mermaid
flowchart LR
    A["🎙️ Nagranie<br/><sub>dyktafon, telefon, LocalSend</sub>"] --> B["🗓️ Dopasowanie do planu<br/><sub>przedmiot i forma zajęć</sub>"]
    B --> C["📝 Transkrypcja<br/><sub>WhisperX lokalnie, mówcy</sub>"]
    C --> D["✨ Lekcja z Claude<br/><sub>quiz, ściąga, słowniczek</sub>"]
    M["📎 Materiały<br/><sub>slajdy, PDF, zdjęcia tablicy</sub>"] --> D
    D --> E["📚 Strona nauki<br/><sub>w aplikacji, na telefonie, w sieci</sub>"]
```

1. **Plan zajęć** układasz raz na semestr. Po nim StudyFlow rozpoznaje godzinę i przedmiot każdego nagrania.
2. **Transkrypcja** działa na Twoim komputerze (WhisperX, karta NVIDIA albo procesor). Do internetu nic nie trafia.
3. **Lekcje** pisze Claude Code na Twoim koncie, z nagrań, materiałów i Twoich notatek. Kliknij *Komplet* przy
   zajęciach, a lekcja zrobi się sama, gdy będzie gotowa transkrypcja.
4. **Strona nauki** to zwykłe pliki HTML. Otworzysz ją w aplikacji, na telefonie (Wi-Fi z kodem QR albo Tailscale)
   albo opublikujesz na GitHub/Vercel.

## Funkcje

<table>
  <tr>
    <td width="50%" valign="top">
      <img src=".github/assets/screenshots/przedmiot.png" alt="Strona przedmiotu z materiałami, zajęciami i lekcjami"><br>
      <b>Przedmiot i forma zajęć.</b> Materiały, nagrania z każdego dnia, transkrypcje i lekcje w jednym miejscu.
      Wykład, ćwiczenia i laboratorium mają osobne nagrania i lekcje.
    </td>
    <td width="50%" valign="top">
      <img src=".github/assets/screenshots/rozmowa.png" alt="Rozmowa z Claude w aplikacji, z pytaniem do ucznia"><br>
      <b>Rozmowa z Claude.</b> Claude zna transkrypcje i materiały z zajęć. Sam dopytuje (odpowiedź jednym
      kliknięciem) i zapisuje ważne fakty, np. termin kolokwium, w notatkach.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src=".github/assets/screenshots/plan.png" alt="Tygodniowy plan zajęć z kolokwiami i terminami"><br>
      <b>Plan zajęć i terminy.</b> Powtarzanie co tydzień, co 2 tygodnie, w wybrane dni. Kolokwia, egzaminy
      i terminy oddania. Polskie święta są wolne automatycznie. Semestry Z1 → L1 → Z2 z archiwum.
    </td>
    <td width="50%" valign="top">
      <img src=".github/assets/screenshots/czytaj.png" alt="Lekcja otwarta w czytniku aplikacji"><br>
      <b>Lekcje do czytania.</b> Czytelny układ, ramki z najważniejszymi rzeczami i ćwiczenia z natychmiastową
      odpowiedzią. StudyFlow liczy czas nauki (tylko wtedy, gdy naprawdę czytasz).
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src=".github/assets/screenshots/nagrania.png" alt="Lista nagrań z dopasowaniem do zajęć i stanem transkrypcji"><br>
      <b>Nagrania.</b> Przeciągnij pliki albo włącz odbieranie z telefonu. Godzinę nagrania StudyFlow bierze
      z nazwy pliku albo metadanych. Widać też, ile trwała każda transkrypcja.
    </td>
    <td width="50%" valign="top">
      <img src=".github/assets/screenshots/lekcja_quiz.png" alt="Quiz w lekcji z wyjaśnieniem poprawnej odpowiedzi"><br>
      <b>Quizy w lekcjach.</b> Pierwsza odpowiedź się liczy, a wyjaśnienie pojawia się od razu. Lekcje działają
      też bez aplikacji, jako zwykłe strony.
    </td>
  </tr>
</table>

**Poza tym:**

- 🪟 **Prawdziwa aplikacja Windows:** instalator z kreatorem, menu Start, przypinanie do paska zadań, praca w tle
  z zasobnika, powiadomienia Windows, aktualizacje jednym kliknięciem (z kontrolą SHA-256).
- 🗂️ **Wiele projektów:** każdy kierunek albo każda osoba ma osobny folder i własne okno.
- 🌍 **Języki:** zajęcia po angielsku, nauka po polsku z polskimi terminami albo wszystko wyłącznie po polsku.
- 💾 **Kopie zapasowe:** automatycznie przy nowej wersji i raz dziennie, poza folderem aplikacji.
- 📱 **Telefon:** strona nauki w domowym Wi-Fi z kodem QR, w Tailnet albo Remote Control dla rozmów z Claude.

## Instalacja

> **Wymagania:** Windows 10 lub 11 (64-bit). Do lekcji i rozmów potrzebny jest
> [Claude Code](https://claude.com/claude-code) z płatną subskrypcją Claude (Pro, Max, Team lub Enterprise).
> Karta NVIDIA z ≥ 6 GB pamięci przyspiesza transkrypcję, ale nie jest wymagana.

1. Pobierz **`StudyFlow-Setup.exe`** z [najnowszego wydania](https://github.com/stasiron/StudyFlow/releases/latest)
   i uruchom go. Albo wklej w PowerShell (pobierze ten sam instalator, sprawdzi sumę SHA-256 i go otworzy):

   ```powershell
   irm https://raw.githubusercontent.com/stasiron/StudyFlow/main/instaluj.ps1 | iex
   ```

2. Kreator przeprowadzi Cię przez licencję, folder (bez uprawnień administratora), skróty, autostart
   i rozpoznawanie mowy. Pythona i biblioteki pobiera sam, z kontrolą sum.
3. W aplikacji: **Ustawienia → Rozpoznawanie mowy** → pobierz model
   (`large-v3` z kartą NVIDIA, `medium`/`small` bez niej). Szczegóły: [docs/MODELE_WHISPER.md](docs/MODELE_WHISPER.md).
4. Zainstaluj Claude Code i zaloguj się (jednorazowo):

   ```powershell
   irm https://claude.ai/install.ps1 | iex
   ```

   Potem w nowym oknie PowerShell uruchom `claude`. Poradnik ze zrzutami ekranu jest pod przyciskiem **?**
   w *Ustawienia → Claude*.

<details>
<summary><b>Windows pokazuje „System Windows ochronił ten komputer”</b></summary>

Instalator nie jest podpisany cyfrowo (certyfikat jest płatny), więc SmartScreen go nie zna. Kliknij
*Więcej informacji → Uruchom mimo to*. Żeby sprawdzić plik, porównaj sumę z opisu wydania albo z `SHA256SUMS.txt`:

```powershell
Get-FileHash .\StudyFlow-Setup.exe
```
</details>

<details>
<summary><b>Instalacja bez instalatora (ZIP albo git clone)</b></summary>

Pobierz ZIP z GitHuba (albo `git clone`), rozpakuj i kliknij dwukrotnie **`Zainstaluj.bat`**. Aplikacja działa
wtedy z tego folderu. Aktualizacja: podmień folder (albo `git pull`) i uruchom `Zainstaluj.bat` ponownie.
</details>

## Pierwsze kroki

| Krok | Gdzie | Co zrobić |
|---|---|---|
| 1 | **Plan zajęć** | Kliknij godzinę w tygodniu (albo przeciągnij) i wybierz przedmiot, formę zajęć i powtarzanie. |
| 2 | **Nagrania** | Przeciągnij pliki albo kliknij *Odbieram nagrania* i wyślij je z telefonu (np. LocalSend). |
| 3 | **Przedmiot** | Dodaj slajdy, PDF-y i zdjęcia tablicy. Claude przeczyta je przy robieniu lekcji. |
| 4 | **Przedmiot** | Kliknij **Zrób lekcje** albo **Komplet** przy dniu zajęć. Gotowa lekcja daje znać powiadomieniem. |
| 5 | **Strona nauki** | Ucz się z lekcji i quizów; pytania zadawaj w **Rozmowie z Claude**. |

Pełny opis wszystkich funkcji (Tailnet, eksport strony, semestry, kopie zapasowe, gdzie są pliki, rozwiązywanie
problemów) jest w **[podręczniku](docs/PODRECZNIK.md)**.

## Prywatność i bezpieczeństwo

- **Wszystko lokalnie.** Panel słucha tylko na `127.0.0.1`. Nagrania i transkrypcje nie opuszczają komputera.
- **Claude na Twoim koncie.** StudyFlow uruchamia oficjalne polecenie `claude`. Do modelu trafia tylko to, co
  wysyłasz w rozmowie albo przyciskiem *Zrób lekcje*. Samo otwarcie aplikacji nie zużywa tokenów.
- **Strona na telefonie** jest tylko do odczytu, działa wyłącznie w sieci lokalnej i wymaga klucza z kodu QR.
  W sieci publicznej StudyFlow najpierw pyta, a po zmianie sieci sam ją wyłącza.
- **Aktualizacje** są pobierane z wydań na GitHubie i sprawdzane sumą SHA-256. Sprawdzanie wersji wyłączysz
  w *Ustawienia → O programie*.
- **Odinstalowanie nigdy nie usuwa projektów** (nagrań, transkrypcji, lekcji) ani kopii zapasowych bez pytania.

Znalazłeś lukę? Zobacz [SECURITY.md](SECURITY.md).

## Architektura

```mermaid
flowchart TB
    subgraph win["Okno aplikacji (pywebview)"]
        UI["Panel: panel.js · plan.js · chat.js"]
    end
    UI <-->|HTTP 127.0.0.1| API["FastAPI · studyflow/app.py"]
    API --> Store[("studyflow.json<br/>folder projektu")]
    API --> Jobs["Kolejka zadań · jobs.py"]
    Jobs --> Engine["WhisperX w osobnym środowisku<br/>engine.py · engine_worker.py"]
    Jobs --> Claude["Claude Code CLI<br/>claude_tools.py · chat.py"]
    API --> Site["Strona nauki · site.py<br/>Jinja2 → HTML"]
    Site --> LAN["Wi-Fi z QR · lan.py"]
    Site --> TS["Tailnet · tailnet.py"]
    Site --> Pub["GitHub/Vercel · publish.py"]
```

| Warstwa | Technologia |
|---|---|
| Okno i serwer | Python 3.11–3.13, [FastAPI](https://fastapi.tiangolo.com/), Uvicorn, [pywebview](https://pywebview.flowrl.com/) |
| Interfejs | Czysty JavaScript i CSS, bez frameworków i bez kroku budowania |
| Transkrypcja | [WhisperX](https://github.com/m-bain/whisperX) (faster-whisper, pyannote) w osobnym środowisku |
| Lekcje i rozmowy | [Claude Code](https://claude.com/claude-code) (`claude -p`, strumień zdarzeń, mostek MCP do pytań) |
| Strona nauki | Szablony Jinja2, KaTeX, własne komponenty quizów |
| Instalator | [Inno Setup](https://jrsoftware.org/isinfo.php) 6.7+, [uv](https://docs.astral.sh/uv/) z `uv.lock` |
| CI/CD | GitHub Actions: testy na Windows, wydanie z instalatorem i `SHA256SUMS.txt` |

## Dla programistów

```powershell
uv sync
uv run pytest
uv run python -m studyflow --browser
```

<details>
<summary><b>Mapa kodu</b></summary>

| Plik | Odpowiada za |
|---|---|
| `studyflow/__main__.py` | Start, okna projektów, wybór projektu, `--install` / `--uninstall` / `--quit` |
| `studyflow/app.py` | API panelu (FastAPI) |
| `studyflow/static/` | Panel (`panel.js`, `plan.js`, `chat.js`), poradniki „?” w `help/` |
| `studyflow/store.py` | Dane projektu (`studyflow.json`), migracje, semestry |
| `studyflow/schedule.py`, `timestamps.py` | Dopasowanie nagrania do planu, godzina nagrania |
| `studyflow/importer.py`, `jobs.py` | Import i obserwowanie folderów, kolejka zadań |
| `studyflow/engine.py`, `engine_worker.py` | WhisperX w `%LOCALAPPDATA%\StudyFlow\engine` |
| `studyflow/claude_tools.py`, `chat.py`, `chat_mcp.py` | Lekcje w tle, rozmowa w aplikacji, pytania do ucznia |
| `studyflow/automation.py` | „Komplet”: lekcja robi się sama po transkrypcji |
| `studyflow/site.py`, `templates/site/` | Strona nauki |
| `studyflow/lan.py`, `tailnet.py`, `remote_panel.py`, `publish.py` | Strona w Wi-Fi, Tailnet, panel na telefon, eksport |
| `studyflow/winapp.py`, `tray.py`, `notify.py` | Skróty, pasek zadań, zasobnik, powiadomienia |
| `studyflow/updates.py`, `backup.py` | Aktualizacje z GitHuba, kopie zapasowe |
| `installer/StudyFlow.iss` | Kreator instalacji: `ISCC installer\StudyFlow.iss` → `dist\StudyFlow-Setup.exe` |

</details>

<details>
<summary><b>Wydanie nowej wersji</b></summary>

1. Podbij wersję w `pyproject.toml` i `studyflow/__init__.py`, potem `uv lock`.
2. Dopisz sekcję `## Co nowego w X.Y.Z` na górze [CHANGELOG.md](CHANGELOG.md).
3. `git tag vX.Y.Z && git push origin vX.Y.Z`.

`.github/workflows/release.yml` uruchomi testy, zbuduje instalator, policzy `SHA256SUMS.txt` i utworzy GitHub
Release z opisem z CHANGELOG.md. Podpis cyfrowy włącza się sam po dodaniu sekretów `SIGN_PFX_BASE64`
i `SIGN_PFX_PASSWORD`. `scripts/third_party.py` odświeża tabelę bibliotek w `THIRD_PARTY_NOTICES.md`.
</details>

Chcesz pomóc? Zajrzyj do [CONTRIBUTING.md](CONTRIBUTING.md).

## Licencja

Kod StudyFlow jest na licencji **MIT** ([LICENSE](LICENSE)). Części innych autorów i ich licencje są
w [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), m.in. instrukcje lekcji oparte na skillu *teach*
Matta Pococka (MIT), biblioteki Pythona, WhisperX i modele mowy (pobierane na Twoje życzenie, na zasadach
ich autorów).

**Claude Code nie jest częścią StudyFlow.** Instalujesz go z oficjalnego źródła i korzystasz z niego na zasadach
Anthropic, własnym kontem. StudyFlow nie jest produktem Anthropic ani nie jest z nim powiązany; „Claude”
i „Claude Code” to znaki towarowe Anthropic.

---

<details>
<summary><b>🇬🇧 English summary</b></summary>

**StudyFlow** is a Windows desktop app for university students. Record a lecture, drop the file in, and
StudyFlow matches it to your timetable, transcribes it locally with WhisperX (speaker diarization, works on
NVIDIA GPUs or CPU), and uses your own Claude Code account to turn it into short lessons with quizzes,
cheat sheets and a glossary. Everything is collected on one study site you can read in the app, on your phone
(LAN with a QR code, or Tailscale), or publish to GitHub/Vercel. Built with Python, FastAPI and pywebview;
the UI is plain JavaScript. The interface is in Polish. MIT licensed.
</details>
