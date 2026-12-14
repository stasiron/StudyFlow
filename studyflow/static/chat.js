/* StudyFlow — rozmowa z Claude w aplikacji (dymki). Serwer: studyflow/chat.py, zdarzenia na żywo przez SSE.
   Ładowany przed panel.js: korzysta z jego pomocników (h, api, icon, btn…) dopiero przy wywołaniu. */
"use strict";

const CHAT = { id: null, es: null, msgs: [], state: "idle", sid: null, kind: null, title: "", els: null, mode: "chat" };
// Ustawienia → Claude → „Wygląd rozmowy”. W „obok siebie” i „sama konsola” w panelu działa prawdziwy CMD z Claude Code
// (terminal.py) — ta sama rozmowa: dymki powstają z jej zapisu, a wiadomość z czatu trafia do CMD.
const CHAT_VIEWS = { chat: "Okno czatu (dymki)", split: "Czat i CMD obok siebie", console: "Sam CMD z Claude" };
const CHAT_VIEW_SHORT = { chat: "Czat", split: "Czat + CMD", console: "CMD" };  // przełącznik w nagłówku rozmowy

// Przełącznik w nagłówku: ten sam zapis co Ustawienia → Claude → „Wygląd rozmowy”, rozmowa zostaje otwarta.
async function setChatView(mode) {
  if (mode === CHAT.mode) return;
  try { await api("/api/settings", "POST", { chat_view: mode }); } catch { return; }
  S.data.settings.chat_view = mode;
  render(true);
}
const TOOL_LABEL = {
  Read: ["Czyta", "doc"], Glob: ["Szuka plików", "folder"], Grep: ["Szuka w materiałach", "folder"],
  Write: ["Zapisuje", "edit"], Edit: ["Poprawia", "edit"], MultiEdit: ["Poprawia", "edit"],
  WebSearch: ["Szuka w internecie", "external"], WebFetch: ["Czyta stronę", "external"],
};
const CHAT_SUGGEST = ["Wytłumacz mi prosto ostatnie zajęcia", "Zrób mi krótki quiz z ostatniego tematu",
  "Co może być na kolokwium?", "Pomóż mi zaplanować naukę na ten tydzień"];

// ---------------------------------------------------------------- Markdown (bezpieczny: najpierw escape, potem znaczniki)
const escHtml = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
function mdInline(t, base) {
  const codes = [];
  t = t.replace(/`([^`\n]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
  t = t.replace(/\$([^$\n]+)\$/g, (_, m) => `<span class="math">${m}</span>`);
  t = t.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>").replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
    .replace(/(^|\W)_([^_\n]+)_(?=\W|$)/g, "$1<em>$2</em>");
  t = t.replace(/\[([^\]\n]+)\]\(([^)\s]+)\)/g, (_, label, url) => {
    const u = url.replace(/&amp;/g, "&");
    if (/^https?:\/\//i.test(u)) return `<a href="${escHtml(u)}" target="_blank" rel="noopener">${label}</a>`;
    if (/^[\w./-]+\.(html?|pdf|png|jpe?g|md)$/i.test(u) && !u.includes("..")) {
      const path = (base + "/" + u.replace(/^\.\//, "")).split("/").map(encodeURIComponent).join("/");
      return `<a href="#czytaj/${path}">${label}</a>`;
    }
    return label;
  });
  return t.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[+i]}</code>`);
}
function md(src, base = "") {
  const lines = escHtml(src || "").split(/\r?\n/);
  const out = [];
  let i = 0;
  const para = [];
  const flush = () => { if (para.length) { out.push(`<p>${para.map((l) => mdInline(l, base)).join("<br>")}</p>`); para.length = 0; } };
  while (i < lines.length) {
    const l = lines[i];
    if (/^```/.test(l)) {
      flush(); const code = []; i++;
      while (i < lines.length && !/^```/.test(lines[i])) code.push(lines[i++]);
      out.push(`<pre><code>${code.join("\n")}</code></pre>`); i++; continue;
    }
    if (/^\$\$/.test(l.trim())) {
      flush(); const m = [l.trim().replace(/^\$\$/, "")]; i++;
      if (!/\$\$\s*$/.test(l.trim().slice(2))) { while (i < lines.length && !/\$\$\s*$/.test(lines[i])) m.push(lines[i++]); m.push((lines[i++] || "").replace(/\$\$\s*$/, "")); }
      out.push(`<div class="math block">${m.join("\n").replace(/\$\$\s*$/, "")}</div>`); continue;
    }
    const hm = /^(#{1,4})\s+(.*)$/.exec(l);
    if (hm) { flush(); out.push(`<h${hm[1].length + 2}>${mdInline(hm[2], base)}</h${hm[1].length + 2}>`); i++; continue; }
    if (/^\s*([-*+]|\d+[.)])\s+/.test(l)) {
      flush(); const ordered = /^\s*\d/.test(l); const items = [];
      while (i < lines.length && /^\s*([-*+]|\d+[.)])\s+/.test(lines[i])) {
        let item = lines[i++].replace(/^\s*([-*+]|\d+[.)])\s+/, "");
        while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !/^\s*([-*+]|\d+[.)])\s+/.test(lines[i])) item += " " + lines[i++].trim();
        items.push(`<li>${mdInline(item, base)}</li>`);
      }
      out.push(ordered ? `<ol>${items.join("")}</ol>` : `<ul>${items.join("")}</ul>`); continue;
    }
    if (/^\s*\|.*\|\s*$/.test(l) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      flush(); const row = (x) => x.trim().replace(/^\||\|$/g, "").split("|").map((c) => mdInline(c.trim(), base));
      const head = row(l); i += 2; const body = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) body.push(row(lines[i++]));
      out.push(`<div class="tbl"><table><thead><tr>${head.map((c) => `<th>${c}</th>`).join("")}</tr></thead><tbody>${body.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
      continue;
    }
    if (/^&gt;\s?/.test(l)) { flush(); const q = []; while (i < lines.length && /^&gt;\s?/.test(lines[i])) q.push(lines[i++].replace(/^&gt;\s?/, "")); out.push(`<blockquote>${q.map((x) => mdInline(x, base)).join("<br>")}</blockquote>`); continue; }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(l)) { flush(); out.push("<hr>"); i++; continue; }
    if (!l.trim()) { flush(); i++; continue; }
    para.push(l); i++;
  }
  flush();
  return out.join("");
}

