/* StudyFlow — rozmowa z Claude w aplikacji (dymki). Serwer: studyflow/chat.py, zdarzenia na żywo przez SSE.
   Ładowany przed panel.js: korzysta z jego pomocników (h, api, icon, btn…) dopiero przy wywołaniu. */
"use strict";

const CHAT = { id: null, es: null, msgs: [], state: "idle", sid: null, kind: null, title: "", els: null, mode: "chat",
  hist: [], histI: 0, conHidden: new Set() };
// Ustawienia → Claude → „Wygląd rozmowy”: dymki | dymki + konsola obok | sama konsola (ta sama rozmowa, ten sam proces)
const CHAT_VIEWS = { chat: "Okno czatu (dymki)", split: "Czat i konsola obok siebie", console: "Sama konsola (jak CMD)" };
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
  if (CHAT.id && !location.hash.startsWith(`#rozmowa/${CHAT.sid}/${CHAT.kind}/${CHAT.id}`)) { closeChatStream(); CHAT.id = null; }
});

function viewChat(r) {
  const [sid, kind, cid] = r.args;
  const s = subj(sid);
  if (!s || !kindsOf(sid).includes(kind)) return h("div", { class: "page" }, emptyBox("chat", "Nie ma takich zajęć.", btn("Wróć", () => go("#przedmioty"))));
  closeChatStream();
  const mode = CHAT_VIEWS[(S.data.settings || {}).chat_view] ? S.data.settings.chat_view : "chat";
  Object.assign(CHAT, { id: cid || null, sid, kind, msgs: [], state: "idle", title: "", notes: true, mode, conHidden: new Set() });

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
  const cmdBtn = (S.data.settings || {}).chat_cmd !== false
    ? btn("Przejdź do CMD", () => chatToCmd(), "ghost sm", "terminal", { title: "Ta sama rozmowa w oknie konsoli — Claude pamięta wszystko" }) : null;
  const compose = h("div", { class: "chat-compose" }, h("div", { class: "chat-box" }, input, sendBtn), h("div", { class: "chat-foot" }, status, h("div", { class: "row" }, notesLbl, stopBtn)));
  const con = mode !== "chat" ? consoleEl(s, sid, kind) : null;
  if (mode === "console") con.bar.append(notesLbl, stopBtn);  // bez okna czatu te przełączniki są na pasku konsoli
  CHAT.els = { list, scroll, input, sendBtn, stopBtn, status, titleEl, notesBox, cmdBtn, con };

  const autosize = () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 220) + "px"; };
  input.addEventListener("input", () => { autosize(); if (con) { con.input.value = input.value; con.autosize(); } });
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendChat(); } });
  sendBtn.addEventListener("click", sendChat);

  const menu = (e) => {
    const items = [
      ["phone", "Otwórz na telefonie (Remote Control)", "Stara rozmowa w oknie terminala — widoczna też w aplikacji Claude na telefonie.", () => { closeModal(); openTerminal(sid, kind); }],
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

  const head = h("div", { class: "chat-head" },
    iconBtn("back", "Wróć do przedmiotu", () => go(`#przedmiot/${sid}/${kind}`)),
    h("div", { class: "badge", style: { background: s.color } }, s.name.charAt(0).toUpperCase()),
    h("div", { class: "grow chat-title" }, h("b", {}, `${s.name} · ${kindName(sid, kind)}`), titleEl),
    btn("Zrób lekcję", chatLesson, "sm", "sparkles", { title: "Wysyła do Claude sam skill lekcji (Ustawienia → Claude), z tym, co wpisałeś w polu wiadomości" }),
    btn("Notatki", () => notesDialog(sid, kind), "ghost sm", "pin", { title: "Twoje notatki dla Claude (KONTEKST.md)" }),
    cmdBtn,
    btn("Rozmowy", () => chatListDialog(sid, kind), "ghost sm", "chat"),
    btn("Nowa", () => go(`#rozmowa/${sid}/${kind}`), "ghost sm", "plus", { title: "Nowa rozmowa" }),
    iconBtn("sliders", "Więcej", menu));

  const main = h("div", { class: "chat-main" }, scroll, compose);
  const page = h("div", { class: "page wide" }, h("div", { class: "chat" }, head,
    h("div", { class: `chat-body ${mode}` }, mode !== "console" ? main : null, con ? con.root : null)));
  if (cid) {
    list.append(h("div", { class: "chat-loading" }, icon("loader", "spin"), "Wczytuję rozmowę…"));
    openStream(cid);
  } else {
    renderEmpty();
  }
  updateChatState();
  setTimeout(() => (mode === "console" ? con.input : input).focus(), 50);
  return page;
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
      CHAT.msgs = ev.chat.messages || []; CHAT.state = ev.chat.state; CHAT.title = ev.chat.title;
      CHAT.notes = ev.chat.notes !== false; CHAT.els.notesBox.checked = CHAT.notes;
      const { list, con } = CHAT.els; list.replaceChildren();
      if (!CHAT.msgs.length) renderEmpty(); else for (const m of CHAT.msgs) list.append(msgEl(m));
      if (con) { con.out.replaceChildren(); for (const m of CHAT.msgs) if (!CHAT.conHidden.has(m.id)) con.out.append(conMsgEl(m)); }
      updateChatState(); scrollChat(true); scrollCon(true);
    } else if (ev.type === "msg") {
      upsertMsg(ev.msg);
    } else if (ev.type === "state") {
      CHAT.state = ev.state; CHAT.title = ev.title || CHAT.title; updateChatState();
    }
  };
  es.onerror = () => { if (CHAT.es === es && es.readyState === EventSource.CLOSED) { CHAT.es = null; setTimeout(() => CHAT.id === cid && openStream(cid), 2000); } };
}

