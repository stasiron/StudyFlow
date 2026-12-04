"""Strona nauki do hostowania: same strony (spis, przedmioty, lekcje, ściągi) bez źródeł i kontekstu.

- export_zip: jeden plik ZIP w Pobranych — rozpakowany na dowolnym serwerze działa od razu (linki względne);
- update_repo: to samo do folderu repozytorium Git, potem commit i push (np. GitHub → Vercel).

Eksport nie zakłada, gdzie skill (np. teach) zapisał lekcje — zbiera strony z całego projektu:
1. każda strona HTML spoza folderów prywatnych (nagrania, transkrypcje, materiały, learning-records,
   .studyflow, .claude…) i plików kontekstu (*.md, kurs.json, studyflow.json);
2. wszystko, czego te strony używają (CSS, JS, obrazki, czcionki, dane wczytywane ze skryptów) — z dowolnego
   miejsca projektu poza folderami prywatnymi;
3. strony, do których nic nie linkuje, dopisuje do spisu (zajęć albo strony głównej);
4. sprawdza każdy link: zła wielkość liter (na Windows działa, na serwerze daje 404) jest poprawiana,
   a link do pliku, którego na stronie nie ma, zostaje zwykłym tekstem (obrazek/skrypt — usunięty).
"""
from __future__ import annotations

import logging
import os
import posixpath
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote

from . import site
from .config import default_downloads_dir
from .media import NO_WINDOW
from .store import INBOX_DIR, SUBJECTS_DIR, Store

log = logging.getLogger("studyflow.publish")

REPO_DIR = Path(".studyflow") / "strona"   # repozytorium strony w projekcie (poza kopiami zapasowymi)
PRIVATE_DIRS = ("materialy", "transkrypcje", "nagrania", "learning-records")
SKIP_DIRS = {*PRIVATE_DIRS, INBOX_DIR, "_wrzuc_nagrania", "node_modules", "__pycache__"}  # + każdy folder „.coś”
CONTEXT_FILES = {"studyflow.json", site.COURSE_FILE}  # + każdy *.md
HTML_EXT = {".html", ".htm"}
JS_EXT = {".js", ".mjs"}
TEXT_EXT = HTML_EXT | JS_EXT | {".css", ".svg"}  # w nich szukamy odwołań do innych plików
WEB_EXT = TEXT_EXT | {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico", ".woff", ".woff2", ".ttf", ".otf"}
_REF_EXT = "|".join(sorted(e[1:] for e in WEB_EXT | {".json", ".pdf", ".txt", ".csv", ".mp3", ".mp4", ".webm"}))

_SOURCE_META = re.compile(r'[ \t]*<meta\s+name=["\']studyflow-source["\'][^>]*>\n?', re.I)
_ATTR = re.compile(r'''\b(href|src|poster|data-src)\s*=\s*(["'])(.*?)\2''', re.I | re.S)
_CSS_URL = re.compile(r'''url\(\s*(["']?)([^"')]+?)\1\s*\)''', re.I)
_JS_PATH = re.compile(r'''(["'`])((?:\.{1,2}/|/)?[^"'`\s<>:]+?\.(?:%s))(?:[?#][^"'`]*)?\1''' % _REF_EXT, re.I)
_A = re.compile(r'<a\b([^>]*)>(.*?)</a\s*>', re.I | re.S)
_SCRIPT = re.compile(r'<script\b([^>]*\bsrc\s*=[^>]*)>\s*</script\s*>', re.I)
_INLINE = re.compile(r'(<(script|style)\b[^>]*>)(.*?)(</\2\s*>)', re.I | re.S)  # kod w stronie — nie ruszamy
_EMBED = re.compile(r'<(?:img|iframe|embed|source|link|video|audio|track)\b([^>]*)>', re.I)


def clean_html(text: str) -> str:
    """Usuwa ślad źródła lekcji (meta studyflow-source z nazwą transkrypcji/materiału)."""
    return _SOURCE_META.sub("", text)


def _allowed(rel: Path) -> bool:
    """Czy plik projektu (ścieżka względna) może trafić na stronę."""
    if any(p.startswith(".") or p.lower() in SKIP_DIRS for p in rel.parts[:-1]):
        return False
    name = rel.name.lower()
    return not name.startswith(".") and not name.endswith(".md") and name not in CONTEXT_FILES


GENERATED_MARK = "Strona wygenerowana przez StudyFlow."  # stopka spisów (templates/site/base.html)
MAX_FILE = 90 * 1024 * 1024  # GitHub odrzuca pliki > 100 MB — większe pomijamy, żeby push się udał


def _generated(src: Path, rel: Path) -> bool:
    """Spisy, które StudyFlow pisze w projekcie (pełna wersja, np. dla usuniętej formy zajęć) — na stronę idą
    tylko ich wersje publiczne z rebuild. Własny index.html skilla (bez naszej stopki) zostaje."""
    if rel.name != "index.html" or not (len(rel.parts) == 1 or rel.parts[0] == SUBJECTS_DIR):
        return False
    try:
        return GENERATED_MARK in src.read_text(encoding="utf-8", errors="replace")[-2000:]
    except OSError:
        return False


def _local(ref: str) -> tuple[str, str] | None:
    """Adres względny → (ścieżka, reszta „?…#…”); None dla adresów zewnętrznych, kotwic i data:."""
    ref = ref.strip()
    if not ref or ref.startswith(("#", "//")) or re.match(r"[a-z][\w+.-]*:", ref, re.I):
        return None
    m = re.match(r"([^?#]*)(.*)", ref, re.S)
    path = unquote(m.group(1))
    return (path, m.group(2)) if path else None


def _find(root: Path, target: Path) -> Path | None:
    """Plik target w root z prawdziwą wielkością liter (na Windows „Lekcja.HTML” też pasuje); folder → jego index.html."""
    try:
        parts = target.relative_to(root).parts
    except ValueError:
        return None
    cur = root
    for part in parts:
        try:
            names = os.listdir(cur)
        except OSError:
            return None
        if part not in names:
            match = [n for n in names if n.casefold() == part.casefold()]
            if len(match) != 1:
                return None
            part = match[0]
        cur = cur / part
    if cur.is_dir():
        return _find(root, cur / "index.html")
    return cur if cur.is_file() else None


def _target(root: Path, base: Path, path: str) -> Path:
    joined = root / path.lstrip("/") if path.startswith("/") else base / path
    return Path(os.path.normpath(joined))


def _refs(src: Path, text: str, js_bases: dict[Path, set[Path]]) -> list[tuple[Path, str]]:
    """(folder bazowy, ścieżka) dla odwołań w pliku. Ścieżki w JS liczą się względem stron, które go wczytują."""
    ext = src.suffix.lower()
    found: list[tuple[Path, str]] = []
    if ext in HTML_EXT or ext == ".svg":
        found += [(src.parent, m.group(3)) for m in _ATTR.finditer(text)]
    found += [(src.parent, m.group(2)) for m in _CSS_URL.finditer(text)]
    if ext in HTML_EXT | JS_EXT:
        bases = {src.parent} | js_bases.get(src, set())
        found += [(b, m.group(2)) for m in _JS_PATH.finditer(text) for b in bases]
    out = []
    for base, ref in found:
        loc = _local(ref)
        if loc:
            out.append((base, loc[0]))
    return out


def _walk(root: Path):
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if not x.startswith(".") and x.lower() not in SKIP_DIRS)
        for f in sorted(files):
            yield Path(d) / f


