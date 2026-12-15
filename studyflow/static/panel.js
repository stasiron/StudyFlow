/* StudyFlow — interfejs aplikacji. Bez frameworków: stan z /api/state co 2 s, widoki wg adresu (#dzis, #przedmiot/fizyka/wyklad…). */
"use strict";

let S = null;            // stan z serwera
let ENGINE = null;       // status rozpoznawania mowy
let CLAUDE = null;       // status Claude Code
let AI = null;           // Ustawienia → AI: dostawca projektu (Claude/Gemini), stan agy, modele Gemini
const classCache = {};   // dane zajęć (lekcje, daty) dla widoku przedmiotu
let rendered = { key: null, sig: null };
let anchorHold = 0;
let weekOffset = 0;      // przewijanie tygodni w planie

const WEEKDAYS = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"];
const WD_SHORT = ["Pon", "Wt", "Śr", "Czw", "Pt", "Sob", "Nd"];
const MONTHS = ["sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru"];
const MODEL_LABELS = {
  "large-v3": "Najdokładniejszy — trudna akustyka i akcenty (zalecany)",
  "large-v3-turbo": "Szybki i bardzo dokładny",
  "medium": "Zrównoważony",
  "small": "Szybki — dla słabszych komputerów",
  "tiny": "Błyskawiczny — najniższa jakość",
};
const STATUS = {
  unassigned: ["do przypisania", "warn", "alert"], ready: ["czeka na transkrypcję", "", "clock"],
  queued: ["w kolejce", "acc", "clock"], transcribing: ["transkrypcja…", "acc", "loader"],
  done: ["tekst gotowy", "ok", "check"], error: ["błąd", "bad", "alert"],
};
const JOB_KIND = { transcribe: ["Transkrypcja", "mic"], lesson: ["Claude robi lekcje", "sparkles"], engine: ["Instalacja", "cpu"], download: ["Pobieranie modelu", "inbox"] };
// Dostawca AI projektu (ai.py): „Claude” albo „Gemini” w napisach; przy Claude teksty jak dotąd
const isGemini = () => ((S.data && S.data.settings) || {}).ai_provider === "gemini";
const aiName = () => (isGemini() ? "Gemini" : "Claude");
const aiQuota = () => (isGemini() ? "Korzysta z limitu Twojego konta Google (Antigravity CLI)." : "Korzysta z limitu Twojej subskrypcji Claude.");
const jobLabel = (j) => (j.kind === "lesson" && (j.meta || {}).provider === "gemini" ? ["Gemini robi lekcje", "sparkles"] : JOB_KIND[j.kind] || ["Zadanie", "info"]);

// ---------------------------------------------------------------- ikony
const ICONS = {
  home: '<path d="M3.5 10.5 12 3.5l8.5 7V19a1.5 1.5 0 0 1-1.5 1.5h-4.5V15h-5v5.5H5A1.5 1.5 0 0 1 3.5 19z"/>',
  book: '<path d="M5 4.5A1.5 1.5 0 0 1 6.5 3H19v15H6.5A1.5 1.5 0 0 0 5 19.5z"/><path d="M5 19.5A1.5 1.5 0 0 0 6.5 21H19v-3M9 7h6"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M9 21h6"/>',
  calendar: '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
  open: '<path d="M2.5 5.5h6A3.5 3.5 0 0 1 12 9v11a2.5 2.5 0 0 0-2.5-2.5h-7z"/><path d="M21.5 5.5h-6A3.5 3.5 0 0 0 12 9v11a2.5 2.5 0 0 1 2.5-2.5h7z"/>',
  phone: '<rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M11 18h2"/>',
  sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  folder: '<path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H9l2 2.5h7.5A2.5 2.5 0 0 1 21 10v7.5a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 17.5z"/>',
  chat: '<path d="M20.5 12a8.5 8.5 0 0 1-12.3 7.6l-4.7.9 1-4.3A8.5 8.5 0 1 1 20.5 12z"/>',
  sparkles: '<path d="M11 3.5l1.7 4.6 4.6 1.7-4.6 1.7-1.7 4.6-1.7-4.6-4.6-1.7 4.6-1.7z"/><path d="M18.5 14.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/>',
  doc: '<path d="M14 3H7.5A2.5 2.5 0 0 0 5 5.5v13A2.5 2.5 0 0 0 7.5 21h9a2.5 2.5 0 0 0 2.5-2.5V8z"/><path d="M14 3v5h5M9 13h6M9 16.5h4"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12.5A1.5 1.5 0 0 0 8.5 21h7a1.5 1.5 0 0 0 1.5-1.5L18 7M9 7V4.5A1.5 1.5 0 0 1 10.5 3h3A1.5 1.5 0 0 1 15 4.5V7"/>',
  refresh: '<path d="M20 12a8 8 0 1 1-2.6-5.9M20 4v5h-5"/>',
  edit: '<path d="M4 20h4L19.5 8.5a2.1 2.1 0 0 0-3-3L5 17z"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  inbox: '<path d="M12 3v11M7.5 9.5 12 14l4.5-4.5"/><path d="M3.5 14.5v3A2.5 2.5 0 0 0 6 20h12a2.5 2.5 0 0 0 2.5-2.5v-3"/>',
  back: '<path d="M19 12H5M11 18l-6-6 6-6"/>',
  chev: '<path d="M9 6l6 6-6 6"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  alert: '<circle cx="12" cy="12" r="8.5"/><path d="M12 8v4.5M12 16v.5"/>',
  layers: '<path d="M12 3.5 3 8l9 4.5L21 8z"/><path d="M3 12.5l9 4.5 9-4.5M3 16.5l9 4.5 9-4.5"/>',
  cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2.5v3M15 2.5v3M9 18.5v3M15 18.5v3M2.5 9h3M2.5 15h3M18.5 9h3M18.5 15h3"/>',
  users: '<circle cx="9" cy="8.5" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 5a3.5 3.5 0 0 1 0 7M18 14.5a6.5 6.5 0 0 1 3.5 5.5"/>',
  lang: '<path d="M4 5h9M8.5 3v2M6 5c.5 3 2.5 5.5 5.5 7M11 5c-.5 3-2.6 6-6.5 8"/><path d="M13 21l4-9 4 9M14.5 18h5"/>',
  loader: '<path d="M12 3a9 9 0 1 0 9 9"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9M18 14v4.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 4 18.5v-11A1.5 1.5 0 0 1 5.5 6H10"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8v.5"/>',
  image: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="10" r="1.8"/><path d="M20.5 16l-5-5-9 8.5"/>',
  play: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M10 9v6l5-3z"/>',
  grid: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M3.5 10h17M3.5 15h17M10 4.5v15"/>',
  slides: '<rect x="3.5" y="4" width="17" height="12" rx="1.5"/><path d="M12 16v4M8.5 20h7M7.5 12.5l3-3 2.5 2 3.5-3.5"/>',
  archive: '<rect x="3.5" y="4" width="17" height="5" rx="1.2"/><path d="M5 9v9.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V9M10 13h4"/>',
  download: '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5"/><path d="M4 15v3.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V15"/>',
  move: '<path d="M3.5 7.5A1.5 1.5 0 0 1 5 6h4l2 2h8a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z"/><path d="M9.5 13.5h6M13 11l2.5 2.5L13 16"/>',
  send: '<path d="M12 19V5M5.5 11.5 12 5l6.5 6.5"/>',
  pin: '<path d="M9 3.5h6M10 3.5v6l-3.5 4h11L14 9.5v-6M12 13.5V21"/>',
  terminal: '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M7 9.5l3 2.5-3 2.5M12.5 15H17"/>',
  qr: '<rect x="3.5" y="3.5" width="6.5" height="6.5" rx="1"/><rect x="14" y="3.5" width="6.5" height="6.5" rx="1"/><rect x="3.5" y="14" width="6.5" height="6.5" rx="1"/><path d="M14 14h2.5v2.5H14zM18 18h2.5v2.5H18zM18 14h2.5M14 18v2.5h2"/>',
  upload: '<path d="M12 16V4M7.5 8.5 12 4l4.5 4.5"/><path d="M4 15v3.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V15"/>',
};
function icon(name, cls) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("class", "i" + (cls ? " " + cls : ""));
  s.innerHTML = ICONS[name] || "";
  return s;
}

// ---------------------------------------------------------------- narzędzia
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") { for (const [sk, sv] of Object.entries(v)) sk.startsWith("--") ? el.style.setProperty(sk, sv) : (el.style[sk] = sv); }
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const btn = (label, onclick, cls = "", ic = null, attrs = {}) => h("button", { type: "button", class: "btn " + cls, onclick, ...attrs }, ic ? icon(ic) : null, label);
const iconBtn = (ic, title, onclick, cls = "") => h("button", { type: "button", class: "btn ghost icon sm " + cls, title, "aria-label": title, onclick }, icon(ic));

async function api(path, method = "GET", body) {
  const opt = { method, headers: {} };
  if (body instanceof FormData) opt.body = body;
  else if (body !== undefined) { opt.body = JSON.stringify(body); opt.headers["Content-Type"] = "application/json"; }
  const r = await fetch(path, opt);
  const txt = await r.text();
  let data; try { data = txt ? JSON.parse(txt) : {}; } catch { data = { detail: txt }; }
  if (!r.ok) { toast(data.detail || r.statusText); throw new Error(data.detail); }
  return data;
}
function toast(msg, ms = 4000) {
  const t = document.getElementById("toast");
  t.textContent = msg; t.hidden = false;
  t.style.animation = "none"; void t.offsetWidth; t.style.animation = "";
  clearTimeout(t._h); t._h = setTimeout(() => (t.hidden = true), ms);
}
const subj = (id) => S.data.subjects.find((s) => s.id === id);
const subjName = (id) => (subj(id) || { name: id || "?" }).name;
// semestry: przedmioty w archiwum zostają w danych (lekcje i pliki), ale nie ma ich w listach
const activeSubjects = () => S.data.subjects.filter((s) => !s.archived);
const inCurSem = (e) => !e.semester || e.semester === (S.data.semester.code || "");
const curSchedule = () => S.data.schedule.filter(inCurSem);
const SEM_KINDS = { Z: "zimowy", L: "letni" };
const REPEATING = ["weekly", "odd", "even", "every_n", "monthly"];
const semOrder = (code) => { const m = /^([ZL])(\d+)$/.exec(code || ""); return m ? Number(m[2]) * 2 + (m[1] === "L" ? 1 : 0) : -1; };
// „Z1 · semestr zimowy” albo „Z1 · <własna nazwa>” (nazwa jest nieobowiązkowa) — jak store.semester_label
function semLabel(code) {
  const s = (S.data.semesters || []).find((x) => x.code === code) || (S.data.semester.code === code ? S.data.semester : { code });
  const name = (s.name || "").trim();
  if (!code || name.startsWith(code)) return name || code;
  return `${code} · ${name || "semestr " + SEM_KINDS[code[0]]}`;
}
function semCodeFields(code, prefix = "sem") {
  const m = /^([ZL])(\d+)$/.exec(code || "");
  return h("div", { class: "sem-code" },
    sel(prefix + "_kind", { "": "—", Z: "zimowy (Z)", L: "letni (L)" }, m ? m[1] : ""),
    h("input", { type: "number", name: prefix + "_num", min: 1, max: 9, value: m ? m[2] : 1, title: "Rok studiów" }));
}
const SEM_NAME_HINT = "opcjonalnie, np. Erasmus";
const semCodeOf = (d, prefix = "sem") => (d[prefix + "_kind"] ? d[prefix + "_kind"] + Math.max(1, Number(d[prefix + "_num"]) || 1) : "");
async function restoreSubject(s) {
  await api(`/api/subjects/${s.id}/archive`, "POST", { archived: false }); toast(`„${s.name}” znów jest wśród przedmiotów`); refresh();
}
const subjColor = (id) => (subj(id) || {}).color || "#8a8f99";
const pad = (n) => String(n).padStart(2, "0");
const isoDate = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const parseISO = (s) => new Date(s.slice(0, 10) + "T12:00:00");
const plDate = (s) => { const d = parseISO(s); return `${WEEKDAYS[(d.getDay() + 6) % 7]}, ${d.toLocaleDateString("pl-PL", { day: "numeric", month: "long" })}`; };
const longDate = (s) => parseISO(s).toLocaleDateString("pl-PL", { weekday: "long", day: "numeric", month: "long" });
const shortDate = (s) => { const d = parseISO(s); return `${d.getDate()} ${MONTHS[d.getMonth()]}`; };
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const fmtTime = (iso) => (iso ? iso.slice(11, 16) : "");
const fmtDur = (s) => { if (!s) return ""; s = Math.round(s); const m = Math.max(1, Math.round(s / 60)); return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`; };
// dokładny czas trwania: „45 s”, „3 min 12 s”, „1 h 5 min”
const fmtSecs = (s) => { if (s == null) return ""; s = Math.round(s); if (s < 60) return `${s} s`; const m = Math.floor(s / 60);
  return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min${s % 60 && m < 10 ? ` ${s % 60} s` : ""}`; };
const fmtTs = (ts) => { const d = new Date(ts * 1000); return `${d.getDate()} ${MONTHS[d.getMonth()]} ${pad(d.getHours())}:${pad(d.getMinutes())}`; };
// „Transkrypcja 3 min · czekało 1 min” — co trwało ile (z job.timings albo recording.timings)
function timingText(t, label) {
  if (!t || t.took == null) return "";
  return [`${label} ${fmtSecs(t.took)}`, t.wait >= 30 ? `czekało ${fmtSecs(t.wait)}` : null].filter(Boolean).join(" · ");
}
function phasesList(t) {
  const ph = (t && t.phases || []).filter((p) => p.secs >= 1);
  if (!ph.length) return null;
  return h("div", { class: "phases" }, ph.map((p) => h("div", { class: "ph" }, h("span", {}, p.name), h("span", { class: "grow dots" }), h("b", {}, fmtSecs(p.secs)))));
}
function daysUntil(dateStr) { return Math.round((parseISO(dateStr) - parseISO(S.today)) / 86400000); }
function countdown(dateStr) { const n = daysUntil(dateStr); return n < 0 ? "minęło" : n === 0 ? "dziś" : n === 1 ? "jutro" : n < 5 ? `za ${n} dni` : `za ${n} dni`; }
const plural = (n, one, few, many) => `${n} ${n === 1 ? one : (n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20)) ? few : many}`;
const readerHref = (path) => "#czytaj/" + path.split("/").map(encodeURIComponent).join("/");
// Strony nauki (lekcje od Claude, materiały HTML) mają własny origin: localhost zamiast 127.0.0.1 (app.access_check).
// Skrypt w lekcji nie sięga więc do API ani do okna panelu — rozmawia z panelem tylko przez postMessage (tytuł, ścieżka).
const CONTENT_ORIGIN = `${location.protocol}//localhost:${location.port}`;
const naukaUrl = (path) => `${CONTENT_ORIGIN}/nauka/` + path.split("/").map(encodeURIComponent).join("/");
const go = (hash) => { location.hash = hash; };
function sel(name, options, value, attrs = {}) {
  return h("select", { name, ...attrs }, Object.entries(options).map(([v, l]) => h("option", { value: v, selected: String(v) === String(value) }, l)));
}
const field = (label, input, cls = "", hint = null) => h("label", { class: "field " + cls }, label, input, hint ? h("span", { class: "hint" }, hint) : null);
const toggle = (name, checked, label, desc) => h("label", { class: "switch" }, h("input", { type: "checkbox", name, checked }), h("span", {}, label, desc ? h("span", { class: "d" }, desc) : null));
function formData(form) {
  const o = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    o[el.name] = el.type === "checkbox" ? el.checked : el.type === "number" ? Number(el.value) : el.value;
  }
  return o;
}
function subjectOptions(withEmpty) {
  const o = withEmpty ? { "": "— wybierz przedmiot —" } : {};
  for (const s of activeSubjects()) o[s.id] = s.name;
  return o;
}
function langSummary(s) {
  const st = S.data.settings;
  const cl = (s && s.class_language) || st.class_language, sl = (s && s.study_language) || st.study_language;
  const cls = { en: "po angielsku", pl: "po polsku", auto: "w różnych językach" }[cl] || cl;
  const stl = { en: "po angielsku", pl: "po polsku" }[sl] || sl;
  return `Zajęcia ${cls} · nauka ${stl}`;
}
function statusPill(r) {
  const [label, cls, ic] = STATUS[r.status] || [r.status, "", "info"];
  return h("span", { class: "pill " + cls, title: r.error || "" }, icon(ic, ic === "loader" ? "spin" : ""), label);
}

// ---------------------------------------------------------------- okna dialogowe
const modalEl = () => document.getElementById("modal");
function modal(...content) {
  const m = modalEl();
  m.classList.remove("help"); // szerokie okno tylko dla poradnika (helpDialog dokłada klasę sam)
  // puste elementy (warunkowe `x ? … : null`) pomijamy — replaceChildren wpisałby je jako tekst „null”
  document.getElementById("modal-body").replaceChildren(...content.flat().filter((x) => x != null && x !== false));
  if (!m.open) m.showModal();
  const first = m.querySelector("input:not([type=hidden]):not([type=checkbox]), textarea, select");
  if (first) setTimeout(() => first.focus(), 30);
}
const closeModal = () => modalEl().open && modalEl().close();
function ask(title, text, ok = "Tak", danger = false) {
  return new Promise((resolve) => {
    let done = false;
    const finish = (v) => { if (done) return; done = true; closeModal(); resolve(v); };
    modal(h("h2", {}, title), h("p", { class: "lead" }, text),
      h("div", { class: "acts" }, btn("Anuluj", () => finish(false), "ghost"), btn(ok, () => finish(true), danger ? "danger" : "primary")));
    modalEl().addEventListener("close", () => finish(false), { once: true });
  });
}
const acts = (...kids) => h("div", { class: "acts" }, ...kids);

// ---------------------------------------------------------------- nagłówki
function head(title, sub, tools = []) {
  return h("div", { class: "head" }, h("div", {}, h("h1", {}, title), sub ? h("p", { class: "sub" }, sub) : null), h("div", { class: "tools" }, tools));
}
const sec = (title, more) => h("h2", { class: "sec" }, title, more ? h("span", { class: "more" }, more) : null);
const emptyBox = (ic, text, action) => h("div", { class: "empty" }, icon(ic), h("div", {}, text), action ? h("div", { style: "margin-top:12px" }, action) : null);

// ================================================================= DZIŚ
function viewToday() {
  const hr = new Date().getHours();
  const greet = hr < 5 ? "Dobranoc" : hr < 18 ? "Dzień dobry" : "Dobry wieczór";
  const page = h("div", { class: "page" }, head(greet, cap(longDate(S.today)), [
    btn("Eksportuj układ stron", exportSite, "ghost", "download", { title: "Strony nauki bez nagrań, transkrypcji i materiałów — jeden plik ZIP do wrzucenia na serwer" }),
    btn("Zaktualizuj układ stron", publishDialog, "ghost", "upload", { title: "To samo, a potem commit i push do repozytorium GitHub" }),
    btn("Dodaj nagrania", () => go("#nagrania"), "", "inbox")]));
  if (!activeSubjects().length) page.append(welcome());
  const hol = (S.holidays || []).find((x) => x.date === S.today);
  if (hol) page.append(h("div", { class: "note warn", style: "margin-bottom:24px" }, icon("calendar"), h("div", {}, h("b", {}, `Dziś święto: ${hol.name}. `), "Zajęć z planu dziś nie ma.")));

  const left = h("div", {});
  left.append(...dayClasses(curSchedule().length > 0));
  const todos = todoItems();
  left.append(sec("Do zrobienia"), h("div", { class: "card flush" }, todos.length ? todos : emptyBox("check", "Wszystko na bieżąco.")));

  const right = h("div", {});
  right.append(sec("Czas nauki", h("a", { href: "#czytaj/index.html" }, "Strona nauki")), studyCard());
  right.append(sec("Nagrania z telefonu"), receiveCard());
  const upcoming = S.data.events.filter((e) => e.date >= S.today).sort((a, b) => (a.date + a.time).localeCompare(b.date + b.time)).slice(0, 5);
  right.append(sec("Nadchodzące terminy", h("a", { href: "#plan" }, "Wszystkie")), eventsCard(upcoming, "Brak zaplanowanych kolokwiów i egzaminów."));
  page.append(h("div", { class: "cols" }, left, right));
  return page;
}
// „Eksportuj / Zaktualizuj układ stron” — strona nauki do hostowania (publish.py)
const linkNote = (r) => [r.added_to_index ? `${plural(r.added_to_index, "strona dopisana", "strony dopisane", "stron dopisanych")} do spisu` : "",
  r.fixed_links ? `${plural(r.fixed_links, "link poprawiony", "linki poprawione", "linków poprawionych")}` : "",
  r.removed_links ? `${plural(r.removed_links, "link", "linki", "linków")} do plików spoza strony → zwykły tekst` : ""].filter(Boolean).map((x) => " · " + x).join("");