function upsertMsg(m) {
  const { list, con } = CHAT.els;
  if (con && !CHAT.conHidden.has(m.id)) {
    const nearC = conNearBottom();
    const old = con.out.querySelector(`[data-mid="${m.id}"]`);
    const el = conMsgEl(m);
    if (old) old.replaceWith(el); else con.out.append(el);
    if (nearC || m.role === "user") scrollCon();
  }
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
  if (e.con) {
    e.con.prompt.textContent = asking ? "?" : ">";
    e.con.input.placeholder = asking ? "numer odpowiedzi albo własna odpowiedź" : "";
  }
}

// Szkic wiadomości jest wspólny dla okna czatu i konsoli (w widoku „obok siebie” widać go po obu stronach)
function setDraft(text) {
  const e = CHAT.els;
  e.input.value = text; e.input.style.height = "auto";
  if (e.con) { e.con.input.value = text; e.con.autosize(); }
}

async function sendChat(arg) {
  const e = CHAT.els; const text = (typeof arg === "string" ? arg : e.input.value).trim();
  if (!text || CHAT.state === "thinking") return;
  setDraft("");
  try {
    if (!CHAT.id) {
      const c = await api("/api/chat", "POST", { subject: CHAT.sid, kind: CHAT.kind, notes: CHAT.notes });
      await api(`/api/chat/${c.id}/send`, "POST", { text });
      go(`#rozmowa/${CHAT.sid}/${CHAT.kind}/${c.id}`);
      return;
    }
    await api(`/api/chat/${CHAT.id}/send`, "POST", { text });
  } catch (err) { setDraft(text); }
}

