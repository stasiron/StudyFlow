# Modele Whisper — jak je pobrać

StudyFlow zamienia nagrania zajęć na tekst na Twoim komputerze. Robi to silnik WhisperX z **modelem mowy**,
który pobierasz raz. Nic nie jest wysyłane do internetu, poza samym pobraniem modeli.

To samo, ze zrzutami ekranu, pokazuje przycisk **?** przy *Ustawienia → Rozpoznawanie mowy* w aplikacji.

## Czy w ogóle muszę coś pobierać?

| Do czego | Co jest potrzebne | Obowiązkowe? |
|---|---|---|
| Zamiana nagrań na tekst (transkrypcja) | silnik + **jeden** model mowy (np. `large-v3`) | **tak** — bez tego nagrania czekają z błędem „Model … nie jest pobrany” |
| Dokładne znaczniki czasu w tekście | modele wyrównania (angielski i polski) | pobierają się same razem z modelem mowy |
| Podpisy „Prowadzący / Student 1” | model podziału na mówców (pyannote) | nie — bez niego transkrypcje działają, tylko bez podziału na osoby |
| Lekcje, quizy i rozmowy z Claude | Claude Code (osobny program) | nie dotyczy modeli Whisper |

**Jak sprawdzić, co już masz:** *Ustawienia → Rozpoznawanie mowy*.
- „Gotowe” — silnik i wybrany model są pobrane, nic nie musisz robić.
- „Brak modelu …” — kliknij **Pobierz model** (krok 2).
- „Nie zainstalowano” — zacznij od kroku 1.

## Krok 1. Silnik (raz na komputer)

1. Otwórz **Ustawienia → Rozpoznawanie mowy**.
2. Masz kartę NVIDIA? Kliknij **Zainstaluj (karta NVIDIA — szybko)**. W przeciwnym razie kliknij **Zainstaluj**.
   - z kartą NVIDIA pobiera się ok. 5 GB, bez niej ok. 2 GB;
   - postęp widać w lewym dolnym rogu okna, a w tym czasie możesz normalnie korzystać z aplikacji.
3. Po instalacji karta pokazuje „Brak modelu…” albo „Gotowe”.

## Krok 2. Model mowy

1. W tej samej karcie, w polu **Jakość**, wybierz model. Te, których jeszcze nie masz, mają dopisek „— do pobrania”.
2. Kliknij **Zapisz** (albo **Pobierz model**, jeśli taki przycisk się pojawi). Pobieranie idzie w tle, a postęp widać w lewym dolnym rogu.
3. Razem z modelem pobierają się modele wyrównania dla angielskiego i polskiego (ok. 2,8 GB, tylko za pierwszym razem).

Który model wybrać:

| Model | Rozmiar | Kiedy |
|---|---|---|
| `large-v3` | ok. 3 GB | najlepsza jakość, trudna akustyka sali i akcenty; karta NVIDIA z ≥ 6 GB pamięci (**zalecany**) |
| `large-v3-turbo` | ok. 1,6 GB | prawie tak dobry, kilka razy szybszy; dobry wybór na słabszą kartę |
| `medium` | ok. 1,5 GB | komputer bez karty NVIDIA, gdy liczy się jakość |
| `small` | ok. 500 MB | komputer bez karty NVIDIA, gdy liczy się czas |
| `tiny` | ok. 75 MB | tylko do testów, słaba jakość |

Na samym procesorze godzina nagrania z `large-v3` może trwać dłużej niż godzinę. Na CPU lepiej sprawdzą się `small` albo `medium`.

Model możesz zmienić w każdej chwili. Kolejny pobierze się obok, a stare nagrania zostają tak, jak były.

## Krok 3 (opcjonalny). Podział na mówców

Model pyannote jest na Hugging Face i wymaga darmowego konta oraz zgody na warunki modelu.

1. Załóż konto na <https://huggingface.co/join>.
2. Otwórz <https://huggingface.co/pyannote/speaker-diarization-community-1> i zaakceptuj warunki (formularz na górze strony).
3. Wejdź w <https://huggingface.co/settings/tokens> i utwórz token typu **Read**. Skopiuj go (zaczyna się od `hf_`).
4. W StudyFlow: **Ustawienia → Kto mówi**. Wklej token, kliknij **Zapisz token**, a potem **Pobierz**.
5. Gdy karta pokaże „Gotowe”, włącz **Rozpoznawaj, kto mówi**.

Token jest zapisany tylko w ustawieniach StudyFlow na tym komputerze (`%APPDATA%\StudyFlow\config.json`) i nie trafia do kopii zapasowych.

## Gdzie leżą modele

`%LOCALAPPDATA%\StudyFlow\models` (np. `C:\Users\<Ty>\AppData\Local\StudyFlow\models`):

- `models--Systran--faster-whisper-<model>` — modele mowy (`large-v3-turbo` ma folder `models--mobiuslabsgmbh--…`),
- `align` — modele wyrównania,
- `pyannote` — podział na mówców.

Modele są wspólne dla wszystkich projektów i nie wchodzą do kopii zapasowych. Żeby zwolnić miejsce, zamknij
StudyFlow i usuń folder niepotrzebnego modelu. W razie potrzeby aplikacja pobierze go ponownie.

## Gdy coś nie działa

- **„Model … nie jest pobrany”** przy nagraniu: zrób krok 2, potem przy nagraniu kliknij *Spróbuj ponownie*.
- **Pobieranie stoi albo kończy się błędem**:
  - sprawdź internet i wolne miejsce na dysku (`large-v3` z wyrównaniem to ok. 6 GB);
  - kliknij pobieranie jeszcze raz — pobrane części nie pobierają się od nowa;
  - szczegóły błędu są w `%LOCALAPPDATA%\StudyFlow\studyflow.log`.
- **Podział na mówców: błąd 401/403**: token jest zły albo nie zaakceptowano warunków modelu (krok 3, punkt 2).
- **Karta NVIDIA nie jest używana**:
  - w *Zaawansowane → Urządzenie* wybierz „karta graficzna”;
  - jeśli to nie pomaga, zainstaluj silnik ponownie wersją dla karty NVIDIA;
  - *Sprawdź ponownie* odświeża stan.
