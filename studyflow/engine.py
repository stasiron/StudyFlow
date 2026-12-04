"""Silnik transkrypcji (WhisperX) — osobne środowisko Pythona, instalowane na żądanie."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .config import ENGINE_DIR, MODELS_DIR, PACKAGE_DIR, load_config
from .media import NO_WINDOW, ffmpeg_bin_dir

WORKER = PACKAGE_DIR / "engine_worker.py"
STATUS_FILE = ENGINE_DIR / "status.json"

TORCH_PINS = ["torch==2.8.0", "torchaudio==2.8.0", "torchvision==0.23.0"]
WHISPERX_PIN = "whisperx==3.8.6"
CUDA_INDEX = "https://download.pytorch.org/whl/cu128"
CPU_INDEX = "https://download.pytorch.org/whl/cpu"

MODELS = {
    "tiny": "najmniejszy, bardzo szybki, słaba jakość (~75 MB)",
    "small": "szybki, przyzwoity na CPU (~500 MB)",
    "medium": "dobry kompromis (~1,5 GB)",
    "large-v3-turbo": "prawie jak large-v3, kilka razy szybszy (~1,6 GB)",
    "large-v3": "najlepsza jakość, trudna akustyka i akcenty (~3 GB, GPU zalecane)",
}


def engine_python() -> Path:
    if sys.platform == "win32":
        return ENGINE_DIR / ".venv" / "Scripts" / "python.exe"
    return ENGINE_DIR / ".venv" / "bin" / "python"


def uv_bin() -> str:
    try:
        from uv import find_uv_bin  # noqa: PLC0415

        return find_uv_bin()
    except Exception:  # noqa: BLE001
        found = shutil.which("uv")
        if not found:
            raise RuntimeError("Nie znaleziono programu uv") from None
        return found


def has_nvidia() -> bool:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return False
    try:
        r = subprocess.run([exe, "-L"], capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW)
        return r.returncode == 0 and "GPU" in r.stdout
    except (OSError, subprocess.TimeoutExpired):
        return False


def worker_env() -> dict:
    env = os.environ.copy()
    env["PATH"] = ffmpeg_bin_dir() + os.pathsep + env.get("PATH", "")
    env["HF_HOME"] = str(MODELS_DIR / "hf")
    env["TORCH_HOME"] = str(MODELS_DIR / "torch")
    env["NLTK_DATA"] = str(MODELS_DIR / "nltk")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    tok = load_config().hf_token
    if tok:
        env["HF_TOKEN"] = tok
    else:
        env.pop("HF_TOKEN", None)
    return env


def worker_cmd(*args: str) -> list[str]:
    return [str(engine_python()), "-u", str(WORKER), *args]


def read_status() -> dict:
    if STATUS_FILE.exists():
        try:
            return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def refresh_status() -> dict:
    """Uruchamia `check` w środowisku silnika i zapisuje wynik."""
    st: dict = {"installed": False}
    if engine_python().exists():
        try:
            r = subprocess.run(worker_cmd("check"), capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=180, env=worker_env(), creationflags=NO_WINDOW)
            for line in r.stdout.splitlines():
                if line.startswith("@@"):
                    info = json.loads(line[2:])
                    st = {"installed": bool(info.get("ok")), **info}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as e:
            st = {"installed": False, "error": str(e)}
    ENGINE_DIR.mkdir(parents=True, exist_ok=True)
    STATUS_FILE.write_text(json.dumps(st, indent=2), encoding="utf-8")
    return st


def downloaded_models() -> list[str]:
    out = set()
    for p in MODELS_DIR.glob("models--*faster-whisper-*"):
        if any(p.glob("snapshots/*/model.bin")):
            out.add(p.name.split("faster-whisper-", 1)[1])
    return sorted(out)


def diarization_ready() -> bool:
    return any((MODELS_DIR / "pyannote").glob("models--pyannote--speaker-diarization*/snapshots/*"))


def status() -> dict:
    st = read_status()
    return {
        **st,
        "python": str(engine_python()),
        "engine_dir": str(ENGINE_DIR),
        "models_dir": str(MODELS_DIR),
        "models": downloaded_models(),
        "available_models": MODELS,
        "diarization_ready": diarization_ready(),
        "nvidia": has_nvidia(),
        "hf_token_set": bool(load_config().hf_token),
    }


def install_steps(variant: str) -> list[tuple[str, list[str]]]:
    """Kroki instalacji jako (opis, komenda). variant: cuda | cpu."""
    uv = uv_bin()
    py = str(engine_python())
    venv = str(ENGINE_DIR / ".venv")
    index = CUDA_INDEX if variant == "cuda" else CPU_INDEX
    return [
        ("Pobieranie Pythona 3.12 (jeśli brak)", [uv, "python", "install", "3.12"]),
        ("Tworzenie środowiska silnika", ["@venv", uv, venv]),
        (f"Instalacja PyTorch ({'CUDA' if variant == 'cuda' else 'CPU'}) — to może potrwać",
         [uv, "pip", "install", "--python", py, *TORCH_PINS, "--index-url", index]),
        ("Instalacja WhisperX", [uv, "pip", "install", "--python", py, WHISPERX_PIN, "imageio-ffmpeg", "hf_xet"]),
    ]


def find_python312(uv: str) -> str:
    """`uv python find` — omija problem z dowiązaniami wersji w niektórych instalacjach Windows."""
    r = subprocess.run([uv, "python", "find", "3.12"], capture_output=True, text=True, creationflags=NO_WINDOW)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip()
    base = Path(os.environ.get("UV_PYTHON_INSTALL_DIR") or Path(os.environ.get("APPDATA", "")) / "uv" / "python")
    for p in sorted(base.glob("cpython-3.12*"), reverse=True):
        exe = p / ("python.exe" if sys.platform == "win32" else "bin/python3")
        if exe.exists():
            return str(exe)
    return "3.12"