// ---------------------------------------------------------------- widok
function closeChatStream() {
  if (CHAT.es) { CHAT.es.close(); CHAT.es = null; }
}
window.addEventListener("hashchange", () => {
  if (CHAT.id && !location.hash.startsWith(`#rozmowa/${CHAT.sid}/${CHAT.kind}/${CHAT.id}`)) { closeChatStream(); closeTermView(); CHAT.id = null; }
});

function viewChat(r) {
  const [sid, kind, cid] = r.args;
  const s = subj(sid);
  if (!s || !kindsOf(sid).includes(kind)) return h("div", { class: "page" }, emptyBox("chat", "Nie ma takich zajęć.", btn("Wróć", () => go("#przedmioty"))));
  closeChatStream();
  closeTermView();
  // Gemini (Ustawienia → AI): rozmowa to sam CMD z agy — bez dymków i bez widoku „obok siebie”
  const gem = isGemini();
  const mode = gem ? "console" : CHAT_VIEWS[(S.data.settings || {}).chat_view] ? S.data.settings.chat_view : "chat";
  Object.assign(CHAT, { id: cid || null, sid, kind, msgs: [], state: "idle", title: "", notes: true, mode, readonly: "", termWait: false });

  const titleEl = h("span", { class: "chat-t" }, cid ? "…" : "Nowa rozmowa");
  const list = h("div", { class: "chat-inner" });
  const scroll = h("div", { class: "chat-scroll" }, list);
  const input = h("textarea", { rows: 1, placeholder: `Napisz do Claude o zajęciach „${kindName(sid, kind)}”…`, "aria-label": "Wiadomość" });
  const sendBtn = h("button", { type: "button", class: "chat-send", title: "Wyślij (Enter)", "aria-label": "Wyślij" }, icon("send"));
  const stopBtn = btn("Zatrzymaj", () => CHAT.id && api(`/api/chat/${CHAT.id}/stop`, "POST"), "ghost sm chat-stop", "x");
  const status = h("div", { class: "chat-status" });
  const notesBox = h("input", { type: "checkbox", checked: true });
  notesBox.addEventListener("change", () => { CHAT.notes = notesBox.checked; if (CHAT.id) api(`/api/chat/${CHAT.id}/notes`, "POST", { on: CHAT.notes }); });
  const notesLbl = h("label", { class: "chat-notes", title: "Claude dostaje Twoje notatki (KONTEKST.md): termin zaliczenia, zakres, cele. Wysyłane tylko, gdy się zmieniły." },
    notesBox, "Dołącz notatki");
  const cmdBtn = (S.data.settings || {}).chat_cmd !== false && mode === "chat" && !gem  // z CMD w panelu niepotrzebny
    ? btn("Przejdź do CMD", () => chatToCmd(), "ghost sm", "terminal", { title: "Ta sama rozmowa w osobnym oknie konsoli — Claude pamięta wszystko" }) : null;
  const viewSeg = gem ? null : h("div", { class: "seg sm chat-views", role: "group", "aria-label": "Wygląd rozmowy" },
    Object.entries(CHAT_VIEW_SHORT).map(([m, label]) => h("button", { type: "button", class: m === mode ? "on" : "",
      title: `${CHAT_VIEWS[m]} (na stałe: Ustawienia → Claude)`, "aria-pressed": String(m === mode), onclick: () => setChatView(m) }, label)));
  const compose = h("div", { class: "chat-compose" }, h("div", { class: "chat-box" }, input, sendBtn), h("div", { class: "chat-foot" }, status, h("div", { class: "row" }, notesLbl, stopBtn)));
  const term = mode !== "chat" ? termPane(s, sid, kind) : null;
  if (mode === "console" && !gem) term.bar.append(notesLbl, stopBtn);  // bez okna czatu te przełączniki są na pasku CMD
  CHAT.els = { list, scroll, input, sendBtn, stopBtn, status, titleEl, notesBox, cmdBtn, term, compose, body: null, main: null };

  const autosize = () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 220) + "px"; };
  input.addEventListener("input", autosize);
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendChat(); } });
  sendBtn.addEventListener("click", sendChat);

  const menu = (e) => {
    const items = [
      gem ? null : ["phone", "Otwórz na telefonie (Remote Control)", "Stara rozmowa w oknie terminala — widoczna też w aplikacji Claude na telefonie.", () => { closeModal(); openTerminal(sid, kind); }],
      CHAT.id ? ["trash", "Usuń tę rozmowę", "Zniknie z listy (trafi do kosza StudyFlow).", async () => {
        closeModal();
        if (!(await ask("Usunąć rozmowę?", "Rozmowa zniknie z listy. Plik trafi do kosza StudyFlow (.studyflow/kosz/czaty).", "Usuń", true))) return;
        await api(`/api/chat/${CHAT.id}/delete`, "POST"); go(`#rozmowa/${sid}/${kind}`);
      }] : null,
    ].filter(Boolean);
    modal(h("h2", {}, "Więcej"), h("div", { class: "stack" }, items.map(([ic, t, d, fn]) =>
      h("button", { type: "button", class: "chat-menu-item", onclick: fn }, icon(ic), h("span", {}, h("b", {}, t), h("span", { class: "small muted" }, d))))));
    e.stopPropagation();
  };

  const lessonBtn = gem ? null : btn("Zrób lekcję", chatLesson, "sm", "sparkles", { title: "Wysyła do Claude sam skill lekcji (Ustawienia → Claude), z tym, co wpisałeś w polu wiadomości" });
  const head = h("div", { class: "chat-head" },
    iconBtn("back", "Wróć do przedmiotu", () => go(`#przedmiot/${sid}/${kind}`)),
    h("div", { class: "badge", style: { background: s.color } }, s.name.charAt(0).toUpperCase()),
    h("div", { class: "grow chat-title" }, h("b", {}, `${s.name} · ${kindName(sid, kind)}`), titleEl),
    viewSeg,
    lessonBtn,
    btn("Notatki", () => notesDialog(sid, kind), "ghost sm", "pin", { title: "Twoje notatki dla Claude (KONTEKST.md)" }),
    cmdBtn,
    btn("Rozmowy", () => chatListDialog(sid, kind), "ghost sm", "chat"),
    btn("Nowa", () => go(`#rozmowa/${sid}/${kind}`), "ghost sm", "plus", { title: "Nowa rozmowa" }),
    iconBtn("sliders", "Więcej", menu));

  const main = h("div", { class: "chat-main" }, scroll, compose);
  const body = h("div", { class: `chat-body ${mode}` }, mode !== "console" ? main : null, term ? term.root : null);
  Object.assign(CHAT.els, { body, main, ownAi: [viewSeg, lessonBtn, cmdBtn] });
  const page = h("div", { class: "page wide" }, h("div", { class: "chat" }, head, body));
  if (cid) {
    list.append(h("div", { class: "chat-loading" }, icon("loader", "spin"), "Wczytuję rozmowę…"));
    openStream(cid);
    // CMD dopiero po stanie rozmowy: rozmowa drugiego dostawcy AI (np. z Claude w projekcie z Gemini) jest tylko do odczytu
    if (term) CHAT.termWait = true; else api(`/api/chat/${cid}/term/close`, "POST").catch(() => {});
  } else {
    renderEmpty();
    if (term) newTermChat(sid, kind);  // CMD potrzebuje rozmowy (sesji Claude) od razu
  }
  updateChatState();
  if (mode !== "console") setTimeout(() => input.focus(), 50);
  return page;
}

