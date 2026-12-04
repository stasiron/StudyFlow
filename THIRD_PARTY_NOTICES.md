# Licencje części, których StudyFlow nie napisał

Kod StudyFlow jest na licencji MIT (plik `LICENSE`). Poniżej to, co pochodzi od innych autorów albo co
StudyFlow pobiera na Twoim komputerze — każda z tych rzeczy ma własną licencję.

## 1. Instrukcje lekcji na podstawie skilla `/teach` (Matt Pocock)

Plik `studyflow/resources/skill/studyflow-teach/SKILL.md` to przeróbka (tłumaczenie i dostosowanie do StudyFlow)
skilla **teach** z repozytorium <https://github.com/mattpocock/skills> (`skills/productivity/teach`).
Z oryginału pochodzi układ przestrzeni nauki (`MISSION.md`, `RESOURCES.md`, `NOTES.md`, `reference/`,
`learning-records/`, `lessons/`, `assets/`) i zasady uczenia (misja, strefa najbliższego rozwoju, ćwiczenia
z natychmiastową informacją zwrotną, zasady quizów, główne źródło do lekcji).

```
MIT License

Copyright (c) 2026 Matt Pocock

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 2. Claude i Claude Code (Anthropic)

StudyFlow **nie zawiera** Claude Code ani żadnej części Claude. Korzysta z programu `claude`, który instalujesz
sam z oficjalnego źródła (<https://claude.com/claude-code>) i używasz swoim kontem Claude — na warunkach
Anthropic (<https://www.anthropic.com/legal>). Gdy robisz lekcję albo rozmawiasz z Claude, transkrypcje
i materiały z danych zajęć trafiają do Anthropic tak samo, jak przy zwykłej pracy z Claude Code.
„Claude” i „Claude Code” to znaki towarowe Anthropic, PBC. StudyFlow nie jest powiązany z Anthropic ani przez
nią wspierany.

## 3. Biblioteki Pythona instalowane z aplikacją

Instalator pobiera je z PyPI (`uv sync` z pliku `uv.lock`, z kontrolą sum). Lista dla wersji z `uv.lock`
(odśwież: `.venv\Scripts\python.exe scripts\third_party.py`):

| Biblioteka | Wersja | Licencja | Źródło |
|---|---|---|---|
| annotated-doc | 0.0.7 | MIT | https://github.com/fastapi/annotated-doc |
| annotated-types | 0.8.0 | MIT | https://github.com/annotated-types/annotated-types |
| anyio | 4.16.0 | MIT | https://github.com/agronholm/anyio |
| bottle | 0.13.4 | MIT | https://github.com/bottlepy/bottle |
| cffi | 2.1.1 | MIT-0 | https://github.com/python-cffi/cffi |
| click | 8.5.1 | BSD-3-Clause | https://github.com/pallets/click/ |
| clr_loader | 0.3.1 | MIT |  |
| fastapi | 0.165.0 | MIT | https://github.com/fastapi/fastapi |
| h11 | 0.16.0 | MIT | https://github.com/python-hyper/h11 |
| idna | 3.20 | BSD-3-Clause | https://github.com/kjd/idna |
| imageio-ffmpeg | 0.8.1 | BSD | https://github.com/imageio/imageio-ffmpeg |
| Jinja2 | 3.1.6 | BSD | https://github.com/pallets/jinja/ |
| MarkupSafe | 3.0.4 | BSD-3-Clause | https://github.com/pallets/markupsafe/ |
| opentelemetry-api | 1.45.2 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-api |
| proxy_tools | 0.1.0 | MIT | http://github.com/jtushman/proxy_tools |
| pycparser | 3.12 | BSD-3-Clause | https://github.com/eliben/pycparser |
| pydantic | 2.14.4 | MIT | https://github.com/pydantic/pydantic |
| pydantic_core | 2.50.5 | MIT | https://github.com/pydantic |
| python-multipart | 0.0.34 | Apache-2.0 | https://github.com/Kludex/python-multipart |
| pythonnet | 3.2.1 | MIT | https://pythonnet.github.io/ |
| pywebview | 6.2.1 | BSD | https://pywebview.flowrl.com/ |
| segno | 1.6.6 | BSD | https://github.com/heuer/segno/ |
| starlette | 1.10.0 | BSD-3-Clause | https://github.com/Kludex/starlette |
| typing_extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions |
| typing-inspection | 0.4.5 | MIT | https://github.com/pydantic/typing-inspection |
| uv | 0.13.10 | MIT OR Apache-2.0 | https://github.com/astral-sh/uv |
| uvicorn | 0.54.0 | BSD-3-Clause | https://uvicorn.dev/ |

Dodatkowo:
- **Python** (PSF License) — pobierany przez uv z projektu python-build-standalone (Astral), <https://github.com/astral-sh/python-build-standalone>.
- **FFmpeg** — program dołączony do paczki imageio-ffmpeg (konwersja nagrań). FFmpeg jest na licencji LGPL/GPL:
  <https://ffmpeg.org/legal.html>. StudyFlow uruchamia go jako osobny program i go nie zmienia.

## 4. Rozpoznawanie mowy (pobierane tylko na Twoje życzenie)

Instalowane do osobnego folderu (`%LOCALAPPDATA%\StudyFlow\engine`), gdy włączysz rozpoznawanie mowy:
- WhisperX (BSD-2-Clause) — <https://github.com/m-bain/whisperX>
- faster-whisper (MIT) i CTranslate2 (MIT) — <https://github.com/SYSTRAN/faster-whisper>
- PyTorch (licencja w stylu BSD) — <https://pytorch.org>
- pyannote.audio (MIT) — <https://github.com/pyannote/pyannote-audio>

Modele pobierane z Hugging Face mają własne licencje: modele Whisper (OpenAI, MIT) w wersji faster-whisper
(Systran), modele wyrównania słów (wav2vec2, licencje na ich stronach) i — opcjonalnie — model podziału na mówców
pyannote, którego warunki akceptujesz sam na <https://huggingface.co/pyannote/speaker-diarization-community-1>.

## 5. Strona nauki

Wzory w lekcjach wyświetla **KaTeX** (MIT, <https://katex.org>), ładowany z CDN jsDelivr tylko przez lekcje
zawierające wzory.

## 6. Instalator

Instalator StudyFlow jest zbudowany programem **Inno Setup** (licencja Inno Setup, <https://jrsoftware.org/files/is/license.txt>).
Pobiera **uv** (MIT OR Apache-2.0, <https://github.com/astral-sh/uv>) z oficjalnych wydań Astral.