def _collect(root: Path, out: Path) -> list[str]:
    """Kopiuje strony i wszystko, czego używają. Pliki już wygenerowane w out (spisy) zostają.
    Zwraca pliki pominięte jako za duże."""
    texts: list[Path] = []
    too_big: list[str] = []

    def put(src: Path) -> None:
        rel = src.relative_to(root)
        dst = out / rel
        if dst.exists() or not _allowed(rel) or _generated(src, rel):
            return
        if src.stat().st_size > MAX_FILE:
            if rel.as_posix() not in too_big:
                too_big.append(rel.as_posix())
            return
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix.lower() in HTML_EXT:
            dst.write_text(clean_html(src.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")
        else:
            shutil.copy2(src, dst)
        if src.suffix.lower() in TEXT_EXT:
            texts.append(src)

    for f in _walk(root):
        if f.suffix.lower() in WEB_EXT:
            put(f)
    js_bases: dict[Path, set[Path]] = {}
    done: set[Path] = set()
    while True:
        batch = sorted((p for p in texts if p not in done), key=lambda p: p.suffix.lower() not in HTML_EXT)
        if not batch:
            break
        for src in batch:  # najpierw strony — wtedy wiadomo, względem czego liczyć ścieżki w skryptach
            done.add(src)
            text = src.read_text(encoding="utf-8", errors="replace")
            for base, path in _refs(src, text, js_bases):
                hit = _find(root, _target(root, base, path))
                if not hit or not _allowed(hit.relative_to(root)):
                    continue
                if hit.suffix.lower() in JS_EXT and src.suffix.lower() in HTML_EXT \
                        and src.parent not in js_bases.setdefault(hit, set()):
                    js_bases[hit].add(src.parent)
                    done.discard(hit)  # skrypt przejrzymy jeszcze raz — względem tej strony
                    if hit not in texts:
                        texts.append(hit)
                put(hit)
    return too_big


def _orphans(out: Path) -> dict[str, list[dict]]:
    """Strony, do których nie prowadzi żaden link — do dopisania w spisie (klucz: folder zajęć albo "")."""
    pages = {p for p in out.rglob("*") if p.suffix.lower() in HTML_EXT and ".git" not in p.parts}
    linked = {out / "index.html"}
    for p in pages:
        for base, path in _refs(p, p.read_text(encoding="utf-8", errors="replace"), {}):
            hit = _find(out, _target(out, base, path))
            if hit and hit != p:
                linked.add(hit)
    classes = {p.parent for p in out.glob(f"{SUBJECTS_DIR}/*/*/index.html")}
    extra: dict[str, list[dict]] = {}
    for p in sorted(pages - linked):
        home = next((c for c in classes if c in p.parents), out)
        extra.setdefault("" if home == out else home.relative_to(out).as_posix(), []).append(
            {"href": quote(p.relative_to(home).as_posix()), "title": site._html_info(p)["title"]})
    return extra


def _case_fixed(out: Path, here: str, want: Path, hit: Path, loc: tuple[str, str]) -> str | None:
    """Nowy adres, gdy link trafia w plik tylko dzięki Windows (inna wielkość liter); inaczej None."""
    real = hit.parent if want.is_dir() else hit  # link do folderu → porównujemy folder, nie jego index.html
    if real.as_posix() == want.as_posix() or real.as_posix().casefold() != want.as_posix().casefold():
        return None
    new = quote(posixpath.relpath(real.relative_to(out).as_posix(), here))
    return new + ("/" if want.is_dir() else "") + loc[1]


def _fix_css(out: Path) -> int:
    """Wielkość liter w url(...) plików CSS (czcionki, obrazki) — serwer jej pilnuje, Windows nie."""
    fixed = 0
    for css in sorted(p for p in out.rglob("*.css") if ".git" not in p.parts):
        text = css.read_text(encoding="utf-8", errors="replace")
        here = css.parent.relative_to(out).as_posix() or "."

        def url(m):
            nonlocal fixed
            loc = _local(m.group(2))
            if not loc:
                return m.group(0)
            want = _target(out, css.parent, loc[0])
            hit = _find(out, want)
            new = _case_fixed(out, here, want, hit, loc) if hit else None
            if not new:
                return m.group(0)
            fixed += 1
            return f"url({m.group(1)}{new}{m.group(1)})"

        new = _CSS_URL.sub(url, text)
        if new != text:
            css.write_text(new, encoding="utf-8")
    return fixed


def _fix_links(out: Path) -> tuple[int, list[str]]:
    """Poprawia wielkość liter w linkach i usuwa linki do plików, których na stronie nie ma."""
    fixed, removed = _fix_css(out), []
    for page in sorted(p for p in out.rglob("*") if p.suffix.lower() in HTML_EXT and ".git" not in p.parts):
        text = page.read_text(encoding="utf-8", errors="replace")
        here = page.parent.relative_to(out).as_posix() or "."

        def check(attrs: str) -> tuple[str, bool]:
            """(atrybuty po poprawce, czy cel istnieje)"""
            nonlocal fixed
            m = next((m for m in _ATTR.finditer(attrs) if m.group(1).lower() in ("href", "src")), None)
            loc = _local(m.group(3)) if m else None
            if not loc:
                return attrs, True
            want = _target(out, page.parent, loc[0])
            hit = _find(out, want)
            if not hit:
                removed.append(f"{page.relative_to(out).as_posix()} → {m.group(3)}")
                return attrs, False
            new = _case_fixed(out, here, want, hit, loc)
            if new:
                attrs = attrs[:m.start(3)] + new + attrs[m.end(3):]
                fixed += 1
            return attrs, True

        def a(m):
            attrs, ok = check(m.group(1))
            return f"<a{attrs}>{m.group(2)}</a>" if ok else m.group(2)

        def tag(m):
            attrs, ok = check(m.group(1))
            return m.group(0).replace(m.group(1), attrs, 1) if ok else ""

        kept: list[str] = []

        def keep(m):  # treść <script>/<style> (np. JS składający '<a href="lessons/' + plik + '">') bez zmian
            if not m.group(3).strip():
                return m.group(0)
            kept.append(m.group(3))
            return f"{m.group(1)}\x00{len(kept) - 1}\x00{m.group(4)}"

        new = _EMBED.sub(tag, _SCRIPT.sub(tag, _A.sub(a, _INLINE.sub(keep, text))))
        new = re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], new)
        if new != text:
            page.write_text(new, encoding="utf-8")
    return fixed, removed


