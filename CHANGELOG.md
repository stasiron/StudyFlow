# Historia zmian

Wszystkie istotne zmiany w StudyFlow. Najnowsze na górze. Opis każdego wydania na GitHubie powstaje z sekcji
„Co nowego w X.Y.Z” w tym pliku (`.github/workflows/release.yml`).

## Co nowego w 0.9.0

- **Gemini 4 zamiast Claude (do wyboru na projekt):** *Ustawienia → Claude → Przełącz na Gemini…*. Lekcje i rozmowę
  robi wtedy Antigravity CLI (`agy`) zalogowany Twoim kontem Google, z wybranym modelem Gemini 4
  (*Ustawienia → AI → Model Gemini*). Przełączenie działa w obie strony i porządkuje tylko pliki zależne od AI:
  lekcje, plan kursu, notatki, postępy, materiały i nagrania zostają bez zmian.
  - **Zrób lekcję** i auto-lekcje po *Komplet* działają tak samo; w szczegółach zadania widać zużyte **tokeny**
    (zamiast kosztu w USD).
  - **Rozmowa** z Gemini to prawdziwy CMD z `agy` w oknie rozmowy (bez dymków); przycisk **Uruchom Gemini** wraca
    do tej samej rozmowy.
  - Zasady StudyFlow (gdzie zapisywać lekcje, wygląd) Gemini czyta z ukrytego pliku `.agents/rules/studyflow.md`
    w folderze zajęć — nie trafia on na stronę nauki ani do publikacji.
  - Rozmowy z telefonu (Remote Control) i panel „Obudź” działają tylko z Claude.
  - Dotychczasowe rozmowy z drugim AI zostają na liście z odznaką, tylko do odczytu.
- Skill lekcji (`/teach`) dla Gemini trzeba raz skopiować do `~/.gemini/config/skills` — instrukcja w pomocy.

## Co nowego w 0.8.1

- **Przełącznik wyglądu w nagłówku rozmowy:** *Czat* · *Czat + CMD* · *CMD*. Jednym kliknięciem, bez wchodzenia
  do ustawień; wybór zostaje zapamiętany (to samo co *Ustawienia → Claude → Wygląd rozmowy z Claude*).
- W widokach z CMD nie ma już przycisku **Przejdź do CMD** (otwierał osobne okno konsoli) — CMD jest w panelu.
- Poprawka: po powrocie do rozmowy CMD nie wpisuje już do Claude śmieciowych znaków (np. `^[[?1;2c`).

## Co nowego w 0.8.0

- **Rozmowa z Claude w prawdziwym CMD:** w *Ustawienia → Claude → Wygląd rozmowy z Claude* wybierzesz:
  - *Okno czatu (dymki)*: jak dotąd;
  - *Czat i CMD obok siebie*: po prawej czarne okno CMD w folderze zajęć, w którym od razu działa Claude Code
    z tą samą rozmową. Piszesz w nim natywnie, jak w zwykłym CMD. Dymki po lewej pokazują na bieżąco, co dzieje
    się w CMD. Wiadomość napisana w czacie trafia do tego samego Claude w CMD;
  - *Sam CMD z Claude*: samo okno konsoli.

  Po `/exit` zostaje zwykły CMD w folderze zajęć, a przycisk **Uruchom Claude** wraca do tej samej rozmowy.
  **Zatrzymaj** w czacie działa jak Esc w CMD.
- Nowe składniki: `pywinpty` (konsola Windows w aplikacji) i `xterm.js` (wyświetlanie konsoli), oba na licencji MIT.
- **Bezpieczeństwo:** strony nauki działają w osobnym obszarze przeglądarki, więc nie mają dostępu do panelu.
  „Otwórz w programie” nie uruchamia plików wykonywalnych z materiałów (.exe, .bat itp.), a nazwy przedmiotów
  z &, | czy < nie zamieniają się w polecenia w konsoli.
- To wydanie zawiera też zmiany z 0.7.1, które nie miały osobnego wydania: szybką lekcję bez pytań, notatki
  `KONTEKST.md`, **Przejdź do CMD** i usuwanie lekcji (szczegóły w sekcji 0.7.1 w `CHANGELOG.md`).

## Co nowego w 0.7.1

- **„Zrób lekcję” to szybka lekcja:** Claude nigdy nie zatrzymuje się na pytaniach i zawsze zapisuje lekcję —
  brakujące rzeczy zakłada i wypisuje w lekcji. Dostaje wybrane nagrania, materiały i Twoje notatki. Gdy mimo to
  lekcja nie powstanie, zobaczysz błąd z wiadomością Claude, a nagranie zostanie „nowe”.
- **Twój skill do lekcji:** lekcje robi Twój skill Claude Code (domyślnie `/teach`). W *Ustawienia → Claude*
  ustawisz skill, opcjonalne prompty bazowe i to, jakie dane StudyFlow dołącza.
- **Notatki dla Claude (`KONTEKST.md`):** fakty o Tobie i kursie (termin zaliczenia, zakres, kalkulator, cele).
  Gdy Claude w rozmowie zapyta o taki fakt, Twoja odpowiedź zapisuje się sama; inne rzeczy dodasz przyciskiem
  **do notatek**. Notatki dostaje każda szybka lekcja i rozmowa z zaznaczonym *Dołącz notatki*. Podgląd i edycja:
  przycisk **Notatki** w rozmowie.
- **Przejdź do CMD:** bieżąca rozmowa w oknie konsoli — ta sama sesja, Claude pamięta wszystko (przycisk do
  wyłączenia w *Ustawienia → Claude*).
- **Usuwanie lekcji** — pojedynczo albo wszystkie z planem kursu, do kosza StudyFlow (dwa pytania przed usunięciem).
- Poprawki: okno nie zawiesza się po kliknięciu w powiadomienie „Lekcja gotowa”; po usunięciu planu kursu znika też
  jego stara nawigacja.