async function exportSite(ev) {
  const b = ev.currentTarget; b.disabled = true;
  try {
    const r = await api("/api/site/export", "POST");
    toast(`Gotowe: ${plural(r.pages, "strona", "strony", "stron")} w pliku ${r.path.split(/[\\/]/).pop()} (Pobrane)${linkNote(r)}`, 10000);
  } finally { b.disabled = false; }
}
function publishDialog() {
  const repo = S.site_repo || "";
  const form = h("form", { class: "stack" },
    field("Repozytorium GitHub", h("input", { name: "repo", value: repo, placeholder: "uzytkownik/repozytorium", required: true }), "",
      "Strony bez nagrań, transkrypcji i materiałów trafią tam jako commit (gałąź main). Repozytorium podłączone do Vercela opublikuje je samo."),
    h("p", { class: "small muted", id: "pub-status" }),
    acts(btn("Anuluj", closeModal, "ghost"), h("button", { type: "submit", class: "btn primary" }, icon("upload"), "Zaktualizuj")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const sub = form.querySelector("[type=submit]"), st = form.querySelector("#pub-status");
    sub.disabled = true; st.textContent = "Buduję strony i wysyłam do GitHuba…";
    try {
      const r = await api("/api/site/publish", "POST", { repo: formData(form).repo });
      closeModal(); refresh();
      toast(r.committed ? `Wysłano ${plural(r.pages, "stronę", "strony", "stron")} (commit ${r.commit})${linkNote(r)}` : `Bez zmian — GitHub ma już aktualną wersję (${r.commit})`, 10000);
    } catch (err) { st.textContent = err.message || "Nie udało się"; sub.disabled = false; }
  });
  modal(h("h2", {}, "Zaktualizuj układ stron"), form);
}
function welcome() {
  const step = (n, t, d) => h("div", {}, h("b", {}, n), h("h4", {}, t), h("p", {}, d));
  return h("div", { class: "card welcome", style: "margin-bottom:30px" },
    h("h3", {}, "Witaj w StudyFlow"),
    h("p", { class: "lead" }, "Nagrywasz zajęcia, a StudyFlow zamienia je w tekst i lekcje do nauki — uporządkowane według przedmiotów i dat."),
    h("div", { class: "steps" },
      step(1, "Dodaj przedmioty", "I godziny zajęć — wtedy aplikacja sama rozpozna, z jakich zajęć jest nagranie."),
      step(2, "Wyślij nagrania", "Z dyktafonu albo telefonu (np. przez LocalSend). Zostaną zamienione na tekst."),
      step(3, "Ucz się", "Claude przygotuje lekcje, ściągi i quizy. Rozmawiaj o materiale także na telefonie.")),
    h("div", { class: "row" }, btn("Dodaj pierwszy przedmiot", () => subjectDialog(null), "primary lg", "plus")));
}
// „Dzisiejsze zajęcia”: to, co trwa, i wszystko, co dziś jeszcze będzie — z przerwami między zajęciami.
// Gdy dziś nic już nie zostało: wszystkie zajęcia najbliższego kolejnego dnia (S.next_classes z serwera).
const clsMin = (hm) => { const [a, b] = String(hm || "0:0").split(":").map(Number); return a * 60 + (b || 0); };
const clsEndMin = (c) => (clsMin(c.end) > clsMin(c.start) ? clsMin(c.end) : clsMin(c.end) + 1440); // kończy się po północy
const nowMinOfDay = () => { const d = new Date(); return d.getHours() * 60 + d.getMinutes(); };
const fmtMinutes = (m) => (m >= 60 ? `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}` : `${m} min`);
const minToHM = (m) => `${pad(Math.floor(m / 60) % 24)}:${pad(m % 60)}`;
function dayClasses(hasPlan) {
  const now = nowMinOfDay(), today = S.today_classes;
  const left = today.filter((c) => clsEndMin(c) > now);
  const next = S.next_classes;
  let title, more, list, live = true, on = S.today;
  if (left.length) {
    title = "Dzisiejsze zajęcia";
    more = left.length < today.length ? `jeszcze ${left.length} z ${today.length}` : plural(left.length, "zajęcia", "zajęcia", "zajęć");
  } else if (next) {
    const n = daysUntil(next.date);
    title = n === 1 ? "Jutro" : cap(plDate(next.date));
    more = today.length ? "dziś już koniec zajęć" : "dziś bez zajęć";
    list = next.classes; live = false; on = next.date;
  } else {
    return [sec("Dzisiejsze zajęcia"), h("div", { class: "card flush" }, emptyBox("calendar",
      today.length ? "Dziś już koniec zajęć." : hasPlan ? "Dziś nie masz zajęć. Dobry dzień na powtórkę." : "Dodaj zajęcia do planu, a pojawią się tutaj.",
      hasPlan ? null : btn("Ułóż plan zajęć", () => go("#plan"), "soft")))];
  }
  list = list || left;
  const rows = [];
  // trwa przerwa (coś się już dziś skończyło, a nic nie trwa) → pasek przerwy na górze, z tym, ile jeszcze zostało
  const ended = live ? today.filter((c) => clsEndMin(c) <= now).map(clsEndMin) : [];
  let lastEnd = ended.length && clsMin(list[0].start) > now ? Math.max(...ended) : null;
  for (const c of list) {
    const s = clsMin(c.start), e = clsEndMin(c);
    if (lastEnd !== null && s >= lastEnd) rows.push(breakRow(lastEnd, s, live && now >= lastEnd && now < s ? s - now : null));
    const state = !live ? "later" : s <= now ? "now" : "next";
    rows.push(classRow(c, { state, on, left: state === "now" ? e - now : null, until: state === "next" && lastEnd === null ? s - now : null }));
    lastEnd = lastEnd === null ? e : Math.max(lastEnd, e);
  }
  return [sec(title, more), h("div", { class: "card flush day" }, rows)];
}
function breakRow(from, to, leftNow) {
  const len = to - from;
  return h("div", { class: "brk" + (leftNow != null ? " on" : "") },
    h("span", { class: "line" }),
    h("span", { class: "lbl" }, len ? `Przerwa ${fmtMinutes(len)}` : "Bez przerwy", len ? h("span", { class: "t" }, ` · ${minToHM(from)}–${minToHM(to)}`) : null,
      leftNow != null ? h("b", {}, ` · teraz, jeszcze ${fmtMinutes(leftNow)}`) : null),
    h("span", { class: "line" }));
}
function classRow(c, opt = {}) {
  const { state = "now", on = S.today } = opt;
  const tag = state === "now" ? h("span", { class: "pill acc" }, icon("clock"), `Trwa · jeszcze ${fmtMinutes(opt.left)}`)
    : opt.until != null ? h("span", { class: "pill" }, icon("clock"), `za ${fmtMinutes(opt.until)}`) : null;
  const cls = "cls" + (state === "now" ? " now" : "");
  if (!c.subject) return h("div", { class: cls },
    h("div", { class: "time" }, c.start, h("span", {}, c.end)),
    h("div", { class: "bar", style: { background: "#8a8f99" } }),
    h("div", {}, h("div", { class: "name" }, c.title), c.room || c.notes ? h("div", { class: "meta" }, [c.room ? "Sala " + c.room : null, c.notes].filter(Boolean).join(" · ")) : null,
      tag ? h("div", { class: "pipe" }, tag) : null),
    h("div", { class: "acts" }, iconBtn("edit", "Zmień", () => planDialog({ entry: S.data.schedule.find((e) => e.id === c.id) || c, on }))));
  if (state !== "now") return h("div", { class: cls },
    h("div", { class: "time" }, c.start, h("span", {}, c.end)),
    h("div", { class: "bar", style: { background: subjColor(c.subject) } }),
    h("div", {},
      h("div", { class: "name" }, subjName(c.subject), h("span", { class: "muted", style: "font-weight:400" }, c.kind !== DEFAULT_FORM ? " · " + kindName(c.subject, c.kind) : "")),
      c.room ? h("div", { class: "meta" }, "Sala " + c.room) : null,
      tag ? h("div", { class: "pipe" }, tag) : null),
    h("div", { class: "acts" }, iconBtn("chev", "Otwórz przedmiot", () => go(`#przedmiot/${c.subject}/${c.kind}`))));
  const recs = S.data.recordings.filter((r) => r.subject === c.subject && r.kind === c.kind && (r.start || "").startsWith(S.today));
  const busy = recs.some((r) => ["queued", "transcribing"].includes(r.status));
  const hasText = recs.some((r) => r.status === "done");
  const lessons = recs.some((r) => r.lessons_made);
  const step = (label, done, spin) => h("span", { class: "pill " + (done ? "ok" : spin ? "acc" : "") }, icon(done ? "check" : spin ? "loader" : "clock", spin ? "spin" : ""), label);
  return h("div", { class: cls },
    h("div", { class: "time" }, c.start, h("span", {}, c.end)),
    h("div", { class: "bar", style: { background: subjColor(c.subject) } }),
    h("div", {},
      h("div", { class: "name" }, subjName(c.subject), h("span", { class: "muted", style: "font-weight:400" }, c.kind !== DEFAULT_FORM ? " · " + kindName(c.subject, c.kind) : "")),
      c.room ? h("div", { class: "meta" }, "Sala " + c.room) : null,
      h("div", { class: "pipe" }, tag, step("Nagranie", recs.length > 0), step(busy ? "Transkrypcja…" : "Tekst", hasText, busy), step("Lekcje", lessons))),
    h("div", { class: "acts" },
      hasText && !lessons ? btn("Zrób lekcje", () => lessonDialog(c.subject, c.kind), "primary sm", "sparkles") : null,
      iconBtn("chev", "Otwórz przedmiot", () => go(`#przedmiot/${c.subject}/${c.kind}`))));
}
function todoItems() {
  const out = [];
  const item = (ic, cls, title, sub, action) => h("div", { class: "todo" }, h("div", { class: "ic " + cls }, icon(ic)), h("div", { class: "grow" }, h("div", { style: "font-weight:560" }, title), sub ? h("div", { class: "small muted" }, sub) : null), action);
  const un = S.data.recordings.filter((r) => r.status === "unassigned").length;
  if (un) out.push(item("alert", "warn", plural(un, "nagranie czeka", "nagrania czekają", "nagrań czeka") + " na przypisanie", "Nie pasowały do żadnych zajęć w planie.", btn("Przypisz", () => go("#nagrania"), "sm")));
  const err = S.data.recordings.filter((r) => r.status === "error").length;
  if (err) out.push(item("alert", "warn", plural(err, "nagranie", "nagrania", "nagrań") + " z błędem", "Transkrypcja się nie udała — możesz spróbować ponownie.", btn("Zobacz", () => go("#nagrania"), "sm")));
  const groups = {};
  for (const r of S.data.recordings) if (r.transcript && r.status === "done" && !r.lessons_made && r.subject) (groups[r.subject + "|" + r.kind] ||= []).push(r);
  for (const [key, rs] of Object.entries(groups)) {
    const [sid, kind] = key.split("|");
    out.push(item("sparkles", "", `${subjName(sid)}${kind !== DEFAULT_FORM ? " · " + kindName(sid, kind) : ""}`, plural(rs.length, "nowa transkrypcja", "nowe transkrypcje", "nowych transkrypcji") + " bez lekcji",
      btn("Zrób lekcje", () => lessonDialog(sid, kind), "soft sm")));
  }
  const recentDays = {};
  for (const r of S.data.recordings) {
    const day = (r.start || "").slice(0, 10);
    if (!r.subject || r.status === "unassigned" || r.lessons_made || !day || daysUntil(day) < -7 || day > S.today) continue;
    if (classMark(r.subject, r.kind, day)) continue;
    recentDays[`${r.subject}|${r.kind}|${day}`] = true;
  }
  for (const key of Object.keys(recentDays).sort().reverse().slice(0, 4)) {
    const [sid, kind, day] = key.split("|");
    out.push(item("check", "", `${subjName(sid)} · ${kindName(sid, kind)}, ${dayLabel(day)}`, "Masz już wszystko z tych zajęć? „Komplet” — a lekcja zrobi się sama.",
      completeButton(sid, kind, day)));
  }
  for (const m of (S.data.class_marks || []).filter((x) => ["running", "waiting", "error"].includes(x.state))) {
    out.push(item(m.state === "error" ? "alert" : "sparkles", m.state === "error" ? "warn" : "", `${subjName(m.subject)} · ${kindName(m.subject, m.kind)}, ${dayLabel(m.date)}`,
      m.state === "error" ? (m.error || "Auto-lekcja się nie udała") : "Auto-lekcja", completeButton(m.subject, m.kind, m.date)));
  }
  if (ENGINE && !ENGINE.installed) out.push(item("cpu", "", "Zainstaluj rozpoznawanie mowy", "Bez tego nagrania nie zamienią się w tekst.", btn("Ustawienia", () => go("#ustawienia"), "sm")));
  if (activeSubjects().length && !curSchedule().length) out.push(item("calendar", "", "Ułóż plan zajęć", "Dzięki niemu nagrania przypiszą się same.", btn("Plan zajęć", () => go("#plan"), "sm")));
  return out;
}
function receiveCard() {
  const rc = S.receive;
  const folder = S.receive_folder.split(/[\\/]/).pop();
  if (rc.active) {
    return h("div", { class: "card receive on" },
      h("div", { class: "row" }, h("span", { class: "pulse" }), h("b", {}, "Odbieram nagrania"), h("span", { class: "muted small", id: "rc-left" }, leftText())),
      h("p", { class: "lead small", style: "margin:0" }, `Wyślij pliki z telefonu (np. LocalSend). Każde nowe nagranie w folderze „${folder}” zostanie dodane samo.`),
      rc.received.length ? h("div", { class: "small" }, h("b", {}, "Odebrane: "), rc.received.join(", ")) : null,
      h("div", {}, btn("Zakończ odbieranie", () => api("/api/receive/stop", "POST").then(refresh), "sm")));
  }
  return h("div", { class: "card receive" },
    h("div", {}, h("h3", {}, "Wysyłasz nagrania z telefonu?"),
      h("p", { class: "lead small" }, `Włącz odbieranie i wyślij pliki (np. przez LocalSend). Przez ${S.data.settings.receive_minutes} min każde nowe nagranie w folderze „${folder}” zostanie dodane samo.`)),
    h("div", {}, btn("Odbieram nagrania", () => api("/api/receive/start", "POST", {}).then(refresh), "primary", "inbox")));
}
function leftText() {
  const s = S.receive.seconds_left || 0;
  return `jeszcze ${Math.floor(s / 60)}:${pad(s % 60)}`;
}
function eventsCard(list, emptyText) {
  return h("div", { class: "card flush" }, list.length ? list.map((e) => {
    const d = parseISO(e.date);
    const n = daysUntil(e.date);
    return h("div", { class: "ev", style: "cursor:pointer", onclick: () => planDialog({ event: e }) },
      h("div", { class: "date" }, h("b", {}, d.getDate()), h("span", {}, MONTHS[d.getMonth()])),
      h("div", { class: "grow" }, h("div", { style: "font-weight:560" }, `${S.event_kinds[e.kind] || e.kind} · ${e.subject ? subjName(e.subject) : e.title}`),
        h("div", { class: "small muted" }, [e.subject ? e.title : null, e.time ? e.time + (e.end ? "–" + e.end : "") : null, e.room ? "sala " + e.room : null].filter(Boolean).join(" · ") || cap(plDate(e.date)))),
      h("span", { class: "pill " + (n <= 7 && n >= 0 ? "warn" : "") }, countdown(e.date)));
  }) : emptyBox("calendar", emptyText));
}

// ================================================================= PRZEDMIOTY
function viewSubjects() {
  const page = h("div", { class: "page" }, head("Przedmioty", "Lekcje, transkrypcje i terminy — wszystko w jednym miejscu.",
    [btn("Nowy przedmiot", () => subjectDialog(null), "primary", "plus")]));
  const grid = h("div", { class: "subjects" });
  for (const s of activeSubjects()) grid.append(subjectCard(s));
  grid.append(h("div", { class: "card subject add", onclick: () => subjectDialog(null) }, h("div", { style: "text-align:center" }, icon("plus"), h("div", {}, "Dodaj przedmiot"))));
  page.append(grid);
  const arch = S.data.subjects.filter((s) => s.archived);
  if (arch.length) {
    const groups = {};
    for (const s of arch) (groups[s.archived] ||= []).push(s);
    page.append(h("details", { class: "adv archive" }, h("summary", {}, `Archiwum (${arch.length})`),
      h("p", { class: "small muted" }, "Przedmioty z poprzednich semestrów. Lekcje, materiały i nagrania są nadal dostępne."),
      Object.entries(groups).sort(([a], [b]) => semOrder(b) - semOrder(a)).map(([code, list]) => h("div", {},
        h("div", { class: "small faint", style: "margin:12px 0 6px" }, semLabel(code)),
        h("div", { class: "card flush" }, list.map((s) => h("div", { class: "arch-row" },
          h("a", { href: "#przedmiot/" + s.id }, h("span", { class: "dot", style: { background: s.color } }), s.name),
          btn("Przywróć", () => restoreSubject(s), "ghost sm"))))))));
  }
  return page;
}
function subjectCard(s) {
  const forms = ownForms(s.id);
  const recs = S.data.recordings.filter((r) => r.subject === s.id);
  const days = [...new Set(curSchedule().filter((e) => e.subject === s.id).sort((a, b) => a.weekday - b.weekday).map((e) => WD_SHORT[e.weekday]))];
  const next = S.data.events.filter((e) => e.subject === s.id && e.date >= S.today).sort((a, b) => a.date.localeCompare(b.date))[0];
  const fresh = recs.filter((r) => r.status === "done" && !r.lessons_made).length;
  return h("div", { class: "card subject", style: { "--c": s.color }, onclick: () => go("#przedmiot/" + s.id) },
    h("div", { class: "row between" }, h("h3", {}, s.name), fresh ? h("span", { class: "pill acc" }, icon("sparkles"), `${fresh} nowe`) : null),
    h("p", { class: "lead small" }, langSummary(s)),
    forms.length ? h("div", { class: "kinds" }, forms.map((f) => h("span", { class: "pill" }, f.name))) : null,
    h("div", { class: "foot" },
      h("span", {}, days.length ? days.join(", ") : "bez planu"),
      h("span", {}, plural(recs.length, "nagranie", "nagrania", "nagrań")),
      next ? h("span", { style: "color:var(--warn)" }, `${S.event_kinds[next.kind]} ${countdown(next.date)}`) : null));
}

function viewSubject(r) {
  loadStudy();
  const s = subj(r.args[0]);
  if (!s) return h("div", { class: "page" }, emptyBox("book", "Nie ma takiego przedmiotu.", btn("Wróć do przedmiotów", () => go("#przedmioty"))));
  const kinds = kindsOf(s.id);
  // bez wskazanej formy: ta, w której coś się dzieje (nagrania, plan), inaczej „Ogólne”
  const kind = kinds.includes(r.args[1]) ? r.args[1]
    : kinds.find((k) => S.data.recordings.some((x) => x.subject === s.id && x.kind === k))
      || kinds.find((k) => S.data.schedule.some((x) => x.subject === s.id && x.kind === k)) || kinds[0];
  const page = h("div", { class: "page" });
  page.append(h("div", { class: "head" },
    h("div", { class: "shead" }, h("div", { class: "badge", style: { background: s.color } }, s.name.charAt(0).toUpperCase()),
      h("div", {}, h("h1", {}, s.name), h("p", { class: "sub", style: "margin-top:4px" }, langSummary(s)))),
    h("div", { class: "tools" },
      btn("Na telefon", () => shareDialog(s), "ghost", "phone", { title: "Spis treści przedmiotu w sieci Tailscale" }),
      btn("Folder", () => api("/api/open-folder", "POST", { subject: s.id, kind }), "ghost", "folder"),
      btn("Ustawienia przedmiotu", () => subjectDialog(s), "", "sliders"))));
  if (s.archived) page.append(h("div", { class: "note", style: "margin-bottom:20px;align-items:center" }, icon("info"),
    h("div", { style: "flex:1" }, `Przedmiot w archiwum (${semLabel(s.archived)}). Lekcje, materiały i nagrania są dostępne.`),
    btn("Przywróć", () => restoreSubject(s), "sm")));

  const recs = S.data.recordings.filter((x) => x.subject === s.id && x.kind === kind);
  const fresh = recs.filter((x) => x.status === "done" && !x.lessons_made).length;
  page.append(h("div", { class: "row between", style: "margin-bottom:22px" },
    formsBar(s, kind),
    h("div", { class: "row" },
      btn(`Rozmowa z ${aiName()}`, () => go(`#rozmowa/${s.id}/${kind}`), "", "chat", { title: isGemini() ? "Gemini w CMD w folderze tych zajęć — zna nagrania i materiały" : "Rozmowa z Claude o tych zajęciach — zna nagrania i materiały" }),
      btn(fresh ? `Zrób lekcje (${fresh} nowe)` : "Zrób lekcje", () => lessonDialog(s.id, kind), "primary", "sparkles"))));

  const key = s.id + "/" + kind;
  const box = h("div", { class: "cols", "data-class": key });
  const fill = () => box.replaceChildren(...classCols(s, kind, classCache[key].data));
  const cached = !!classCache[key];
  if (cached) fill(); else box.append(h("div", { class: "card" }, emptyBox("loader", "Wczytuję…")));
  // „bez zmian” nie wystarcza, gdy to pole jeszcze pokazuje „Wczytuję…”: dane mogły przyjść do pola z poprzedniego
  // rysowania (dwa render() tuż po sobie), a to zostałoby puste na zawsze
  loadClass(key).then((changed) => { if ((changed || !cached) && box.isConnected && classCache[key]) fill(); });
  page.append(box);
  return page;
}
async function loadClass(key) {
  try {
    const d = await api("/api/class/" + key);
    const str = JSON.stringify(d);
    if (classCache[key] && classCache[key].str === str) return false;
    classCache[key] = { data: d, str };
    return true;
  } catch { return false; }
}
// ---------------------------------------------------------------- „Komplet”: wszystko z zajęć jest w StudyFlow → auto-lekcja
const classMark = (sid, kind, day) => (S.data.class_marks || []).find((m) => m.subject === sid && m.kind === kind && m.date === day);
function completeButton(s, kind, day) {
  const sid = s.id || s;
  const m = classMark(sid, kind, day);
  const undo = () => api(`/api/class/${sid}/${kind}/complete`, "POST", { date: day, undo: true }).then(refresh);
  if (!m) return btn("Komplet", () => completeDialog(sid, kind, day), "ghost sm", "check",
    { title: "Wszystko z tych zajęć (nagranie, materiały) jest już w StudyFlow — zrób z tego lekcję automatycznie" });
  const wrap = (...k) => h("span", { class: "mark-state" }, ...k);
  if (m.state === "waiting") return wrap(h("span", { class: "pill acc", title: "Lekcja ruszy sama, gdy nagranie z tych zajęć zamieni się w tekst" }, icon("clock"), "Komplet · czeka na transkrypcję"), iconBtn("x", "Cofnij „Komplet”", undo));
  if (m.state === "running") return wrap(h("span", { class: "pill acc" }, icon("loader", "spin"), `${aiName()} robi lekcję…`));
  if (m.state === "done") return wrap(h("span", { class: "pill ok" }, icon("check"), "Komplet · lekcja gotowa"),
    m.lesson ? btn("Otwórz", () => go(readerHref(m.lesson)), "soft sm", "sparkles") : null);
  if (m.state === "off") return wrap(h("span", { class: "pill ok", title: "Auto-lekcje są wyłączone w Ustawieniach → Automatyzacja" }, icon("check"), "Komplet"),
    btn("Zrób lekcję", () => lessonDialog(sid, kind), "soft sm", "sparkles"), iconBtn("x", "Cofnij „Komplet”", undo));
  return wrap(h("span", { class: "pill bad", title: m.error || "" }, icon("alert"), "Lekcja się nie udała"),
    btn("Ponów", () => api(`/api/class/${sid}/${kind}/complete`, "POST", { date: day }).then(() => { toast("Próbuję jeszcze raz"); refresh(); }), "soft sm", "refresh"),
    iconBtn("x", "Cofnij „Komplet”", undo));
}
async function completeDialog(sid, kind, day) {
  const recs = S.data.recordings.filter((r) => r.subject === sid && r.kind === kind && (r.start || "").slice(0, 10) === day);
  const key = sid + "/" + kind;
  if (!classCache[key]) await loadClass(key);
  const mats = (((classCache[key] || {}).data || {}).materials || []).filter((m) => m.session === day);
  const auto = S.data.settings.auto_lessons !== false;
  const li = (ic, text, pill) => h("div", { class: "row", style: "gap:8px" }, icon(ic, "faint"), h("span", { class: "grow" }, text), pill);
  const pending = recs.some((r) => ["ready", "queued", "transcribing"].includes(r.status));
  modal(h("h2", {}, `Komplet: ${subjName(sid)} · ${kindName(sid, kind)}, ${dayLabel(day)}`),
    h("p", { class: "lead" }, auto
      ? `Wszystko z tych zajęć jest już w StudyFlow? ${aiName()} zrobi z tego lekcję w tle, a gdy skończy, dostaniesz powiadomienie w rogu ekranu.`
      : "Oznaczysz zajęcia jako kompletne. Auto-lekcje są wyłączone (Ustawienia → Automatyzacja), więc lekcję zrobisz sam przyciskiem."),
    h("div", { class: "card stack small", style: "gap:8px;margin-bottom:14px" },
      recs.length ? recs.map((r) => li("mic", `Nagranie ${fmtTime(r.start)}${r.duration ? " · " + fmtDur(r.duration) : ""}`, statusPill(r))) : li("mic", "Brak nagrania z tego dnia", null),
      mats.length ? mats.map((m) => li(MAT_TYPE[m.type] || "doc", m.name, null)) : li("doc", "Brak materiałów przypisanych do tych zajęć", null)),
    pending && auto ? h("p", { class: "small muted" }, icon("clock"), " Nagranie nie ma jeszcze tekstu — lekcja ruszy sama po transkrypcji.") : [],
    !recs.length && !mats.length ? h("div", { class: "note warn" }, icon("alert"), h("div", {}, `Nie ma tu jeszcze niczego, z czego ${aiName()} mógłby zrobić lekcję.`)) : [],
    acts(btn("Anuluj", closeModal, "ghost"), btn(auto ? "Komplet — zrób lekcję" : "Oznacz jako komplet", async () => {
      const r = await api(`/api/class/${sid}/${kind}/complete`, "POST", { date: day });
      closeModal();
      const st = r.mark && r.mark.state;
      toast(st === "running" ? `${aiName()} robi lekcję w tle — powiadomię Cię, gdy będzie gotowa.` : st === "waiting" ? "Lekcja ruszy po transkrypcji nagrania." : st === "error" ? (r.mark.error || "Nie udało się") : "Zapisano", 7000);
      refresh();
    }, "primary", "check", { disabled: !recs.length && !mats.length ? true : null })));
}

