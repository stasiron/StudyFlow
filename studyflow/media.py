"""ffmpeg: odnajdywanie programu i odczyt metadanych nagrań (bez ffprobe)."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from .config import LOCAL_DIR

AUDIO_EXTS = {
    ".mp3", ".m4a", ".wav", ".aac", ".ogg", ".opus", ".flac", ".wma", ".amr",
    ".3gp", ".mp4", ".webm", ".mka", ".aiff", ".aif",
}

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW


def is_audio(path: Path) -> bool:
    return path.suffix.lower() in AUDIO_EXTS


@lru_cache(maxsize=1)
def ffmpeg_exe() -> str:
    """Systemowy ffmpeg albo dołączony z imageio-ffmpeg (skopiowany jako ffmpeg.exe,
    żeby WhisperX znalazł go w PATH)."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg  # noqa: PLC0415

    src = Path(imageio_ffmpeg.get_ffmpeg_exe())
    bin_dir = LOCAL_DIR / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    dst = bin_dir / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
    if not dst.exists() or dst.stat().st_size != src.stat().st_size:
        shutil.copy2(src, dst)
    return str(dst)


def ffmpeg_bin_dir() -> str:
    return str(Path(ffmpeg_exe()).parent)


_DUR = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_CT = re.compile(r"creation_time\s*:\s*(\S+)")
_DATE_TAG = re.compile(r"^\s*date\s*:\s*(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?)", re.M)


def probe(path: Path) -> dict:
    """{'duration': sekundy | None, 'created': datetime lokalny | None}"""
    try:
        proc = subprocess.run(
            [ffmpeg_exe(), "-hide_banner", "-i", str(path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60, creationflags=NO_WINDOW,
        )
        err = proc.stderr
    except (OSError, subprocess.TimeoutExpired):
        return {"duration": None, "created": None}

    duration = None
    m = _DUR.search(err)
    if m:
        h, mi, s = m.groups()
        duration = int(h) * 3600 + int(mi) * 60 + float(s)

    created = None
    m = _CT.search(err)
    if m:
        created = _parse_iso_utc(m.group(1))
    if created is None:
        m = _DATE_TAG.search(err)
        if m:
            try:
                created = datetime.fromisoformat(m.group(1).replace(" ", "T"))
            except ValueError:
                created = None
    # niektóre urządzenia wpisują 1970/2000 itp. — odrzucamy bzdury
    if created and created.year < 2015:
        created = None
    return {"duration": duration, "created": created}


def _parse_iso_utc(s: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().replace(tzinfo=None)