## Co nowego w 0.7.0

- **Prawdziwy instalator Windows** — jeden plik **`StudyFlow-Setup.exe`** i kreator jak w dużych aplikacjach:
  licencja, informacja o tym, co idzie do internetu, wybór folderu i skrótów. Do wyboru: *uruchamianie razem
  z Windows* i *rozpoznawanie mowy* (kreator sam wykrywa kartę NVIDIA i proponuje wersję szybką albo na procesor).
  Kreator sprawdza też, czy masz Claude Code, a jeśli nie — prowadzi do oficjalnej instrukcji instalacji.
  Pythona i biblioteki pobiera sam, z kontrolą sum, bez uprawnień administratora.
- **Aktualizacje jednym kliknięciem:** raz dziennie StudyFlow sprawdza na GitHubie, czy jest nowa wersja. Gdy jest —
  plakietka przy *Ustawieniach* i powiadomienie; w *Ustawienia → O programie* widać listę zmian i przycisk
  **Zaktualizuj**. Instalator jest pobierany z wydania, sprawdzany sumą SHA-256 i uruchamiany po cichu; StudyFlow
  sam się potem włącza ponownie.
- **Odinstalowanie** z *Ustawienia → Aplikacje* pyta, czy usunąć też silnik mowy z modelami i ustawienia
  (z rozmiarami). Twoje projekty zostają zawsze.
- **Licencja MIT** i lista licencji użytych części (*Ustawienia → O programie*, plik `THIRD_PARTY_NOTICES.md`).
- **Nauka wyłącznie po polsku:** nowa opcja *Terminy w lekcjach → wyłącznie polskie — bez angielskich słówek*.
  Lekcje, słowniczek i rozmowa z Claude są wtedy w całości po polsku, bez „(ang. …)”.
- **Strona nauki na telefonie przez Wi-Fi — z kodem QR.** Nowy przełącznik *Strona lokalnie* na pasku bocznym:
  zeskanuj kod telefonem w tej samej sieci i gotowe, bez Tailscale. Strona jest tylko do odczytu, odpowiada tylko
  urządzeniom z Twojej sieci lokalnej i tylko z kluczem z kodu QR — nie jest dostępna z internetu. W sieci
  publicznej (kawiarnia, akademik) StudyFlow najpierw pyta, czy na pewno, a po zmianie sieci strona sama się wyłącza.
  Kody QR mają też obie strony w Tailnet.
- **Twoje dane są bezpieczniejsze przy aktualizacjach:** ustawienia zapisane przez nowszą wersję nie znikają po
  powrocie do starszej, uszkodzony plik ustawień nie kasuje listy projektów (jest kopia), a deinstalator nigdy
  nie usuwa kopii zapasowych projektów.
- **Mniej pracy w tle:** panel nie odpytuje aplikacji, gdy okno jest schowane w zasobniku; nieudany import nagrania
  nie powtarza się co kilka sekund; log nie rośnie bez końca; zamykanie StudyFlow przy aktualizacji nie dotyka
  innych programów.

## Co nowego w 0.6.0

- **Rozmowa z Claude w aplikacji** — dymki jak w komunikatorze zamiast okna terminala. Claude zna nagrania
  i materiały z zajęć, a gdy chce się czegoś dowiedzieć („Za ile dni masz kartkówkę?”, „Jak się czujesz
  z tematem?”), pokazuje pytanie z odpowiedziami do kliknięcia. Rozmowy zostają zapisane i można do nich wrócić.
  Stara rozmowa z telefonem (Remote Control) jest w menu **Więcej**.
- **„Komplet” = lekcja sama się robi.** Przy dniu zajęć kliknij *Komplet*, gdy masz już nagranie i materiały —
  StudyFlow poczeka na transkrypcję, zrobi lekcję i pokaże **powiadomienie Windows** w prawym dolnym rogu.
- **Praca w tle:** zamknięcie okna chowa StudyFlow do **zasobnika** (ikona przy zegarze) — transkrypcje i lekcje
  idą dalej. *Zakończ StudyFlow* w menu ikony zamyka aplikację całkiem. Wyłączysz to w *Ustawienia → Automatyzacja*.
- **Czas nauki:** StudyFlow liczy, ile czasu spędzasz na lekcjach (tylko gdy naprawdę czytasz) — karta na „Dziś”,
  czas przy każdej lekcji i przy formie zajęć.
- **Strona nauki w osobnym oknie** — przycisk *Osobne okno* w czytniku.
- **Ile co trwało:** przy nagraniach i zadaniach widać czas oczekiwania, transkrypcji i jej etapów;
  pełna lista w *Ustawienia → Historia zadań*.
- **Materiały wg daty i wg zajęć** — przełącznik *Foldery / Wg daty / Wg zajęć* grupuje pliki w wirtualne
  podfoldery (pliki zostają na miejscu); plik można ręcznie przypisać do innych zajęć.

## Co nowego w 0.5.0

- **Semestry** (Z1 → L1 → Z2…): *Zakończ semestr* przenosi wybrane przedmioty dalej, resztę odkłada do archiwum;
  stary plan zostaje w historii.
- StudyFlow jest **prawdziwą aplikacją Windows**: menu Start, przypinanie do paska zadań, lista projektów pod
  prawym przyciskiem, wpis w *Ustawienia → Aplikacje* z odinstalowaniem.
- **Poradniki „?”** ze zrzutami ekranu przy instalacji Whispera i Claude; wyraźna informacja, gdy brakuje modelu mowy.
- Zajęcia nachodzące na siebie stoją w planie obok siebie zamiast się zasłaniać.
