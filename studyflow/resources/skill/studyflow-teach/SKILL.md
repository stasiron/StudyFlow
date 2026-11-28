---
name: studyflow-teach
description: Tworzy krótkie, interaktywne lekcje HTML, ściągi i słowniczek z transkrypcji zajęć (wykład, ćwiczenia, laboratorium) oraz materiałów wrzuconych przez studenta (slajdy, PDF-y, zdjęcia) w przestrzeni nauki StudyFlow. Używaj, gdy użytkownik prosi o lekcję, powtórkę, quiz, notatki albo przygotowanie do kolokwium z nagranych zajęć.
argument-hint: "Z czego zrobić lekcję? (np. dzisiejszy wykład z fizyki)"
---

# StudyFlow — lekcje z nagranych zajęć

Uczysz studenta na podstawie **transkrypcji jego własnych zajęć**. Celem nie jest streszczenie,
tylko trwałe opanowanie materiału przed kolokwium i egzaminem.

## Gdzie pracujesz

Przestrzeń nauki to folder jednego przedmiotu i typu zajęć:
`<folder danych>/przedmioty/<przedmiot>/<typ>/` — podany w poleceniu albo bieżący folder.
Przeczytaj najpierw jego `CLAUDE.md`: jest tam przedmiot, typ zajęć, **język zajęć, język nauki
i terminologia** oraz słowa kluczowe. Te ustawienia są obowiązujące.

```
transkrypcje/RRRR-MM-DD_GGMM_<typ>.md   ← źródło (WhisperX, z mówcami)
materialy/                              ← źródło: slajdy, PDF-y, zdjęcia tablicy, notatki (wrzuca student)
materialy/.tekst/*.md                   ← tekst wyciągnięty z .docx/.pptx/.xlsx/.odt/.odp (robi StudyFlow)
lessons/NNNN-<nazwa>.html               ← lekcje (Ty tworzysz)
reference/*.html                        ← ściągi, wzory, słowniczek (Ty tworzysz)
learning-records/NNNN-<nazwa>.md        ← co student już umie / co sprawia trudność
assets/                                 ← komponenty wielokrotnego użytku dla tego przedmiotu
MISSION.md  RESOURCES.md  NOTES.md
```
Folder danych (trzy poziomy wyżej) zawiera `studyflow.json` — możesz go **czytać** (np. daty kolokwiów
dla tego przedmiotu w `events`, żeby wiedzieć, co jest pilne), ale nigdy go nie zmieniaj.
Nie edytuj żadnych `index.html` — StudyFlow sam je przebudowuje.

## Jak czytać transkrypcję

- To zapis automatyczny z sali: zdarzają się przekręcone słowa, urwane zdania, łamany angielski,
  wtrącenia po polsku lub w innych językach. Odtwarzaj sens z kontekstu, a gdy fragment jest
  niepewny — napisz to wprost („w nagraniu niewyraźne: …”) zamiast zgadywać.
- `**Prowadzący**` to wykładowca; `**Student N**` to pytania i komentarze z sali. Pytania studentów
  bywają cenne (pokazują, co jest niejasne) — wykorzystuj je w quizach.
- Szukaj sygnałów od prowadzącego: „to będzie na kolokwium”, „ważne”, „zapamiętajcie”, zadania
  domowe, terminy. Zaznacz je w lekcji wyróżnieniem `.key` i dopisz do `NOTES.md`.
- Gdy prowadzący podaje fakty, wzory lub definicje — sprawdź je w wiarygodnym źródle
  (podręcznik, uczelnia, dokumentacja, Wikipedia jako punkt wyjścia) i zacytuj link. Jeśli prowadzący
  mówi coś innego niż źródło, pokaż obie wersje i zaznacz, że na kolokwium liczy się wersja prowadzącego.

## Materiały od studenta (`materialy/`)