function classCols(s, kind, d) {
  // dni z nagraniami/lekcjami + ostatnie zajęcia z planu (np. same materiały) — przy każdym „Komplet”
  const known = new Set(d.days.map((x) => x.date));
  const recent = (d.material_sessions || []).filter((x) => x <= S.today && daysUntil(x) >= -21 && !known.has(x));
  const allDays = [...d.days, ...recent.map((x) => ({ date: x, recordings: [], lessons: [], planned: true }))].sort((a, b) => b.date.localeCompare(a.date));
  const matsBy = {};
  for (const m of d.materials || []) if (m.session) matsBy[m.session] = (matsBy[m.session] || 0) + 1;
  const days = allDays.length ? allDays.map((day) => {
    const dd = parseISO(day.date);
    const nm = matsBy[day.date];
    return h("div", { class: "day-block" },
      h("div", { class: "d" }, `${dd.getDate()} ${MONTHS[dd.getMonth()]}`, h("span", {}, WEEKDAYS[(dd.getDay() + 6) % 7])),
      h("div", { class: "grow" },
        day.recordings.map((r) => h("div", { class: "item" }, icon("mic", "faint"), h("span", {}, `${fmtTime(r.start)}${r.duration ? " · " + fmtDur(r.duration) : ""}`), statusPill(r),
          r.transcript_path ? btn("Transkrypcja", () => go(readerHref(r.transcript_path)), "soft sm", "doc") : null)),
        day.planned && !nm ? h("div", { class: "item small muted" }, icon("calendar", "faint"), "Zajęcia z planu — bez nagrania") : null,
        nm ? h("div", { class: "item small muted" }, icon("folder", "faint"), h("a", { href: "#", onclick: (e) => { e.preventDefault(); localStorage.setItem("sf.matMode." + s.id + "/" + kind, "session"); matVDir[s.id + "/" + kind] = day.date; render(true); } },
          plural(nm, "materiał", "materiały", "materiałów"))) : null,
        day.lessons.map((l) => h("div", { class: "item" }, icon("sparkles", "faint"), h("a", { href: readerHref(l.path) }, l.title))),
        day.date <= S.today ? h("div", { class: "item mark" }, completeButton(s, kind, day.date)) : null));
  }) : [emptyBox("mic", "Jeszcze nie ma nagrań z tych zajęć.")];
  const lessons = [...d.lessons].reverse();
  const evs = S.data.events.filter((e) => e.subject === s.id && e.date >= S.today).sort((a, b) => a.date.localeCompare(b.date));
  const lessonRow = (l, ref) => h("div", { class: "lesson", onclick: () => go(readerHref(l.path)) },
    h("div", { class: "ic" + (ref ? " ref" : "") }, icon(ref ? "layers" : "sparkles")),
    h("div", { class: "grow" }, h("div", { style: "font-weight:560" }, l.title), ref ? null : h("div", { class: "small muted" }, "z zajęć " + shortDate(l.date))),
    iconBtn("trash", ref ? "Usuń ściągę" : "Usuń lekcję", (e) => { e.stopPropagation(); deleteLesson(s, kind, l.path, l.title, ref); }, "danger"),
    icon("chev", "faint"));
  const course = d.course && d.course.lessons.length ? d.course : null;
  const inCourse = new Set(course ? course.lessons.map((l) => l.path).filter(Boolean) : []);
  const other = lessons.filter((l) => !inCourse.has(l.path));
  return [
    h("div", {}, materialsSection(s, kind, d), sec("Zajęcia"), h("div", { class: "card flush" }, days)),
    h("div", {},
      subjectPlanCard(s, kind),
      d.course && d.course.error ? h("div", { class: "note warn" }, icon("alert"), h("div", {}, "Plan kursu (kurs.json) jest uszkodzony: " + d.course.error)) : null,
      course ? [sec("Kurs", [`${course.ready} z ${course.total}`, STUDY && STUDY.forms[s.id + "/" + kind] ? ` · nauka ${fmtSecs(STUDY.forms[s.id + "/" + kind])}` : ""].join("")), courseCard(s, kind, course)] : null,
      lessons.length || course ? h("div", { class: "row", style: "justify-content:flex-end;margin-top:6px" },
        btn("Usuń wszystkie lekcje", () => deleteAllLessons(s, kind, lessons.length, !!course), "ghost sm danger", "trash")) : null,
      course && !other.length ? null : sec(course ? "Inne lekcje" : "Lekcje", other.length ? String(other.length) : null),
      course && !other.length ? null : h("div", { class: "card flush" }, other.length ? other.map((l) => lessonRow(l, false)) : emptyBox("sparkles", `Kliknij „Zrób lekcję”: ${aiName()} uruchomi skill ${lessonCmd()} w folderze tych zajęć.`)),
      d.refs.length ? [sec("Ściągi i słowniczek"), h("div", { class: "card flush" }, d.refs.map((l) => lessonRow(l, true)))] : null,
      sec("Terminy", h("a", { href: "#", onclick: (e) => { e.preventDefault(); planDialog({ type: "kolokwium", subject: s.id }); } }, "+ Dodaj")),
      eventsCard(evs, "Brak terminów."),
      d.page || d.toc ? h("div", { class: "row", style: "margin-top:14px" },
        d.toc ? btn("Spis lekcji", () => go(readerHref(d.toc)), "ghost sm", "book") : null,
        d.page ? btn("Strona zajęć", () => go(readerHref(d.page)), "ghost sm", "open") : null) : null),
  ];
}
// ---------------------------------------------------------------- materiały do zajęć
const MAT_TYPE = {
  pdf: "doc", slides: "slides", doc: "doc", sheet: "grid", image: "image", text: "doc", web: "external",
  audio: "mic", video: "play", archive: "archive", other: "doc",
};
const OFFICE_TYPES = ["slides", "doc", "sheet"];
const matApi = (sid, kind, what = "") => `/api/class/${encodeURIComponent(sid)}/${encodeURIComponent(kind)}/materials${what}`;
// Materiały można rozkładać do folderów (np. laby: „Wejściówki”, „Protokoły”) — chodzi się po nich jak w Eksploratorze.
const matDir = {};  // otwarty folder materiałów: "przedmiot/forma" → "Wejściówki/Lab 1" ("" = główny)
const MAT_DRAG = "application/x-studyflow-material";
const parentOf = (p) => (p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "");
const dragHas = (e, type) => [...(e.dataTransfer?.types || [])].includes(type);
function matDropTarget(el, s, kind, path) {
  // upuszczenie kafelka materiału = przeniesienie tutaj; upuszczenie plików z dysku = dodanie tutaj
  el.addEventListener("dragover", (e) => { if (dragHas(e, MAT_DRAG) || dragHas(e, "Files")) { e.preventDefault(); e.stopPropagation(); el.classList.add("over"); } });
  el.addEventListener("dragleave", (e) => { if (!el.contains(e.relatedTarget)) el.classList.remove("over"); });
  el.addEventListener("drop", (e) => {
    el.classList.remove("over");
    const name = e.dataTransfer.getData(MAT_DRAG);
    if (name) { e.preventDefault(); e.stopPropagation(); moveMaterial(s, kind, name, path); }
    else if (e.dataTransfer.files.length) { e.preventDefault(); e.stopPropagation(); uploadMaterials(s.id, kind, e.dataTransfer.files, path); }
  });
}
function openMatDir(s, kind, path) { matDir[s.id + "/" + kind] = path; render(true); }
// Widok materiałów: prawdziwe foldery albo wirtualne „foldery” wg daty / wg zajęć (pliki zostają na miejscu)
const MAT_MODES = { folders: "Foldery", date: "Wg daty", session: "Wg zajęć" };
const matVDir = {};  // otwarty wirtualny folder: "przedmiot/forma" → dzień ("2026-03-12") albo "none"
const matMode = (key) => { const m = localStorage.getItem("sf.matMode." + key); return MAT_MODES[m] ? m : "folders"; };
function setMatMode(key, m) { localStorage.setItem("sf.matMode." + key, m); matVDir[key] = ""; render(true); }
const dayLabel = (day) => { const d = parseISO(day); return `${WD_SHORT[(d.getDay() + 6) % 7]} ${shortDate(day)}${d.getFullYear() !== new Date().getFullYear() ? " " + d.getFullYear() : ""}`; };
function vGroupLabel(s, kind, mode, g) {
  if (g === "none") return mode === "session" ? "Bez zajęć" : "Bez daty";
  return mode === "session" ? `${kindName(s.id, kind)} · ${dayLabel(g)}` : cap(plDate(g));
}
function materialsVirtual(s, kind, d, mode, all, key, upload) {
  const field_ = mode === "session" ? "session" : "date";
  const groups = {};
  for (const m of all) (groups[m[field_] || "none"] = groups[m[field_] || "none"] || []).push(m);
  const order = Object.keys(groups).sort((a, b) => (a === "none" ? 1 : b === "none" ? -1 : b.localeCompare(a)));
  let g = matVDir[key] || "";
  if (g && !groups[g]) g = matVDir[key] = "";
  const open = (x) => { matVDir[key] = x; render(true); };
  if (!g) {
    const tiles = order.map((x) => {
      const list = groups[x];
      const types = [...new Set(list.map((m) => m.type))].slice(0, 3).map((t) => icon(MAT_TYPE[t] || "doc"));
      return h("div", { class: "mat t-folder vfolder" + (x === "none" ? " none" : ""), tabindex: 0, title: vGroupLabel(s, kind, mode, x),
        onclick: () => open(x), onkeydown: (e) => e.key === "Enter" && open(x) },
        h("div", { class: "thumb" }, h("div", { class: "glyph" }, icon(mode === "session" ? "calendar" : "folder"), h("span", {}, x === "none" ? "—" : shortDate(x).toUpperCase()))),
        h("div", { class: "meta" }, h("div", { class: "nm" }, vGroupLabel(s, kind, mode, x)),
          h("div", { class: "small muted row", style: "gap:4px" }, plural(list.length, "plik", "pliki", "plików"), h("span", { class: "vtypes" }, types))));
    });
    return { crumbs: null, tiles: [...tiles, upload] };
  }
  const crumbs = h("div", { class: "mat-crumbs" },
    iconBtn("back", "Wyżej", () => open("")),
    h("a", { href: "#", onclick: (e) => { e.preventDefault(); open(""); } }, `Materiały ${MAT_MODES[mode].toLowerCase()}`),
    h("span", { class: "sep" }, "›"), h("span", { class: "cur" }, vGroupLabel(s, kind, mode, g)),
    h("span", { class: "grow" }),
    mode === "session" && g !== "none" && typeof completeButton === "function" ? completeButton(s, kind, g) : null);
  return { crumbs, tiles: [...groups[g].map((m) => matTile(s, kind, m, true)), upload] };
}
function assignDialog(s, kind, m) {
  const d = (classCache[s.id + "/" + kind] || {}).data || {};
  const sessions = [...(d.material_sessions || [])].filter((x) => x <= S.today || daysUntil(x) <= 14).reverse();
  const opts = { "": `Automatycznie${m.date_src !== "manual" && m.session ? " (" + dayLabel(m.session) + ")" : ""}` };
  for (const x of sessions.slice(0, 60)) opts[x] = `${kindName(s.id, kind)} · ${cap(plDate(x))}`;
  if (m.date_src === "manual" && !opts[m.date]) opts[m.date] = cap(plDate(m.date));
  const f = h("form", { class: "stack", onsubmit: async (e) => {
    e.preventDefault();
    await api(matApi(s.id, kind, "/assign"), "POST", { name: m.name, date: f.date.value || null });
    closeModal(); toast(f.date.value ? `Przypisano do zajęć: ${dayLabel(f.date.value)}` : "Przypisanie automatyczne");
    if (await loadClass(s.id + "/" + kind)) render(true);
  } },
    field("Zajęcia", sel("date", opts, m.date_src === "manual" ? m.date : ""), "", "Automatycznie: zajęcia z dnia pliku albo ostatnie zajęcia w tygodniu przed nim."),
    acts(btn("Anuluj", closeModal, "ghost"), h("button", { type: "submit", class: "btn primary" }, icon("calendar"), "Zapisz")));
  modal(h("h2", {}, `Do których zajęć należy „${m.name.split("/").pop()}”?`), f);
}
function materialsSection(s, kind, d) {
  const key = s.id + "/" + kind;
  const mode = matMode(key);
  const folders = d.material_folders || [];
  const all = d.materials || [];
  let dir = matDir[key] || "";
  if (dir && !folders.some((f) => f.name === dir)) dir = matDir[key] = ""; // folder zniknął (np. usunięty w Eksploratorze)
  const mats = all.filter((m) => (m.dir || "") === dir);
  const subs = folders.filter((f) => parentOf(f.name) === dir);
  const empty = !mats.length && !subs.length;
  const input = h("input", { type: "file", multiple: true, hidden: true, onchange: () => uploadMaterials(s.id, kind, input.files, dir) });
  const add = h("div", { class: "mat add" + (empty ? " wide" : ""), tabindex: 0, onclick: () => input.click(), onkeydown: (e) => e.key === "Enter" && input.click() },
    h("div", { class: "thumb" }, icon("upload")),
    h("div", { class: "meta" }, h("div", { class: "nm" }, dir ? `Dodaj do „${dir.split("/").pop()}”` : "Dodaj materiały"),
      h("div", { class: "small muted" }, !empty ? "albo przeciągnij pliki tutaj"
        : dir ? "Folder jest pusty — przeciągnij tu pliki z dysku albo kafelki materiałów."
          : `Slajdy, PDF-y, zdjęcia tablicy, notatki — przeciągnij tutaj. ${aiName()} użyje ich przy lekcjach.`)));
  const newFolder = h("div", { class: "mat add folder-new", tabindex: 0, title: "Nowy folder, np. „Wejściówki” albo „Protokoły”",
    onclick: () => folderDialog(s, kind, dir), onkeydown: (e) => e.key === "Enter" && folderDialog(s, kind, dir) },
    h("div", { class: "thumb" }, icon("folder")),
    h("div", { class: "meta" }, h("div", { class: "nm" }, "Nowy folder"), h("div", { class: "small muted" }, "do porządkowania materiałów")));
  const virtual = mode !== "folders" && all.length ? materialsVirtual(s, kind, d, mode, all, key, add) : null;
  const grid = virtual ? h("div", { class: "mats" }, virtual.tiles, input)
    : h("div", { class: "mats" }, subs.map((f) => folderTile(s, kind, f)), mats.map((m) => matTile(s, kind, m)), add, newFolder, input);
  grid.addEventListener("dragover", (e) => { if (dragHas(e, "Files")) { e.preventDefault(); grid.classList.add("over"); } });
  grid.addEventListener("dragleave", (e) => { if (!grid.contains(e.relatedTarget)) grid.classList.remove("over"); });
  grid.addEventListener("drop", (e) => {
    grid.classList.remove("over");
    if (!e.dataTransfer.files.length) return;
    e.preventDefault(); e.stopPropagation(); uploadMaterials(s.id, kind, e.dataTransfer.files, dir);
  });
  let crumbs = virtual ? virtual.crumbs : null;
  if (dir && !virtual) { // ścieżka: Materiały › Laby › Wejściówki — klik otwiera, upuszczenie kafelka przenosi wyżej
    const parts = dir.split("/");
    const crumb = (label, path, last) => {
      const el = h(last ? "span" : "a", last ? { class: "cur" } : { href: "#", onclick: (e) => { e.preventDefault(); openMatDir(s, kind, path); } }, label);
      if (!last) matDropTarget(el, s, kind, path);
      return el;
    };
    crumbs = h("div", { class: "mat-crumbs" },
      iconBtn("back", "Wyżej", () => openMatDir(s, kind, parentOf(dir))),
      crumb("Materiały", "", false), parts.map((p, i) => [h("span", { class: "sep" }, "›"), crumb(p, parts.slice(0, i + 1).join("/"), i === parts.length - 1)]));
  }
  const modes = all.length ? h("div", { class: "seg sm mat-modes" }, Object.entries(MAT_MODES).map(([m, label]) =>
    h("button", { type: "button", class: m === mode ? "on" : "", onclick: () => setMatMode(key, m) }, label))) : null;
  return [sec("Materiały", h("span", {}, modes, " ", all.length ? plural(all.length, "plik", "pliki", "plików") + " · " : "",
    h("a", { href: "#", onclick: (e) => { e.preventDefault(); api("/api/open-folder", "POST", { which: "materials", subject: s.id, kind, dir }); } }, "Otwórz folder"))), crumbs, grid];
}
function folderTile(s, kind, f) {
  const name = f.name.split("/").pop();
  const stop = (fn) => (e) => { e.stopPropagation(); fn(); };
  const open = () => openMatDir(s, kind, f.name);
  const el = h("div", { class: "mat t-folder", title: f.name, tabindex: 0, draggable: "true", onclick: open, onkeydown: (e) => e.key === "Enter" && open(),
    ondragstart: (e) => { e.dataTransfer.setData(MAT_DRAG, f.name); e.dataTransfer.effectAllowed = "move"; } },
    h("div", { class: "thumb" }, h("div", { class: "glyph" }, icon("folder"), h("span", {}, "FOLDER"))),
    h("div", { class: "meta" }, h("div", { class: "nm" }, name),
      h("div", { class: "small muted" }, f.files ? plural(f.files, "plik", "pliki", "plików") : "pusty")),
    h("div", { class: "mat-acts" },
      iconBtn("move", "Przenieś do innego folderu", stop(() => moveDialog(s, kind, { name: f.name, folder: true }))),
      iconBtn("edit", "Zmień nazwę", stop(() => renameDialog(s, kind, { name: f.name, folder: true }))),
      iconBtn("trash", "Usuń folder", stop(() => delMaterial(s, kind, { name: f.name, folder: true, files: f.files })), "danger")));
  matDropTarget(el, s, kind, f.name);
  return el;
}
function folderDialog(s, kind, parent) {
  const f = h("form", { class: "stack", onsubmit: async (e) => {
    e.preventDefault();
    const r = await api(matApi(s.id, kind, "/folder"), "POST", { parent, name: f.name.value });
    closeModal(); await loadClass(s.id + "/" + kind); openMatDir(s, kind, r.name);
  } },
    field("Nazwa folderu", h("input", { name: "name", required: true, placeholder: "np. Wejściówki, Protokoły, Kolokwium 1" }), "",
      parent ? `Powstanie w „${parent}”.` : "Pliki przeniesiesz do niego przeciągnięciem albo przyciskiem „Przenieś”."),
    acts(btn("Anuluj", closeModal, "ghost"), h("button", { type: "submit", class: "btn primary" }, icon("folder"), "Utwórz")));
  modal(h("h2", {}, "Nowy folder"), f);
}
function renameDialog(s, kind, item) {
  const cur = item.name.split("/").pop();
  const f = h("form", { class: "stack", onsubmit: async (e) => {
    e.preventDefault();
    await api(matApi(s.id, kind, "/rename"), "POST", { name: item.name, new: f.name.value });
    closeModal(); if (await loadClass(s.id + "/" + kind)) render(true);
  } },
    field(item.folder ? "Nazwa folderu" : "Nazwa pliku", h("input", { name: "name", required: true, value: cur })),
    acts(btn("Anuluj", closeModal, "ghost"), h("button", { type: "submit", class: "btn primary" }, "Zmień nazwę")));
  modal(h("h2", {}, item.folder ? "Zmień nazwę folderu" : "Zmień nazwę pliku"), f);
}
function moveDialog(s, kind, item) {
  const d = (classCache[s.id + "/" + kind] || {}).data || {};
  const from = parentOf(item.name);
  const opts = { "": "Materiały (główny folder)" };
  for (const fo of d.material_folders || []) {
    if (item.folder && (fo.name === item.name || fo.name.startsWith(item.name + "/"))) continue; // nie do siebie samego
    opts[fo.name] = "Materiały › " + fo.name.split("/").join(" › ");
  }
  const f = h("form", { class: "stack", onsubmit: async (e) => {
    e.preventDefault();
    let to = f.to.value;
    if (f.fresh.value.trim()) to = (await api(matApi(s.id, kind, "/folder"), "POST", { parent: to, name: f.fresh.value })).name;
    closeModal(); await moveMaterial(s, kind, item.name, to);
  } },
    field("Przenieś do", sel("to", opts, from)),
    field("albo do nowego folderu w nim (opcjonalnie)", h("input", { name: "fresh", placeholder: "np. Wejściówki" })),
    acts(btn("Anuluj", closeModal, "ghost"), h("button", { type: "submit", class: "btn primary" }, icon("move"), "Przenieś")));
  modal(h("h2", {}, `Przenieś „${item.name.split("/").pop()}”`), f);
}
async function moveMaterial(s, kind, name, to) {
  if (parentOf(name) === to || name === to) return;
  const r = await api(matApi(s.id, kind, "/move"), "POST", { name, to });
  toast(`Przeniesiono do: ${to || "Materiały"}`, 3000);
  if (await loadClass(s.id + "/" + kind)) render(true);
  return r;
}
function matTile(s, kind, m, virtual = false) {
  const parts = m.name.split("/");
  const file = parts.pop();
  const openSys = (reveal) => api(matApi(s.id, kind, "/open"), "POST", { name: m.name, reveal });
  const open = () => (m.viewable ? go(readerHref(m.path)) : openSys(false));
  const url = naukaUrl(m.path);
  const thumb = m.type === "image" && m.ext !== "heic" ? h("img", { src: url, alt: "", loading: "lazy" })
    : h("div", { class: "glyph" }, icon(MAT_TYPE[m.type] || "doc"), h("span", {}, m.ext.toUpperCase() || "PLIK"));
  const unread = OFFICE_TYPES.includes(m.type) && !m.text_path;
  const stop = (fn) => (e) => { e.stopPropagation(); fn(); };
  return h("div", { class: `mat t-${m.type}`, title: m.name, tabindex: 0, draggable: "true", onclick: open, onkeydown: (e) => e.key === "Enter" && open(),
    ondragstart: (e) => { e.dataTransfer.setData(MAT_DRAG, m.name); e.dataTransfer.effectAllowed = "move"; } },
    h("div", { class: "thumb" }, thumb),
    h("div", { class: "meta" },
      h("div", { class: "nm" }, file),
      h("div", { class: "small muted" }, [fmtSize(m.size), shortDate(m.date || m.mtime)].filter(Boolean).join(" · ")),
      virtual && m.dir ? h("span", { class: "pill", title: "Folder: " + m.dir }, icon("folder"), m.dir.split("/").pop()) : null,
      unread ? h("span", { class: "pill warn", title: "Claude nie czyta starych plików Office (.ppt, .doc, .xls). Zapisz jako PDF albo .pptx/.docx." }, "Claude nie przeczyta") : null),
    h("div", { class: "mat-acts" },
      iconBtn("external", "Otwórz w programie (np. PowerPoint, Word)", stop(() => openSys(false))),
      iconBtn("open", "Pokaż w Eksploratorze", stop(() => openSys(true))),
      iconBtn("calendar", "Przypisz do zajęć", stop(() => assignDialog(s, kind, m))),
      iconBtn("move", "Przenieś do folderu", stop(() => moveDialog(s, kind, m))),
      iconBtn("edit", "Zmień nazwę", stop(() => renameDialog(s, kind, m))),
      iconBtn("trash", "Usuń", stop(() => delMaterial(s, kind, m)), "danger")));
}
async function uploadMaterials(sid, kind, files, dir = "") {
  if (!files || !files.length) return;
  const fd = new FormData();
  for (const f of files) fd.append("files", f, f.name);
  fd.append("dir", dir);
  fd.append("mtimes", JSON.stringify([...files].map((f) => f.lastModified || null))); // data pliku z dysku → grupowanie wg daty
  toast(`Dodaję ${plural(files.length, "materiał", "materiały", "materiałów")}…`, 60000);
  const r = await api(matApi(sid, kind), "POST", fd);
  toast(`Dodano ${plural(r.saved.length, "materiał", "materiały", "materiałów")} do: ${subjName(sid)} · ${kindName(sid, kind)}${dir ? " › " + dir.split("/").join(" › ") : ""}`, 5000);
  if (await loadClass(sid + "/" + kind)) render(true);
}
async function delMaterial(s, kind, m) {
  const ok = m.folder
    ? await ask("Usunąć folder?", `Folder „${m.name}”${m.files ? " razem z " + plural(m.files, "plikiem", "plikami", "plikami") : ""} zniknie z listy. Nic nie jest kasowane na stałe — trafi do kosza StudyFlow (folder .studyflow/kosz).`, "Usuń folder", true)
    : await ask("Usunąć materiał?", `„${m.name}” zniknie z listy. Plik nie jest kasowany na stałe — trafi do kosza StudyFlow (folder .studyflow/kosz).`, "Usuń", true);
  if (!ok) return;
  await api(matApi(s.id, kind, "/delete"), "POST", { name: m.name });
  if (await loadClass(s.id + "/" + kind)) render(true);
}
async function openTerminal(sid, kind) {
  await api("/api/claude/terminal", "POST", { subject: sid, kind });
  toast(`Otworzyłem rozmowę „${subjName(sid)} – ${kindName(sid, kind)}”. Na telefonie znajdziesz ją w aplikacji Claude → Code.`, 7000);
}