// ---------------------------------------------------------------- konsola (czarne okno jak CMD)
// To ta sama rozmowa co w dymkach, tylko pokazana surowo: polecenie startu Claude, dokładnie wysłany tekst (z notatkami),
// narzędzia, odpowiedzi, pytania z numerami. Pisać można w obu miejscach — wynik widać w obu.
function consoleEl(s, sid, kind) {
  const out = h("div", { class: "con-out", role: "log", "aria-live": "polite" });
  const prompt = h("span", { class: "con-prompt" }, ">");
  const input = h("textarea", { rows: 1, spellcheck: "false", "aria-label": "Polecenie dla Claude" });
  const autosize = () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 160) + "px"; };
  const bar = h("div", { class: "con-bar" }, icon("terminal"), h("span", { class: "grow con-title" }, `Claude Code — ${s.name} · ${kindName(sid, kind)}`));
  const banner = h("div", { class: "con-banner" },
    h("div", {}, "StudyFlow · konsola Claude Code"),
    h("div", { class: "con-dim" }, "Ta sama rozmowa co w oknie czatu: widać tu dokładnie, co idzie do Claude i co wraca."),
    h("div", { class: "con-dim" }, "Enter — wyślij · Shift+Enter — nowa linia · ↑↓ — poprzednie · Ctrl+C — przerwij · cls — wyczyść ekran"));
  const scroller = h("div", { class: "con-scroll" }, banner, out, h("div", { class: "con-in" }, prompt, input));
  const root = h("div", { class: "con", tabindex: "-1" }, bar, scroller);

  input.addEventListener("input", () => { autosize(); CHAT.els.input.value = input.value; });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); conSubmit(); return; }
    if ((e.key === "ArrowUp" || e.key === "ArrowDown") && !input.value.includes("\n") && CHAT.hist.length) {
      e.preventDefault();
      CHAT.histI = Math.max(0, Math.min(CHAT.hist.length, CHAT.histI + (e.key === "ArrowUp" ? -1 : 1)));
      setDraft(CHAT.hist[CHAT.histI] || "");
    }
  });
  root.addEventListener("keydown", (e) => {  // Ctrl+C: z zaznaczeniem kopiuje, bez — przerywa Claude (jak w CMD)
    if (!(e.ctrlKey && (e.key === "c" || e.key === "C"))) return;
    const sel = String(window.getSelection() || "") || (input.selectionStart !== input.selectionEnd);
    if (sel) return;
    e.preventDefault();
    if (CHAT.id && CHAT.state !== "idle") api(`/api/chat/${CHAT.id}/stop`, "POST");
    else setDraft("");
  });
  scroller.addEventListener("click", () => { if (!String(window.getSelection() || "")) input.focus(); });
  return { root, bar, out, scroller, input, prompt, autosize };
}

function conSubmit() {
  const con = CHAT.els.con; let text = con.input.value;
  if (!text.trim()) return;
  if (/^\s*cls\s*$/i.test(text)) {  // jak w CMD: czyści tylko ekran, rozmowa zostaje
    for (const m of CHAT.msgs) CHAT.conHidden.add(m.id);
    con.out.replaceChildren(); setDraft(""); return;
  }
  CHAT.hist.push(text); CHAT.histI = CHAT.hist.length;
  if (CHAT.state === "asking") text = askByNumber(text);
  sendChat(text);
}

// W konsoli odpowiedź na pytanie Claude można podać numerem opcji („2”, przy wielokrotnym wyborze „1,3”)
function askByNumber(text) {
  const p = CHAT.msgs.flatMap((m) => m.parts || []).filter((x) => x.type === "ask" && x.answer == null).pop();
  if (!p || !/^\s*\d+(\s*[,; ]\s*\d+)*\s*$/.test(text)) return text;
  const nums = text.match(/\d+/g).map(Number);
  if (nums.some((n) => n < 1 || n > (p.options || []).length) || (!p.multi && nums.length > 1)) return text;
  return nums.map((n) => p.options[n - 1]).join(", ");
}

const conNearBottom = () => { const s = CHAT.els.con.scroller; return s.scrollHeight - s.scrollTop - s.clientHeight < 80; };
const scrollCon = () => { const c = CHAT.els && CHAT.els.con; if (c) requestAnimationFrame(() => { c.scroller.scrollTop = c.scroller.scrollHeight; }); };
const fmtSec = (ms) => (ms >= 60000 ? `${Math.floor(ms / 60000)} min ${Math.round((ms % 60000) / 1000)} s` : `${(ms / 1000).toFixed(1).replace(".", ",")} s`);