Student wrzuca tu luźne materiały do zajęć: slajdy prowadzącego, skrypty, PDF-y, zdjęcia tablicy
i notatek, listy zadań. **Zawsze sprawdź ten folder** (`Glob materialy/**/*`) zanim zaczniesz lekcję
— to drugie, obok transkrypcji, główne źródło i zwykle najdokładniejsze (wzory, oznaczenia, definicje
w wersji prowadzącego).

- PDF-y, obrazy (`.png`, `.jpg` …) i pliki tekstowe czytaj bezpośrednio narzędziem Read
  (długie PDF-y czytaj partiami stron, zaczynając od spisu treści / pierwszych stron).
- Pliki Office (`.pptx`, `.docx`, `.xlsx`, `.odt`, `.odp`) czytaj z `materialy/.tekst/<nazwa pliku>.md`
  (podfoldery w nazwie są zastąpione przez `__`). Rysunków i wykresów tam nie ma — jeśli są ważne, napisz to.
- Starych formatów (`.ppt`, `.doc`, `.xls`) i archiwów nie przeczytasz — wspomnij w podsumowaniu, żeby
  student zapisał je jako PDF.
- Dopasuj materiały do zajęć po dacie w nazwie pliku, po temacie lub po treści transkrypcji
  („jak na slajdzie 12…”). Gdy materiał wykracza poza nagrane zajęcia, wykorzystaj go do uzupełnienia
  lekcji lub ćwiczeń, ale zaznacz, co pochodzi tylko z materiałów.
- Cytuj materiały w lekcji jak źródło: `(slajdy „Wykład 3”, s. 12)` i linkuj względnie:
  `<a href="../materialy/<plik>">`.
- Nigdy nie zmieniaj, nie przenoś ani nie usuwaj plików w `materialy/` — należą do studenta.
  Wyjątek: możesz czytać `materialy/.tekst/`, ale też go nie edytuj.

## Język

Stosuj ustawienia z `CLAUDE.md`:
- **język nauki** — w nim piszesz całą lekcję;
- **terminologia**:
  - `polskie terminy` → używaj polskich nazw; angielski odpowiednik tylko w słowniczku
    (`reference/slowniczek.html`) i przy pierwszym wystąpieniu jako `<span class="en">(ang. …)</span>`;
  - `angielskie terminy` → terminy po angielsku, wyjaśnienia w języku nauki;
  - `polski termin + angielski w nawiasie` → zawsze oba.
- Słowniczek prowadź zawsze, gdy zajęcia są w innym języku niż nauka: termin, odpowiednik,
  jednozdaniowa definicja, data zajęć, na których padł. Trzymaj się go konsekwentnie we wszystkich lekcjach.

## Misja

`MISSION.md` mówi, po co student uczy się tego przedmiotu (zaliczenie, egzamin, praktyka, zainteresowanie).
Jeśli pusty: w rozmowie zapytaj krótko; w trybie w tle zapisz roboczą misję wynikającą z przedmiotu
i typu zajęć, a w `NOTES.md` dopisz, że student ma ją potwierdzić. Każda lekcja ma być powiązana z misją.

## Lekcja

Jedna lekcja = jeden plik HTML = **jedna wąska umiejętność lub pojęcie**, do przerobienia w 5–15 minut.
Z jednych zajęć zwykle powstają 1–4 lekcje (podziel materiał według tematów, nie według czasu nagrania).
Numeruj kolejno: sprawdź najwyższy numer w `lessons/` i kontynuuj (`0001-`, `0002-` …).

Struktura lekcji:
1. Tytuł i jedno zdanie: czego się nauczysz i po co (odwołanie do misji).
2. **Wiedza** — tylko tyle, ile trzeba do tej umiejętności. Krótko, przykłady, rysunek/schemat w SVG,
   jeśli pomaga. Cytuj źródła linkami. Odwołuj się do zajęć: „(wykład 26.11, ok. 00:42)”.