// Rozmowa z innym AI niż teraz używa projekt: same zapisane dymki, bez CMD i bez pisania (chat.py: Chat.read_only)
function chatReadOnly(provider) {
  const e = CHAT.els; if (!e || CHAT.readonly) return;
  const who = provider === "gemini" ? "Gemini" : "Claude";
  CHAT.readonly = `Ta rozmowa była z ${who} — projekt używa teraz innego AI, więc można ją tylko przeczytać.`;
  CHAT.termWait = false;
  if (e.term) { closeTermView(); }
  const con = e.body && e.body.querySelector(".con"); if (con) con.remove();
  if (e.body && e.main && !e.main.isConnected) e.body.append(e.main);
  if (e.body) e.body.className = "chat-body chat";
  CHAT.roProvider = provider;
  for (const el of e.ownAi || []) if (el) el.remove();  // wygląd, lekcja i CMD dotyczą AI projektu, nie tej rozmowy
  e.compose.replaceChildren(h("div", { class: "note" }, icon("info"), h("div", {}, CHAT.readonly + " Zacznij nową rozmowę przyciskiem „Nowa”.")));
}

function chatReadOnlyEmpty() {
  CHAT.els.list.replaceChildren(h("div", { class: "chat-empty" }, h("p", { class: "muted" }, CHAT.roProvider === "gemini"
    ? "Rozmowa z Gemini odbywała się w CMD — jej treść jest w Antigravity CLI (agy), nie w StudyFlow."
    : "Ta rozmowa nie ma zapisanych wiadomości w StudyFlow.")));
}