function conMsgEl(m) {
  const el = h("div", { class: "con-msg", "data-mid": m.id });
  const line = (cls, ...kids) => h("div", { class: "con-l " + cls }, ...kids);
  if (m.role === "user") {
    if (m.start) el.append(line("cmd", h("span", { class: "con-dim" }, `${m.start.cwd}>`), m.start.cmd));
    const extra = m.sent ? (m.sent.endsWith(m.text) ? m.sent.slice(0, -m.text.length) : m.sent + "\n") : "";
    if (extra) el.append(line("con-dim", h("span", { class: "con-tag" }, "+ dołączone do wiadomości (notatki KONTEKST.md):"), "\n" + extra.trimEnd()));
    el.append(line("user", h("span", { class: "con-p" }, "> "), m.text));
    return el;
  }
  for (const p of m.parts || []) {
    if (p.type === "text" && p.text.trim()) el.append(line("text", h("span", { class: "con-dot" }, "● "), p.text.trim()));
    else if (p.type === "tool") {
      el.append(line("tool " + (p.status || ""), h("span", { class: "con-dot" }, "● "), h("b", {}, p.name), `(${p.target || ""})`),
        line("con-dim", "  ⎿  " + (p.status === "running" ? "…" : p.status === "error" ? "nie wyszło" : "gotowe")));
    } else if (p.type === "ask") {
      el.append(line("ask", "? " + p.question), ...(p.options || []).map((o, i) => line("ask-o", `  [${i + 1}] ${o}`)));
      if (p.answer != null) el.append(line(p.cancelled ? "con-dim" : "ans", p.cancelled ? "  (bez odpowiedzi)" : `  → ${p.answer}`));
      else el.append(line("con-dim", p.multi ? "  Wpisz numery (np. 1,3) albo własną odpowiedź i naciśnij Enter" : "  Wpisz numer albo własną odpowiedź i naciśnij Enter"));
    }
  }
  const waiting = (m.parts || []).some((p) => p.type === "ask" && p.answer == null);
  if (!m.done && CHAT.state !== "idle" && !waiting) el.append(line("con-dim", h("span", { class: "con-spin" }), " Claude pracuje… (Ctrl+C — przerwij)"));
  if (m.error) el.append(line("err", "✗ " + m.error));
  if (m.note) el.append(line("con-dim", "# " + m.note));
  if (m.done && m.stats && m.stats.ms) el.append(line("con-dim", `✓ ${fmtSec(m.stats.ms)}${m.stats.turns ? ` · ${plural(m.stats.turns, "krok", "kroki", "kroków")}` : ""}`));
  return el;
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
  const rows = r.chats.map((c) => h("button", { type: "button", class: "chat-row" + (c.id === CHAT.id ? " on" : ""), onclick: () => { closeModal(); go(`#rozmowa/${sid}/${kind}/${c.id}`); } },
    icon(c.state !== "idle" ? "loader" : "chat", c.state !== "idle" ? "spin" : ""),
    h("span", { class: "grow" }, h("b", {}, c.title), h("span", { class: "small muted" }, `${fmtTs(c.updated)} · ${plural(c.count, "wiadomość", "wiadomości", "wiadomości")}`))));
  modal(h("h2", {}, `Rozmowy · ${subjName(sid)} · ${kindName(sid, kind)}`),
    rows.length ? h("div", { class: "chat-list" }, rows) : emptyBox("chat", "Jeszcze nie ma rozmów."),
    acts(btn("Zamknij", closeModal, "ghost"), btn("Nowa rozmowa", () => { closeModal(); go(`#rozmowa/${sid}/${kind}`); }, "primary", "plus")));
}