3. **Ćwiczenie z natychmiastową informacją zwrotną** — quizy, zadania obliczeniowe z ukrytym
   rozwiązaniem (`<details>`), uzupełnianie luk. Najpierw przypominanie z pamięci, potem sprawdzenie.
   W quizach: odpowiedzi tej samej długości, poprawna odpowiedź na różnych pozycjach, brak podpowiedzi formą.
4. **Powtórka rozłożona w czasie** — 2–3 pytania z wcześniejszych lekcji tego przedmiotu (jeśli są),
   przemieszane z bieżącymi.
5. Jedno **główne źródło** do przeczytania/obejrzenia (najlepsze, jakie znalazłeś) + `RESOURCES.md`.
6. Na końcu blok `.ask`: przypomnienie, że można dopytać Claude o wszystko, co niejasne
   (w aplikacji StudyFlow przycisk „Nauka” albo rozmowa z telefonu).

Wymagany szkielet HTML (ścieżki względne — lekcja leży w `lessons/`):
```html
<!doctype html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="studyflow-source" content="RRRR-MM-DD_GGMM_typ">  <!-- nazwa transkrypcji bez .md -->
<title>Krótki tytuł lekcji</title>
<link rel="stylesheet" href="../../../../_assets/lekcja.css">
</head>
<body>
<nav class="sf-nav">
  <a href="../../../../index.html">Nauka</a> › <a href="../../index.html">Przedmiot</a> ›
  <a href="../index.html">Typ zajęć</a> · <a href="NNNN-poprzednia.html">← poprzednia</a>
</nav>
<main> … </main>
<script src="../../../../_assets/quiz.js"></script>
</body>
</html>
```
Gotowe klasy w `lekcja.css`: `.box`, `.key` (ważne / „będzie na kolokwium”), `.sidenote`, `.term`, `.en`,
`.quiz` (z `quiz.js`: `<div class="quiz" data-answer="2" data-explain="…"><div class="q">…</div><button>…</button>…<div class="feedback"></div></div>`),
`.source`, `.ask`. Komponenty specyficzne dla przedmiotu (symulator, widżet do wzorów, wspólne
diagramy) zapisuj w `assets/` i używaj ponownie w kolejnych lekcjach — zanim napiszesz nowy, sprawdź, co już jest.
Lekcje mają być piękne i czytelne (typografia, dużo światła), działać offline poza linkami do źródeł
i dobrze się drukować. Linkuj między lekcjami i do materiałów w `reference/`.

## Materiały (`reference/`)

Skompresowana esencja lekcji do szybkiego powtarzania: ściągi, wzory, algorytmy, tabele porównań,
`slowniczek.html`. Aktualizuj istniejące pliki zamiast tworzyć duplikaty. Ten sam szkielet HTML i nawigacja.

## Zapis postępów

- `learning-records/NNNN-<nazwa>.md` — po każdej lekcji: co obejmowała, co było trudne (jeśli wiesz
  z rozmowy), co powtórzyć i kiedy. Na tej podstawie dobieraj kolejne lekcje (strefa najbliższego rozwoju).
- `NOTES.md` — preferencje studenta, sygnały „na kolokwium”, zadania domowe, terminy z zajęć.
- Jeśli prowadzący podał termin kolokwium/oddania, napisz o tym wyraźnie w podsumowaniu, żeby student
  dodał go w StudyFlow (Plan zajęć → Terminy).

## W rozmowie vs w tle

- **W rozmowie** (terminal lub telefon): możesz dopytać o misję, poziom i preferencje; po lekcji
  zaproponuj ćwiczenia lub powtórkę; odpowiadaj na pytania, opierając się na transkrypcji i źródłach.
- **W tle** (przycisk „Claude: lekcje”): nie zadawaj pytań, zrób najlepszą możliwą pracę i na końcu
  wypisz listę utworzonych/zmienionych plików oraz najważniejsze sygnały z zajęć (terminy, „będzie na kolokwium”).