function renderEmpty() {
  const { list } = CHAT.els;
  list.replaceChildren(h("div", { class: "chat-empty" },
    h("div", { class: "chat-hello" }, icon("sparkles")),
    h("h2", {}, "O czym chcesz porozmawiać?"),
    h("p", { class: "muted" }, "Claude zna nagrania i materiały z tych zajęć. Możesz pytać o trudne fragmenty, poprosić o quiz albo plan nauki."),
    h("div", { class: "chat-chips" }, CHAT_SUGGEST.map((t) => h("button", { type: "button", class: "chip", onclick: () => { CHAT.els.input.value = t; sendChat(); } }, t)))));
}

function openStream(cid) {
  closeChatStream();
  const es = new EventSource(`/api/chat/${cid}/events`);
  CHAT.es = es;
  es.onmessage = (e) => {
    if (CHAT.es !== es) return;
    let ev; try { ev = JSON.parse(e.data); } catch { return; }
    if (ev.type === "snapshot") {
      if ((ev.chat.provider || "claude") !== (isGemini() ? "gemini" : "claude")) chatReadOnly(ev.chat.provider || "claude");
      else if (CHAT.termWait) { CHAT.termWait = false; startTerm(cid); }
      CHAT.msgs = ev.chat.messages || []; CHAT.state = ev.chat.state; CHAT.title = ev.chat.title;
      CHAT.notes = ev.chat.notes !== false; CHAT.els.notesBox.checked = CHAT.notes;
      const { list } = CHAT.els; list.replaceChildren();
      if (!CHAT.msgs.length) { if (!CHAT.readonly) renderEmpty(); else chatReadOnlyEmpty(); } else for (const m of CHAT.msgs) list.append(msgEl(m));
      updateChatState(); scrollChat(true);
    } else if (ev.type === "msg") {
      upsertMsg(ev.msg);
    } else if (ev.type === "state") {
      CHAT.state = ev.state; CHAT.title = ev.title || CHAT.title; updateChatState();
    }
  };
  es.onerror = () => { if (CHAT.es === es && es.readyState === EventSource.CLOSED) { CHAT.es = null; setTimeout(() => CHAT.id === cid && openStream(cid), 2000); } };
}