def build(store: Store, out: Path) -> dict:
    """Czysta strona w folderze out (folder .git zostaje — to może być repozytorium)."""
    out.mkdir(parents=True, exist_ok=True)
    for p in out.iterdir():
        if p.name == ".git":
            continue
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    site.rebuild(store, out=out, public=True)  # spisy: strona główna, przedmioty, zajęcia — w wersji publicznej
    too_big = _collect(store.root, out)
    extra = _orphans(out)
    if extra:
        site.rebuild(store, out=out, public=True, extra=extra)
    fixed, removed = _fix_links(out)
    for d in [p for p in sorted(out.rglob("*"), reverse=True) if p.is_dir() and ".git" not in p.parts]:
        if not any(d.iterdir()):
            d.rmdir()
    files = [p for p in out.rglob("*") if p.is_file() and ".git" not in p.parts]
    if removed:
        log.info("Strona: usunięte linki do brakujących plików:\n%s", "\n".join(removed))
    return {"pages": sum(p.suffix.lower() in HTML_EXT for p in files), "files": len(files),
            "added_to_index": sum(len(v) for v in extra.values()), "fixed_links": fixed,
            "removed_links": len(removed), "removed": removed[:50], "too_big": too_big}


def export_zip(store: Store, project_id: str, target_dir: Path | None = None) -> dict:
    target_dir = target_dir or default_downloads_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    zpath = target_dir / f"{project_id or 'nauka'}-strona-{datetime.now():%Y-%m-%d}.zip"
    with tempfile.TemporaryDirectory(prefix="studyflow-strona-") as tmp:
        stats = build(store, Path(tmp))
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(Path(tmp).rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(tmp).as_posix())
    return {**stats, "path": str(zpath)}


