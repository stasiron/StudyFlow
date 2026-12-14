# StudyFlow

*[Polska wersja README](README.pl.md) (full user guide)*

StudyFlow is a Windows desktop app for university students. You record a class, drop in the recording, and StudyFlow does the rest:

1. It works out which class the recording belongs to by matching its time against your timetable.
2. It transcribes the audio locally with WhisperX, which handles difficult acoustics, accents and speaker separation.
3. Claude turns the transcript and your class materials into short lessons with quizzes, cheat sheets and a glossary.
4. Everything ends up on one study site: **subject → class type (lecture, seminar…) → dates, tests, lessons**.

You can also talk to Claude about your classes inside the app or from your phone. When you mark a class as **"Complete"**, its lesson is generated automatically.

> The app interface and the generated lessons are in Polish. You can choose English or mixed terminology for lessons in the language settings.

Release history: [CHANGELOG.md](CHANGELOG.md) (in Polish).

## Features

- **Timetable and semesters.** Recurring classes (weekly, every 2 weeks, every N weeks, monthly), tests, exams and deadlines. Polish public holidays are skipped automatically. *End semester* carries chosen subjects forward and archives the rest.
- **Automatic import.** Drag recordings into the app or send them from a phone with LocalSend. The recording time is read from the file name, metadata or file date and matched to the timetable.
- **Local transcription.** WhisperX runs on your computer: fast on an NVIDIA GPU, slower on the CPU. Nothing is sent to the internet for transcription.
- **Lessons from Claude.** Lessons use the transcripts and materials you add (PDF, slides, photos of the board, notes). Text is extracted from .pptx, .docx and .xlsx automatically.
- **Chat with Claude in the app.** Claude knows your recordings and materials. It can ask follow-up questions with clickable answers and saves important facts, such as a test date, to `KONTEKST.md`.
- **Claude Code in a real console.** Optionally, the chat can sit next to an embedded Windows console (or be replaced by it) running Claude Code with the same conversation. You type in it natively, and the chat bubbles follow along.
- **Study site.** Plain HTML files that also work when opened from disk. You can export them as a ZIP or push them to a GitHub repository connected to Vercel.
- **Phone access.** A read-only study site over home Wi-Fi with a QR code key, or over Tailscale on your own devices only. Neither is exposed to the internet.
- **Background work.** Closing the window keeps StudyFlow in the system tray, so transcriptions and lessons continue.
- **Backups and updates.** Daily ZIP backups of each project, kept outside the app folder. Updates are downloaded from GitHub Releases and checked against a SHA-256 checksum.

## Installation (Windows)

1. Download **`StudyFlow-Setup.exe`** from the [latest release](https://github.com/stasiron/StudyFlow/releases/latest) and run it. The installer is not code-signed, so Windows SmartScreen may warn you. The SHA-256 checksum is in the release notes and in `SHA256SUMS.txt`.
2. The wizard installs per user, without administrator rights. It downloads `uv`, then Python and the libraries pinned in `uv.lock`, verifying checksums.
3. In **Settings → Speech recognition**, install the speech engine and download a model (`large-v3`, `large-v3-turbo`, `medium` or `small`). See [docs/MODELE_WHISPER.md](docs/MODELE_WHISPER.md) (in Polish).
4. For lessons and chat, install **[Claude Code](https://claude.com/claude-code)** and sign in with your own Claude account. A paid plan (Pro, Max, Team or Enterprise) is required. StudyFlow only calls the official `claude` command. Since 0.9.0 a project can use Gemini 4 instead, through the official Antigravity CLI (`agy`) signed in with your Google account (*Settings → Claude → Switch to Gemini…*); remote access from a phone stays Claude-only.

## Privacy and token use

- Transcription runs locally and does not use Claude.
- Opening the app or starting a chat session sends nothing to the model. Tokens are used only by your chat messages and by **"Make lessons"**.
- The update check sends only a request for the latest version number to GitHub. It can be turned off.
- The phone study sites are read-only and reachable only from your local network (with a QR key) or your own Tailscale devices.

## For developers

```powershell
uv sync
uv run pytest
uv run python -m studyflow --no-browser
```

| Area | Files |
| --- | --- |
| Panel API (FastAPI) and UI | `studyflow/app.py`, `static/panel.js`, `static/plan.js` |
| Project data, migrations, semesters | `store.py` |
| Matching recordings to the timetable | `schedule.py`, `timestamps.py` |
| Import and job queue | `importer.py`, `jobs.py` |
| WhisperX in a separate environment | `engine.py`, `engine_worker.py` |
| Claude Code integration | `claude_tools.py`, `chat.py` (`claude -p`, Remote Control), `terminal.py` (console in the panel) |
| Windows integration (shortcuts, taskbar, Apps entry) | `winapp.py` |
| Installer (Inno Setup 6.7+) | `installer/StudyFlow.iss`, `firstrun.py` |
| Updates | `updates.py`, `instaluj.ps1` |
| Study site | `site.py`, `templates/site/` |

**Releasing:** bump the version in `pyproject.toml` and `studyflow/__init__.py` (then `uv lock`), add a "Co nowego w X.Y.Z" section to `CHANGELOG.md`, and push a `vX.Y.Z` tag. `.github/workflows/release.yml` runs the tests, builds the installer and `SHA256SUMS.txt`, and creates the GitHub Release with notes taken from `CHANGELOG.md`.

## License

StudyFlow's own code is licensed under the [MIT License](LICENSE). Third-party parts keep their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). This includes the lesson instructions adapted from Matt Pocock's *teach* skill (MIT), the Python libraries, WhisperX and the speech models.

**Claude Code is not part of StudyFlow.** You install it from the official source and use it under Anthropic's terms with your own account. StudyFlow is not an Anthropic product and is not affiliated with Anthropic. "Claude" and "Claude Code" are trademarks of Anthropic.