function upsertMsg(m) {
  const { list } = CHAT.els;
  const near = nearBottom();
  const i = CHAT.msgs.findIndex((x) => x.id === m.id);
  if (i >= 0) CHAT.msgs[i] = m; else CHAT.msgs.push(m);
  if (list.querySelector(".chat-empty")) list.replaceChildren();
  const old = list.querySelector(`[data-mid="${m.id}"]`);
  const el = msgEl(m);
  if (old) old.replaceWith(el); else list.append(el);
  updateChatState();
  if (near || m.role === "user") scrollChat();
}
const nearBottom = () => { const s = CHAT.els.scroll; return s.scrollHeight - s.scrollTop - s.clientHeight < 140; };
const scrollChat = (instant) => { const s = CHAT.els.scroll; requestAnimationFrame(() => s.scrollTo({ top: s.scrollHeight, behavior: instant ? "auto" : "smooth" })); };

function toolTarget(p) {
  const t = p.target || "";
  if (p.name === "WebFetch") { try { return new URL(t).hostname; } catch { return t; } }
  if (p.name === "WebSearch" || p.name === "Grep") return t ? `„${t}”` : "";
  return t.split(/[\\/]/).filter(Boolean).pop() || "";
}

function msgEl(m) {
  const base = `przedmioty/${CHAT.sid}/${CHAT.kind}`;
  if (m.role === "user") return h("div", { class: "msg user", "data-mid": m.id }, h("div", { class: "bubble" }, m.text));
  const body = h("div", { class: "msg-body" });
  let tools = null;
  for (const p of m.parts || []) {
    if (p.type === "tool") {
      const [label, ic] = TOOL_LABEL[p.name] || ["Pracuje", "sparkles"];
      if (!tools) { tools = h("div", { class: "msg-tools" }); body.append(tools); }
      tools.append(h("span", { class: "tool " + (p.status || ""), title: p.target || "" }, icon(p.status === "running" ? "loader" : ic, p.status === "running" ? "spin" : ""), label, toolTarget(p) ? h("b", {}, toolTarget(p)) : null));
      continue;
    }
    tools = null;
    if (p.type === "text") { if (p.text.trim()) { const d = h("div", { class: "md" }); d.innerHTML = md(p.text, base); body.append(d); } }
    else if (p.type === "ask") body.append(askEl(p));
  }
  const live = !m.done && CHAT.state !== "idle";
  const hasText = (m.parts || []).some((p) => p.type === "text" && p.text.trim());
  if (live && !(m.parts || []).some((p) => p.type === "ask" && p.answer == null)) body.append(h("div", { class: "typing" + (hasText ? " small" : "") }, h("i"), h("i"), h("i")));
  if (m.error) body.append(h("div", { class: "note warn small" }, icon("alert"), h("div", {}, m.error)));
  if (m.note) body.append(h("div", { class: "msg-note" }, m.note));
  if (m.done && hasText) body.append(m.pinned ? h("div", { class: "msg-note" }, "📌 zapisano w notatkach")
    : h("button", { type: "button", class: "msg-pin", title: "Zapisz tę wypowiedź w notatkach (KONTEKST.md)", onclick: () => pinChat({ msg: m.id }) }, icon("pin"), "do notatek"));
  return h("div", { class: "msg claude", "data-mid": m.id }, h("div", { class: "avatar" }, icon("sparkles")), body);
}