# ------------------------------------------------------------------ Git

def normalize_repo(url: str) -> str:
    """„user/repo” albo adres strony GitHuba → adres do git push."""
    url = (url or "").strip().rstrip("/")
    if re.fullmatch(r"[\w.-]+/[\w.-]+", url):
        url = f"https://github.com/{url}"
    if url.startswith("https://github.com/") and not url.endswith(".git"):
        url += ".git"
    return url


def saved_remote(store: Store) -> str:
    """Repozytorium strony: z ustawień projektu, a gdy go tam nie ma — z .git/config repozytorium strony
    (sam odczyt pliku, bez uruchamiania gita: wołane przy każdym odświeżeniu panelu)."""
    url = store.settings.get("site_repo") or ""
    if url:
        return url
    try:
        cfg = (store.root / REPO_DIR / ".git" / "config").read_text(encoding="utf-8")
    except OSError:
        return ""
    m = re.search(r'\[remote "origin"\][^\[]*?^\s*url\s*=\s*(\S+)', cfg, re.M | re.S)
    return m.group(1).strip('"').replace("\\\\", "\\") if m else ""  # git zapisuje „\” jako „\\”


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    exe = shutil.which("git")
    if not exe:
        raise RuntimeError("Nie znaleziono Gita — zainstaluj Git for Windows (git-scm.com)")
    r = subprocess.run([exe, "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=300, creationflags=NO_WINDOW)
    if check and r.returncode:
        msg = (r.stderr or r.stdout).strip().splitlines()
        raise RuntimeError(f"git {args[0]}: " + (msg[-1] if msg else f"kod {r.returncode}"))
    return r


def update_repo(store: Store, remote: str, branch: str = "main") -> dict:
    """Buduje stronę w repozytorium projektu (.studyflow/strona), commituje zmiany i wypycha je."""
    remote = normalize_repo(remote)
    if not remote:
        raise RuntimeError("Podaj adres repozytorium GitHub")
    repo = store.root / REPO_DIR
    repo.mkdir(parents=True, exist_ok=True)
    if not (repo / ".git").exists():
        _git(repo, "init", "-b", branch)
    urls = _git(repo, "remote", check=False).stdout.split()
    _git(repo, "remote", "set-url" if "origin" in urls else "add", "origin", remote)
    stats = build(store, repo)
    _git(repo, "add", "-A")
    committed = bool(_git(repo, "status", "--porcelain").stdout.strip())
    if committed:
        _git(repo, "commit", "-m", f"Aktualizacja strony nauki {datetime.now():%Y-%m-%d %H:%M}")
    elif _git(repo, "rev-parse", "--verify", "HEAD", check=False).returncode:
        raise RuntimeError("Strona jest pusta — nie ma czego wysłać")
    _git(repo, "push", "-u", "origin", f"HEAD:{branch}")
    head = _git(repo, "rev-parse", "--short", "HEAD").stdout.strip()
    return {**stats, "committed": committed, "commit": head, "remote": remote, "path": str(repo)}
