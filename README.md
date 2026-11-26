# StudyFlow

Nagrywasz zajęcia → wrzucasz nagranie → StudyFlow sam rozpoznaje, z jakich to zajęć (po planie),
robi transkrypcję WhisperX (trudna akustyka, akcenty, podział na mówców) → Claude robi z niej
krótkie lekcje z quizami, ściągi i słowniczek → wszystko na jednej stronie: **Nauka → przedmiot →
wykład / ćwiczenia / laboratorium → daty, kolokwia, lekcje**. Rozmowy z Claude działają też z telefonu.

## Instalacja (Windows)

1. Pobierz i rozpakuj StudyFlow (albo `git clone`).
2. Kliknij dwukrotnie **`Zainstaluj.bat`**. Zainstaluje się `uv`, Python i aplikacja (bez uprawnień administratora),
   a na pulpicie pojawi się skrót **StudyFlow**.
3. Uruchom StudyFlow skrótem — panel otworzy się w przeglądarce (`http://127.0.0.1:8765`).
4. **Ustawienia → Silnik transkrypcji**: zainstaluj silnik (karta NVIDIA = szybko, sam procesor = wolniej)
   i pobierz model. Aplikacja przychodzi bez modelu — pobierasz tylko to, czego chcesz używać:

   | model | kiedy |
   |---|---|
   | `large-v3` | najlepsza jakość, trudna akustyka i akcenty — karta NVIDIA z ≥ 6 GB |
   | `large-v3-turbo` | prawie tak dobrze, kilka razy szybciej |
   | `medium` / `small` | komputer bez karty NVIDIA |

5. (Opcjonalnie) **Podział na mówców** — wymaga darmowego tokenu Hugging Face; instrukcja krok po kroku jest w Ustawieniach.
6. Do lekcji i rozmów: **[Claude Code](https://claude.com/claude-code)** zalogowany Twoim kontem Claude (subskrypcja).
   StudyFlow używa tylko oficjalnego polecenia `claude` — każdy korzysta z własnego konta.

## Codzienne użycie

1. **Plan zajęć** (raz na semestr): przedmioty, godziny, tygodnie parzyste/nieparzyste, dni wolne, kolokwia.
2. **Nagrania**: przeciągnij pliki do panelu albo kliknij **„Odbieram nagrania”** i wyślij je z telefonu przez
   LocalSend — każdy nowy plik audio w folderze odbioru (domyślnie *Pobrane*) zostanie zaimportowany.
   Możesz też w LocalSend ustawić folder zapisu na `…\Nauka\_wrzuc_nagrania` — wtedy import działa zawsze.
   Godzinę nagrania StudyFlow bierze z nazwy pliku, metadanych albo daty pliku i dopasowuje do planu
   (także fragmenty i nagrania włączone trochę wcześniej). Jeśli nie pasuje — wybierasz ręcznie.
3. Transkrypcja rusza sama (kolejka, postęp w prawym dolnym rogu).
4. **Nauka**:
   - **„Claude: lekcje”** — Claude w tle robi lekcje z nowych transkrypcji;
   - **„Nauka”** — otwiera rozmowę z Claude w folderze zajęć (z włączonym Remote Control — ta sama rozmowa
     jest w aplikacji Claude na telefonie). Kilka rozmów naraz = kilka kliknięć;
   - **„📱 Remote z telefonem”** — serwer Remote Control dla całego folderu nauki: z telefonu zaczynasz
     dowolnie wiele nowych rozmów. Komputer musi być włączony, a okno konsoli otwarte.
5. **Strona nauki** (przycisk u góry) — wszystko podlinkowane: dziś, terminy, przedmioty, lekcje wg dat.
   To zwykłe pliki HTML w folderze danych — działają też po otwarciu z dysku.

## Język

Ustawiasz osobno: język zajęć (dla Whispera), język nauki i terminologię
(polskie terminy / angielskie / polski + angielski w nawiasie). Każdy przedmiot może to nadpisać.
Przykład: studia po angielsku, nauka po polsku z polskimi terminami — albo wszystko po polsku.

## Gdzie są pliki

| co | gdzie |
|---|---|
| Twoje dane (plan, nagrania, transkrypcje, lekcje) | `Dokumenty\Nauka` (zmienisz w Ustawieniach) |
| Silnik transkrypcji i modele | `%LOCALAPPDATA%\StudyFlow` |
| Ustawienia komputera (folder danych, token HF) | `%APPDATA%\StudyFlow\config.json` |

Struktura folderu danych:
```
Nauka/
  index.html                     strona główna
  studyflow.json                 plan zajęć, przedmioty, terminy, nagrania
  _wrzuc_nagrania/               wrzuć tu plik → import
  przedmioty/fizyka/wyklad/
    nagrania/  transkrypcje/  lessons/  reference/  learning-records/  assets/
    CLAUDE.md  MISSION.md  NOTES.md  index.html
```

## Dla programistów

```powershell
uv sync
uv run pytest
uv run python -m studyflow --no-browser
```

- `studyflow/app.py` — API panelu (FastAPI), `static/panel.js` — panel
- `schedule.py` — dopasowanie nagrania do planu, `timestamps.py` — godzina nagrania
- `importer.py` — import i obserwowanie folderów, `jobs.py` — kolejka zadań
- `engine.py` + `engine_worker.py` — WhisperX w osobnym środowisku (`%LOCALAPPDATA%\StudyFlow\engine`)
- `claude_tools.py` — `claude -p` (lekcje w tle), `claude --remote-control`, `claude remote-control`
- `site.py` + `templates/site/` — strona nauki; `resources/skill/studyflow-teach/` — skill lekcji