function askEl(p) {
  const card = h("div", { class: "ask" + (p.answer != null ? " answered" : "") }, h("div", { class: "ask-q" }, icon("chat"), h("span", {}, p.question)));
  if (p.answer != null) {
    card.append(h("div", { class: "ask-a" }, p.cancelled ? h("span", { class: "muted" }, "Bez odpowiedzi") : [icon("check"), p.answer]));
    if (p.answer && !p.cancelled) card.append(p.pinned ? h("div", { class: "msg-note" }, "📌 zapisano w notatkach")
      : h("button", { type: "button", class: "msg-pin", title: "Zapisz pytanie i odpowiedź w notatkach (KONTEKST.md)", onclick: () => pinChat({ ask: p.ask_id }) }, icon("pin"), "do notatek"));
    return card;
  }
  const answer = (text) => { if (!text.trim()) return; card.classList.add("sending"); api(`/api/chat/${CHAT.id}/answer`, "POST", { ask: p.ask_id, answer: text }).catch(() => card.classList.remove("sending")); };
  const picked = new Set();
  const opts = h("div", { class: "ask-opts" }, (p.options || []).map((o) => {
    const b = h("button", { type: "button", class: "chip" }, o);
    b.addEventListener("click", () => {
      if (!p.multi) return answer(o);
      picked.has(o) ? picked.delete(o) : picked.add(o); b.classList.toggle("on");
    });
    return b;
  }));
  const own = h("input", { placeholder: "Inna odpowiedź…", "aria-label": "Własna odpowiedź" });
  own.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); answer(p.multi && picked.size ? [...picked, own.value].filter(Boolean).join(", ") : own.value); } });
  const ok = btn(p.multi ? "Odpowiedz" : "Wyślij", () => answer(p.multi ? [...picked, own.value.trim()].filter(Boolean).join(", ") : own.value), "primary sm");
  card.append(opts, h("div", { class: "ask-own" }, own, ok));
  return card;
}

function updateChatState() {
  const e = CHAT.els; if (!e) return;
  const busy = CHAT.state === "thinking", asking = CHAT.state === "asking";
  e.titleEl.textContent = CHAT.title || (CHAT.id ? "Nowa rozmowa" : "Nowa rozmowa");
  e.sendBtn.disabled = busy;
  e.stopBtn.hidden = !(busy || asking);
  if (e.cmdBtn) e.cmdBtn.hidden = !CHAT.id;
  e.status.textContent = busy ? "Claude pisze…" : asking ? "Claude czeka na Twoją odpowiedź — kliknij albo napisz poniżej" : "Enter — wyślij · Shift+Enter — nowa linia";
  e.input.placeholder = asking ? "Twoja odpowiedź…" : `Napisz do Claude o zajęciach „${kindName(CHAT.sid, CHAT.kind)}”…`;
}

async function sendChat() {
  const e = CHAT.els; const text = e.input.value.trim();
  if (!text || CHAT.state === "thinking") return;
  e.input.value = ""; e.input.style.height = "auto";
  try {
    if (!CHAT.id) {
      const c = await api("/api/chat", "POST", { subject: CHAT.sid, kind: CHAT.kind, notes: CHAT.notes });
      await api(`/api/chat/${c.id}/send`, "POST", { text });
      go(`#rozmowa/${CHAT.sid}/${CHAT.kind}/${c.id}`);
      return;
    }
    await api(`/api/chat/${CHAT.id}/send`, "POST", { text });
  } catch (err) { e.input.value = text; }
}

// ---------------------------------------------------------------- CMD w panelu (xterm.js ↔ terminal.py)
let XTERM = null;
function loadXterm() {
  const load = (tag, attrs) => new Promise((ok, err) => { const el = document.createElement(tag); Object.assign(el, attrs); el.onload = ok; el.onerror = err; document.head.append(el); });
  XTERM = XTERM || Promise.all([load("link", { rel: "stylesheet", href: "/static/xterm/xterm.css" }), load("script", { src: "/static/xterm/xterm.js" })])
    .then(() => load("script", { src: "/static/xterm/addon-fit.js" }));
  return XTERM;
}

function termPane(s, sid, kind) {
  const screen = h("div", { class: "term-screen" });
  const phase = h("span", { class: "term-phase" }, "uruchamiam…");
  const who = aiName();
  const restart = btn(`Uruchom ${who}`, () => CHAT.id && api(`/api/chat/${CHAT.id}/term/restart`, "POST"), "ghost sm", "refresh",
    { title: `${who} z tą rozmową od nowa w tym CMD (np. po /exit)` });
  const bar = h("div", { class: "con-bar" }, icon("terminal"), h("span", { class: "grow con-title" }, `${isGemini() ? "Gemini (Antigravity CLI)" : "Claude Code"} — ${s.name} · ${kindName(sid, kind)}`), phase, restart);
  return { root: h("div", { class: "con" }, bar, screen), bar, screen, phase, restart, cid: null, term: null, es: null, ro: null };
}