// ================================================================= CZYTNIK (lekcje, transkrypcje, strona nauki)
function viewReader(r) {
  const path = r.raw.slice("czytaj/".length) || "index.html";
  const src = `${CONTENT_ORIGIN}/nauka/` + path;
  const cur = { path: (() => { try { return decodeURIComponent(path); } catch { return path; } })(), act: 0 };
  const title = h("span", { class: "title" }, cur.path.split("/").pop());
  const frame = h("iframe", { src, title: "Strona nauki" });
  // ramka ma inny origin — tytuł, ścieżkę i aktywność podaje skrypt dopisywany przez serwer (app.FRAME_SCRIPT)
  const onMsg = (e) => {
    const d = e.data;
    if (e.origin !== CONTENT_ORIGIN || e.source !== frame.contentWindow || !d || d.sf !== 1) return;
    if (d.type === "page" && typeof d.path === "string" && d.path.startsWith("/nauka/")) {
      try { cur.path = decodeURIComponent(d.path.slice(7)) || "index.html"; } catch { /* */ }
      title.textContent = String(d.title || "").slice(0, 200) || cur.path.split("/").pop();
    } else if (d.type === "act") cur.act = Date.now();
  };
  window.addEventListener("message", onMsg);
  readerTimer(frame, cur, () => window.removeEventListener("message", onMsg));
  const ownWindow = async () => {
    const r = await api("/api/window/site", "POST", { path: cur.path });
    if (!r.ok) window.open(r.url, "_blank", "noopener");
    if (history.length > 1) history.back(); else go("#dzis");
  };
  return h("div", { class: "page wide" }, h("div", { class: "reader" },
    h("div", { class: "bar" },
      btn("Wróć", () => (history.length > 1 ? history.back() : go("#dzis")), "ghost sm", "back"),
      title, h("span", { class: "grow" }),
      btn("Odśwież", () => { frame.src = naukaUrl(cur.path); }, "ghost sm", "refresh"),
      btn("Osobne okno", ownWindow, "ghost sm", "layers", { title: "Otwórz stronę nauki w osobnym oknie — panel zostaje obok" }),
      h("a", { class: "btn ghost sm", href: src, target: "_blank", rel: "noopener", title: "Otwórz w przeglądarce (np. do druku)" }, icon("external"), "W przeglądarce")),
    frame));
}

// Czas nauki w czytniku panelu (każda strona w ramce; czas.js liczy tylko poza ramką — w osobnym oknie i przeglądarce)
function readerTimer(frame, cur, done) {
  let acc = 0, last = Date.now(), lastAct = Date.now();
  const act = () => { lastAct = Date.now(); };
  ["mousemove", "keydown", "wheel", "mousedown"].forEach((e) => document.addEventListener(e, act, { passive: true }));
  window.addEventListener("blur", act);  // klik w PDF przenosi fokus do ramki — to też aktywność
  const flush = () => {
    const sec_ = Math.round(acc / 1000); acc = 0;
    if (sec_ >= 1 && cur.path) navigator.sendBeacon("/api/study-time", new Blob([JSON.stringify({ path: cur.path, seconds: sec_ })], { type: "application/json" }));
  };
  let n = 0;
  const t = setInterval(() => {
    const now = Date.now();
    if (!document.body.contains(frame)) { flush(); clearInterval(t); done(); return; }
    if (cur.act > lastAct) lastAct = cur.act;  // ruch myszy / klawiatura w ramce (postMessage)
    if (document.visibilityState === "visible" && document.hasFocus() && now - lastAct < 10 * 60000) acc += Math.min(now - last, 10000);
    last = now;
    if (++n % 6 === 0) flush();
  }, 5000);
}

// Czas nauki — podsumowanie z /api/study-time/summary (odświeżane co najwyżej raz na minutę)
let STUDY = null, studyAt = 0;
function loadStudy() {
  if (Date.now() - studyAt < 60000) return;
  studyAt = Date.now();
  api("/api/study-time/summary?days=14").then((r) => { const changed = JSON.stringify(r) !== JSON.stringify(STUDY); STUDY = r; if (changed) { rendered.sig = null; render(); } }).catch(() => {});
}
function studyCard() {
  loadStudy();
  const st = STUDY;
  if (!st) return h("div", { class: "card small muted" }, "Wczytuję…");
  if (!st.total) return h("div", { class: "card small muted" }, icon("clock"), " Tu zobaczysz, ile czasu uczysz się na stronie nauki. Liczy się tylko aktywny czas w aplikacji.");
  const week = st.daily.slice(-7), max = Math.max(60, ...week.map((d) => d.secs));
  const bars = h("div", { class: "study-bars" }, week.map((d) => h("div", { class: "b" + (d.date === S.today ? " today" : ""), title: `${cap(plDate(d.date))}: ${d.secs ? fmtSecs(d.secs) : "—"}` },
    h("i", { style: { height: `${Math.max(d.secs ? 6 : 2, Math.round((d.secs / max) * 100))}%` } }), h("span", {}, WD_SHORT[(parseISO(d.date).getDay() + 6) % 7]))));
  const subjects = st.subjects.slice(0, 4).map((x) => h("div", { class: "study-subj" }, h("span", { class: "dot", style: { background: subjColor(x.id) } }), h("span", { class: "grow" }, x.name), h("b", {}, fmtSecs(x.secs))));
  return h("div", { class: "card study" },
    h("div", { class: "study-nums" },
      h("div", {}, h("b", {}, st.today ? fmtSecs(st.today) : "0 min"), h("span", {}, "dziś")),
      h("div", {}, h("b", {}, fmtSecs(st.week) || "0 min"), h("span", {}, "ostatnie 7 dni"))),
    bars, subjects.length ? h("div", { class: "study-list" }, subjects) : null,
    st.top_week.length ? h("details", { class: "adv" }, h("summary", {}, "Najdłużej czytane w tym tygodniu"),
      h("div", { class: "study-list" }, st.top_week.slice(0, 6).map((x) => h("a", { class: "study-subj", href: readerHref(x.path) }, h("span", { class: "grow" }, x.title), h("b", {}, fmtSecs(x.secs)))))) : null);
}

// ================================================================= NAGRANIA
function viewRecordings() {
  const page = h("div", { class: "page" }, head("Nagrania", "Dodaj nagrania z dyktafonu lub telefonu — StudyFlow sam rozpozna, z jakich są zajęć."));
  const input = h("input", { type: "file", multiple: true, accept: "audio/*,video/*", hidden: true, onchange: () => upload(input.files) });
  const drop = h("div", { class: "drop", onclick: () => input.click() },
    h("div", { class: "big" }, icon("inbox")), h("strong", {}, "Przeciągnij tutaj nagrania"), h("span", { class: "muted small" }, "albo kliknij, żeby wybrać pliki · mp3, m4a, wav i inne"));
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); e.stopPropagation(); drop.classList.remove("over"); upload(e.dataTransfer.files); });
  page.append(h("div", { class: "cols-2" }, h("div", {}, drop, input), receiveCard()));
  page.append(h("p", { class: "small muted", style: "margin:12px 2px 0" }, icon("info"), " Wskazówka: jeśli w LocalSend ustawisz folder zapisu na ",
    h("a", { href: "#", onclick: (e) => { e.preventDefault(); api("/api/open-folder", "POST", { which: "drop" }); } }, "_wrzuc_nagrania"),
    ", nagrania będą dodawane zawsze, bez klikania."));

  const recs = [...S.data.recordings].sort((a, b) => (b.start || "").localeCompare(a.start || ""));
  const un = recs.filter((r) => r.status === "unassigned");
  if (un.length) page.append(sec(`Do przypisania · ${un.length}`), h("div", { class: "stack" }, un.map(assignCard)));
  const rest = recs.filter((r) => r.status !== "unassigned");
  page.append(sec("Wszystkie nagrania", rest.length ? String(rest.length) : null),
    h("div", { class: "card flush" }, rest.length ? rest.map(recRow) : emptyBox("mic", "Nie ma jeszcze nagrań.")));
  return page;
}
async function upload(files) {
  if (!files || !files.length) return;
  const fd = new FormData();
  for (const f of files) fd.append("files", f, f.name);
  toast(`Dodaję ${plural(files.length, "plik", "pliki", "plików")}…`, 60000);
  const r = await api("/api/upload", "POST", fd);
  const ok = r.imported.filter((x) => x.status !== "unassigned").length;
  const dup = r.imported.filter((x) => x.duplicate).length;
  const un = r.imported.length - ok;
  toast(`Dodano ${r.imported.length}: ${ok} przypisane do zajęć` + (un ? `, ${un} do przypisania` : "") + (dup ? `, ${dup} już było` : ""), 6000);
  refresh();
}
function assignCard(r) {
  const f = h("form", { class: "form", onsubmit: async (e) => {
    e.preventDefault(); const d = formData(f);
    if (!d.subject) { toast("Wybierz przedmiot"); return; }
    await api(`/api/recordings/${r.id}/assign`, "POST", d); toast("Przypisano"); refresh(); } },
    field("Przedmiot", sel("subject", subjectOptions(true), "", { onchange: (e) => f.kind.replaceChildren(...sel("kind", formOptions(e.target.value), DEFAULT_FORM).children) })),
    field("Forma zajęć", sel("kind", formOptions(null), DEFAULT_FORM)),
    field("Początek nagrania", h("input", { type: "datetime-local", name: "start", value: (r.start || "").slice(0, 16),
      onchange: async (e) => { const m = await api(`/api/recordings/${r.id}/suggest`, "POST", { start: e.target.value });
        if (m.match) { f.subject.value = m.match.subject; f.kind.replaceChildren(...sel("kind", formOptions(m.match.subject), m.match.kind).children); f.kind.value = m.match.kind; toast(`Pasuje do: ${subjName(m.match.subject)} · ${kindName(m.match.subject, m.match.kind)}`); } } })),
    h("div", { class: "row wide" }, h("button", { class: "btn primary" }, icon("check"), "Przypisz"), btn("Usuń", () => delRec(r), "ghost danger", "trash")));
  const src = { filename: "z nazwy pliku", metadata: "z danych nagrania", mtime: "z daty pliku — może być niedokładna", manual: "wpisana ręcznie" }[r.start_source] || "";
  return h("div", { class: "card assign" },
    h("div", { class: "row" }, h("div", { class: "todo", style: "padding:0;border:0" }, h("div", { class: "ic warn" }, icon("mic"))),
      h("div", { class: "grow" }, h("div", { style: "font-weight:600" }, r.original_name),
        h("div", { class: "small muted" }, r.start ? `${cap(plDate(r.start))}, ${fmtTime(r.start)} (${src}) · ${fmtDur(r.duration)} — nie pasuje do żadnych zajęć z planu.` : "Nie udało się ustalić, kiedy było nagranie."))),
    f);
}
function recRow(r) {
  return h("div", { class: "rec" },
    h("span", { class: "dot", style: { background: subjColor(r.subject) } }),
    h("div", { class: "grow" },
      h("div", { style: "font-weight:560" }, `${subjName(r.subject)}${r.kind && r.kind !== DEFAULT_FORM ? " · " + kindName(r.subject, r.kind) : ""}`),
      h("div", { class: "small muted" }, [r.start ? `${cap(plDate(r.start))}, ${fmtTime(r.start)}` : null, fmtDur(r.duration), r.speakers ? plural(r.speakers, "mówca", "mówców", "mówców") : null].filter(Boolean).join(" · ")),
      r.timings && r.status === "done" ? h("div", { class: "small faint", title: (r.timings.phases || []).map((p) => `${p.name}: ${fmtSecs(p.secs)}`).join("\n") }, icon("clock"), " ", timingText(r.timings, "Transkrypcja trwała")) : null,
      r.error ? h("div", { class: "small", style: "color:var(--bad);margin-top:2px" }, r.error) : null),
    statusPill(r),
    h("div", { class: "acts" },
      r.transcript ? iconBtn("doc", "Otwórz transkrypcję", () => go(readerHref(r.transcript.replace(/\.md$/, ".html")))) : null,
      ["ready", "error", "done"].includes(r.status) ? iconBtn("refresh", r.status === "done" ? "Zrób transkrypcję ponownie" : "Zrób transkrypcję", () => api(`/api/recordings/${r.id}/transcribe`, "POST").then(() => { toast("Dodano do kolejki"); refresh(); })) : null,
      iconBtn("edit", "Przypisz do innych zajęć", () => api(`/api/recordings/${r.id}/unassign`, "POST").then(() => { toast("Nagranie czeka teraz na przypisanie (u góry)"); refresh(); })),
      iconBtn("trash", "Usuń", () => delRec(r), "danger")));
}
async function delRec(r) {
  if (!(await ask("Usunąć nagranie?", `„${r.original_name}” zniknie z listy. Plik trafi do kosza StudyFlow, a transkrypcja i lekcje zostaną.`, "Usuń", true))) return;
  await api(`/api/recordings/${r.id}`, "DELETE"); refresh();
}

// ================================================================= PLAN
function viewPlan() {
  const sem = S.data.semester;
  const page = h("div", { class: "page" }, head("Plan zajęć", semLabel(sem.code) || (sem.start ? `Semestr od ${shortDate(sem.start)}` : "Tydzień zajęć — kliknij w wolne miejsce, żeby dodać zajęcia."),
    [weekOffset ? btn("Ten tydzień", () => { weekOffset = 0; render(true); }, "ghost") : null, btn("Dodaj do planu", () => planDialog({}), "primary", "plus")]));
  page.append(h("p", { class: "small muted plan-tip" }, icon("info"), " Kliknij godzinę w tygodniu albo przeciągnij, żeby zaznaczyć dokładny czas — potem wybierz, co to jest."));
  page.append(weekGrid());
  const evs = [...S.data.events].sort((a, b) => (a.date + a.time).localeCompare(b.date + b.time));
  const future = evs.filter((e) => e.date >= S.today), past = evs.filter((e) => e.date < S.today);
  page.append(h("div", { class: "cols", style: "margin-top:10px" },
    h("div", {}, sec("Kolokwia, egzaminy, terminy", h("a", { href: "#", onclick: (e) => { e.preventDefault(); planDialog({ type: "kolokwium" }); } }, "+ Dodaj")),
      eventsCard(future, "Brak terminów — dodaj kolokwia, żeby Claude wiedział, na co się przygotować."),
      past.length ? h("details", { class: "adv" }, h("summary", {}, `Minione (${past.length})`), h("div", {}, eventsCard(past.reverse(), ""))) : null),
    h("div", {}, sec("Semestr"), semesterCard())));
  return page;
}
function semesterCard() {
  const sem = S.data.semester;
  const f = h("form", { class: "form sem-form", onsubmit: async (e) => { e.preventDefault();
    const d = formData(f);
    await api("/api/semester", "POST", { code: semCodeOf(d), name: d.name, start: d.start, end: d.end, days_off: S.data.days_off }); toast("Zapisano"); refresh(); } },
    sem.code ? null : h("div", { class: "note wide", style: "padding:10px 12px" }, icon("info"), h("div", {}, "Wybierz, który to semestr (np. Z1 — zimowy, 1. rok). Dzięki temu na koniec semestru przeniesiesz plan dalej.")),
    field("Semestr", semCodeFields(sem.code), "wide"),
    field("Nazwa", h("input", { name: "name", value: sem.name, placeholder: SEM_NAME_HINT }), "wide"),
    field("Początek", h("input", { type: "date", name: "start", value: sem.start })),
    field("Koniec", h("input", { type: "date", name: "end", value: sem.end })),
    h("div", { class: "wide row between" }, h("span", { class: "small faint" }, "Pierwszy tydzień semestru = nieparzysty."), h("button", { class: "btn sm" }, "Zapisz")));
  const offDate = h("input", { type: "date" }), offNote = h("input", { placeholder: "np. Dzień rektorski" });
  const holForm = h("form", { "data-autosave": "" }, toggle("polish_holidays", S.data.settings.polish_holidays !== false, "Polskie święta to dni wolne",
    "Np. 1 i 11 listopada, Wigilia, Boże Ciało — wykrywane automatycznie, także w kolejnych latach."));
  holForm.addEventListener("change", async () => { await api("/api/settings", "POST", formData(holForm)); toast("Zapisano"); refresh(); });
  const semHol = (S.holidays || []).filter((x) => (!sem.start || x.date >= sem.start) && (!sem.end || x.date <= sem.end) && x.date >= S.today);
  return h("div", { class: "card" }, f,
    h("div", { style: "margin-top:18px;padding-top:14px;border-top:1px solid var(--line-2)" },
      holForm,
      semHol.length ? h("details", { class: "adv", style: "margin:10px 0 4px" }, h("summary", {}, `Najbliższe święta (${semHol.length})`),
        h("div", { class: "row" }, semHol.map((x) => h("span", { class: "pill", title: x.name }, `${shortDate(x.date)} · ${x.name}`)))) : null,
      h("div", { class: "field", style: "margin:16px 0 8px" }, "Inne dni wolne (np. dni rektorskie)"),
      h("div", { class: "row", style: "margin-bottom:10px" }, S.data.days_off.length ? S.data.days_off.map((d, i) => h("span", { class: "pill" }, `${shortDate(d.date)}${d.note ? " · " + d.note : ""}`,
        h("a", { href: "#", style: "color:inherit", onclick: async (e) => { e.preventDefault();
          await api("/api/semester", "POST", { ...sem, days_off: S.data.days_off.filter((_, j) => j !== i) }); refresh(); } }, "×"))) : h("span", { class: "small faint" }, "brak")),
      h("div", { class: "days-off-add" }, offDate, offNote, btn("Dodaj", async () => { if (!offDate.value) return;
        await api("/api/semester", "POST", { ...sem, days_off: [...S.data.days_off, { date: offDate.value, note: offNote.value }] }); refresh(); }, "sm"))));
}

