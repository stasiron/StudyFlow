# StudyFlow

Nagrywasz zajęcia → wrzucasz nagranie → StudyFlow sam rozpoznaje, z jakich to zajęć (po planie),
robi transkrypcję WhisperX (trudna akustyka, akcenty, podział na mówców) → Claude robi z niej
krótkie lekcje z quizami, ściągi i słowniczek → wszystko na jednej stronie: **Nauka → przedmiot →
forma zajęć (np. wykład, ćwiczenia) → daty, kolokwia, lekcje**. Z Claude rozmawiasz w samej aplikacji
(albo z telefonu), a oznaczone jako „Komplet” zajęcia zamieniają się w lekcję same.

**Pomoc w aplikacji:** przy sekcjach w Ustawieniach jest przycisk **?** — otwiera poradnik krok po kroku
ze zrzutami ekranu (instalacja rozpoznawania mowy, podział na mówców, włączenie Claude).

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

## Instalacja (Windows)

1. Pobierz **`StudyFlow-Setup.exe`** z [najnowszego wydania](https://github.com/stasiron/StudyFlow/releases/latest)
   i uruchom go. Albo wklej w PowerShell (pobierze ten sam instalator, sprawdzi jego sumę SHA-256 i go otworzy):
   ```powershell
   irm https://raw.githubusercontent.com/stasiron/StudyFlow/main/instaluj.ps1 | iex
   ```
   **„System Windows ochronił ten komputer”** (SmartScreen): instalator nie jest podpisany cyfrowo (certyfikat
   kosztuje), więc Windows go nie zna. Kliknij *Więcej informacji → Uruchom mimo to*. Jeśli wolisz sprawdzić plik:
   jego suma SHA-256 jest w opisie wydania i w `SHA256SUMS.txt` (`Get-FileHash StudyFlow-Setup.exe`).
2. Kreator przeprowadzi Cię przez licencję, folder (domyślnie `%LOCALAPPDATA%\Programs\StudyFlow`, bez uprawnień
   administratora), skróty i opcje: *start z Windows*, *rozpoznawanie mowy*. Potem pobierze `uv` (oficjalne
   wydanie, sprawdzana suma), a przez nie Pythona i biblioteki (sumy z `uv.lock`) — to kilka minut. Aplikacja
   pojawi się w **menu Start**, opcjonalnie na pulpicie i w **Ustawienia → Aplikacje**.

   *Bez instalatora:* pobierz ZIP z GitHuba (albo `git clone`), rozpakuj i kliknij dwukrotnie **`Zainstaluj.bat`** —
   aplikacja działa wtedy z tego folderu.
3. Uruchom StudyFlow z menu Start albo skrótem z pulpitu — najpierw wybierasz projekt, potem otwiera się jego okno. Wszystko działa lokalnie na Twoim komputerze (nic nie jest wystawiane do internetu). Gdyby okno nie działało, `StudyFlow.bat --browser` otworzy ten sam panel w przeglądarce; log jest w `%LOCALAPPDATA%\StudyFlow\studyflow.log`.
4. **Ustawienia → Rozpoznawanie mowy**: zainstaluj silnik (karta NVIDIA = szybko, sam procesor = wolniej)
   i pobierz model. Aplikacja przychodzi bez modelu — pobierasz tylko to, czego chcesz używać:

   | model | kiedy |
   |---|---|
   | `large-v3` | najlepsza jakość, trudna akustyka i akcenty — karta NVIDIA z ≥ 6 GB |
   | `large-v3-turbo` | prawie tak dobrze, kilka razy szybciej |
   | `medium` / `small` | komputer bez karty NVIDIA |

   Bez pobranego modelu nagrania nie zamienią się w tekst — karta pokaże wtedy „Brak modelu” i przycisk **Pobierz model**.
   Krok po kroku (z podziałem na mówców i rozwiązywaniem problemów): **[docs/MODELE_WHISPER.md](docs/MODELE_WHISPER.md)**.
5. (Opcjonalnie) **Podział na mówców** — wymaga darmowego tokenu Hugging Face; poradnik: przycisk **?** przy
   *Ustawienia → Kto mówi*.
6. Do lekcji i rozmów: **[Claude Code](https://claude.com/claude-code)** zalogowany Twoim kontem Claude — potrzebna
   płatna subskrypcja (Pro, Max, Team lub Enterprise). Instalacja to jedno polecenie w PowerShell:
   ```powershell
   irm https://claude.ai/install.ps1 | iex
   ```
   potem w nowym oknie PowerShell `claude` (logowanie w przeglądarce). Poradnik ze zrzutami: przycisk **?** przy
   *Ustawienia → Claude*. StudyFlow używa tylko oficjalnego polecenia `claude` — każdy korzysta z własnego konta.

## Codzienne użycie

1. **Plan zajęć** (raz na semestr): kliknij godzinę w tygodniu (albo przeciągnij, żeby zaznaczyć dokładny czas)
   i wybierz, co to jest — zajęcia, kolokwium, egzamin, termin oddania — z jakiego przedmiotu albo pod dowolną nazwą
   (wtedy to zwykły wpis w kalendarzu). Powtarzanie: jednorazowo, co tydzień, co 2 tygodnie (parzyste/nieparzyste),
   co N tygodni, raz w miesiącu (np. 2. środa), w wybrane dni; pojedyncze zajęcia można odwołać.
   Każdy przedmiot ma formę „Ogólne” i dowolne własne formy (np. Wykład, Konwersatorium) — każda ma swoje
   nagrania i lekcje. Godziny przedmiotu ustawisz też na jego stronie, w karcie „Plan zajęć”.
   Polskie święta (1 i 11 listopada, Wigilia, Wielkanoc, Boże Ciało…) są dniami wolnymi automatycznie — można to wyłączyć.
2. **Nagrania**: przeciągnij pliki do panelu albo kliknij **„Odbieram nagrania”** i wyślij je z telefonu przez
   LocalSend — każdy nowy plik audio w folderze odbioru (domyślnie *Pobrane*) zostanie zaimportowany.
   Możesz też w LocalSend ustawić folder zapisu na `…\Nauka\_wrzuc_nagrania` — wtedy import działa zawsze.
   Godzinę nagrania StudyFlow bierze z nazwy pliku, metadanych albo daty pliku i dopasowuje do planu
   (także fragmenty i nagrania włączone trochę wcześniej). Jeśli nie pasuje — wybierasz ręcznie.
3. Transkrypcja rusza sama (kolejka, postęp na pasku bocznym).
4. **Materiały**: w zakładce przedmiotu (dla wybranej formy zajęć) dodaj slajdy, PDF-y, zdjęcia tablicy,
   notatki czy listy zadań — przyciskiem, przeciągnięciem do okna albo po prostu kopiując pliki do folderu
   `materialy` tych zajęć w Eksploratorze. PDF-y, zdjęcia i teksty otwierają się w aplikacji, reszta
   w programie systemowym. Claude czyta je przy robieniu lekcji (z .pptx/.docx/.xlsx StudyFlow sam wyciąga
   tekst do `materialy/.tekst`; starych .ppt/.doc nie przeczyta — zapisz je jako PDF). Lekcje można też
   zrobić z samych materiałów, bez nagrania.
5. **Nauka** (na stronie przedmiotu):
   - **„Zrób lekcje”** — Claude w tle robi lekcje z nowych transkrypcji i materiałów;
   - **„Rozmowa z Claude”** — rozmowa w oknie aplikacji: pytasz o trudne fragmenty, prosisz o quiz albo plan nauki.
     Claude czyta transkrypcje i materiały, czasem sam dopytuje (pytanie z przyciskami), a ważne ustalenia
     (np. termin kartkówki) zapisuje w `NOTES.md`. Poprzednie rozmowy: przycisk **Rozmowy**. Rozmowa widoczna też
     na telefonie: **Więcej → Otwórz na telefonie (Remote Control)** — otwiera okno konsoli jak dawniej;
   - **„Komplet”** przy dniu zajęć — gdy wrzuciłeś już wszystko z tych zajęć, StudyFlow sam zrobi lekcję
     (poczeka na transkrypcję) i da znać powiadomieniem. Stan widać przy dniu zajęć i na „Dziś”;
   - **Telefon** (pasek boczny) — serwer Remote Control dla całego folderu nauki: z telefonu zaczynasz
     dowolnie wiele nowych rozmów. Komputer musi być włączony, a okno konsoli otwarte.
6. **Strona nauki** (przycisk u góry) — wszystko podlinkowane: dziś, terminy, przedmioty, lekcje wg dat.
   To zwykłe pliki HTML w folderze danych — działają też po otwarciu z dysku.

## Strona w internecie (eksport i GitHub/Vercel)

Na ekranie **Dziś** są dwa przyciski:

- **Eksportuj układ stron** — jeden plik ZIP w *Pobranych* z samymi stronami: spis, przedmioty, lekcje, ściągi
  i wszystko, czego używają (style, skrypty, obrazki). Rozpakowany na dowolnym serwerze działa od razu.
- **Zaktualizuj układ stron** — to samo, a potem commit i push do repozytorium GitHub (adres podajesz raz).
  Repozytorium podłączone do Vercela (Add New → Project → Import, bez kroku budowania) publikuje każdą wersję samo.

Na stronę **nie** trafiają: nagrania, transkrypcje, materiały, `learning-records`, pliki `*.md`, `kurs.json`,
`studyflow.json` ani nic z folderów `.coś`. Eksport nie zakłada, gdzie skill zapisał lekcje: bierze każdą stronę HTML
z projektu i wszystko, do czego linkuje; strony, do których nic nie prowadzi, dopisuje do spisu („Inne strony”).
Każdy link jest sprawdzany — zła wielkość liter (na Windows działa, na serwerze nie) jest poprawiana, a link do pliku,
którego na stronie nie ma (np. PDF z materiałów), zostaje zwykłym tekstem. Pliki > 90 MB są pomijane (limit GitHuba).
Repozytorium strony leży w projekcie w `.studyflow\strona` (bez kopii zapasowych).

## Telefon i Tailnet

W **Ustawieniach → Telefon i Tailnet** wybierasz, co ma się samo włączać przy otwarciu projektu (domyślnie nic):

- **Rozmowa z Claude z Remote Control** — okno konsoli z Claude w folderze nauki, widoczne też w aplikacji
  Claude na telefonie (Code). Albo serwer Remote Control, z którego zaczynasz nowe rozmowy na telefonie.
  Jeśli taka rozmowa już działa (np. z poprzedniego otwarcia), druga się nie otworzy.
- **Panel sterowania w Tailnet** — strona na telefon z listą przedmiotów i ich form zajęć. Przycisk **„Obudź”**
  otwiera na komputerze rozmowę Claude z Remote Control dla całej nauki, całego przedmiotu albo jednej formy
  zajęć (np. Fizyka · Laby) — od razu widoczną w aplikacji Claude → Code. Przy każdej pozycji widać, czy rozmowa
  już działa (drugie okno się nie otworzy). Panel wpuszcza tylko właściciela komputera w Tailscale (Twoje konto);
  inni użytkownicy tailnetu dostają „Brak dostępu”. Samo obudzenie nie zużywa tokenów.
- **Strona nauki w Tailnet** — spis treści, przedmioty, lekcje i materiały pod adresem
  `https://<komputer>.<tailnet>.ts.net:8443/` (kolejne strony i projekty: 8444, 8445…), tylko na Twoich urządzeniach
  w sieci Tailscale, nie w internecie. Linki do konkretnego przedmiotu: przycisk **„Na telefon”** w jego zakładce.
  Pliki wewnętrzne (`studyflow.json`, `.studyflow`, `.claude`) nie są udostępniane.
- **Strona lokalnie** (tylko pasek boczny) — strona nauki w domowej sieci Wi-Fi, bez Tailscale: zeskanuj kod QR
  telefonem podłączonym do tej samej sieci. Serwer tylko do odczytu słucha wyłącznie na prywatnym adresie komputera
  (192.168.x.x / 10.x / 172.16–31.x), odpowiada tylko urządzeniom z sieci lokalnej i tylko z kluczem z kodu QR
  (zapisywanym w ciasteczku), sprawdza nagłówek Host. Nie jest dostępna z internetu i nie włącza się sama — działa do
  zamknięcia okna. **Nowy link** zmienia klucz: stare kody QR i telefony tracą dostęp. Połączenie to zwykły HTTP, więc
  w sieci, którą Windows oznaczył jako **publiczną**, strona domyślnie się nie włącza — StudyFlow pyta „czy na pewno?”,
  a po zgodzie cały czas pokazuje ostrzeżenie (lepiej użyć strony w Tailnet). Po zmianie sieci (np. z domu do
  kawiarni) strona sama się wyłącza. Przy pierwszym włączeniu Windows może zapytać o zaporę dla Pythona — zezwól
  tylko w sieciach prywatnych.
- Wszystkie trzy strony działają, dopóki okno projektu jest otwarte. Na dole paska bocznego każda ma swój wiersz ze
  stanem (działa / wyłączona / błąd), **przełącznikiem** i — gdy działa — **kodem QR** do zeskanowania telefonem oraz
  przyciskiem **przeładuj** (zdejmuje adres i stawia od nowa). Przełączniki Tailnet są zapamiętane: włączona strona
  włącza się sama przy każdym starcie StudyFlow.
- **Uruchamiaj StudyFlow po zalogowaniu do Windows** — po restarcie komputera StudyFlow sam otwiera ten projekt
  (razem z włączonymi stronami w Tailnet). To skrót w Autostarcie (`shell:startup`), bez uprawnień administratora.
  Jeśli Tailscale prosi o administratora: masz ręcznie udostępniony folder (`tailscale serve <folder>`) —
  usuń go raz poleceniem `tailscale serve reset` w PowerShell uruchomionym jako administrator.

**Tokeny Claude:** samo otwarcie aplikacji ani włączenie rozmowy/Remote Control nie wysyła niczego do modelu.
Tokeny zużywają tylko: Twoje wiadomości w rozmowie z Claude i przycisk **„Zrób lekcje”**.
Transkrypcja nagrań działa lokalnie (WhisperX) i z Claude nie korzysta.

## Projekty

Każdy projekt to niezależny folder nauki — własny plan, przedmioty, nagrania, lekcje i ustawienia języka.
Np. osobny projekt na kierunek albo dla innej osoby na tym samym komputerze. Kolejne semestry są w tym samym projekcie.

- Skrót **StudyFlow** otwiera listę projektów: *Nowy projekt*, *Otwórz istniejący folder…*.
- Każdy projekt działa we **własnym oknie** — możesz mieć otwartych kilka naraz.
- Menu ⋯ przy projekcie → **Skrót na pulpicie** — skrót, który od razu otwiera ten projekt.
- **Pasek zadań**: prawy klik na ikonie StudyFlow → *Przypnij do paska zadań*. Przypięta ikona uruchamia StudyFlow,
  a jej prawy klik pokazuje listę **Projekty** — otwiera wybrany projekt od razu. Wszystkie okna StudyFlow mają jedną
  ikonę (AppUserModelID `StudyFlow.App`, ten sam w skrócie w menu Start). Ponowne uruchomienie StudyFlow pokazuje
  już otwarte okno zamiast otwierać drugie. Brakujący skrót w menu Start i wpis w Aplikacjach StudyFlow odtwarza
  sam przy starcie (`python -m studyflow --install` robi to ręcznie, `--uninstall` usuwa).
- W oknie projektu przycisk **Zmień** (pasek boczny, u góry) otwiera listę projektów.
- Transkrypcje z kilku projektów i tak idą po kolei (jedna karta graficzna).

### Semestry

- Semestr ma kod: **Z** (zimowy) albo **L** (letni) i rok studiów — Z1 → L1 → Z2 → L2… Nowy projekt pyta,
  od którego semestru zaczynasz; w starszym projekcie wybierz go w **Plan zajęć → Semestr**.
- **Ustawienia → Semestr → Zakończ semestr…**: podajesz następny semestr (kod, nazwa i daty są podpowiedziane)
  i dla każdego przedmiotu wybierasz: *Zostaje w planie* (zajęcia przechodzą dalej), *Zostaje bez planu* albo
  *Archiwum* (domyślnie). Przed zmianą robi się kopia zapasowa.
- Stary plan zostaje w historii: poprzednie tygodnie pokazują dawne zajęcia, a spóźnione nagrania z tamtego
  semestru same trafiają do właściwego przedmiotu.
- Przedmioty w archiwum znikają z list, ale ich lekcje, materiały i nagrania zostają — **Przedmioty → Archiwum**
  (z przyciskiem *Przywróć*). Przedmiot można też odłożyć do archiwum ręcznie w jego ustawieniach.

## Kopie zapasowe i aktualizacje

StudyFlow sam robi kopię projektu (ZIP):
- przy pierwszym uruchomieniu **nowej wersji** — zanim cokolwiek zmieni w plikach,
- **raz dziennie**,
- ręcznie: Ustawienia → Kopie zapasowe → *Zrób kopię teraz*.

Kopie leżą w %APPDATA%\StudyFlow\kopie\<projekt> (można wskazać inny folder, np. OneDrive) — **poza folderem
aplikacji i poza folderem projektu**, więc aktualizacja ani reinstalacja StudyFlow ich nie usunie. Zostaje 30 najnowszych.
W kopii są plan, transkrypcje, lekcje i ustawienia; nagrania audio tylko po włączeniu tej opcji (dużo miejsca).
Przywracanie: Ustawienia → Kopie zapasowe → *Przywróć* (najpierw zawsze robi kopię obecnego stanu).

**Aktualizacja**: StudyFlow raz dziennie pyta GitHuba o najnowszą wersję (tylko numer wersji, bez żadnych danych
o Tobie; wyłączysz to w *Ustawienia → O programie*). Gdy jest nowa — plakietka przy *Ustawieniach* i powiadomienie.
*Ustawienia → O programie → Zaktualizuj* pobiera instalator z wydania, sprawdza sumę SHA-256, instaluje po cichu
i uruchamia StudyFlow ponownie. Możesz też po prostu uruchomić nowszy `StudyFlow-Setup.exe` — rozpozna istniejącą
instalację. Przy instalacji z ZIP-a/`git clone` aplikacja tylko informuje o nowej wersji: podmień folder
(albo `git pull`) i uruchom Zainstaluj.bat. Twoje dane są w folderach projektów, a ustawienia w %APPDATA%\StudyFlow —
aktualizacja ich nie dotyka.

**Odinstalowanie**: *Ustawienia → Aplikacje → StudyFlow → Odinstaluj*. Usuwa program, skróty, autostart i wpis;
zapyta, czy usunąć też **rozpoznawanie mowy** (silnik i modele, kilka GB) oraz **ustawienia, listę projektów
i kopie zapasowe**. Foldery projektów (nagrania, transkrypcje, lekcje) zostają zawsze.

## Licencje

Kod StudyFlow jest na licencji **MIT** ([LICENSE](LICENSE)). Części innych autorów i ich licencje:
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) — m.in. instrukcje lekcji oparte na skillu *teach* Matta Pococka
(MIT), biblioteki Pythona, WhisperX i modele mowy (pobierane na Twoje życzenie, na zasadach ich autorów).
**Claude Code nie jest częścią StudyFlow** — instalujesz go z oficjalnego źródła i korzystasz z niego na zasadach
Anthropic, własnym kontem. StudyFlow nie jest produktem Anthropic ani nie jest z nim powiązany; „Claude” i
„Claude Code” to znaki towarowe Anthropic.

## Język

Ustawiasz osobno: język zajęć (dla Whispera), język nauki i terminologię
(polskie terminy z angielskimi w słowniczku / **wyłącznie polskie — bez angielskich słówek** / angielskie /
polski + angielski w nawiasie). Każdy przedmiot może to nadpisać.
Przykład: studia po angielsku, nauka po polsku z polskimi terminami — albo wszystko po polsku, bez żadnych
angielskich wtrąceń (*Ustawienia → Język → Terminy w lekcjach: wyłącznie polskie*).

## Gdzie są pliki

| co | gdzie |
|---|---|
| Program (z instalatora) | `%LOCALAPPDATA%\Programs\StudyFlow` |
| Python i pamięć podręczna uv (kopia z instalatora) | `%LOCALAPPDATA%\StudyFlow\python`, `uv-cache` |
| Twoje dane (plan, nagrania, transkrypcje, lekcje) | folder projektu, domyślnie `Dokumenty\Nauka` |
| Kopie zapasowe | `%APPDATA%\StudyFlow\kopie` |
| Silnik transkrypcji i modele | `%LOCALAPPDATA%\StudyFlow` |
| Lista projektów, token HF | `%APPDATA%\StudyFlow\config.json` |
| Log aplikacji | `%LOCALAPPDATA%\StudyFlow\studyflow.log` |
| Rozmowy z Claude, czas nauki, historia zadań | `.studyflow/` w folderze projektu (`czaty/`, `czas_nauki.json`, `historia_zadan.jsonl`) |

Struktura folderu danych:
```
Nauka/
  index.html                     strona główna
  studyflow.json                 plan zajęć, przedmioty, terminy, nagrania
  _wrzuc_nagrania/               wrzuć tu plik → import
  przedmioty/fizyka/wyklad/
    nagrania/  transkrypcje/  materialy/  lessons/  reference/  learning-records/  assets/
    MISSION.md  NOTES.md  index.html
```

## Gdy aplikacja się nie uruchamia

- Komunikat **„Python Launcher is sorry to say… No Python at …”** oznacza, że zniknął Python, na którym
  stoi środowisko aplikacji (np. po czyszczeniu `uv` albo gdy instalację robił program działający
  w piaskownicy). Uruchom ponownie **`Zainstaluj.bat`** — odtworzy środowisko; Twoje dane i kopie zostają.
- Instaluj i uruchamiaj StudyFlow zwykłym dwuklikiem w Eksploratorze. Aplikacje ze Sklepu Microsoft
  (np. Claude dla Windows) zapisują AppData do swojej prywatnej piaskownicy — Python, silnik i ustawienia
  zainstalowane z ich wnętrza nie są widoczne dla skrótu na pulpicie.
- Ponowne uruchomienie StudyFlow nie otwiera drugiej kopii tego samego projektu — pokazuje już otwarte okno.
- Claude „nie znaleziony” zaraz po instalacji: kliknij *Sprawdź ponownie* na karcie Claude (StudyFlow szuka też
  w `%USERPROFILE%\.local\bin`, więc restart nie jest potrzebny).
- Szczegóły błędu są w logu: `%LOCALAPPDATA%\StudyFlow\studyflow.log`.

## Dla programistów

```powershell
uv sync
uv run pytest
uv run python -m studyflow --no-browser
```

- `studyflow/app.py` — API panelu (FastAPI), `static/panel.js` + `static/plan.js` — panel, `static/help/` — zrzuty do poradników „?”
- `store.py` — dane projektu (`studyflow.json`, migracje, semestry), `winapp.py` — skróty, pasek zadań, wpis w Aplikacjach
- `schedule.py` — dopasowanie nagrania do planu, `timestamps.py` — godzina nagrania
- `importer.py` — import i obserwowanie folderów, `jobs.py` — kolejka zadań
- `engine.py` + `engine_worker.py` — WhisperX w osobnym środowisku (`%LOCALAPPDATA%\StudyFlow\engine`)
- `claude_tools.py` — `claude -p` (lekcje w tle), `claude --remote-control`, `claude remote-control`
- `installer/StudyFlow.iss` — kreator instalacji (Inno Setup 6.7+): `ISCC installer\StudyFlow.iss` → `dist\StudyFlow-Setup.exe`;
  grafiki kreatora: `scripts/make_wizard_images.py`. Opcje z kreatora → `installer.json` → `firstrun.py`
- `updates.py` — sprawdzanie wydań i aktualizacja; `instaluj.ps1` — pobiera najnowszy `StudyFlow-Setup.exe`, sprawdza sumę i go uruchamia
- **Wydanie:** podbij wersję w `pyproject.toml` i `studyflow/__init__.py` (+ `uv lock`), dopisz „Co nowego w X.Y.Z”
  w README, potem `git tag vX.Y.Z && git push origin vX.Y.Z` — `.github/workflows/release.yml` zrobi testy,
  instalator, `SHA256SUMS.txt` i GitHub Release. Podpis cyfrowy włącza się sam po dodaniu sekretów
  `SIGN_PFX_BASE64` i `SIGN_PFX_PASSWORD`. `scripts/third_party.py` odświeża tabelę bibliotek w `THIRD_PARTY_NOTICES.md`
- `site.py` + `templates/site/` — strona nauki; `docs/MODELE_WHISPER.md` — poradnik modeli mowy; lekcje robi Twój skill Claude Code (domyślnie `/teach`, Ustawienia → Claude), a rozmowa w aplikacji to zwykły Claude — StudyFlow nie dokleja własnych promptów, chyba że wpiszesz prompt bazowy