async function newTermChat(sid, kind) {
  try {
    const c = await api("/api/chat", "POST", { subject: sid, kind, notes: CHAT.notes });
    if (CHAT.sid !== sid || CHAT.kind !== kind || CHAT.id) return;
    CHAT.id = c.id;
    history.replaceState(null, "", `#rozmowa/${sid}/${kind}/${c.id}`);
    rendered.key = location.hash.slice(1);  // panel.js: to ten sam widok, bez przerysowania
    openStream(c.id);
    startTerm(c.id);
  } catch { /* api pokazało błąd */ }
}

function setTermPhase(T, ph) {
  const gem = isGemini();  // faza "claude" = AI pracuje w CMD (u Gemini to agy)
  T.phase.textContent = ph === "claude" ? (gem ? "Gemini" : "Claude Code") : ph === "cmd" ? `CMD (${gem ? "Gemini" : "Claude"} zamknięty)` : "zamknięty";
  T.phase.className = "term-phase " + (ph || "off");
  T.restart.hidden = ph === "claude";
}

async function startTerm(cid) {
  const T = CHAT.els && CHAT.els.term;
  if (!T || T.cid) return;
  T.cid = cid;
  try { await loadXterm(); } catch { T.phase.textContent = "nie udało się wczytać CMD"; return; }
  if (CHAT.els.term !== T) return;  // użytkownik zdążył przejść gdzie indziej
  const term = new Terminal({ cursorBlink: true, fontFamily: '"Cascadia Mono", Consolas, "Courier New", monospace', fontSize: 13,
    scrollback: 5000, theme: { background: "#0c0c0c", foreground: "#cccccc", cursor: "#ffffff", selectionBackground: "#264f78" } });
  const fit = new FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open(T.screen);
  T.term = term;
  try { fit.fit(); } catch { /* panel jeszcze bez rozmiaru */ }

  // klawisze → CMD (po kolei, bez gubienia przy szybkim pisaniu)
  let pending = "", sending = false;
  const flush = async () => {
    if (sending) return; sending = true;
    while (pending) {
      const data = pending; pending = "";
      try { await fetch(`/api/chat/${cid}/term/input`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ data }) }); } catch { /* następne spróbuje */ }
    }
    sending = false;
  };
  // Odtwarzany zapis ekranu zawiera zapytania programu do terminala (np. „jaki to terminal?”). xterm odpowiada na nie
  // przez onData — te odpowiedzi dostał już program przy pierwszym wyświetleniu, więc przy odtwarzaniu nie idą do CMD.
  let replaying = false;
  term.onData((d) => { if (replaying) return; pending += d; flush(); });
  term.attachCustomKeyEventHandler((e) => {
    if (e.type !== "keydown" || !e.ctrlKey) return true;
    const k = e.key.toLowerCase();
    if (k === "c" && term.hasSelection()) { navigator.clipboard.writeText(term.getSelection()); term.clearSelection(); return false; }  // jak w Windows Terminal
    if (k === "v") return false;  // wklejanie robi przeglądarka (zdarzenie paste → xterm)
    return true;
  });
  let rt = 0;
  term.onResize(({ rows, cols }) => { clearTimeout(rt); rt = setTimeout(() => fetch(`/api/chat/${cid}/term/resize`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ rows, cols }) }).catch(() => {}), 120); });
  T.ro = new ResizeObserver(() => { try { fit.fit(); } catch { /* ukryty */ } });
  T.ro.observe(T.screen);

  try { await api(`/api/chat/${cid}/term/start`, "POST", { rows: term.rows, cols: term.cols }); } catch { setTermPhase(T, ""); return; }
  if (CHAT.els.term !== T) return;
  const es = new EventSource(`/api/chat/${cid}/term/events`);
  T.es = es;
  es.onmessage = (e) => {
    let ev; try { ev = JSON.parse(e.data); } catch { return; }
    if (ev.type === "replay") { term.reset(); replaying = true; term.write(ev.data, () => { replaying = false; }); setTermPhase(T, ev.phase); }
    else if (ev.type === "out") term.write(ev.data);
    else if (ev.type === "phase") setTermPhase(T, ev.phase);
  };
  if (CHAT.mode === "console") term.focus();
}

