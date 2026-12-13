# Bezpieczeństwo

## Obsługiwane wersje

Poprawki bezpieczeństwa trafiają do najnowszego wydania. StudyFlow aktualizuje się jednym kliknięciem
(*Ustawienia → O programie*), więc zawsze używaj najnowszej wersji.

| Wersja | Wsparcie |
|---|---|
| najnowsze wydanie | ✅ |
| starsze | ❌ |

## Zgłaszanie luki

**Nie zakładaj publicznego zgłoszenia (issue).** Użyj prywatnego zgłoszenia na GitHubie:
[Security → Report a vulnerability](https://github.com/stasiron/StudyFlow/security/advisories/new).

Opisz:

- czego dotyczy luka (np. serwer panelu, strona w sieci lokalnej, Tailnet, instalator, aktualizacje),
- jak ją odtworzyć, krok po kroku,
- jaki może mieć skutek.

Odpowiedź dostaniesz zwykle w ciągu kilku dni. Po wydaniu poprawki opiszę ją w
[CHANGELOG.md](CHANGELOG.md) i, jeśli chcesz, podziękuję Ci z imienia.

## Model bezpieczeństwa w skrócie

- Panel aplikacji słucha tylko na `127.0.0.1`.
- Strony nauki są serwowane z osobnego originu niż panel; StudyFlow nie uruchamia programów z materiałów.
- Strona w sieci lokalnej jest tylko do odczytu, słucha na prywatnym adresie, wymaga klucza z kodu QR
  i sprawdza nagłówek `Host`.
- Panel w Tailnet wpuszcza tylko właściciela komputera w Tailscale.
- Instalator i aktualizacje sprawdzają sumy SHA-256 pobieranych plików (`uv`, biblioteki z `uv.lock`, instalator).