// ================================================================= USTAWIENIA
function viewSettings(r) {
  const page = h("div", { class: "page" }, head("Ustawienia"));
  const section = (ic, title, desc, ...content) => h("div", { class: "set" },
    h("div", {}, h("h3", { class: "row", style: "gap:8px" }, icon(ic), title), h("p", {}, desc)), h("div", {}, content));
  const st = S.data.settings;

  const lang = h("form", { class: "form", onsubmit: async (e) => { e.preventDefault(); await api("/api/settings", "POST", formData(lang)); toast("Zapisano"); refresh(); } },
    field("Zajęcia są prowadzone", sel("class_language", { en: "po angielsku", pl: "po polsku", auto: "w różnych językach (wykryj)" }, st.class_language)),
    field("Uczę się", sel("study_language", { pl: "po polsku", en: "po angielsku" }, st.study_language)),
    field("Terminy w lekcjach", sel("terminology", S.terminology, st.terminology), "wide"),
    h("div", { class: "wide" }, h("button", { class: "btn primary sm" }, "Zapisz")));
  page.append(section("lang", "Język", "Np. zajęcia po angielsku, a nauka po polsku z polskimi terminami — albo wszystko po polsku. Każdy przedmiot może mieć własne ustawienie.", h("div", { class: "card" }, lang)));

  const imp = h("form", { class: "form", onsubmit: async (e) => { e.preventDefault(); const d = formData(imp); d.receive_minutes = Number(d.receive_minutes); await api("/api/settings", "POST", d); toast("Zapisano"); refresh(); } },
    field("Folder, do którego trafiają pliki z telefonu", h("input", { name: "receive_folder", value: st.receive_folder, placeholder: S.receive_folder }), "wide", "Puste = folder Pobrane. LocalSend zapisuje tam domyślnie."),
    field("Odbieraj nagrania przez", sel("receive_minutes", { 10: "10 minut", 15: "15 minut", 30: "30 minut", 60: "godzinę", 120: "2 godziny" }, st.receive_minutes)),
    h("div", { class: "wide" }, toggle("auto_transcribe", st.auto_transcribe, "Od razu zamieniaj nagrania na tekst", "Transkrypcja zaczyna się sama po dodaniu nagrania.")),
    h("details", { class: "adv wide" }, h("summary", {}, "Zaawansowane"), h("div", { class: "form" },
      field("Nagranie może się zacząć przed zajęciami o (min)", h("input", { type: "number", name: "match_tolerance_min", value: st.match_tolerance_min, min: 0, max: 90 })))),
    h("div", { class: "wide" }, h("button", { class: "btn primary sm" }, "Zapisz")));
  page.append(section("inbox", "Nagrania", "Skąd StudyFlow bierze nagrania i co z nimi robi.", h("div", { class: "card" }, imp)));

  page.append(section("cpu", ["Rozpoznawanie mowy", helpBtn("whisper")], "Zamienia nagrania na tekst — na Twoim komputerze, nic nie jest wysyłane do internetu.", engineCard()));
  page.append(section("users", ["Kto mówi", h("button", { class: "help-btn", type: "button", title: "Jak to zrobić? (krok po kroku)",
    onclick: () => helpDialog("whisper", "diarize") }, "?")], "Oddziela wypowiedzi prowadzącego od pytań i komentarzy studentów.", speakersCard()));
  page.append(isGemini()
    ? section("sparkles", ["AI: Gemini", helpBtn("gemini")], "Tworzy lekcje i rozmawia z Tobą w CMD w oknie rozmowy. Korzysta z Twojego konta Google (Antigravity CLI).", aiCard())
    : section("sparkles", ["Claude", helpBtn("claude")], "Tworzy lekcje i rozmawia z Tobą o materiale. Korzysta z Twojego konta Claude.", aiCard()));
  page.append(section("sparkles", ["Automatyzacja", helpBtn("auto")], "Lekcje, które robią się same, i powiadomienia w rogu ekranu — także gdy pracujesz w innym programie.", automationCard()));
  page.append(section("phone", "Telefon i Tailnet", `Co ma się samo włączać przy otwarciu tego projektu. Domyślnie nic — samo otwarcie aplikacji nie zużywa tokenów ${aiName()}.`, remoteCard()));

  page.append(section("calendar", "Semestr", "Na koniec semestru zmienia się plan: część przedmiotów przechodzi dalej, reszta trafia do archiwum.", semesterSettingsCard()));

  const df = h("form", { class: "stack", onsubmit: async (e) => { e.preventDefault(); const d = formData(df);
    if (d.project_name && S.project && d.project_name !== S.project.name) { await api("/api/config", "POST", { project_name: d.project_name }); toast("Zapisano"); }
    if (d.data_dir === S.data_dir) { refresh(); return; }
    if (!(await ask("Zmienić folder?", "Obecne przedmioty i lekcje zostaną w starym folderze — StudyFlow zacznie korzystać z nowego.", "Zmień"))) return;
    await api("/api/config", "POST", { data_dir: d.data_dir }); toast("Zapisano"); refresh(); } },
    S.project ? field("Nazwa projektu", h("input", { name: "project_name", value: S.project.name })) : null,
    field("Folder", h("input", { name: "data_dir", value: S.data_dir })),
    h("div", { class: "row" }, h("button", { class: "btn sm" }, "Zapisz"), btn("Otwórz folder", () => api("/api/open-folder", "POST", {}), "ghost sm", "folder"),
      btn("Inne projekty…", () => api("/api/launcher", "POST").then(() => toast("Otwieram listę projektów…")), "ghost sm", "layers")));
  page.append(section("folder", "Projekt", "Ten projekt to niezależny folder z całą nauką (wszystkie semestry). Inne projekty (np. drugi kierunek) otwierasz w osobnych oknach.", h("div", { class: "card" }, df)));
  page.append(section("clock", "Historia zadań", `Co StudyFlow robił i ile to trwało: pobieranie, transkrypcje, lekcje ${aiName()}.`, historyCard()));
  page.append(section("refresh", "Kopie zapasowe", "Robią się same: raz dziennie i zawsze przed aktualizacją StudyFlow. Leżą poza folderem aplikacji, więc aktualizacja ich nie usunie.", backupsCard()));
  const about = section("info", "O programie", "Wersja, aktualizacje i licencje.", aboutCard());
  about.dataset.anchor = "o-programie"; // #ustawienia/o-programie (np. klik w powiadomienie o aktualizacji)
  page.append(about);
  page.append(h("p", { class: "small faint", style: "text-align:center;margin-top:30px" }, `StudyFlow ${S.version} · działa lokalnie na tym komputerze`));
  return page;
}
// Ustawienia → O programie: wersja, aktualizacja z GitHuba (updates.py), licencje
function agoText(ts) {
  if (!ts) return "jeszcze nie sprawdzano";
  const min = Math.round((Date.now() / 1000 - ts) / 60);
  return min < 1 ? "przed chwilą" : min < 60 ? `${min} min temu` : min < 48 * 60 ? `${Math.round(min / 60)} godz. temu` : `${Math.round(min / 1440)} dni temu`;
}
async function licenseDialog(which) {
  let r;
  try { r = await api("/api/licenses/" + which); } catch { return; }
  const body = h("div", { class: "md" });
  body.innerHTML = r.name.endsWith(".md") ? md(r.text) : `<pre>${escHtml(r.text)}</pre>`;
  modal(h("h2", {}, which === "license" ? "Licencja StudyFlow (MIT)" : "Licencje innych części"), body, acts(btn("Zamknij", closeModal, "primary")));
}
async function startUpdate(u) {
  if (!(await ask(`Zaktualizować do ${u.latest}?`,
    "StudyFlow pobierze instalator z GitHuba, sprawdzi jego sumę kontrolną i zainstaluje nową wersję. Na chwilę się zamknie i sam uruchomi ponownie. Trwające transkrypcje i lekcje zostaną przerwane — projekty, nagrania i ustawienia zostają.",
    "Zaktualizuj"))) return;
  try { await api("/api/update", "POST", { action: "install" }); } catch { /* api() pokazał powód */ }
  refresh();
}
function aboutCard() {
  const u = S.update || {};
  const inst = u.install || {};
  let row;
  if (inst.phase === "download") row = statusRow(true, `Pobieram StudyFlow ${u.latest}… ${Math.round((inst.progress || 0) * 100)}%`, "Z oficjalnego wydania na GitHubie.", "loader");
  else if (inst.phase === "starting") row = statusRow(true, "Uruchamiam instalator…", "StudyFlow zaraz się zamknie i uruchomi w nowej wersji.", "loader");
  else if (inst.phase === "error") row = statusRow(false, "Aktualizacja się nie udała", inst.error);
  else if (u.available) row = statusRow(false, `Jest nowa wersja: ${u.latest}`, `Masz ${u.current}.` + (u.setup ? "" : " Ta kopia nie pochodzi z instalatora — zaktualizuj ją ręcznie (strona wydania)."), "download");
  else row = statusRow(true, `StudyFlow ${u.current || S.version}`, u.error || (u.checked_at ? `Masz najnowszą wersję · sprawdzono ${agoText(u.checked_at)}` : "Jeszcze nie sprawdzano aktualizacji"));
  const busy = ["download", "starting"].includes(inst.phase);
  const notes = u.notes ? h("div", { class: "md" }) : null;
  if (notes) notes.innerHTML = md(u.notes);
  const f = h("form", { class: "form", "data-autosave": "", onsubmit: (e) => e.preventDefault() },
    h("div", { class: "wide" }, toggle("check_updates", u.auto !== false, "Sprawdzaj aktualizacje raz dziennie",
      "Pyta tylko GitHuba o numer najnowszej wersji — bez żadnych danych o Tobie. Niczego nie instaluje bez Twojego kliknięcia.")));
  f.check_updates.addEventListener("change", async () => { await api("/api/update", "POST", { auto: f.check_updates.checked }); toast("Zapisano"); refresh(); });
  return h("div", { class: "card stack" }, row,
    h("div", { class: "row" },
      u.can_install && !busy ? btn(`Zaktualizuj do ${u.latest}`, () => startUpdate(u), "primary sm", "download") : null,
      u.available && !u.setup ? h("a", { class: "btn primary sm", href: u.url, target: "_blank", rel: "noopener" }, icon("external"), "Strona wydania") : null,
      busy ? null : btn("Sprawdź teraz", async (e) => { e.target.disabled = true;
        const r = await api("/api/update", "POST", { action: "check" }).catch(() => null);
        toast(!r ? "Nie udało się sprawdzić" : r.error || (r.available ? `Jest nowa wersja ${r.latest}` : "Masz najnowszą wersję"), 5000); refresh(); }, "ghost sm", "refresh")),
    notes ? h("details", { class: "adv", open: u.available || null }, h("summary", {}, u.available ? `Co nowego w ${u.latest}` : `Co nowego w ${u.current}`), notes) : null,
    f,
    h("div", { class: "row small" },
      h("a", { href: "#", onclick: (e) => { e.preventDefault(); licenseDialog("license"); } }, "Licencja (MIT)"), " · ",
      h("a", { href: "#", onclick: (e) => { e.preventDefault(); licenseDialog("notices"); } }, "Licencje innych części"), " · ",
      ext("https://github.com/stasiron/StudyFlow", "Kod na GitHubie")),
    h("p", { class: "small faint", style: "margin:0" }, "StudyFlow nie jest produktem Anthropic ani nie jest z nim powiązany. „Claude” i „Claude Code” to znaki towarowe Anthropic."));
}
function automationCard() {
  const st = S.data.settings;
  const f = h("form", { class: "form", "data-autosave": "", onsubmit: (e) => e.preventDefault() },
    h("div", { class: "wide" }, toggle("auto_lessons", st.auto_lessons !== false, "Auto-lekcje po „Komplet”",
      `Gdy przy zajęciach klikniesz „Komplet” (nagranie i materiały są już dodane), ${aiName()} sam zrobi z nich lekcję. ${aiQuota()}`)),
    h("div", { class: "wide" }, toggle("notifications", st.notifications !== false, "Powiadomienia Windows",
      "„Lekcja gotowa”, „Transkrypcja gotowa” w prawym dolnym rogu ekranu, gdy StudyFlow nie jest na wierzchu. Klik otwiera lekcję.")),
    h("div", { class: "wide" }, toggle("keep_in_tray", st.keep_in_tray !== false, "Po zamknięciu okna działaj w tle",
      "Zamknięcie okna chowa StudyFlow do zasobnika (ikona przy zegarze) — transkrypcje i auto-lekcje robią się dalej. Pełne wyjście: prawy przycisk na ikonie → Zakończ.")));
  for (const name of ["auto_lessons", "notifications", "keep_in_tray"]) {
    f[name].addEventListener("change", async () => { await api("/api/settings", "POST", { [name]: f[name].checked }); toast("Zapisano"); refresh(); });
  }
  return h("div", { class: "card" }, f);
}
// Ustawienia → Historia zadań (z pliku .studyflow/historia_zadan.jsonl — przetrwa restart)
let historyData = null;
function historyCard() {
  const card = h("div", { class: "card flush hist" }, h("div", { class: "small muted", style: "padding:14px" }, "Wczytuję…"));
  const show = (list) => {
    if (!list.length) { card.replaceChildren(emptyBox("clock", "Jeszcze nic się nie wydarzyło.")); return; }
    const sums = {};
    for (const j of list) if (j.status === "done" && j.timings && j.timings.took) { const k = j.kind; sums[k] = sums[k] || { n: 0, s: 0 }; sums[k].n++; sums[k].s += j.timings.took; }
    const avg = Object.entries(sums).map(([k, v]) => h("span", { class: "pill" }, `${k === "lesson" ? "Lekcje" : (JOB_KIND[k] || [k])[0]}: śr. ${fmtSecs(v.s / v.n)}`));
    const rows = list.slice(0, 40).map((j) => {
      const [label, ic] = jobLabel(j);
      const t = j.timings || {};
      return h("div", { class: "rec", style: "cursor:pointer", onclick: () => jobDialog(j.id) },
        icon(j.status === "error" ? "alert" : j.status === "cancelled" ? "x" : ic),
        h("div", { class: "grow" }, h("div", { style: "font-weight:560" }, j.title),
          h("div", { class: "small muted" }, [j.started ? fmtTs(j.started) : fmtTs(j.created), t.wait >= 30 ? `w kolejce ${fmtSecs(t.wait)}` : null,
            (t.phases || []).filter((p) => p.secs >= 1).slice(0, 4).map((p) => `${p.name} ${fmtSecs(p.secs)}`).join(", ") || null].filter(Boolean).join(" · "))),
        h("span", { class: "pill " + ({ done: "ok", error: "bad", cancelled: "" }[j.status] || "") }, j.status === "done" ? fmtSecs(t.took) : ({ error: "błąd", cancelled: "anulowano" }[j.status] || j.status)));
    });
    card.replaceChildren(avg.length ? h("div", { class: "row wrap", style: "padding:12px 14px;gap:6px" }, avg) : null, ...rows);
  };
  if (historyData) show(historyData);
  api("/api/jobs/history?limit=300").then((r) => { historyData = r.jobs; show(r.jobs); }).catch(() => {});
  return card;
}
function semesterSettingsCard() {
  const sem = S.data.semester, hist = S.data.semesters || [];
  const dates = (x) => (x.start || x.end ? `${x.start ? shortDate(x.start) : "?"} – ${x.end ? shortDate(x.end) : "?"}` : "bez dat");
  return h("div", { class: "card stack" },
    h("div", { class: "row between" },
      h("div", {}, h("div", { style: "font-weight:600" }, sem.code ? semLabel(sem.code) : "Nie wybrano semestru"),
        h("div", { class: "small muted" }, sem.code ? dates(sem) : "Ustaw go w Plan → Semestr (np. Z1).")),
      sem.code ? btn("Zakończ semestr…", endSemesterDialog, "", "check") : btn("Ustaw semestr", () => go("#plan"), "sm")),
    hist.length ? h("details", { class: "adv" }, h("summary", {}, `Poprzednie semestry (${hist.length})`),
      h("div", { class: "stack", style: "gap:6px;margin-top:8px" }, [...hist].reverse().map((x) => h("div", { class: "small" },
        h("b", {}, semLabel(x.code)), ` · ${dates(x)} · w archiwum: ${S.data.subjects.filter((s) => s.archived === x.code).length}`)))) : null);
}
async function endSemesterDialog() {
  const old = S.data.semester;
  let nx; try { nx = await api("/api/semester/next"); } catch { return; }
  const subs = activeSubjects(), cur = curSchedule();
  const free = cur.filter((e) => !e.subject && REPEATING.includes(e.repeat));
  const CHOICES = { plan: "Zostaje w planie", keep: "Zostaje bez planu", archive: "Archiwum" };
  const summary = h("p", { class: "small muted", style: "margin:0" });
  const f = h("form", { class: "stack", onsubmit: async (e) => { e.preventDefault();
    const d = formData(f), code = semCodeOf(d, "n");
    const subjects = Object.fromEntries(subs.map((s) => [s.id, d["c_" + s.id]]));
    const carry = free.filter((x) => d["e_" + x.id]).map((x) => x.id);
    let r;
    try { r = await api("/api/semester/end", "POST", { next: { code, name: d.n_name, start: d.n_start, end: d.n_end }, subjects, carry_entries: carry }); } catch { return; }
    closeModal(); toast(`Zaczyna się ${r.semester.code}. Do archiwum: ${r.archived}, przeniesione zajęcia: ${r.carried}.`, 6000);
    await refresh(); go("#plan"); } },
    h("div", { class: "form sem-form" },
      field("Następny semestr", semCodeFields(nx.code, "n")), field("Nazwa", h("input", { name: "n_name", placeholder: SEM_NAME_HINT })),
      field("Początek", h("input", { type: "date", name: "n_start", value: nx.start })), field("Koniec", h("input", { type: "date", name: "n_end", value: nx.end }))),
    h("div", { class: "field" }, "Co z przedmiotami?"),
    subs.length ? h("div", { class: "card flush" }, subs.map((s) => {
      const n = cur.filter((e) => e.subject === s.id).length;
      return h("div", { class: "arch-row" },
        h("span", {}, h("span", { class: "dot", style: { background: s.color } }), h("b", {}, s.name),
          h("span", { class: "small muted" }, n ? " · " + plural(n, "wpis", "wpisy", "wpisów") + " w planie" : " · bez planu")),
        sel("c_" + s.id, CHOICES, "archive"));
    })) : h("p", { class: "small muted" }, "Nie masz aktywnych przedmiotów."),
    free.length ? h("details", { class: "adv" }, h("summary", {}, `Inne wpisy w planie (${free.length})`),
      h("div", { class: "stack", style: "gap:6px;margin-top:8px" }, free.map((x) => toggle("e_" + x.id, false, `${x.title || "Wpis"} · ${WD_SHORT[x.weekday]} ${x.start}–${x.end}`, "Przenieś do nowego semestru")))) : null,
    h("p", { class: "small muted", style: "margin:0" }, "„Zostaje w planie” — zajęcia przechodzą do nowego semestru (sprawdź potem godziny). „Bez planu” — przedmiot zostaje na liście, plan ułożysz od nowa. „Archiwum” — znika z list, ale lekcje i pliki zostają. Stary plan zostaje w historii (poprzednie tygodnie)."),
    summary,
    acts(btn("Anuluj", closeModal, "ghost"), h("button", { class: "btn primary" }, "Zakończ semestr")));
  const update = () => {
    const d = formData(f), code = semCodeOf(d, "n");
    const c = { plan: 0, keep: 0, archive: 0 };
    subs.forEach((s) => c[d["c_" + s.id]]++);
    summary.textContent = `${old.code} → ${code || "?"}: w planie ${c.plan}, bez planu ${c.keep}, do archiwum ${c.archive}. Przed zmianą zrobię kopię zapasową.`;
  };
  f.addEventListener("change", update);
  f.addEventListener("input", (e) => { if (e.target.name === "n_num") update(); });
  update();
  modal(h("h2", {}, `Zakończ semestr ${old.code}`), f);
}
let BACKUPS = null;
const REASONS = { codzienna: "codzienna", reczna: "ręczna", "przed-przywroceniem": "przed przywróceniem", "pierwsza-kopia": "pierwsza kopia" };
const reasonText = (r) => REASONS[r] || (r.startsWith("przed-wersja-") ? "przed aktualizacją do " + r.slice(13) : r);
const fmtSize = (b) => (b > 1e9 ? (b / 1e9).toFixed(1) + " GB" : b > 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1e3)) + " kB");
const fmtWhen = (iso) => { const d = iso.slice(0, 10); const t = iso.slice(11, 16); return (d === S.today ? "dziś" : shortDate(d)) + ", " + t; };
function backupsCard() {
  const box = h("div", { class: "card" }, statusRow(true, "Sprawdzam…", null, "loader"));
  const fill = () => {
    const b = BACKUPS, items = b.items;
    const opts = h("form", { class: "stack", "data-autosave": "" }, toggle("backup_recordings", !!S.data.settings.backup_recordings, "Kopiuj też nagrania audio",
      "Zajmuje dużo miejsca. Bez tego kopia ma transkrypcje, lekcje, plan i ustawienia."));
    opts.addEventListener("change", async () => { await api("/api/settings", "POST", formData(opts)); toast("Zapisano"); refresh(); });
    const dir = h("form", { class: "row", onsubmit: async (e) => { e.preventDefault(); await api("/api/config", "POST", { backup_dir: dir.backup_dir.value }); BACKUPS = null; toast("Zapisano"); render(true); } },
      h("input", { name: "backup_dir", value: S.config.backup_dir || "", placeholder: b.root, style: "flex:1" }), h("button", { class: "btn sm" }, "Zapisz"));
    box.replaceChildren(
      items.length ? statusRow(true, `Ostatnia kopia: ${fmtWhen(items[0].created)}`, `${plural(items.length, "kopia", "kopie", "kopii")} · najstarsze są usuwane po 30`)
        : statusRow(false, "Nie ma jeszcze kopii", "Pierwsza zrobi się sama — albo kliknij „Zrób kopię teraz”."),
      h("div", { class: "row", style: "margin:16px 0" },
        btn("Zrób kopię teraz", async (e) => { e.currentTarget.disabled = true; await api("/api/backups", "POST"); BACKUPS = null; toast("Kopia gotowa"); render(true); }, "primary sm", "check"),
        btn("Pokaż folder", () => api("/api/open-folder", "POST", { which: "backups" }), "ghost sm", "folder")),
      items.length ? h("div", {}, items.slice(0, 5).map((x) => h("div", { class: "backup-row" },
        h("div", { class: "grow" }, h("div", { style: "font-weight:560" }, fmtWhen(x.created)), h("div", { class: "small muted" }, `${reasonText(x.reason)} · ${fmtSize(x.size)}`)),
        btn("Przywróć", async () => {
          if (!(await ask("Przywrócić tę kopię?", `Pliki projektu wrócą do stanu z ${fmtWhen(x.created)}. Najpierw zrobię kopię obecnego stanu, więc zawsze możesz to cofnąć.`, "Przywróć"))) return;
          const r = await api("/api/backups/restore", "POST", { name: x.name }); BACKUPS = null; toast(`Przywrócono ${plural(r.restored, "plik", "pliki", "plików")}`); refresh(); render(true); }, "ghost sm")))) : null,
      h("details", { class: "adv" }, h("summary", {}, "Zaawansowane"), h("div", { class: "stack" }, opts,
        field("Folder na kopie (np. OneDrive albo dysk zewnętrzny)", dir, "", "Puste = folder ustawień StudyFlow w profilu użytkownika."))));
  };
  if (BACKUPS) fill();
  api("/api/backups").then((d) => { const changed = JSON.stringify(d) !== JSON.stringify(BACKUPS); BACKUPS = d; if (changed && box.isConnected) fill(); }).catch(() => {});
  return box;
}
const statusRow = (ok, title, sub, ic) => h("div", { class: "status" }, h("div", { class: "ic" + (ok ? "" : " warn") }, icon(ic || (ok ? "check" : "alert"))), h("div", {}, h("div", { style: "font-weight:600" }, title), sub ? h("div", { class: "small muted" }, sub) : null));
function engineCard() {
  const e = ENGINE;
  if (!e) return h("div", { class: "card" }, statusRow(true, "Sprawdzam…", null, "loader"));
  if (!e.installed) {
    return h("div", { class: "card stack" }, statusRow(false, "Nie zainstalowano", "Silnik i model mowy to kilka GB — pobierasz je raz."),
      h("div", { class: "row" },
        e.nvidia ? btn("Zainstaluj (karta NVIDIA — szybko)", () => installEngine("cuda"), "primary", "inbox") : null,
        btn(e.nvidia ? "Zainstaluj bez karty graficznej" : "Zainstaluj", () => installEngine("cpu"), e.nvidia ? "ghost" : "primary", e.nvidia ? null : "inbox"),
        btn("Jak to zrobić?", () => helpDialog("whisper"), "ghost sm", "info")),
      e.error ? h("div", { class: "small", style: "color:var(--bad)" }, e.error) : null);
  }
  const st = S.data.settings.engine;
  const models = {};
  for (const k of Object.keys(e.available_models)) models[k] = `${MODEL_LABELS[k] || k}${e.models.includes(k) ? "" : " — do pobrania"}`;
  const f = h("form", { class: "stack", onsubmit: async (ev) => { ev.preventDefault(); const d = formData(f);
    await api("/api/settings", "POST", { engine: { model: d.model, denoise: d.denoise, device: d.device, batch_size: d.batch_size } });
    if (!e.models.includes(d.model)) { await api("/api/engine/download", "POST", { model: d.model, diarize: false }); toast("Zapisano — pobieram model (postęp po lewej)", 6000); }
    else toast("Zapisano");
    refresh(); } },
    field("Jakość", sel("model", models, st.model)),
    toggle("denoise", st.denoise, "Poprawiaj słabą akustykę", "Odszumianie i wyrównanie głośności przed rozpoznawaniem."),
    h("details", { class: "adv" }, h("summary", {}, "Zaawansowane"), h("div", { class: "form" },
      field("Urządzenie", sel("device", { auto: "automatycznie", cuda: "karta graficzna", cpu: "procesor" }, st.device)),
      field("Rozmiar paczki (mniej = mniej pamięci)", h("input", { type: "number", name: "batch_size", value: st.batch_size, min: 1, max: 32 })),
      h("div", { class: "wide small muted" }, `WhisperX ${e.whisperx || "?"} · modele: ${e.models_dir}`),
      h("div", { class: "wide" }, btn("Sprawdź ponownie", async () => { ENGINE = await api("/api/status/engine?refresh=true"); render(true); }, "ghost sm", "refresh")))),
    h("div", {}, h("button", { class: "btn primary sm" }, "Zapisz")));
  const hw = e.cuda ? `Karta graficzna ${e.gpu}${e.vram_gb ? ` (${e.vram_gb} GB)` : ""}` : "Procesor — działa, ale wolniej";
  const busy = (S.jobs || []).some((j) => j.kind === "download" && ["queued", "running"].includes(j.status));
  if (!e.models.includes(st.model)) return h("div", { class: "card stack" },
    statusRow(false, busy ? "Pobieram model…" : `Brak modelu „${st.model}”`, busy ? "Postęp widać po lewej. Potem nagrania same zamienią się w tekst."
      : "Silnik jest gotowy, ale bez modelu mowy nagrania nie zamienią się w tekst. Model pobierasz raz."),
    busy ? null : h("div", {}, btn(`Pobierz model ${st.model}`, () => api("/api/engine/download", "POST", { model: st.model, diarize: false })
      .then(() => { toast("Pobieram — postęp po lewej", 5000); refresh(); }), "primary sm", "inbox")), f);
  return h("div", { class: "card stack" }, statusRow(true, "Gotowe", hw), f);
}
function speakersCard() {
  const e = ENGINE;
  if (!e || !e.installed) return h("div", { class: "card" }, h("p", { class: "lead", style: "margin:0" }, "Najpierw zainstaluj rozpoznawanie mowy."));
  const st = S.data.settings.engine;
  if (e.diarization_ready) {
    const f = h("form", { class: "stack", "data-autosave": "" }, toggle("diarize", st.diarize, "Rozpoznawaj, kto mówi", "Transkrypcje oznaczą „Prowadzący” i „Student 1, 2…”."));
    f.addEventListener("change", async () => { await api("/api/settings", "POST", { engine: { diarize: formData(f).diarize } }); toast("Zapisano"); refresh(); });
    return h("div", { class: "card stack" }, statusRow(true, "Gotowe"), f);
  }
  const tok = h("form", { class: "row", onsubmit: async (ev) => { ev.preventDefault();
    await api("/api/config", "POST", { hf_token: tok.hf_token.value }); tok.hf_token.value = ""; toast("Zapisano token"); refresh(); } },
    h("input", { name: "hf_token", type: "password", autocomplete: "off", placeholder: S.config.hf_token_set ? "token zapisany — wklej nowy, żeby zmienić" : "wklej token (hf_…)", style: "flex:1" }),
    h("button", { class: "btn sm" }, "Zapisz token"));
  return h("div", { class: "card" },
    statusRow(false, "Wyłączone", "Jednorazowa konfiguracja, ok. 5 minut. Bez tego transkrypcje działają, tylko bez podziału na osoby."),
    h("ol", { class: "ol" },
      h("li", {}, "Załóż darmowe konto na ", ext("https://huggingface.co/join", "huggingface.co"), "."),
      h("li", {}, "Otwórz ", ext("https://huggingface.co/pyannote/speaker-diarization-community-1", "stronę modelu"), " i zaakceptuj warunki."),
      h("li", {}, "Utwórz token typu „Read” w ", ext("https://huggingface.co/settings/tokens", "ustawieniach konta"), " i wklej go poniżej."),
      h("li", {}, "Kliknij „Pobierz”.")),
    tok,
    h("div", { style: "margin-top:12px" }, btn("Pobierz", () => api("/api/engine/download", "POST", { model: st.model, diarize: true }).then(() => { toast("Pobieram — postęp po lewej", 5000); refresh(); }), "primary sm", "inbox", { disabled: !S.config.hf_token_set })));
}
// Ustawienia → AI: Claude albo Gemini w tym projekcie + przełączanie (ai.convert porządkuje pliki)
function aiCard() {
  const gem = isGemini();
  const conv = h("div", { class: "row" }, h("span", { class: "grow small muted" },
    `Projekt używa: ${aiName()}. Przy zmianie lekcje, plan kursu, notatki i materiały zostają — zmieniają się tylko pliki zależne od AI.`),
    btn(`Przełącz na ${gem ? "Claude" : "Gemini"}…`, () => convertAi(gem ? "claude" : "gemini"), "ghost sm", "refresh"));
  const card = gem ? geminiCard() : claudeCard();
  card.append(conv);
  return card;
}
function geminiCard() {
  if (!AI) return h("div", { class: "card stack" }, statusRow(true, "Sprawdzam…", null, "loader"));
  const recheck = btn("Sprawdź ponownie", async (e) => { e.currentTarget.disabled = true; AI = await api("/api/status/ai?refresh=true"); render(true); }, "ghost sm", "refresh");
  const g = AI.gemini || {};
  if (!g.installed) return h("div", { class: "card stack" }, statusRow(false, "Nie znaleziono Antigravity CLI", "Zainstaluj go i zaloguj się kontem Google — polecenie agy."),
    h("div", { class: "row" }, btn("Jak włączyć — krok po kroku", () => helpDialog("gemini"), "primary sm", "info"), recheck));
  const st = S.data.settings;
  const opts = { "": "domyślny (jak w agy)" };
  for (const m of AI.models || []) opts[m.id] = m.name;
  if (st.gemini_model && !opts[st.gemini_model]) opts[st.gemini_model] = st.gemini_model;
  const model = field("Model Gemini", sel("gemini_model", opts, st.gemini_model || "",
    { onchange: async (e) => { await api("/api/settings", "POST", { gemini_model: e.target.value }); toast("Zapisano"); refresh(); } }), "wide",
    "Do lekcji i do rozmowy w CMD. Wyższy poziom (High, XHigh) — lepsze lekcje, ale wolniej i większe zużycie limitu.");
  return h("div", { class: "card stack" }, statusRow(true, "Połączono", `Antigravity CLI ${g.version || ""}`.trim()),
    h("div", { class: "row" }, recheck), h("div", { class: "form" }, model),
    h("div", { class: "note" }, icon("info"), h("div", {}, "Rozmowa z Gemini działa w CMD w oknie rozmowy (bez dymków). Rozmowy z telefonu (Remote Control) są tylko w projektach z Claude.")),
    claudePromptsForm());
}
async function convertAi(to) {
  const name = to === "gemini" ? "Gemini" : "Claude";
  const what = to === "gemini"
    ? "StudyFlow zapisze zasady dla Gemini (.agents/rules/studyflow.md) w folderach zajęć. Lekcje, plan kursu, notatki, materiały i nagrania zostają bez zmian. Dotychczasowe rozmowy z Claude zostaną na liście tylko do odczytu. Rozmowy z telefonu (Remote Control) przestaną działać."
    : "StudyFlow usunie zasady dla Gemini z folderów zajęć (tylko pliki, które sam zapisał). Lekcje, plan kursu, notatki, materiały i nagrania zostają bez zmian. Rozmowy z Gemini zostaną na liście tylko do odczytu.";
  if (!(await ask(`Przełączyć projekt na ${name}?`, what, "Przełącz"))) return;
  let r; try { r = await api("/api/ai/convert", "POST", { to }); } catch { return; }
  toast(`Projekt używa teraz ${name}. Dodano plików: ${r.added}, usunięto: ${r.removed}.` + (r.warnings.length ? " " + r.warnings.join(" ") : ""), 10000);
  if (S.data && S.data.settings) S.data.settings.ai_provider = to;  // karta od razu w nowym trybie; stan agy i modele zaraz dojdą
  render(true);
  try { AI = await api("/api/status/ai?refresh=true"); } catch { /* później */ }
  refresh();
}
function claudeCard() {
  if (!CLAUDE) return h("div", { class: "card" }, statusRow(true, "Sprawdzam…", null, "loader"));
  const recheck = btn("Sprawdź ponownie", async (e) => { e.currentTarget.disabled = true; CLAUDE = await api("/api/status/claude?refresh=true"); render(true); }, "ghost sm", "refresh");
  if (!CLAUDE.installed) return h("div", { class: "card stack" }, statusRow(false, "Nie znaleziono Claude Code", "Zainstaluj go i zaloguj się swoim kontem — potrzebna subskrypcja Claude."),
    h("div", { class: "row" }, btn("Jak włączyć — krok po kroku", () => helpDialog("claude"), "primary sm", "info"), recheck));
  return h("div", { class: "card stack" }, statusRow(true, "Połączono", `Claude Code ${CLAUDE.version || ""}`.trim()),
    h("div", { class: "row" }, btn("Claude na telefonie", phoneDialog, "", "phone"), recheck), claudePromptsForm());
}
// Co StudyFlow wysyła do Claude: „Zrób lekcję” = sam skill (domyślnie /teach) + dane StudyFlow (gdzie zapisywać,
// wygląd; język nauki) — każde do wyłączenia. Prompty bazowe są opcjonalne.
function claudePromptsForm() {
  const st = S.data.settings;
  const gem = isGemini();  // Gemini: bez wyglądu rozmowy i „Przejdź do CMD” (rozmowa to sam CMD)
  const info = (CLAUDE && CLAUDE.info) || {};
  const pre = (text) => h("pre", { class: "small", style: "white-space:pre-wrap;margin:6px 0 0" }, text || "");
  const f = h("form", { class: "form", "data-autosave": "", onsubmit: (e) => e.preventDefault() },
    h("div", { class: "wide" }, toggle("claude_site_info", st.claude_site_info !== false, "Dołączaj dane StudyFlow",
      "Gdzie zapisywać lekcje, żeby były w panelu i na stronie nauki, i jak mają wyglądać. Dołączane do lekcji i rozmowy (bez nich lekcja może nie pojawić się w panelu).")),
    gem && AI && AI.rules ? h("details", { class: "adv wide" }, h("summary", {}, "Pokaż zasady dla Gemini (.agents/rules/studyflow.md w folderze zajęć)"), pre(AI.rules))
      : info.site ? h("details", { class: "adv wide" }, h("summary", {}, "Pokaż, co dokładnie dostaje Claude"), pre(info.site)) : null,
    h("div", { class: "wide" }, toggle("claude_lang_info", st.claude_lang_info !== false, "Dołączaj język nauki",
      info.lang ? `Teraz: ${info.lang} Przedmiot z własnym ustawieniem języka podaje swoje.` : "Język nauki i terminologia z ustawień Język.")),
    gem ? null : field("Wygląd rozmowy z Claude", sel("chat_view", CHAT_VIEWS, CHAT_VIEWS[st.chat_view] ? st.chat_view : "chat",
      { onchange: async (e) => { await api("/api/settings", "POST", { chat_view: e.target.value }); toast("Zapisano"); refresh(); } }), "wide",
      "Okno czatu — dymki jak dotąd. Obok siebie — po lewej czat, po prawej prawdziwy CMD z Claude Code w folderze zajęć (ta sama rozmowa): piszesz w nim jak w zwykłym CMD, a wynik widać też w czacie; wiadomość z czatu trafia do tego samego Claude. Po /exit zostaje zwykły CMD. Sam CMD — tylko to czarne okno."),
    gem ? null : h("div", { class: "wide" }, toggle("chat_cmd", st.chat_cmd !== false, "Przycisk „Przejdź do CMD” w rozmowie",
      "Przenosi bieżącą rozmowę do okna konsoli (claude w folderze zajęć) — ta sama rozmowa, Claude pamięta wszystko. Wrócić do okna rozmowy możesz zawsze.")),
    field("Skill do robienia lekcji", h("input", { name: "lesson_command", value: st.lesson_command || "/teach", placeholder: "/teach" }), "wide",
      gem ? "„Zrób lekcję” uruchamia Gemini (agy) w folderze zajęć z tym poleceniem (i tym, co dopiszesz: feedback, życzenia). Skill musi być w ~/.gemini/config/skills."
        : "„Zrób lekcję” uruchamia Claude w folderze zajęć z samym tym poleceniem (i tym, co dopiszesz: feedback, życzenia). Ten sam skill wywołuje przycisk „Zrób lekcję” w rozmowie."),
    field("Prompt bazowy do lekcji (opcjonalnie)", h("textarea", { name: "lesson_base_prompt", rows: 3, placeholder: "puste = bez promptu, tylko skill" }, st.lesson_base_prompt || ""), "wide",
      gem ? "Dopisywany do polecenia przy każdej lekcji robionej w tle." : "Dodawany do instrukcji systemowych Claude przy każdej lekcji robionej w tle."),
    field("Prompt bazowy do rozmowy (opcjonalnie)", h("textarea", { name: "chat_base_prompt", rows: 3, placeholder: gem ? "puste = tylko zasady StudyFlow" : "puste = zwykły Claude, bez promptu" }, st.chat_base_prompt || ""), "wide",
      gem ? "Dopisywany do zasad Gemini w folderze zajęć — działa od następnego uruchomienia Gemini w CMD." : "Dodawany do instrukcji systemowych w rozmowach w aplikacji. Zmiana działa od nowej rozmowy albo po 15 min przerwy."));
  for (const name of ["lesson_command", "lesson_base_prompt", "chat_base_prompt"]) {
    f[name].addEventListener("change", async () => { await api("/api/settings", "POST", { [name]: f[name].value }); toast("Zapisano"); refresh(); });
  }
  for (const name of ["claude_site_info", "claude_lang_info", "chat_cmd"]) {
    if (f[name]) f[name].addEventListener("change", async () => { await api("/api/settings", "POST", { [name]: f[name].checked }); toast("Zapisano"); refresh(); });
  }
  return f;
}
async function installEngine(variant) {
  if (!(await ask("Zainstalować rozpoznawanie mowy?", `Pobiorę ok. ${variant === "cuda" ? "5" : "2"} GB. Możesz w tym czasie korzystać z aplikacji — postęp zobaczysz po lewej.`, "Zainstaluj"))) return;
  await api("/api/engine/install", "POST", { variant }); refresh();
}

