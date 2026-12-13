"""Mały serwer MCP (stdio) dla czatu StudyFlow — bez zależności.

`claude -p` uruchamia go przez `--mcp-config`. Udostępnia jedno narzędzie, `zapytaj`: Claude zadaje
uczniowi pytanie z gotowymi odpowiedziami, a StudyFlow pokazuje je w czacie jako kartę z przyciskami.
Narzędzie czeka, aż uczeń kliknie albo wpisze odpowiedź, i zwraca ją Claude.

Połączenie ze StudyFlow: zmienne środowiskowe STUDYFLOW_ASK_URL (np. http://127.0.0.1:8765/api/chat/<id>/ask)
i STUDYFLOW_ASK_TOKEN (losowy sekret tej rozmowy). Protokół: JSON-RPC 2.0, jedna wiadomość na linię.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

SERVER_NAME = "studyflow"
TOOL = "zapytaj"
MAX_WAIT_S = 60 * 60  # po godzinie bez odpowiedzi oddajemy Claude „brak odpowiedzi”
POLL_S = 25

TOOLS = [{
    "name": TOOL,
    "description": (
        "Zadaj uczniowi pytanie w oknie czatu StudyFlow i poczekaj na odpowiedź. Używaj, gdy chcesz się czegoś "
        "dowiedzieć od ucznia: kiedy ma kartkówkę lub kolokwium, jak się czuje z tematem, co sprawia mu trudność, "
        "od czego zacząć. Podaj 2–5 krótkich odpowiedzi do kliknięcia; uczeń może też wpisać własną."),
    "inputSchema": {
        "type": "object",
        "properties": {
            "pytanie": {"type": "string", "description": "Krótkie pytanie do ucznia, prostym językiem."},
            "odpowiedzi": {"type": "array", "items": {"type": "string"},
                           "description": "2–5 krótkich propozycji odpowiedzi (przyciski)."},
            "wiele": {"type": "boolean", "description": "Czy uczeń może zaznaczyć kilka odpowiedzi.", "default": False},
            "zapamietaj": {"type": "boolean", "default": False, "description": (
                "true, gdy pytasz o fakt o uczniu lub kursie, który przyda się później (termin i forma zaliczenia, "
                "zakres, dozwolony kalkulator, cele) — odpowiedź trafi do notatek ucznia (KONTEKST.md), które "
                "dostają kolejne lekcje i rozmowy. false przy ćwiczeniach, quizach i pytaniach na teraz.")},
        },
        "required": ["pytanie"],
    },
}]


def _post(url: str, token: str, body: dict, timeout: float) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-StudyFlow-Token": token})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 — tylko 127.0.0.1 z env
        return json.loads(r.read().decode() or "{}")


def ask(args: dict, url: str | None = None, token: str | None = None) -> str:
    """Wysyła pytanie do StudyFlow i czeka na odpowiedź ucznia (long-poll)."""
    url = url or os.environ.get("STUDYFLOW_ASK_URL", "")
    token = token or os.environ.get("STUDYFLOW_ASK_TOKEN", "")
    if not url:
        return "Nie można zapytać ucznia (brak połączenia ze StudyFlow). Zapytaj zwykłą wiadomością."
    question = str(args.get("pytanie") or "").strip()
    options = [str(o).strip() for o in (args.get("odpowiedzi") or []) if str(o).strip()][:6]
    try:
        r = _post(url, token, {"question": question, "options": options, "multi": bool(args.get("wiele")),
                            "remember": bool(args.get("zapamietaj"))}, 15)
        ask_id = r["ask"]
        deadline = time.monotonic() + MAX_WAIT_S
        while time.monotonic() < deadline:
            r = _post(f"{url}/{ask_id}/wait", token, {}, POLL_S + 15)
            if r.get("cancelled"):
                return "Uczeń zamknął pytanie bez odpowiedzi."
            if "answer" in r:
                return f"Uczeń odpowiedział: {r['answer']}"
        return "Uczeń nie odpowiedział (minęła godzina). Nie czekaj dłużej — kontynuuj albo zapytaj później."
    except (urllib.error.URLError, OSError, KeyError, ValueError) as e:
        return f"Nie udało się zapytać ucznia ({e}). Zapytaj zwykłą wiadomością."


def handle(msg: dict) -> dict | None:
    """Jedna wiadomość JSON-RPC → odpowiedź (albo None dla powiadomień)."""
    mid = msg.get("id")
    method = msg.get("method", "")
    if mid is None:  # powiadomienie (np. notifications/initialized)
        return None
    if method == "initialize":
        ver = (msg.get("params") or {}).get("protocolVersion") or "2024-11-05"
        result = {"protocolVersion": ver, "capabilities": {"tools": {}},
                  "serverInfo": {"name": SERVER_NAME, "version": "1"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = msg.get("params") or {}
        if params.get("name") != TOOL:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "Nieznane narzędzie"}}
        result = {"content": [{"type": "text", "text": ask(params.get("arguments") or {})}]}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Nieznana metoda {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> None:
    import threading  # noqa: PLC0415

    out_lock = threading.Lock()

    def reply(msg: dict):
        resp = handle(msg)
        if resp is not None:
            with out_lock:
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()

    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if msg.get("method") == "tools/call":  # czekanie na ucznia nie blokuje pingów
            threading.Thread(target=reply, args=(msg,), daemon=True).start()
        else:
            reply(msg)


if __name__ == "__main__":
    main()
