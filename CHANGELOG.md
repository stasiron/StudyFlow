# Historia zmian

Opis wydania na GitHubie powstaje automatycznie z sekcji „Co nowego w X.Y.Z” w tym pliku (`.github/workflows/release.yml`).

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