// ================================================================= POMOC („?” przy ustawieniach)
// Poradniki krok po kroku ze zrzutami ekranu (static/help/*.png), otwierane tam, gdzie się to robi.
const ext = (href, label) => h("a", { href, target: "_blank", rel: "noopener" }, label);
const kbd = (t) => h("b", {}, t);
function copyCode(code) {
  return h("div", { class: "help-code" }, h("code", {}, code),
    btn("Kopiuj", (e) => { navigator.clipboard.writeText(code); e.currentTarget.textContent = "Skopiowano"; }, "ghost sm"));
}
const HELP = {
  auto: () => ({
    title: "Jak działa „Komplet” i lekcje, które robią się same",
    intro: "Oznaczasz dzień zajęć jako „Komplet”, gdy wrzuciłeś już wszystko, co z nich masz (nagranie, slajdy, zdjęcia tablicy). Dalej StudyFlow działa sam — możesz w tym czasie robić coś innego, nawet zamknąć okno.",
    steps: [
      { t: ["Wejdź w przedmiot i wybierz formę zajęć (np. Wykład). Przy dniu zajęć kliknij ", kbd("Komplet"), ". Ten sam przycisk znajdziesz na „Dziś” (lista „Do zrobienia”) i w materiałach w widoku ", kbd("Wg zajęć"), "."] },
      { t: ["Okno pokaże, co wejdzie do lekcji: nagrania i materiały z tego dnia. Kliknij ", kbd("Komplet — zrób lekcję"), "."] },
      { t: ["Jeśli nagranie nie jest jeszcze zamienione na tekst, StudyFlow poczeka na transkrypcję (", kbd("Komplet · czeka na transkrypcję"), "). Potem Claude robi lekcję (", kbd("Claude robi lekcję…"), ") — zwykle kilka minut."] },
      { t: ["Gdy lekcja jest gotowa, w prawym dolnym rogu ekranu pojawi się powiadomienie Windows — kliknij je, żeby otworzyć lekcję. Przy dniu zajęć zobaczysz ", kbd("Komplet · lekcja gotowa"), "."] },
      { t: ["Zamknięcie okna chowa StudyFlow do zasobnika (ikona przy zegarze, czasem pod strzałką ", kbd("^"), "). Kliknij ikonę, żeby wrócić; ", kbd("Zakończ StudyFlow"), " w jej menu zamyka aplikację całkiem."] },
    ],
    note: "Poniżej możesz wyłączyć auto-lekcje (Komplet zostanie tylko znacznikiem), powiadomienia albo działanie w tle. Powiadomień nie widać? Sprawdź Ustawienia Windows → System → Powiadomienia (StudyFlow i tryb „Nie przeszkadzać”).",
  }),
  whisper: () => ({
    title: "Jak zainstalować rozpoznawanie mowy (Whisper)",
    intro: "Whisper zamienia nagrania zajęć na tekst — na tym komputerze, nagrania nie wychodzą do internetu. Instalujesz raz: silnik i jeden model mowy. Potrzebujesz ok. 10 GB wolnego miejsca i internetu na czas pobierania.",
    steps: [
      { t: ["Otwórz ", kbd("Ustawienia → Rozpoznawanie mowy"), ". Masz kartę graficzną NVIDIA? Kliknij ", kbd("Zainstaluj (karta NVIDIA — szybko)"), ". Bez karty NVIDIA kliknij ", kbd("Zainstaluj"), "."], img: "whisper-1.png" },
      { t: ["Potwierdź. Pobierze się ok. 5 GB (z kartą NVIDIA) albo 2 GB. Postęp widać w lewym dolnym rogu okna — w tym czasie możesz normalnie korzystać z aplikacji."], img: ["whisper-2.png", "whisper-2b.png"] },
      { t: ["Po instalacji karta pokaże ", kbd("Brak modelu"), ". Kliknij ", kbd("Pobierz model"), " — domyślnie large-v3, najlepsza jakość (ok. 3 GB plus ok. 2,8 GB modeli wyrównania dla angielskiego i polskiego)."], img: "whisper-3.png" },
      { t: ["Inny model wybierzesz w polu ", kbd("Jakość"), " i klikniesz ", kbd("Zapisz"), ": large-v3 — karta NVIDIA z min. 6 GB pamięci; large-v3-turbo — słabsza karta, kilka razy szybciej; small lub medium — komputer bez karty NVIDIA."] },
      { t: ["Gotowe: karta pokazuje ", kbd("Gotowe"), " i nazwę karty graficznej. Nowe nagrania same zamienią się w tekst (opcja ", kbd("Od razu zamieniaj nagrania na tekst"), " w sekcji Nagrania)."], img: "whisper-4.png" },
      { id: "diarize", t: [kbd("Opcjonalnie — kto mówi."), " Żeby transkrypcje oznaczały „Prowadzący” i „Student 1, 2…”: w ", kbd("Ustawienia → Kto mówi"), " załóż darmowe konto na ", ext("https://huggingface.co/join", "huggingface.co"), ", zaakceptuj warunki ",
        ext("https://huggingface.co/pyannote/speaker-diarization-community-1", "modelu pyannote"), ", utwórz token typu „Read” w ", ext("https://huggingface.co/settings/tokens", "ustawieniach konta"), ", wklej go, kliknij ", kbd("Zapisz token"), " i ", kbd("Pobierz"), "."], img: "whisper-5.png" },
    ],
    note: "Coś nie działa? Szczegóły i rozwiązania problemów: docs\\MODELE_WHISPER.md w folderze StudyFlow. Log aplikacji: %LOCALAPPDATA%\\StudyFlow\\studyflow.log.",
  }),
  gemini: () => ({
    title: "Jak włączyć Gemini",
    intro: "Gemini robi z transkrypcji lekcje, ściągi i quizy oraz rozmawia z Tobą w CMD w oknie rozmowy. StudyFlow korzysta z Antigravity CLI (polecenie agy) zalogowanego Twoim kontem Google.",
    steps: [
      { t: ["Zainstaluj Antigravity CLI według instrukcji na ", ext("https://antigravity.google", "antigravity.google"), ". Sprawdź instalację w PowerShell — powinien pojawić się numer wersji:"], code: "agy --version" },
      { t: ["Uruchom raz ", kbd("agy"), " w PowerShell. Zaloguj się kontem Google i przejdź ekrany powitalne (kolory, regulamin i zgody — to Twoje decyzje). Potem wpisz ", kbd("/exit"), "."], code: "agy" },
      { t: ["Skopiuj skill lekcji z Claude do Gemini (jeśli używasz /teach):"], code: 'Copy-Item -Recurse "$env:USERPROFILE\\.claude\\skills\\teach" "$env:USERPROFILE\\.gemini\\config\\skills\\"' },
      { t: ["W StudyFlow: ", kbd("Ustawienia → Claude → Przełącz na Gemini…"), ". Potem wybierz model w ", kbd("Ustawienia → AI"), "."] },
    ],
    note: "Gemini pracuje (i zużywa limit konta) tylko wtedy, gdy klikniesz „Zrób lekcje” albo piszesz w CMD rozmowy — samo otwarcie StudyFlow nic nie zużywa.",
  }),
  claude: () => ({
    title: "Jak włączyć Claude",
    intro: "Claude robi z transkrypcji lekcje, ściągi i quizy oraz rozmawia z Tobą o materiale — także na telefonie. StudyFlow korzysta z programu Claude Code zalogowanego Twoim kontem. Potrzebna jest płatna subskrypcja Claude (Pro, Max, Team albo Enterprise) — darmowy plan nie obejmuje Claude Code.",
    steps: [
      { t: ["Na karcie ", kbd("Ustawienia → Claude"), " widzisz ", kbd("Nie znaleziono Claude Code"), " — trzeba go zainstalować (raz na komputer)."], img: "claude-1.png" },
      { t: ["Otwórz PowerShell: kliknij ", kbd("Start"), ", wpisz ", kbd("PowerShell"), " i naciśnij Enter. Wklej to polecenie i naciśnij Enter (uprawnienia administratora nie są potrzebne):"], code: "irm https://claude.ai/install.ps1 | iex" },
      { t: ["Zamknij okno PowerShell i otwórz je ponownie. Sprawdź instalację — powinien pojawić się numer wersji, np. „2.1.x (Claude Code)”:"], code: "claude --version" },
      { t: ["Zaloguj się: wpisz poniższe polecenie i naciśnij Enter. Wybierz logowanie kontem Claude (subskrypcja) — otworzy się przeglądarka, zaloguj się i zatwierdź dostęp. Potem wróć do PowerShell i wpisz ", kbd("/exit"), "."], code: "claude" },
      { t: ["Wróć do StudyFlow i kliknij ", kbd("Sprawdź ponownie"), " na karcie Claude. Gdy pokaże ", kbd("Połączono"), ", w przedmiocie możesz kliknąć ", kbd("Zrób lekcje"), " albo ", kbd("Rozmowa z Claude"), "."], img: ["claude-2.png", "claude-3.png"] },
    ],
    note: "Claude pracuje (i zużywa limit subskrypcji) tylko wtedy, gdy klikniesz „Zrób lekcje” albo otworzysz rozmowę — samo otwarcie StudyFlow nic nie zużywa. Zamiast PowerShell możesz użyć wiersza poleceń (CMD): curl -fsSL https://claude.ai/install.cmd -o install.cmd && install.cmd && del install.cmd",
  }),
};
function helpBtn(key) {
  return h("button", { class: "help-btn", type: "button", title: "Jak to zrobić? (krok po kroku)", "aria-label": "Pomoc: jak to zrobić",
    onclick: (e) => { e.preventDefault(); e.stopPropagation(); helpDialog(key); } }, "?");
}
function helpDialog(key, focus) {
  const x = HELP[key]();
  modal(h("h2", {}, x.title), h("p", { class: "lead" }, x.intro),
    h("ol", { class: "help-steps" }, x.steps.map((st) => h("li", { "data-step": st.id || null },
      h("div", {}, st.t), st.code ? copyCode(st.code) : null,
      [st.img || []].flat().map((img) => h("img", { src: "/static/help/" + img, alt: "", title: "Kliknij, żeby otworzyć w pełnym rozmiarze",
        onclick: () => window.open("/static/help/" + img, "_blank") }))))),
    x.note ? h("p", { class: "small muted" }, x.note) : null,
    acts(btn("Zamknij", closeModal, "primary")));
  const m = modalEl();
  m.classList.add("help");
  m.scrollTop = 0;
  if (focus) {  // przewiń do kroku dopiero po wczytaniu obrazków nad nim (inaczej treść „ucieka” w dół)
    const imgs = [...m.querySelectorAll("img")].map((i) => (i.complete ? null : new Promise((r) => { i.onload = i.onerror = r; })));
    Promise.all(imgs).then(() => m.querySelector(`[data-step="${focus}"]`)?.scrollIntoView({ block: "start" }));
  }
}

