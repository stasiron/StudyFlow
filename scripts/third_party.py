"""Wypisuje licencje bibliotek, które instalator StudyFlow instaluje razem z aplikacją.

Uruchom w środowisku aplikacji:  .venv\\Scripts\\python.exe scripts\\third_party.py > lista.md
Wynik (tabela Markdown) wklej do THIRD_PARTY_NOTICES.md w sekcji „Biblioteki Pythona”.
Liczy tylko zależności uruchomieniowe (bez grupy dev i bez dodatków „extra”), rekurencyjnie od pakietu studyflow.
"""
from __future__ import annotations

import re
import sys
from importlib import metadata


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _requirements(dist: metadata.Distribution) -> list[str]:
    out = []
    for req in dist.requires or []:
        name, _, marker = req.partition(";")
        if "extra ==" in marker or "extra==" in marker:
            continue
        if marker.strip() and "sys_platform" in marker and "win32" not in marker and "!=" not in marker:
            continue  # zależność tylko dla innych systemów (np. pyobjc na macOS)
        out.append(_norm(re.split(r"[ <>=!~\[(]", name.strip(), maxsplit=1)[0]))
    return out


def _license(dist: metadata.Distribution) -> str:
    md = dist.metadata
    expr = md.get("License-Expression")
    if expr:
        return expr
    classifiers = [c.split("::")[-1].strip() for c in md.get_all("Classifier") or [] if c.startswith("License ::")]
    classifiers = [c.replace(" License", "") for c in classifiers if c != "OSI Approved"]
    if classifiers:
        return " / ".join(dict.fromkeys(classifiers))
    lic = (md.get("License") or "").strip()
    if lic:
        return lic.splitlines()[0][:60]
    for f in dist.files or []:  # brak w metadanych → pierwsza linia pliku licencji („MIT License”)
        if "licen" in f.name.lower():
            first = (f.read_text() or "").strip().splitlines()
            if first:
                return first[0].replace(" License", "").strip()[:60]
    return "?"


def _url(dist: metadata.Distribution) -> str:
    md = dist.metadata
    for entry in md.get_all("Project-URL") or []:
        label, _, url = entry.partition(",")
        if label.strip().lower() in ("source", "source code", "repository", "homepage", "home", "github"):
            return url.strip()
    return (md.get("Home-page") or "").strip()


def collect(root: str = "studyflow") -> list[metadata.Distribution]:
    seen: dict[str, metadata.Distribution] = {}
    todo = _requirements(metadata.distribution(root))
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue  # zależność warunkowa, niezainstalowana na tym systemie
        seen[name] = dist
        todo.extend(_requirements(dist))
    return sorted(seen.values(), key=lambda d: _norm(d.metadata["Name"]))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    print("| Biblioteka | Wersja | Licencja | Źródło |")
    print("|---|---|---|---|")
    for d in collect():
        print(f"| {d.metadata['Name']} | {d.version} | {_license(d)} | {_url(d)} |")


if __name__ == "__main__":
    main()
