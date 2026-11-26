"""Proces transkrypcji — uruchamiany Pythonem silnika (osobne środowisko z WhisperX).

Nie importuje nic ze StudyFlow: działa samodzielnie. Postęp wypisuje liniami
"@@{json}" na stdout, które czyta aplikacja.

Użycie:
  python engine_worker.py check
  python engine_worker.py download --model large-v3 --models-dir DIR [--diarize] [--align en,pl]
  python engine_worker.py transcribe --input A --outdir D --name N --model M --models-dir DIR ...
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
except AttributeError:
    pass


def no_symlinks():
    """Windows bez trybu dewelopera nie pozwala na dowiązania — cache HF ma kopiować pliki."""
    try:
        import huggingface_hub.file_download as fd

        fd.are_symlinks_supported = lambda *a, **k: False
    except Exception:  # noqa: BLE001
        pass


os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
no_symlinks()


def emit(**kw):
    print("@@" + json.dumps(kw, ensure_ascii=False), flush=True)


def ensure_ffmpeg() -> str:
    """WhisperX woła `ffmpeg` z PATH — podstawiamy binarkę z imageio-ffmpeg, jeśli trzeba."""
    import shutil

    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg

    src = Path(imageio_ffmpeg.get_ffmpeg_exe())
    bin_dir = Path(tempfile.gettempdir()) / "studyflow-ffmpeg"
    bin_dir.mkdir(exist_ok=True)
    dst = bin_dir / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not dst.exists():
        shutil.copy2(src, dst)
    os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
    return str(dst)


def pick_device(pref: str) -> tuple[str, str]:
    import torch

    if pref in ("auto", "cuda") and torch.cuda.is_available():
        return "cuda", "float16"
    return "cpu", "int8"


def cmd_check(_args):
    info = {"ok": True}
    try:
        import torch
        import whisperx  # noqa: F401
        from importlib.metadata import version

        info["whisperx"] = version("whisperx")
        info["torch"] = torch.__version__
        info["cuda"] = torch.cuda.is_available()
        if info["cuda"]:
            p = torch.cuda.get_device_properties(0)
            info["gpu"] = p.name
            info["vram_gb"] = round(p.total_memory / 1024**3, 1)
    except Exception as e:  # noqa: BLE001
        info = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    emit(type="check", **info)


def models_present(models_dir: Path) -> list[str]:
    out = []
    for p in models_dir.glob("models--Systran--faster-whisper-*"):
        if any(p.glob("snapshots/*/model.bin")):
            out.append(p.name.replace("models--Systran--faster-whisper-", ""))
    for p in models_dir.glob("models--mobiuslabsgmbh--faster-whisper-large-v3-turbo"):
        if any(p.glob("snapshots/*/model.bin")):
            out.append("large-v3-turbo")
    return sorted(set(out))


def cmd_download(args):
    models_dir = Path(args.models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    import whisperx

    device, compute = pick_device(args.device)
    emit(type="progress", stage="Pobieranie modelu Whisper " + args.model, progress=0.05)
    m = whisperx.load_model(args.model, device, compute_type=compute, download_root=str(models_dir))
    del m
    gc.collect()
    langs = [x for x in (args.align or "").split(",") if x]
    for i, lang in enumerate(langs):
        emit(type="progress", stage=f"Model wyrównania ({lang})", progress=0.5 + 0.3 * i / max(1, len(langs)))
        try:
            a, _meta = whisperx.load_align_model(language_code=lang, device=device, model_dir=str(models_dir / "align"))
            del a
        except Exception as e:  # noqa: BLE001
            emit(type="warning", message=f"Brak modelu wyrównania dla {lang}: {e}")
    if args.diarize:
        token = os.environ.get("HF_TOKEN") or None
        emit(type="progress", stage="Model podziału na mówców (pyannote)", progress=0.85)
        from whisperx.diarize import DiarizationPipeline

        d = DiarizationPipeline(token=token, device=device, cache_dir=str(models_dir / "pyannote"))
        del d
    emit(type="done", models=models_present(models_dir))


def preprocess(src: Path, denoise: bool, workdir: Path) -> Path:
    """Mono 16 kHz + filtr na kiepską akustykę sal: odcięcie buczenia, odszumianie, wyrównanie głośności."""
    ff = ensure_ffmpeg()
    out = workdir / "audio16k.wav"
    filters = ["highpass=f=80", "lowpass=f=8000"]
    if denoise:
        filters += ["afftdn=nr=12:nf=-30", "dynaudnorm=f=250:g=15"]
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
           "-ac", "1", "-ar", "16000", "-af", ",".join(filters), str(out)]
    subprocess.run(cmd, check=True)
    return out


def label_speakers(segments: list[dict]) -> dict[str, str]:
    """Najdłużej mówiący = Prowadzący, reszta = Student 1, 2…"""
    talk: dict[str, float] = {}
    for s in segments:
        sp = s.get("speaker")
        if sp:
            talk[sp] = talk.get(sp, 0.0) + float(s["end"]) - float(s["start"])
    order = sorted(talk, key=talk.get, reverse=True)
    names = {}
    for i, sp in enumerate(order):
        names[sp] = "Prowadzący" if i == 0 else f"Student {i}"
    return names


def fmt_ts(sec: float, srt: bool = False) -> str:
    sec = max(0.0, float(sec))
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    if srt:
        ms = int(round((sec - int(sec)) * 1000))
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def write_outputs(result: dict, outdir: Path, name: str, title: str, lang: str, names: dict[str, str]):
    outdir.mkdir(parents=True, exist_ok=True)
    segs = result["segments"]
    for s in segs:
        if s.get("speaker"):
            s["speaker_name"] = names.get(s["speaker"], s["speaker"])

    # JSON (pełny wynik, bez słów — te są duże)
    slim = [{k: v for k, v in s.items() if k not in ("words", "chars")} for s in segs]
    (outdir / f"{name}.json").write_text(
        json.dumps({"language": lang, "segments": slim}, ensure_ascii=False, indent=1), encoding="utf-8")

    # SRT
    lines = []
    for i, s in enumerate(segs, 1):
        who = f"[{s['speaker_name']}] " if s.get("speaker_name") else ""
        lines += [str(i), f"{fmt_ts(s['start'], True)} --> {fmt_ts(s['end'], True)}", who + s["text"].strip(), ""]
    (outdir / f"{name}.srt").write_text("\n".join(lines), encoding="utf-8")

    # Markdown — czytelny, sklejony w akapity per mówca
    md = [f"# {title}", "", f"_Język: {lang} · segmentów: {len(segs)}_", ""]
    cur_sp, buf, buf_start = None, [], 0.0
    def flush():
        if buf:
            who = f" **{cur_sp}**:" if cur_sp else ""
            md.append(f"[{fmt_ts(buf_start)}]{who} " + " ".join(buf))
            md.append("")
    for s in segs:
        sp = s.get("speaker_name")
        text = s["text"].strip()
        if not text:
            continue
        if sp != cur_sp or len(buf) >= 8:
            flush()
            cur_sp, buf, buf_start = sp, [], float(s["start"])
        buf.append(text)
    flush()
    (outdir / f"{name}.md").write_text("\n".join(md), encoding="utf-8")


def cmd_transcribe(args):
    import torch
    import whisperx

    models_dir = Path(args.models_dir)
    device, compute = pick_device(args.device)
    lang = None if args.language in ("", "auto") else args.language
    t0 = time.time()

    with tempfile.TemporaryDirectory(prefix="studyflow-") as tmp:
        emit(type="progress", stage="Przygotowanie dźwięku (odszumianie)", progress=0.02)
        wav = preprocess(Path(args.input), args.denoise, Path(tmp))
        audio = whisperx.load_audio(str(wav))
        dur = len(audio) / 16000.0

        emit(type="progress", stage=f"Wczytywanie modelu {args.model} ({device})", progress=0.05)
        asr_options = {"initial_prompt": args.prompt or None, "hotwords": args.hotwords or None}
        try:
            model = whisperx.load_model(args.model, device, compute_type=compute, language=lang,
                                        download_root=str(models_dir), asr_options=asr_options)
        except (RuntimeError, ValueError) as e:
            if device == "cuda":
                emit(type="warning", message=f"float16 nie zadziałało ({e}); próbuję int8_float16")
                compute = "int8_float16"
                model = whisperx.load_model(args.model, device, compute_type=compute, language=lang,
                                            download_root=str(models_dir), asr_options=asr_options)
            else:
                raise

        def asr_cb(p):
            emit(type="progress", stage="Transkrypcja", progress=0.08 + 0.6 * p / 100.0)

        batch = args.batch_size
        while True:
            try:
                result = model.transcribe(audio, batch_size=batch, language=lang, progress_callback=asr_cb)
                break
            except torch.OutOfMemoryError:
                if batch <= 1:
                    raise
                batch = max(1, batch // 2)
                torch.cuda.empty_cache()
                emit(type="warning", message=f"Za mało pamięci GPU — zmniejszam batch do {batch}")
        detected = result.get("language") or lang or "en"
        del model
        gc.collect()
        if device == "cuda":
            torch.cuda.empty_cache()

        emit(type="progress", stage="Wyrównanie słów", progress=0.70)
        try:
            model_a, meta = whisperx.load_align_model(language_code=detected, device=device,
                                                      model_dir=str(models_dir / "align"))
            result = whisperx.align(result["segments"], model_a, meta, audio, device,
                                    return_char_alignments=False,
                                    progress_callback=lambda p: emit(type="progress", stage="Wyrównanie słów",
                                                                     progress=0.70 + 0.1 * p / 100.0))
            del model_a
            gc.collect()
            if device == "cuda":
                torch.cuda.empty_cache()
        except Exception as e:  # noqa: BLE001
            emit(type="warning", message=f"Pominięto wyrównanie: {e}")

        names: dict[str, str] = {}
        if args.diarize:
            token = os.environ.get("HF_TOKEN") or None
            if not token:
                emit(type="warning", message="Brak tokenu Hugging Face — pomijam podział na mówców")
            else:
                emit(type="progress", stage="Podział na mówców", progress=0.82)
                try:
                    from whisperx.diarize import DiarizationPipeline

                    dp = DiarizationPipeline(token=token, device=device, cache_dir=str(models_dir / "pyannote"))
                    diar = dp(audio, min_speakers=args.min_speakers or None, max_speakers=args.max_speakers or None,
                              progress_callback=lambda p: emit(type="progress", stage="Podział na mówców",
                                                               progress=0.82 + 0.13 * p / 100.0))
                    result = whisperx.assign_word_speakers(diar, result)
                    names = label_speakers(result["segments"])
                except Exception as e:  # noqa: BLE001
                    emit(type="warning", message=f"Podział na mówców nie zadziałał: {type(e).__name__}: {e}")

        emit(type="progress", stage="Zapisywanie", progress=0.97)
        write_outputs(result, Path(args.outdir), args.name, args.title or args.name, detected, names)
        emit(type="done", language=detected, duration=dur, seconds=round(time.time() - t0, 1),
             speakers=len(names), device=device, compute=compute,
             md=str(Path(args.outdir) / f"{args.name}.md"))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")

    d = sub.add_parser("download")
    d.add_argument("--model", default="large-v3")
    d.add_argument("--models-dir", required=True)
    d.add_argument("--device", default="auto")
    d.add_argument("--align", default="en,pl")
    d.add_argument("--diarize", action="store_true")

    t = sub.add_parser("transcribe")
    t.add_argument("--input", required=True)
    t.add_argument("--outdir", required=True)
    t.add_argument("--name", required=True)
    t.add_argument("--title", default="")
    t.add_argument("--model", default="large-v3")
    t.add_argument("--models-dir", required=True)
    t.add_argument("--language", default="en")
    t.add_argument("--device", default="auto")
    t.add_argument("--batch-size", type=int, default=8)
    t.add_argument("--prompt", default="")
    t.add_argument("--hotwords", default="")
    t.add_argument("--diarize", action="store_true")
    t.add_argument("--denoise", action="store_true")
    t.add_argument("--min-speakers", type=int, default=0)
    t.add_argument("--max-speakers", type=int, default=0)

    args = ap.parse_args()
    try:
        {"check": cmd_check, "download": cmd_download, "transcribe": cmd_transcribe}[args.cmd](args)
    except Exception as e:  # noqa: BLE001
        emit(type="error", message=f"{type(e).__name__}: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