// ================================================================= DIALOGI
function subjectDialog(s) {
  const isNew = !s;
  s = s || { name: "", color: S.palette[S.data.subjects.length % S.palette.length], class_language: "", study_language: "", terminology: "", glossary: "" };
  const color = h("input", { type: "hidden", name: "color", value: s.color });
  const sw = h("div", { class: "swatches" }, S.palette.map((c) => h("button", { type: "button", class: c === s.color ? "on" : "", style: { background: c }, title: c,
    onclick: (e) => { color.value = c; sw.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.currentTarget)); } })));
  const inherit = (o) => ({ "": "jak w ustawieniach", ...o });
  const fe = formsEditor(isNew ? [{ id: DEFAULT_FORM, name: "Ogólne" }] : subjForms(s.id));
  const f = h("form", { class: "stack", onsubmit: async (e) => { e.preventDefault();
    let out;
    try { out = await api("/api/subjects", "POST", { ...formData(f), id: s.id, forms: fe.value() }); } catch { return; }
    closeModal(); toast("Zapisano"); await refresh();
    if (isNew) go("#przedmiot/" + out.id); } },
    field("Nazwa", h("input", { name: "name", value: s.name, placeholder: "np. Fizyka", required: true })),
    h("div", { class: "field" }, "Formy zajęć", fe.el, h("span", { class: "hint" }, "„Ogólne” jest zawsze. Dodaj własne, jeśli przedmiot ma np. wykład i ćwiczenia osobno — każda forma ma swoje nagrania i lekcje.")),
    h("div", { class: "field" }, "Kolor", sw, color),
    h("details", { class: "adv", open: !isNew && !!(s.class_language || s.study_language || s.terminology || s.glossary) }, h("summary", {}, "Język i słowa kluczowe"),
      h("div", { class: "form" },
        field("Zajęcia są prowadzone", sel("class_language", inherit({ en: "po angielsku", pl: "po polsku", auto: "w różnych językach" }), s.class_language)),
        field("Uczę się", sel("study_language", inherit({ pl: "po polsku", en: "po angielsku" }), s.study_language)),
        field("Terminy w lekcjach", sel("terminology", inherit(S.terminology), s.terminology), "wide"),
        field("Słowa kluczowe", h("textarea", { name: "glossary", placeholder: "np. Schrödinger, eigenvalue, Hamiltonian" }, s.glossary || ""), "wide",
          "Nazwiska, terminy, wzory — pomagają poprawnie rozpoznać mowę i napisać lekcje."))),
    acts(isNew ? null : btn("Usuń przedmiot", async () => {
      if (!(await ask(`Usunąć „${s.name}”?`, "Przedmiot zniknie z planu. Pliki (nagrania, transkrypcje, lekcje) zostaną na dysku.", "Usuń", true))) return;
      await api(`/api/subjects/${s.id}`, "DELETE"); toast("Usunięto"); go("#przedmioty"); refresh(); }, "ghost danger left", "trash"),
      isNew ? null : s.archived ? btn("Przywróć z archiwum", () => { closeModal(); restoreSubject(s); }, "ghost")
        : btn("Do archiwum", async () => { await api(`/api/subjects/${s.id}/archive`, "POST", { archived: true });
          closeModal(); toast(`„${s.name}” jest w archiwum`); go("#przedmioty"); refresh(); }, "ghost", "layers"),
      btn("Anuluj", closeModal, "ghost"), h("button", { class: "btn primary" }, isNew ? "Dodaj przedmiot" : "Zapisz")));
  modal(h("h2", {}, isNew ? "Nowy przedmiot" : "Ustawienia przedmiotu"), f);
}
function formsEditor(forms) {
  const list = h("div", { class: "forms-ed" });
  const row = (f) => h("div", { class: "fe-row", "data-id": f.id || "" },
    h("input", { "data-form": "1", value: f.name, placeholder: "np. Wykład, Ćwiczenia, Konwersatorium", disabled: f.id === DEFAULT_FORM, title: f.id === DEFAULT_FORM ? "Forma ogólna — jest zawsze" : "" }),
    f.id === DEFAULT_FORM ? h("span", { class: "fe-sp" }) : iconBtn("trash", "Usuń formę (tylko bez nagrań)", (e) => e.currentTarget.closest(".fe-row").remove(), "danger"));
  forms.forEach((f) => list.append(row(f)));
  const add = btn("Dodaj formę", () => { const r = row({ id: "", name: "" }); list.append(r); r.querySelector("input").focus(); }, "ghost sm", "plus");
  return {
    el: h("div", { class: "stack", style: "gap:8px" }, list, h("div", {}, add)),
    value: () => [...list.querySelectorAll(".fe-row")].map((r) => ({ id: r.dataset.id, name: r.querySelector("input").value.trim() })).filter((x) => x.id === DEFAULT_FORM || x.name),
  };
}
const COURSE_STATE = { done: ["ok", "przerobiona"], now: ["acc", "teraz"], ready: ["", "gotowa"] };
function courseCard(s, kind, course) {
  let part = null;
  const rows = [];
  for (const l of course.lessons) {
    if (l.part && l.part !== part) rows.push(h("div", { class: "course-part" }, l.part));
    part = l.part;
    const st = COURSE_STATE[l.state];
    const text = h("div", { class: "grow" },
      h("div", { style: "font-weight:560" }, `${l.n}. ${l.title}`),
      l.goal || l.time || (l.path && STUDY && STUDY.paths[l.path]) ? h("div", { class: "small muted" }, [l.goal, l.time,
        l.path && STUDY && STUDY.paths[l.path] ? `uczysz się ${fmtSecs(STUDY.paths[l.path])}` : null].filter(Boolean).join(" · ")) : null);
    if (l.path) {
      rows.push(h("div", { class: "lesson", onclick: () => go(readerHref(l.path)) },
        h("div", { class: "ic" }, icon(l.state === "done" ? "check" : "sparkles")), text,
        st ? h("span", { class: "pill " + st[0] }, st[1]) : null,
        iconBtn("trash", "Usuń lekcję", (e) => { e.stopPropagation(); deleteLesson(s, kind, l.path, `${l.n}. ${l.title}`, false); }, "danger"),
        icon("chev", "faint")));
    } else {
      const isNext = l.n === course.next;
      rows.push(h("div", { class: "lesson soon" + (isNext ? " next" : "") },
        h("div", { class: "ic" }, icon("clock")), text,
        isNext ? btn(`Zrób lekcję ${l.n}`, (e) => { e.stopPropagation(); nextLessonDialog(s.id, kind, course, l); }, "primary sm", "sparkles")
          : h("span", { class: "pill" }, "wkrótce")));
    }
  }
  return h("div", { class: "card flush" }, rows);
}
// Usuwanie lekcji — dwa pytania, potem do kosza StudyFlow (.studyflow/kosz/lekcje), nie na stałe.
async function deleteLesson(s, kind, path, title, ref) {
  const what = ref ? "ściągę" : "lekcję";
  if (!(await ask(`Usunąć ${what}?`, `„${title}” zniknie z panelu i ze strony nauki.`, "Usuń", true))) return;
  if (!(await ask("Na pewno?", `Plik trafi do kosza StudyFlow (.studyflow/kosz/lekcje) — da się go stamtąd wyciągnąć ręcznie.`, `Tak, usuń ${what}`, true))) return;
  await api(`/api/class/${encodeURIComponent(s.id)}/${encodeURIComponent(kind)}/lessons/delete`, "POST", { file: path.split("/").pop(), ref });
  delete classCache[s.id + "/" + kind];
  toast(ref ? "Ściąga usunięta" : "Lekcja usunięta"); refresh();
}
async function deleteAllLessons(s, kind, n, hasCourse) {
  const label = `${s.name}${kind !== DEFAULT_FORM ? " · " + kindName(s.id, kind) : ""}`;
  if (!(await ask("Usunąć wszystkie lekcje?", `${label}: ${plural(n, "lekcja", "lekcje", "lekcji")}${hasCourse ? " i plan kursu (kurs.json)" : ""}. Ściągi, notatki (NOTES.md), misja i zapis postępów zostają. Nagrania znowu będą „nowe”.`, "Usuń wszystkie", true))) return;
  if (!(await ask("Na pewno usunąć wszystkie?", `To drugie pytanie. Pliki trafią do kosza StudyFlow (.studyflow/kosz/lekcje) — da się je stamtąd wyciągnąć ręcznie.`, "Tak, usuń wszystkie", true))) return;
  const r = await api(`/api/class/${encodeURIComponent(s.id)}/${encodeURIComponent(kind)}/lessons/delete`, "POST", { all: true });
  delete classCache[s.id + "/" + kind];
  toast(`Usunięto ${plural(r.moved, "plik", "pliki", "plików")} — możesz zrobić lekcję od nowa`, 5000); refresh();
}
const lessonCmd = () => { const c = (S.data.settings.lesson_command || "/teach").trim(); return c.startsWith("/") ? c : "/" + c; };
function nextLessonDialog(sid, kind, course, l) {
  const prev = course.lessons[course.lessons.indexOf(l) - 1];
  const f = h("form", { class: "stack", onsubmit: async (e) => { e.preventDefault();
    await api("/api/claude/lesson", "POST", { subject: sid, kind, next: l.n, feedback: f.feedback.value, extra: f.extra.value });
    closeModal(); toast(`${aiName()} przygotowuje lekcję ${l.n} — postęp widać po lewej.`, 6000); refresh(); } },
    prev ? field(`Jak poszła lekcja ${prev.n} („${prev.title}”)?`,
      h("textarea", { name: "feedback", rows: 4, placeholder: "np. quiz 4/5, pomyliłem znaki przy hamowaniu; podpunkt c) dopiero z podpowiedzią; wektory już rozumiem" }),
      "", "Trafi do skilla razem z życzeniami.") : h("input", { type: "hidden", name: "feedback", value: "" }),
    field("Dodatkowe życzenia (opcjonalnie)", h("textarea", { name: "extra", rows: 2, placeholder: "np. więcej zadań obliczeniowych, krócej" })),
    acts(btn("Anuluj", closeModal, "ghost"), h("button", { class: "btn primary" }, icon("sparkles"), `Zrób lekcję ${l.n}`)));
  modal(h("h2", {}, `Lekcja ${l.n} · ${l.title}`),
    h("p", { class: "lead" }, (l.goal ? l.goal + " " : "") + `${aiName()} uruchomi skill ${lessonCmd()} z Twoim feedbackiem i życzeniami. ${aiQuota()}`), f);
}
function lessonDialog(sid, kind) {
  const recs = S.data.recordings.filter((r) => r.subject === sid && r.kind === kind && r.transcript).sort((a, b) => (b.start || "").localeCompare(a.start || ""));
  const cached = (classCache[sid + "/" + kind] || {}).data || {};
  const mats = cached.materials || [];
  if (!recs.length && !mats.length) { toast("Najpierw dodaj nagranie z transkrypcją albo materiały (PDF, slajdy, zdjęcia).", 6000); return; }
  const f = h("form", { class: "stack", onsubmit: async (e) => { e.preventDefault();
    const transcripts = [...f.querySelectorAll("input[name=t]:checked")].map((x) => x.value);
    if (!transcripts.length && !mats.length) { toast("Zaznacz co najmniej jedno nagranie"); return; }
    await api("/api/claude/lesson", "POST", { subject: sid, kind, transcripts, materials_only: !transcripts.length, extra: f.extra.value });
    closeModal(); toast(`${aiName()} przygotowuje lekcje — postęp widać po lewej.`, 6000); refresh(); } },
    h("div", { class: "checks" }, recs.map((r) => h("label", {}, h("input", { type: "checkbox", name: "t", value: r.transcript, checked: !r.lessons_made }),
      h("span", { class: "grow" }, `${cap(plDate(r.start))}, ${fmtTime(r.start)}`, h("span", { class: "muted small" }, " · " + fmtDur(r.duration))),
      r.lessons_made ? h("span", { class: "pill ok" }, icon("check"), "lekcje są") : h("span", { class: "pill acc" }, "nowe")))),
    mats.length ? h("div", { class: "note" }, icon("layers"), h("div", {},
      `W folderze zajęć jest też ${plural(mats.length, "materiał", "materiały", "materiałów")} — skill sam zdecyduje, z czego skorzysta.`)) : null,
    field("Dodatkowe życzenia (opcjonalnie)", h("textarea", { name: "extra", placeholder: "np. skup się na zadaniach obliczeniowych; za tydzień kolokwium z tego działu" })),
    acts(btn("Anuluj", closeModal, "ghost"), h("button", { class: "btn primary" }, icon("sparkles"), "Zrób lekcję")));
  modal(h("h2", {}, `Lekcja · ${subjName(sid)}${kind !== DEFAULT_FORM ? ", " + kindName(sid, kind).toLowerCase() : ""}`),
    h("p", { class: "lead" }, `${aiName()} uruchomi w folderze tych zajęć skill ${lessonCmd()}. Twoje życzenia trafią do skilla jako jego argument. Skill, dołączane dane (gdzie zapisać lekcję, wygląd, język) i opcjonalny prompt bazowy ustawisz w ${isGemini() ? "Ustawienia → AI" : "Ustawienia → Claude"}. ${aiQuota()}`), f);
}
// ---------------------------------------------------------------- telefon: Remote Control i Tailnet
const AUTOSTART = { "": "nic — uruchamiam ręcznie", chat: "rozmowę z Claude (z Remote Control)", server: "Remote Control — nowe rozmowy z telefonu" };
const copyText = (text) => navigator.clipboard.writeText(text).then(() => toast("Skopiowano"), () => toast(text, 10000));
function remoteCard() {
  const st = S.data.settings;
  const save = (d) => api("/api/settings", "POST", d).then(() => { toast("Zapisano"); refresh(); });
  const gem = isGemini();  // rozmowy z telefonu (Remote Control) i panel „Obudź” — tylko z Claude
  const f = h("form", { class: "form", "data-autosave": "", onsubmit: (e) => e.preventDefault() },
    gem ? h("div", { class: "note wide" }, icon("info"), h("div", {}, "Ten projekt używa Gemini — rozmowy z telefonu (Remote Control) i panel sterowania działają tylko z Claude. Strona nauki w Tailnet działa normalnie.")) : null,
    gem ? null : field("Przy otwarciu projektu uruchom", sel("autostart_chat", AUTOSTART, st.autostart_chat || "", { onchange: (e) => save({ autostart_chat: e.target.value }) }), "wide",
      "Otwiera okno konsoli z Claude w folderze nauki, widoczne też w aplikacji Claude na telefonie (Code). Jeśli takie okno już działa, drugie się nie otworzy. Tokeny zużywają dopiero Twoje wiadomości."),
    gem ? null : h("div", { class: "row wide" },
      btn("Otwórz rozmowę teraz", () => api("/api/claude/chat", "POST").then((r) => toast(`Otworzyłem rozmowę „${r.name}” — na telefonie: Claude → Code`, 7000)), "sm", "chat"),
      btn("Claude na telefonie…", phoneDialog, "ghost sm", "phone")),
    gem ? null : h("div", { class: "wide" }, toggle("tailnet_panel", !!st.tailnet_panel, "Panel sterowania w Tailnet",
      "Strona na telefon z listą przedmiotów i form zajęć: przycisk „Obudź” otwiera na komputerze rozmowę Claude z Remote Control dla wybranego przedmiotu albo zajęć. Tylko dla Ciebie (Twoje konto Tailscale), nie w internecie. Włącza się przy każdym starcie StudyFlow.")),
    h("div", { class: "wide" }, toggle("tailnet_site", !!st.tailnet_site, "Strona nauki w Tailnet",
      "Spis treści, przedmioty, lekcje i materiały otworzysz na telefonie przez Tailscale — tylko na Twoich urządzeniach, nie w internecie. Włącza się przy każdym starcie StudyFlow, działa, dopóki okno jest otwarte.")),
    S.winstart && S.winstart.available ? h("div", { class: "wide" }, toggle("winstart", !!S.winstart.on, "Uruchamiaj StudyFlow po zalogowaniu do Windows",
      "Po włączeniu komputera StudyFlow sam otworzy ten projekt — razem z włączonymi wyżej stronami w Tailnet. Skrót w Autostarcie Windows, bez uprawnień administratora."
      + (S.winstart.project && !S.winstart.on ? ` Teraz uruchamia się inny projekt — włączenie przestawi na ten.` : ""))) : null);
  if (f.tailnet_panel) f.tailnet_panel.addEventListener("change", (e) => tailnetToggle("panel", e.target.checked));
  f.tailnet_site.addEventListener("change", (e) => tailnetToggle("site", e.target.checked));
  if (f.winstart) f.winstart.addEventListener("change", async (e) => {
    const r = await api("/api/winstart", "POST", { on: e.target.checked });
    toast(r.on ? "StudyFlow będzie się uruchamiać po zalogowaniu do Windows" : "StudyFlow nie uruchomi się sam po zalogowaniu", 5000);
    refresh();
  });
  return h("div", { class: "card stack" }, f, gem ? null : tailnetStatus("panel", st.tailnet_panel), tailnetStatus("site", st.tailnet_site));
}
function tailnetStatus(which, wanted) {
  const t = (which === "panel" ? S.tailnet_panel : S.tailnet) || {};
  const what = which === "panel" ? "Panel sterowania" : "Strona nauki";
  if (t.busy) return statusRow(true, `${what}: włączam w Tailnet…`, null, "loader");
  if (t.active) return h("div", { class: "stack", style: "gap:8px" },
    statusRow(true, `${what} jest w Tailnet`, t.url),
    h("div", { class: "row" }, btn("Kod QR", () => qrDialog(which), "sm", "qr"), btn("Kopiuj link", () => copyText(t.url), "ghost sm", "doc"), h("a", { class: "btn ghost sm", href: t.url, target: "_blank", rel: "noopener" }, icon("external"), "Otwórz")));
  if (t.error) return h("div", { class: "note warn" }, icon("alert"), h("div", { class: "stack", style: "gap:8px" },
    h("div", {}, t.error),
    t.fix ? h("div", { class: "row" }, t.fix.startsWith("http") ? h("a", { href: t.fix, target: "_blank", rel: "noopener" }, t.fix)
      : [h("code", {}, t.fix), btn("Kopiuj", () => copyText(t.fix), "ghost sm")]) : null,
    t.fix && !t.fix.startsWith("http") ? h("div", { class: "small muted" }, "Uruchom to w PowerShell otwartym jako administrator (prawy klik → „Uruchom jako administrator”). Usuwa wszystkie ręczne udostępnienia „tailscale serve” na tym komputerze.") : null,
    h("div", {}, btn("Spróbuj ponownie", () => api("/api/tailnet/start", "POST", { which }).then(refresh), "sm", "refresh"))));
  return wanted ? statusRow(false, `${what} w Tailnet jest wyłączona`, "Kliknij przełącznik ponownie albo uruchom ponownie projekt.") : null;
}
function shareDialog(s) {
  const t = S.tailnet || {};
  if (!t.active) {
    modal(h("h2", {}, `${s.name} na telefonie`),
      h("p", { class: "lead" }, "Spis treści przedmiotu, lekcje i materiały możesz otwierać na telefonie przez Tailscale — tylko na Twoich urządzeniach."),
      t.error ? h("div", { class: "note warn" }, icon("alert"), h("div", {}, t.error, " Szczegóły: Ustawienia → Telefon i Tailnet.")) : null,
      acts(btn("Anuluj", closeModal, "ghost"), btn("Włącz udostępnianie", async () => {
        await api("/api/tailnet/toggle", "POST", { which: "site", on: true });
        closeModal(); toast("Włączam… za chwilę kliknij „Na telefon” jeszcze raz.", 6000); refresh(); }, "primary", "phone")));
    return;
  }
  const link = (path) => t.url + path.split("/").map(encodeURIComponent).join("/");
  const row = (label, url) => h("div", { class: "row between", style: "gap:10px" },
    h("div", { style: "min-width:0" }, h("div", { style: "font-weight:600" }, label), h("div", { class: "small muted", style: "overflow-wrap:anywhere" }, url)),
    h("div", { class: "row", style: "flex:none" }, iconBtn("doc", "Kopiuj link", () => copyText(url)), h("a", { class: "btn ghost icon sm", href: url, target: "_blank", rel: "noopener", title: "Otwórz" }, icon("external"))));
  modal(h("h2", {}, `${s.name} na telefonie`),
    h("p", { class: "lead" }, "Otwórz link na telefonie z włączonym Tailscale. Dodaj go do ekranu głównego, żeby mieć spis treści pod ręką."),
    h("div", { class: "card stack" },
      row("Spis treści przedmiotu", link(`przedmioty/${s.id}/index.html`)),
      subjForms(s.id).map((f) => row(f.name, link(`przedmioty/${s.id}/${f.id}/index.html`))),
      row("Cała nauka", t.url)),
    acts(btn("Zamknij", closeModal, "")));
}
function phoneDialog() {
  if (isGemini()) {  // Remote Control to funkcja Claude Code — w projekcie z Gemini zostaje strona nauki na telefonie
    modal(h("h2", {}, "Telefon i Gemini"),
      h("p", { class: "lead" }, "Rozmowy z telefonu (Remote Control) działają tylko w projektach z Claude — Antigravity CLI tego nie ma."),
      h("ul", { class: "ol" },
        h("li", {}, "Lekcje, ściągi i materiały otworzysz na telefonie przez „Strona w Tailnet” albo „Strona lokalnie” (pasek po lewej)."),
        h("li", {}, "Z Gemini rozmawiasz w CMD w oknie rozmowy przy zajęciach."),
        h("li", {}, "Rozmowy z telefonu wrócą po przełączeniu projektu na Claude (Ustawienia → AI).")),
      acts(btn("Ustawienia AI", () => { closeModal(); go("#ustawienia"); }, "ghost", "sliders"), btn("Zamknij", closeModal, "primary")));
    return;
  }
  modal(h("h2", {}, "Claude na telefonie"),
    h("p", { class: "lead" }, "Rozmawiaj o materiale z dowolnego miejsca — także o kilku przedmiotach naraz."),
    h("ol", { class: "ol" },
      h("li", {}, "Kliknij „Połącz”. Otworzy się okno konsoli z Claude — nie zamykaj go."),
      h("li", {}, "Na telefonie otwórz aplikację Claude i przejdź do zakładki Code."),
      h("li", {}, `Wybierz sesję „${S.session_name || "StudyFlow"}” i zacznij rozmowę. Komputer musi być włączony.`)),
    h("p", { class: "small muted" }, "Rozmowy otwarte przyciskiem „Rozmowa z Claude” przy przedmiocie też są widoczne na telefonie."),
    acts(btn("Anuluj", closeModal, "ghost"), btn("Połącz", async () => { await api("/api/claude/remote", "POST"); closeModal(); toast(`Gotowe — na telefonie: Claude → Code → ${S.session_name || "StudyFlow"}`, 7000); }, "primary", "phone")));
}
async function jobDialog(id) {
  const j = await api(`/api/jobs/${id}`);
  const running = ["queued", "running"].includes(j.status);
  const tok = j.result && j.result.tokens && j.result.tokens.total;  // Gemini: tokeny zamiast kosztu w USD
  const cost = j.result && j.result.cost_usd ? ` · koszt ok. ${j.result.cost_usd.toFixed(2)} USD z limitu subskrypcji`
    : tok ? ` · ${Number(tok).toLocaleString("pl-PL")} tokenów (wejście ${Number(j.result.tokens.input || 0).toLocaleString("pl-PL")}, wyjście ${Number(j.result.tokens.output || 0).toLocaleString("pl-PL")})` : "";
  const t = j.timings || {};
  const when = [j.started ? `start ${fmtTs(j.started)}` : null, t.took != null ? (running ? `trwa ${fmtSecs(t.took)}` : `trwało ${fmtSecs(t.took)}`) : null,
    t.wait >= 5 ? `w kolejce ${fmtSecs(t.wait)}` : null].filter(Boolean).join(" · ");
  modal(h("h2", {}, j.title),
    h("p", { class: "lead" }, ({ queued: "Czeka w kolejce", running: j.stage || "W toku…", done: "Gotowe" + cost, error: "Nie udało się", cancelled: "Anulowano" })[j.status]),
    when ? h("p", { class: "small muted" }, icon("clock"), " ", when) : null,
    phasesList(t),
    j.status === "error" ? h("div", { class: "note warn" }, icon("alert"), h("div", {}, j.stage || "Błąd")) : null,
    j.result && j.result.text ? h("div", { class: "card small", style: "white-space:pre-wrap;max-height:220px;overflow:auto" }, j.result.text) : null,
    h("details", { class: "adv" }, h("summary", {}, "Szczegóły techniczne"), h("div", {}, h("pre", { class: "log" }, (j.lines || []).join("\n")))),
    acts(running ? btn("Przerwij", async () => { await api(`/api/jobs/${id}/cancel`, "POST"); closeModal(); refresh(); }, "ghost danger") : null, btn("Zamknij", closeModal, "")));
}