function closeTermView() {
  const T = CHAT.els && CHAT.els.term;
  if (!T) return;
  if (T.es) T.es.close();
  if (T.ro) T.ro.disconnect();
  if (T.term) T.term.dispose();
  CHAT.els.term = null;  // CMD działa dalej na serwerze — po powrocie ekran się odtworzy
}

// „Zrób lekcję” w rozmowie: sam skill lekcji (domyślnie /teach) + ewentualny tekst z pola wiadomości
function chatLesson() {
  if (CHAT.state === "thinking") return;
  let cmd = ((S.data.settings || {}).lesson_command || "/teach").trim();
  if (!cmd.startsWith("/")) cmd = "/" + cmd;
  const e = CHAT.els;
  e.input.value = `${cmd} ${e.input.value.trim()}`.trim();
  sendChat();
}

async function pinChat(body) {
  try { await api(`/api/chat/${CHAT.id}/pin`, "POST", body); toast("Zapisano w notatkach"); } catch (e) { /* api pokazuje błąd */ }
}

async function chatToCmd() {
  if (!CHAT.id) return;
  if (CHAT.state !== "idle" && !(await ask("Przenieść do CMD?", "Claude jeszcze pracuje — przerwę to i otworzę tę rozmowę w oknie konsoli.", "Przenieś"))) return;
  try { await api(`/api/chat/${CHAT.id}/cmd`, "POST"); toast("Otwarto w oknie CMD"); } catch (e) { /* api pokazuje błąd */ }
}

// Notatki dla Claude (KONTEKST.md w folderze zajęć) — podgląd i edycja
async function notesDialog(sid, kind) {
  const r = await api(`/api/class/${sid}/${kind}/notes`);
  const ta = h("textarea", { rows: 16, style: "width:100%;font-family:var(--mono, monospace);font-size:13px",
    placeholder: "Jeszcze pusto. Notatki dopisują się same, gdy odpowiesz Claude na pytanie o termin, zakres czy cele — albo klikniesz „do notatek” przy wiadomości." }, r.text || "");
  modal(h("h2", {}, `Notatki dla Claude · ${subjName(sid)} · ${kindName(sid, kind)}`),
    h("p", { class: "small muted" }, `Plik ${r.file} w folderze zajęć. Dostaje go każda szybka lekcja i rozmowa z zaznaczonym „Dołącz notatki”. Nowszy wpis o tym samym nagłówku (## …) zastępuje starszy.`),
    ta,
    acts(btn("Anuluj", closeModal, "ghost"), btn("Zapisz", async () => { await api(`/api/class/${sid}/${kind}/notes`, "POST", { text: ta.value }); closeModal(); toast("Zapisano"); }, "primary", "check")));
}

async function chatListDialog(sid, kind) {
  const r = await api(`/api/chat?subject=${encodeURIComponent(sid)}&kind=${encodeURIComponent(kind)}`);
  const proj = isGemini() ? "gemini" : "claude";
  const rows = r.chats.map((c) => h("button", { type: "button", class: "chat-row" + (c.id === CHAT.id ? " on" : ""), onclick: () => { closeModal(); go(`#rozmowa/${sid}/${kind}/${c.id}`); } },
    icon(c.state !== "idle" ? "loader" : "chat", c.state !== "idle" ? "spin" : ""),
    h("span", { class: "grow" }, h("b", {}, c.title), h("span", { class: "small muted" }, `${fmtTs(c.updated)} · ${(c.provider || "claude") === "gemini" ? "rozmowa w CMD" : plural(c.count, "wiadomość", "wiadomości", "wiadomości")}`)),
    (c.provider || "claude") !== proj ? h("span", { class: "pill", title: "Rozmowa z innym AI niż teraz używa projekt — tylko do odczytu" }, (c.provider || "claude") === "gemini" ? "Gemini" : "Claude") : null));
  modal(h("h2", {}, `Rozmowy · ${subjName(sid)} · ${kindName(sid, kind)}`),
    rows.length ? h("div", { class: "chat-list" }, rows) : emptyBox("chat", "Jeszcze nie ma rozmów."),
    acts(btn("Zamknij", closeModal, "ghost"), btn("Nowa rozmowa", () => { closeModal(); go(`#rozmowa/${sid}/${kind}`); }, "primary", "plus")));
}
