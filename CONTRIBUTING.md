# Jak pomóc przy StudyFlow

Dzięki, że chcesz pomóc! Zgłoszenia błędów, pomysły i poprawki są mile widziane.

## Zgłoszenie błędu albo pomysłu

- **Błąd:** [nowe zgłoszenie → Błąd](https://github.com/stasiron/StudyFlow/issues/new?template=blad.yml).
  Dołącz wersję StudyFlow (*Ustawienia → O programie*), wersję Windows i fragment logu
  `%LOCALAPPDATA%\StudyFlow\studyflow.log`. Przed wklejeniem usuń z logu nazwy plików i ścieżki, których
  nie chcesz pokazywać.
- **Pomysł:** [nowe zgłoszenie → Pomysł](https://github.com/stasiron/StudyFlow/issues/new?template=pomysl.yml).
- **Luka bezpieczeństwa:** nie zakładaj publicznego zgłoszenia, zobacz [SECURITY.md](SECURITY.md).

## Środowisko

Potrzebujesz Windows 10/11, [uv](https://docs.astral.sh/uv/) i Git. Node.js przyda się do sprawdzania składni
skryptów panelu.

```powershell
git clone https://github.com/stasiron/StudyFlow.git
cd StudyFlow
uv sync
uv run python -m studyflow --browser
```

Transkrypcja wymaga silnika mowy (*Ustawienia → Rozpoznawanie mowy*), a lekcje i rozmowy zainstalowanego
Claude Code. Większość zmian w panelu da się sprawdzić bez nich.

## Zanim wyślesz pull request

1. Utwórz gałąź od `main`, np. `fix/opis-poprawki` albo `feat/nowa-funkcja`.
2. Uruchom testy i sprawdzenie składni, tak jak robi to CI:

   ```powershell
   uv run pytest -q
   node --check studyflow/static/panel.js
   node --check studyflow/static/chat.js
   node --check studyflow/static/plan.js
   ```

3. Do zmiany w zachowaniu dopisz test w `tests/`.
4. Opisz zmianę dla użytkownika w [CHANGELOG.md](CHANGELOG.md), w sekcji najbliższej wersji.
5. Wiadomości commitów piszemy w stylu [Conventional Commits](https://www.conventionalcommits.org/):
   `feat(plan): …`, `fix(instalator): …`, `docs: …`.

## Zasady w kodzie

- **Interfejs jest po polsku.** Teksty w panelu, komunikaty błędów i dokumentacja: krótko i prostym językiem.
- **Bez frameworków w panelu.** Czysty JavaScript i CSS, bez kroku budowania.
- **Dane użytkownika są najważniejsze.** Nic nie usuwa projektów bez pytania, zmiany w `studyflow.json`
  przechodzą przez `store.py` (z migracją, gdy zmienia się format).
- **Nic nie wychodzi do internetu bez potrzeby.** Serwer słucha tylko na `127.0.0.1`; każda nowa funkcja
  sieciowa wymaga zgody użytkownika.
- **Nowe zależności** dopisuj do `pyproject.toml`, odśwież `uv.lock` i tabelę w `THIRD_PARTY_NOTICES.md`
  (`uv run python scripts/third_party.py`).

Wysyłając zmiany, zgadzasz się na ich publikację na licencji [MIT](LICENSE).