// ================================================================= PASEK BOCZNY: aktywność
function renderActivity() {
  const box = document.getElementById("activity");
  const now = Date.now() / 1000;
  const list = S.jobs.filter((j) => ["queued", "running"].includes(j.status) || (j.status === "done" && now - j.finished < 20) || (j.status === "error" && now - j.finished < 900));
  box.replaceChildren(...list.slice(0, 4).map((j) => {
    const [label, ic] = jobLabel(j);
    const sub = j.title.includes(": ") ? j.title.split(": ").slice(1).join(": ") : j.title;
    const running = j.status === "running", queued = j.status === "queued";
    const indet = running && j.progress == null;
    return h("div", { class: "job " + j.status, title: j.stage || "", onclick: () => jobDialog(j.id) },
      h("div", { class: "t" }, icon(running ? "loader" : queued ? "clock" : j.status === "done" ? "check" : j.status === "error" ? "alert" : ic, running ? "spin" : ""),
        j.status === "error" ? "Błąd: " + label.toLowerCase() : label),
      h("div", { class: "s" }, sub),
      running && j.timings && j.timings.took >= 5 ? h("div", { class: "s faint" }, `${j.stage && j.stage !== "Start" ? j.stage + " · " : ""}${fmtSecs(j.timings.took)}`)
        : j.status === "done" && j.timings ? h("div", { class: "s faint" }, `trwało ${fmtSecs(j.timings.took)}`) : null,
      running || queued ? h("div", { class: "progress" + (indet || queued ? " indet" : "") }, h("i", { style: { width: `${Math.round((j.progress || 0) * 100)}%` } })) : null);
  }));
}

// ================================================================= PASEK BOCZNY: strony na telefon
// Trzy strony: panel sterowania i strona nauki w Tailnet oraz strona nauki w sieci lokalnej (lan.py).
// Przełączniki Tailnet zapisują wybór w ustawieniach projektu (włączają się przy każdym starcie StudyFlow);
// strona lokalna nie — działa tylko do zamknięcia okna. Przy każdej działającej stronie jest kod QR.
const TS_ROWS = [
  { which: "panel", title: "Panel sterowania", state: "tailnet_panel", setting: "tailnet_panel" },
  { which: "site", title: "Strona w Tailnet", state: "tailnet", setting: "tailnet_site" },
  { which: "local", title: "Strona lokalnie", state: "lan", setting: null },
];
async function tailnetReload(which = "site") {
  const row = TS_ROWS.find((r) => r.which === which);
  const t = S[row.state] || {};
  if (t.busy) return;
  if (which === "local" && t.active && !await ask("Nowy link do strony lokalnej?",
    "Telefony, które już ją otwierały, i stare kody QR stracą dostęp — trzeba będzie zeskanować nowy kod.", "Nowy link")) return;
  S[row.state] = { ...t, busy: true, reloading: !!t.active, error: "" }; renderTailnet();
  try {
    if (which === "local") { await api(t.active ? "/api/lan/renew" : "/api/lan/toggle", "POST", { on: true, allow_public: !!t.active && t.network === "Public" }); waitForQr(which); }
    else await api("/api/tailnet/restart", "POST", { which });
  } catch { /* komunikat pokazał api() */ }
  refresh();
}
async function tailnetToggle(which, on) {
  const row = TS_ROWS.find((r) => r.which === which);
  if (row.setting) S.data.settings[row.setting] = on;
  S[row.state] = { ...(S[row.state] || {}), busy: on, active: false, error: "" }; renderTailnet();
  try {
    if (which === "local") {
      await api("/api/lan/toggle", "POST", { on });
      toast(on ? "Strona lokalnie: włączam — zeskanuj kod QR telefonem w tej samej sieci Wi-Fi" : "Strona lokalnie: wyłączona", 5000);
      if (on) waitForQr(which);
    } else {
      await api("/api/tailnet/toggle", "POST", { which, on });
      toast(on ? `${row.title}: włączam — będzie się włączać przy każdym starcie StudyFlow` : `${row.title}: wyłączona (zapamiętane)`, 4000);
    }
  } catch { /* komunikat pokazał api() */ }
  refresh();
}
// po włączeniu strony lokalnej od razu pokazujemy kod QR (gdy serwer już stoi);
// w sieci publicznej serwer się nie włącza — pytamy, czy na pewno (zwykły HTTP widzą inni w tej sieci)
async function waitForQr(which, asked = false) {
  const row = TS_ROWS.find((r) => r.which === which);
  for (let i = 0; i < 80; i++) {  // sprawdzenie rodzaju sieci w Windows trwa do kilku sekund
    await new Promise((r) => setTimeout(r, 300));
    const st = await api("/api/state").catch(() => null);
    const t = st && st[row.state];
    if (t && t.busy) continue;
    if (t) { S[row.state] = t; renderTailnet(); }
    if (t && t.public_blocked && !asked) return confirmPublic(which);
    if (t && t.active) qrDialog(which);
    return;
  }
}
async function confirmPublic(which) {
  const yes = await ask("Sieć publiczna — czy na pewno chcesz to zrobić?",
    "Windows oznaczył tę sieć jako publiczną (np. kawiarnia, akademik, hotel). Strona lokalna używa zwykłego, nieszyfrowanego HTTP — inne osoby w tej sieci mogłyby podejrzeć przesyłane strony nauki (klucz z kodu QR też). Bezpieczniej: strona w Tailnet. Jeśli to Twoja sieć domowa, oznacz ją w Windows jako prywatną (Ustawienia → Sieć i Internet → właściwości sieci → Prywatna).",
    "Włącz mimo to", true);
  if (!yes) { toast("Strona lokalnie została wyłączona — w sieci publicznej użyj strony w Tailnet", 6000); await api("/api/lan/toggle", "POST", { on: false }).catch(() => null); refresh(); return; }
  S.lan = { ...(S.lan || {}), busy: true, error: "", public_blocked: false }; renderTailnet();
  await api("/api/lan/toggle", "POST", { on: true, allow_public: true }).catch(() => null);
  waitForQr(which, true);
}
const QR_INFO = {
  panel: ["Panel sterowania na telefonie", "Zeskanuj aparatem telefonu z włączonym Tailscale (to samo konto). Działa tylko na Twoich urządzeniach, nie w internecie."],
  site: ["Strona nauki przez Tailnet", "Zeskanuj aparatem telefonu z włączonym Tailscale (to samo konto). Połączenie szyfrowane, tylko Twoje urządzenia — działa też poza domem."],
  local: ["Strona nauki w sieci lokalnej", "Zeskanuj aparatem telefonu połączonego z tą samą siecią Wi-Fi co komputer. Strona odpowiada tylko urządzeniom z sieci lokalnej i tylko z kluczem z tego kodu — nie jest dostępna z internetu. Działa, dopóki to okno jest otwarte."],
};
function qrDialog(which) {
  const row = TS_ROWS.find((r) => r.which === which);
  const t = S[row.state] || {};
  if (!t.active || !t.url) { toast(`${row.title} jest wyłączona — włącz ją przełącznikiem na pasku bocznym`); return; }
  const [title, lead] = QR_INFO[which];
  const shown = which === "local" ? t.url.replace(/\?k=.*$/, "") : t.url;  // klucza nie pokazujemy w tekście
  modal(h("h2", {}, title), h("p", { class: "lead" }, lead),
    h("div", { class: "qr-box" }, h("img", { src: `/api/qr?which=${which}&t=${Date.now()}`, alt: `Kod QR: ${shown}`, width: 228, height: 228 })),
    h("div", { class: "small muted", style: "text-align:center;overflow-wrap:anywhere" }, shown),
    which === "local" && t.network === "Public" ? h("div", { class: "note warn" }, icon("alert"), h("div", {},
      h("b", {}, "Sieć publiczna. "), "Połączenie nie jest szyfrowane — inne osoby w tej sieci mogą podejrzeć strony. Wyłącz stronę, gdy skończysz, albo użyj strony w Tailnet.")) : null,
    which === "local" ? h("div", { class: "note" }, icon("info"), h("div", {},
      "Jeśli telefon nie może się połączyć: Windows mógł zapytać o zaporę dla Pythona — zezwól tylko w sieciach prywatnych. W sieci publicznej (kawiarnia, akademik) używaj strony w Tailnet.")) : null,
    acts(which === "local" ? btn("Nowy link", () => { closeModal(); tailnetReload("local"); }, "ghost", "refresh", { title: "Nowy klucz: stare kody i telefony tracą dostęp" }) : null,
      btn("Kopiuj link", () => copyText(t.url), "ghost", "doc"), btn("Gotowe", closeModal, "primary")));
}
function renderTailnet() {
  const box = document.getElementById("tailnet-box");
  if (!box || !S.project) return;
  const rows = TS_ROWS.map((r) => {
    const t = S[r.state] || {};
    const st = t.busy ? "busy" : t.active ? "on" : t.error ? "err" : "off";
    return { ...r, t, st, on: (r.setting && !!S.data.settings[r.setting]) || st === "on" || st === "busy" };
  }).filter((r) => !(r.which === "panel" && isGemini() && !r.on)); // Gemini: panel sterowania tylko z Claude (włączony da się wyłączyć)
  const sig = JSON.stringify(rows.map((r) => [r.st, r.on, r.t.url, r.t.error, !!r.t.reloading, r.t.network, !!r.t.public_blocked]));
  if (box.dataset.sig === sig) return; // bez podmiany przycisków co 2 s (kliknięcie nie ginie)
  box.dataset.sig = sig;
  box.replaceChildren(...rows.map(tailnetRow));
}
function tailnetRow({ which, title, t, st, on }) {
  const sub = {
    busy: h("span", {}, t.reloading ? "Przeładowuję…" : "Włączam…"),
    on: h("span", {}, which === "local" && t.network === "Public" ? h("b", { class: "ts-pub", title: "Sieć publiczna: połączenie nieszyfrowane" }, "sieć publiczna · ") : "Działa · ", h("a", { href: "#", title: "Pokaż kod QR do zeskanowania telefonem", onclick: (e) => { e.preventDefault(); qrDialog(which); } }, "kod QR")),
    err: t.public_blocked ? h("span", {}, "Sieć publiczna · ", h("a", { href: "#", title: t.error, onclick: (e) => { e.preventDefault(); confirmPublic(which); } }, "włączyć?"))
      : h("span", {}, "Błąd · ", h("a", { href: "#ustawienia", title: t.error }, "szczegóły")),
    off: h("span", {}, which === "local" ? "Wyłączona · tylko Wi-Fi" : "Wyłączona"),
  }[st];
  const label = on ? `Wyłącz: ${title}` : which === "local" ? `Włącz: ${title} (tylko w sieci lokalnej, do zamknięcia okna)` : `Włącz: ${title} (będzie się włączać przy każdym starcie)`;
  const sw = h("label", { class: "ts-sw", title: label },
    h("input", { type: "checkbox", checked: on, disabled: st === "busy", "aria-label": label, onchange: (e) => tailnetToggle(which, e.target.checked) }),
    h("span", {}));
  const again = st === "on" ? (which === "local" ? "Nowy link (stare kody QR przestają działać)" : "Przeładuj (zdejmuje adres i stawia od nowa)") : st === "err" ? "Spróbuj ponownie" : null;
  return h("div", { class: "ts-row", "data-st": st },
    h("span", { class: "ts-dot" }),
    h("div", { class: "ts-txt" }, h("div", { class: "ts-t" }, title), h("div", { class: "ts-s" }, sub)),
    st === "on" ? h("button", { type: "button", class: "btn ghost icon sm ts-btn", title: "Kod QR", "aria-label": `Kod QR: ${title}`, onclick: () => qrDialog(which) }, icon("qr")) : null,
    again ? h("button", { type: "button", class: "btn ghost icon sm ts-btn", title: again, "aria-label": again, onclick: () => tailnetReload(which) }, icon("refresh")) : null,
    sw);
}

// ================================================================= RENDER + PĘTLA
const VIEWS = { dzis: viewToday, przedmioty: viewSubjects, przedmiot: viewSubject, nagrania: viewRecordings, plan: viewPlan, ustawienia: viewSettings, czytaj: viewReader,
  rozmowa: (r) => viewChat(r) };  // chat.js
function parseRoute() {
  const raw = (location.hash || "#dzis").slice(1) || "dzis";
  const [view, ...rest] = raw.split("/");
  return { view: VIEWS[view] ? view : "dzis", args: rest.map((x) => { try { return decodeURIComponent(x); } catch { return x; } }), raw };
}
function stateSig() {
  return JSON.stringify([S.data, S.today, S.data_dir, S.config, S.tailnet, S.tailnet_panel, S.lan, S.winstart, S.receive.active, S.receive.received, S.jobs.map((j) => j.id + j.status), S.update,
    ENGINE && [ENGINE.installed, ENGINE.models, ENGINE.diarization_ready, ENGINE.error], CLAUDE && CLAUDE.installed, AI && [AI.provider, AI.gemini && AI.gemini.installed, (AI.models || []).length]]);
}
function render(force) {
  if (!S) return;
  const r = parseRoute();
  document.querySelectorAll("#nav a, .nav-bottom a").forEach((a) => a.classList.toggle("on",
    r.view === "czytaj" ? (r.raw === "czytaj/index.html" ? a.dataset.view === "czytaj" : a.dataset.view === "przedmioty")
      : a.dataset.view === r.view || (["przedmiot", "rozmowa"].includes(r.view) && a.dataset.view === "przedmioty")));
  const un = S.data.recordings.filter((x) => x.status === "unassigned").length;
  const badge = document.getElementById("count-unassigned");
  badge.hidden = !un; badge.textContent = un;
  const upd = document.getElementById("update-badge");
  upd.hidden = !(S.update && S.update.available); upd.textContent = S.update && S.update.latest ? "↑ " + S.update.latest : "";
  renderActivity();
  renderTailnet();
  if (S.project) {
    document.getElementById("proj-name").textContent = S.project.name;
    document.getElementById("proj-dot").style.background = S.project.color;
    const ps = document.getElementById("proj-sem");
    ps.hidden = !S.data.semester.code; ps.textContent = S.data.semester.code || ""; ps.title = semLabel(S.data.semester.code);
    document.title = `${S.project.name} — StudyFlow`;
  }
  const left = document.getElementById("rc-left");
  if (left && S.receive.active) left.textContent = leftText();

  const main = document.getElementById("main");
  const sig = stateSig() + (r.view === "dzis" ? "|" + nowMinOfDay() : ""); // „Dziś”: co minutę (trwa / przerwa / za ile)
  const same = rendered.key === r.raw;
  if (!force && same && (r.view === "czytaj" || r.view === "rozmowa" || rendered.sig === sig)) return; // czytnik i czat żyją same
  if (!force && same) {
    const a = document.activeElement;
    if (main.querySelector("form[data-dirty]") || (a && main.contains(a) && ["INPUT", "SELECT", "TEXTAREA"].includes(a.tagName)
      && !a.closest("form[data-autosave]"))) return; // nie przerywamy pisania (pola zapisywane od razu mogą się odświeżać)
  }
  const scroll = main.scrollTop;
  main.replaceChildren(VIEWS[r.view](r));
  main.scrollTop = same ? scroll : 0;
  // #widok/kotwica: przewiń do sekcji; przez chwilę także po kolejnych odświeżeniach (karty doczytują się w tle)
  const anchor = r.args[0] && [...main.querySelectorAll("[data-anchor]")].find((el) => el.dataset.anchor === r.args[0]);
  if (anchor && !same) anchorHold = Date.now() + 3000;
  if (anchor && anchorHold > Date.now()) anchor.scrollIntoView({ block: "start" });
  rendered = { key: r.raw, sig };
}
let engineJobs = 0;
async function refresh() {
  try { S = await api("/api/state"); } catch { return; }
  const n = S.jobs.filter((j) => ["engine", "download"].includes(j.kind) && ["queued", "running"].includes(j.status)).length;
  if (n < engineJobs) refreshStatus();
  engineJobs = n;
  render();
}
async function refreshStatus() {
  try { ENGINE = await api("/api/status/engine"); } catch { /* później */ }
  try { CLAUDE = await api("/api/status/claude"); } catch { /* później */ }
  try { AI = await api("/api/status/ai"); } catch { /* później */ }
  render();
}

// ikony w statycznym HTML
document.querySelectorAll("i[data-icon]").forEach((el) => el.replaceWith(icon(el.dataset.icon)));
document.getElementById("main").addEventListener("wheel", () => { anchorHold = 0; }, { passive: true });
document.getElementById("nav-phone").addEventListener("click", (e) => { e.preventDefault(); phoneDialog(); });
document.getElementById("modal-x").addEventListener("click", closeModal);
document.getElementById("proj-switch").addEventListener("click", () => api("/api/launcher", "POST").then(() => toast("Otwieram listę projektów — wybrany projekt otworzy się w osobnym oknie.", 6000)));
window.addEventListener("hashchange", () => render(true));
// formularz z niezapisanymi zmianami nie jest odświeżany w tle
const markDirty = (e) => { const f = e.target.form; if (f && !f.hasAttribute("data-autosave")) f.setAttribute("data-dirty", ""); };
document.getElementById("main").addEventListener("input", markDirty);
document.getElementById("main").addEventListener("change", markDirty);
document.getElementById("main").addEventListener("submit", (e) => e.target.removeAttribute("data-dirty"), true);
// pliki można upuścić w dowolnym miejscu okna: nagrania trafiają do nagrań, a inne pliki
// (PDF, slajdy, zdjęcia) — do materiałów zajęć, które są właśnie otwarte
const REC_EXT = /\.(mp3|m4a|wav|aac|ogg|opus|flac|wma|amr|3gp|mp4|webm|mka|aiff?)$/i;
document.addEventListener("dragover", (e) => { if ([...(e.dataTransfer?.types || [])].includes("Files")) e.preventDefault(); });
document.addEventListener("drop", (e) => {
  const files = [...(e.dataTransfer?.files || [])];
  if (!files.length) return;
  e.preventDefault();
  const isRec = (f) => REC_EXT.test(f.name) || /^(audio|video)\//.test(f.type);
  const recs = files.filter(isRec), other = files.filter((f) => !isRec(f));
  if (recs.length) upload(recs);
  if (!other.length) return;
  const box = document.querySelector("[data-class]");
  if (box) { const [sid, kind] = box.dataset.class.split("/"); uploadMaterials(sid, kind, other, matDir[box.dataset.class] || ""); }
  else toast("To nie są nagrania. Materiały (PDF, slajdy, zdjęcia) dodasz w zakładce przedmiotu.", 6000);
});
// lekcje robione ręcznie w rozmowie z Claude: odśwież listę lekcji w widoku przedmiotu
setInterval(() => {
  const box = document.querySelector("[data-class]");
  if (!box || document.hidden) return;
  const key = box.dataset.class;
  loadClass(key).then((changed) => { if (changed) render(true); });
}, 8000);

// Odświeżanie: co 2 s, gdy okno jest na wierzchu; co 10 s, gdy pracujesz w innym programie;
// wcale, gdy okno jest schowane w zasobniku albo zminimalizowane (zadania i tak działają na serwerze).
// Po powrocie do okna — od razu.
let pollTimer = 0, lastStatus = Date.now();
function poll() {
  clearTimeout(pollTimer);
  if (document.hidden) return;  // wznowi „visibilitychange”
  refresh();
  if (Date.now() - lastStatus > 30000) { lastStatus = Date.now(); refreshStatus(); }
  pollTimer = setTimeout(poll, document.hasFocus() ? 2000 : 10000);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
window.addEventListener("focus", poll);
refreshStatus();
poll();
