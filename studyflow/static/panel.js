/* StudyFlow — panel. Bez frameworków: stan z /api/state co 2 s, render per zakładka. */
"use strict";

let S = null;            // ostatni stan z serwera
let ENGINE = null;       // status silnika
let CLAUDE = null;       // status Claude CLI
let tab = (location.hash || "#dzis").slice(1);
const WEEKDAYS = ["Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota", "Niedziela"];
const STATUS = {
  unassigned: ["nieprzypisane", "warn"], ready: ["czeka na transkrypcję", ""], queued: ["w kolejce", "acc"],
  transcribing: ["transkrypcja…", "acc"], done: ["transkrypcja gotowa", "ok"], error: ["błąd", "bad"],
};
const SOURCE = { filename: "z nazwy pliku", metadata: "z metadanych", mtime: "z daty pliku — sprawdź!", manual: "ręcznie", none: "nieznana" };
let editing = {};        // które formularze są otwarte (żeby odświeżanie ich nie kasowało)

// ---------------------------------------------------------------- narzędzia
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
async function api(path, method = "GET", body) {
  const opt = { method, headers: {} };
  if (body instanceof FormData) opt.body = body;
  else if (body !== undefined) { opt.body = JSON.stringify(body); opt.headers["Content-Type"] = "application/json"; }
  const r = await fetch(path, opt);
  const txt = await r.text();
  let data; try { data = txt ? JSON.parse(txt) : {}; } catch { data = { detail: txt }; }
  if (!r.ok) { toast("⚠ " + (data.detail || r.statusText)); throw new Error(data.detail); }
  return data;
}
function toast(msg, ms = 3500) {
  const t = document.getElementById("toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(t._h); t._h = setTimeout(() => (t.hidden = true), ms);
}
const subj = (id) => S.data.subjects.find((s) => s.id === id);
const subjName = (id) => (subj(id) || { name: id || "?" }).name;
const kindName = (k) => S.kinds[k] || k;
const fmtDT = (iso) => iso ? `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)} ${iso.slice(11, 16)}` : "—";
const fmtDur = (s) => { if (!s) return ""; s = Math.round(s); const m = Math.floor(s / 60); return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`; };
const siteHref = (rel) => "/nauka/" + rel.split("/").map(encodeURIComponent).join("/");
function sel(name, options, value, attrs = {}) {
  return h("select", { name, ...attrs }, Object.entries(options).map(([v, l]) => h("option", { value: v, selected: v === value }, l)));
}
function formData(form) {
  const o = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    o[el.name] = el.type === "checkbox" ? el.checked : el.type === "number" ? Number(el.value) : el.value;
  }
  return o;
}
function subjectOptions(withEmpty) {
  const o = withEmpty ? { "": "— wybierz —" } : {};
  for (const s of S.data.subjects) o[s.id] = s.name;
  return o;
}
function modal(...content) {
  const m = document.getElementById("modal");
  const b = document.getElementById("modal-body");
  b.replaceChildren(...content);
  if (!m.open) m.showModal();
}

// ---------------------------------------------------------------- zakładki
document.getElementById("tabs").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-tab]"); if (!b) return;
  tab = b.dataset.tab; location.hash = tab; editing = {}; render();
});
document.getElementById("btn-remote").addEventListener("click", async () => {
  await api("/api/claude/remote", "POST");
  toast("Otworzyłem okno z Remote Control. Na telefonie: aplikacja Claude → Code → sesja „StudyFlow”.", 7000);
});

function render() {
  if (!S) return;
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t.id === "tab-" + tab));
  const un = S.data.recordings.filter((r) => r.status === "unassigned").length;
  const badge = document.getElementById("badge-unassigned");
  badge.hidden = !un; badge.textContent = un;
  const active = document.activeElement;
  if (active && active.closest(".tab.on") && ["INPUT", "SELECT", "TEXTAREA"].includes(active.tagName)) {
    renderJobs(); return; // nie przerywamy pisania
  }
  const fn = { dzis: renderToday, nagrania: renderRecordings, plan: renderPlan, nauka: renderLearn, ustawienia: renderSettings }[tab];
  const root = document.getElementById("tab-" + tab);
  if (Object.values(editing).some(Boolean) && root.dataset.rendered) { renderJobs(); return; }
  root.replaceChildren(...[fn()].flat());
  root.dataset.rendered = "1";
  renderJobs();
}

// ---------------------------------------------------------------- Dziś
function renderToday() {
  const out = [h("h1", {}, "Dziś"), h("p", { class: "sub" }, new Date().toLocaleDateString("pl-PL", { weekday: "long", day: "numeric", month: "long" }))];
  if (!S.data.subjects.length) {
    out.push(h("div", { class: "hint" }, "Zacznij od zakładki ", h("a", { href: "#plan", onclick: () => { tab = "plan"; render(); } }, "Plan zajęć"),
      ": dodaj przedmioty i godziny zajęć. Wtedy StudyFlow sam rozpozna, z jakich zajęć jest nagranie."));
  }
  if (ENGINE && !ENGINE.installed) {
    out.push(h("div", { class: "hint warn" }, "Silnik transkrypcji nie jest jeszcze zainstalowany — ", h("a", { href: "#ustawienia", onclick: () => { tab = "ustawienia"; render(); } }, "Ustawienia → Silnik transkrypcji"), "."));
  }
  const today = S.today;
  const recsToday = S.data.recordings.filter((r) => (r.start || "").startsWith(today));
  const classes = S.today_classes;
  const list = h("div", { class: "grid" });
  for (const c of classes) {
    const recs = recsToday.filter((r) => r.subject === c.subject && r.kind === c.kind);
    list.append(h("div", { class: "card" },
      h("div", { class: "row between" }, h("b", {}, `${c.start}–${c.end}`), c.room ? h("span", { class: "pill" }, c.room) : null),
      h("h3", { style: "margin-top:6px" }, h("span", { class: "dot", style: { background: (subj(c.subject) || {}).color } }), `${subjName(c.subject)} — ${kindName(c.kind)}`),
      recs.length ? recs.map((r) => statusLine(r)) : h("div", { class: "muted small" }, "Brak nagrania"),
      h("div", { class: "row", style: "margin-top:10px" },
        h("button", { class: "btn ghost", onclick: () => openTerminal(c.subject, c.kind) }, "Nauka"),
        recs.some((r) => r.transcript) ? h("button", { class: "btn", onclick: () => lessonDialog(c.subject, c.kind) }, "Claude: lekcje") : null)));
  }
  out.push(h("h2", {}, "Zajęcia"), classes.length ? list : h("div", { class: "card empty" }, "Dziś nie ma zajęć w planie."));
  out.push(h("h2", {}, "Szybki import"), receiveCard());
  const upcoming = S.data.events.filter((e) => e.date >= today).sort((a, b) => (a.date + a.time).localeCompare(b.date + b.time)).slice(0, 6);
  out.push(h("h2", {}, "Najbliższe terminy"), h("div", { class: "card" }, upcoming.length ? h("ul", { class: "list" }, upcoming.map((e) =>
    h("li", { class: "row" }, h("b", {}, `${e.date.slice(8, 10)}.${e.date.slice(5, 7)}`), h("span", { class: "pill warn" }, S.event_kinds[e.kind]), h("span", {}, subjName(e.subject) + (e.title ? " — " + e.title : ""))))) : h("div", { class: "empty" }, "Brak.")));
  return out;
}
function statusLine(r) {
  const [label, cls] = STATUS[r.status] || [r.status, ""];
  return h("div", { class: "row small", style: "margin-top:4px" }, h("span", { class: "pill " + cls }, label),
    h("span", { class: "muted" }, `${r.start ? r.start.slice(11, 16) : ""} · ${fmtDur(r.duration)}`),
    r.transcript ? h("a", { href: siteHref(r.transcript.replace(/\.md$/, ".html")), target: "_blank" }, "transkrypcja") : null);
}

// ---------------------------------------------------------------- Nagrania
function receiveCard() {
  const rc = S.receive;
  const card = h("div", { class: "card" });
  if (rc.active) {
    const m = Math.floor(rc.seconds_left / 60), s = rc.seconds_left % 60;
    card.append(h("div", { class: "row between" },
      h("div", {}, h("b", {}, "📥 Odbieram nagrania… "), h("span", { class: "muted" }, `zostało ${m}:${String(s).padStart(2, "0")}`),
        h("div", { class: "small muted" }, "Folder: " + rc.folder), rc.received.length ? h("div", { class: "small" }, "Odebrane: " + rc.received.join(", ")) : null),
      h("button", { class: "btn quiet", onclick: () => api("/api/receive/stop", "POST").then(refresh) }, "Zakończ")));
  } else {
    card.append(h("div", { class: "row between" },
      h("div", {}, h("b", {}, "Wysyłasz nagrania z telefonu przez LocalSend?"),
        h("div", { class: "small muted" }, `Kliknij, potem wyślij pliki. Każde nowe nagranie, które pojawi się w „${S.receive_folder}”, zostanie zaimportowane.`)),
      h("button", { class: "btn big", onclick: () => api("/api/receive/start", "POST", {}).then(refresh) }, "📥 Odbieram nagrania")));
  }
  return card;
}

function renderRecordings() {
  const out = [h("h1", {}, "Nagrania")];
  const drop = h("div", { class: "drop" }, h("strong", {}, "Upuść tutaj nagrania z dyktafonu"), "albo kliknij, żeby wybrać pliki · mp3, m4a, wav, …");
  const input = h("input", { type: "file", multiple: true, accept: "audio/*,video/*", hidden: true, onchange: () => upload(input.files) });
  drop.addEventListener("click", () => input.click());
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); upload(e.dataTransfer.files); });
  out.push(h("div", { class: "cols" }, h("div", {}, drop, input), receiveCard()));
  out.push(h("p", { class: "small muted" }, "Możesz też ustawić w LocalSend folder zapisu na ",
    h("a", { href: "#", onclick: (e) => { e.preventDefault(); api("/api/open-folder", "POST", { which: "drop" }); } }, S.drop_folder),
    " — wtedy nagrania importują się zawsze, bez klikania."));

  const recs = [...S.data.recordings].sort((a, b) => (b.start || "").localeCompare(a.start || ""));
  const un = recs.filter((r) => r.status === "unassigned");
  if (un.length) {
    out.push(h("h2", {}, `Do przypisania (${un.length})`));
    out.push(...un.map(assignCard));
  }
  out.push(h("h2", {}, "Wszystkie nagrania"));
  const rest = recs.filter((r) => r.status !== "unassigned");
  out.push(h("div", { class: "card" }, rest.length ? h("ul", { class: "list" }, rest.map(recRow)) : h("div", { class: "empty" }, "Brak nagrań.")));
  return out;
}
async function upload(files) {
  if (!files || !files.length) return;
  const fd = new FormData();
  for (const f of files) fd.append("files", f, f.name);
  toast(`Wysyłam ${files.length} plik(i)…`, 60000);
  const r = await api("/api/upload", "POST", fd);
  const ok = r.imported.filter((x) => x.status !== "unassigned").length;
  const dup = r.imported.filter((x) => x.duplicate).length;
  toast(`Zaimportowano ${r.imported.length}: przypisane automatycznie ${ok}` + (dup ? `, duplikaty ${dup}` : ""), 6000);
  refresh();
}
function assignCard(r) {
  const f = h("form", { class: "form", onsubmit: async (e) => {
    e.preventDefault(); const d = formData(f);
    await api(`/api/recordings/${r.id}/assign`, "POST", d); editing[r.id] = false; toast("Przypisano"); refresh();
  } },
    h("label", {}, "Przedmiot", sel("subject", subjectOptions(true), "")),
    h("label", {}, "Zajęcia", sel("kind", S.kinds, "wyklad")),
    h("label", {}, "Początek nagrania", h("input", { type: "datetime-local", name: "start", value: (r.start || "").slice(0, 16),
      onchange: async (e) => { const m = await api(`/api/recordings/${r.id}/suggest`, "POST", { start: e.target.value });
        if (m.match) { f.subject.value = m.match.subject; f.kind.value = m.match.kind; toast(`Pasuje: ${subjName(m.match.subject)} — ${kindName(m.match.kind)}`); } } })),
    h("div", { class: "row" }, h("button", { class: "btn" }, "Przypisz"),
      h("button", { type: "button", class: "btn danger", onclick: () => delRec(r) }, "Usuń")));
  f.addEventListener("focusin", () => (editing[r.id] = true));
  return h("div", { class: "card" },
    h("div", { class: "row between" }, h("b", {}, r.original_name), h("span", { class: "muted small" }, fmtDur(r.duration))),
    h("div", { class: "small muted", style: "margin-bottom:8px" },
      r.start ? `Początek: ${fmtDT(r.start)} (${SOURCE[r.start_source] || r.start_source}) — nie pasuje do żadnych zajęć w planie.` : "Nie udało się ustalić godziny nagrania."),
    f);
}
function recRow(r) {
  const [label, cls] = STATUS[r.status] || [r.status, ""];
  const tr = r.transcript ? h("a", { class: "btn ghost", href: siteHref(r.transcript.replace(/\.md$/, ".html")), target: "_blank" }, "Transkrypcja") : null;
  return h("li", {},
    h("div", { class: "row between" },
      h("div", {}, h("span", { class: "dot", style: { background: (subj(r.subject) || {}).color } }), h("b", {}, `${subjName(r.subject)} — ${kindName(r.kind)}`),
        " ", h("span", { class: "muted" }, fmtDT(r.start)), " ", h("span", { class: "pill " + cls }, label),
        r.start_source === "mtime" ? h("span", { class: "pill warn", title: "Godzina wzięta z daty pliku — może być niedokładna" }, "godzina?") : null),
      h("div", { class: "row" }, tr,
        ["ready", "error", "done"].includes(r.status) ? h("button", { class: "btn quiet", onclick: () => api(`/api/recordings/${r.id}/transcribe`, "POST").then(refresh) }, r.status === "done" ? "Transkrybuj ponownie" : "Transkrybuj") : null,
        h("button", { class: "btn quiet", onclick: () => api(`/api/recordings/${r.id}/unassign`, "POST").then(refresh), title: "Przenieś do „Do przypisania”" }, "Zmień zajęcia"),
        h("button", { class: "btn danger", onclick: () => delRec(r) }, "Usuń"))),
    h("div", { class: "small muted" }, `${r.original_name} · ${fmtDur(r.duration)}`, r.speakers ? ` · mówców: ${r.speakers}` : "", r.error ? h("div", { style: "color:var(--bad)" }, r.error) : null));
}
async function delRec(r) {
  if (!confirm(`Usunąć nagranie „${r.original_name}” z listy? Plik trafi do kosza StudyFlow (.studyflow/kosz), transkrypcja zostaje.`)) return;
  await api(`/api/recordings/${r.id}`, "DELETE"); refresh();
}

// ---------------------------------------------------------------- Plan zajęć
function renderPlan() {
  const out = [h("h1", {}, "Plan zajęć")];

  // przedmioty
  out.push(h("h2", {}, "Przedmioty"));
  const grid = h("div", { class: "grid" });
  for (const s of S.data.subjects) grid.append(subjectCard(s));
  grid.append(subjectCard(null));
  out.push(grid);

  // tydzień
  out.push(h("h2", {}, "Tydzień"));
  if (!S.data.subjects.length) out.push(h("div", { class: "card empty" }, "Najpierw dodaj przedmiot."));
  else {
    const week = h("div", { class: "week" });
    const days = S.data.schedule.some((e) => e.weekday >= 5) ? 7 : 5;
    for (let d = 0; d < days; d++) {
      const items = S.data.schedule.filter((e) => e.weekday === d).sort((a, b) => a.start.localeCompare(b.start));
      week.append(h("div", { class: "day" }, h("h3", {}, WEEKDAYS[d]), items.map((e) =>
        h("div", { class: "slot", style: { borderLeftColor: (subj(e.subject) || {}).color }, onclick: () => scheduleForm(e) },
          h("b", {}, subjName(e.subject)), `${kindName(e.kind)} · ${e.start}–${e.end}`,
          e.weeks !== "all" ? ` · ${e.weeks === "odd" ? "nieparz." : "parz."}` : "", e.room ? ` · ${e.room}` : ""))));
    }
    out.push(week, h("div", { class: "row", style: "margin-top:10px" }, h("button", { class: "btn", onclick: () => scheduleForm(null) }, "+ Dodaj zajęcia")));
  }

  // semestr
  const sem = S.data.semester;
  const semForm = h("form", { class: "form", onsubmit: async (e) => { e.preventDefault();
    await api("/api/semester", "POST", { ...formData(semForm), days_off: S.data.days_off }); editing.sem = false; toast("Zapisano semestr"); refresh(); } },
    h("label", {}, "Nazwa", h("input", { name: "name", value: sem.name, placeholder: "np. Semestr zimowy 2026/27" })),
    h("label", {}, "Początek", h("input", { type: "date", name: "start", value: sem.start })),
    h("label", {}, "Koniec", h("input", { type: "date", name: "end", value: sem.end })),
    h("button", { class: "btn" }, "Zapisz"));
  semForm.addEventListener("focusin", () => (editing.sem = true));
  const off = h("div", { class: "row", style: "margin-top:10px" }, h("span", { class: "muted small" }, "Dni wolne:"),
    S.data.days_off.map((d, i) => h("span", { class: "pill" }, `${d.date} ${d.note || ""} `, h("a", { href: "#", onclick: async (e) => { e.preventDefault();
      const days_off = S.data.days_off.filter((_, j) => j !== i); await api("/api/semester", "POST", { ...sem, days_off }); refresh(); } }, "×"))),
    h("input", { type: "date", id: "off-date" }), h("input", { id: "off-note", placeholder: "opis (np. Święto)" }),
    h("button", { class: "btn quiet", onclick: async () => { const date = document.getElementById("off-date").value; if (!date) return;
      await api("/api/semester", "POST", { ...sem, days_off: [...S.data.days_off, { date, note: document.getElementById("off-note").value }] }); refresh(); } }, "+ Dzień wolny"));
  out.push(h("h2", {}, "Semestr"), h("div", { class: "card" }, h("p", { class: "small muted", style: "margin-top:0" },
    "Początek semestru wyznacza tygodnie parzyste/nieparzyste (pierwszy tydzień = nieparzysty)."), semForm, off));

  // terminy
  out.push(h("h2", {}, "Terminy i kolokwia"));
  const evs = [...S.data.events].sort((a, b) => (a.date + a.time).localeCompare(b.date + b.time));
  out.push(h("div", { class: "card" }, evs.length ? h("ul", { class: "list" }, evs.map((e) => h("li", { class: "row between" },
    h("div", {}, h("b", {}, `${e.date.slice(8, 10)}.${e.date.slice(5, 7)}.${e.date.slice(0, 4)} ${e.time || ""}`), " ",
      h("span", { class: "pill warn" }, S.event_kinds[e.kind]), " ", subjName(e.subject), e.title ? ` — ${e.title}` : "",
      e.notes ? h("div", { class: "small muted" }, e.notes) : null),
    h("div", { class: "row" }, h("button", { class: "btn quiet", onclick: () => eventForm(e) }, "Edytuj"),
      h("button", { class: "btn danger", onclick: async () => { if (confirm("Usunąć termin?")) { await api(`/api/events/${e.id}`, "DELETE"); refresh(); } } }, "Usuń"))))) : h("div", { class: "empty" }, "Brak terminów."),
    h("div", { class: "row", style: "margin-top:10px" }, h("button", { class: "btn", onclick: () => eventForm(null), disabled: !S.data.subjects.length }, "+ Dodaj termin"))));
  return out;
}
function subjectCard(s) {
  const isNew = !s;
  s = s || { name: "", color: S.palette[S.data.subjects.length % S.palette.length], class_language: "", study_language: "", terminology: "", glossary: "" };
  const inherit = (o) => ({ "": "jak w ustawieniach", ...o });
  const f = h("form", { class: "stack", onsubmit: async (e) => { e.preventDefault();
    await api("/api/subjects", "POST", { ...formData(f), id: s.id }); editing["s" + (s.id || "new")] = false; toast("Zapisano przedmiot"); refresh(); } },
    h("div", { class: "row" }, h("input", { type: "color", name: "color", value: s.color, style: "width:44px;padding:2px" }),
      h("input", { name: "name", value: s.name, placeholder: isNew ? "Nowy przedmiot, np. Fizyka" : "", required: true, style: "flex:1" })),
    isNew ? null : h("details", {}, h("summary", { class: "small" }, "Język i słowa kluczowe"),
      h("div", { class: "form", style: "margin-top:8px" },
        h("label", {}, "Język zajęć", sel("class_language", inherit(S.langs), s.class_language)),
        h("label", {}, "Język nauki", sel("study_language", inherit({ pl: "polski", en: "angielski" }), s.study_language)),
        h("label", { class: "wide" }, "Terminologia", sel("terminology", inherit(S.terminology), s.terminology)),
        h("label", { class: "wide" }, "Słowa kluczowe (pomagają Whisperowi i Claude: nazwiska, terminy, wzory)",
          h("textarea", { name: "glossary", placeholder: "np. Schrödinger, eigenvalue, Hamiltonian, Planck constant" }, s.glossary || "")))),
    h("div", { class: "row" }, h("button", { class: "btn" }, isNew ? "+ Dodaj" : "Zapisz"),
      isNew ? null : h("button", { type: "button", class: "btn danger", onclick: async () => {
        if (!confirm(`Usunąć przedmiot „${s.name}” z planu? Pliki (lekcje, transkrypcje) zostaną na dysku.`)) return;
        await api(`/api/subjects/${s.id}`, "DELETE"); refresh(); } }, "Usuń")));
  f.addEventListener("focusin", () => (editing["s" + (s.id || "new")] = true));
  f.addEventListener("focusout", () => setTimeout(() => { if (!f.contains(document.activeElement)) editing["s" + (s.id || "new")] = false; }, 50));
  return h("div", { class: "card" }, f);
}
function scheduleForm(e) {
  const isNew = !e;
  e = e || { subject: S.data.subjects[0]?.id, kind: "wyklad", weekday: 0, start: "08:00", end: "09:30", room: "", weeks: "all" };
  const days = {}; WEEKDAYS.forEach((d, i) => (days[i] = d));
  const f = h("form", { class: "form", onsubmit: async (ev) => { ev.preventDefault();
    await api("/api/schedule", "POST", { ...formData(f), id: e.id }); document.getElementById("modal").close(); toast("Zapisano"); refresh(); } },
    h("label", {}, "Przedmiot", sel("subject", subjectOptions(false), e.subject)),
    h("label", {}, "Zajęcia", sel("kind", S.kinds, e.kind)),
    h("label", {}, "Dzień", sel("weekday", days, String(e.weekday))),
    h("label", {}, "Od", h("input", { type: "time", name: "start", value: e.start, required: true })),
    h("label", {}, "Do", h("input", { type: "time", name: "end", value: e.end, required: true })),
    h("label", {}, "Tygodnie", sel("weeks", { all: "co tydzień", odd: "nieparzyste", even: "parzyste" }, e.weeks)),
    h("label", {}, "Sala", h("input", { name: "room", value: e.room })),
    h("div", { class: "row wide" }, h("button", { class: "btn" }, "Zapisz"),
      isNew ? null : h("button", { type: "button", class: "btn danger", onclick: async () => { await api(`/api/schedule/${e.id}`, "DELETE"); document.getElementById("modal").close(); refresh(); } }, "Usuń z planu")));
  modal(h("h2", { style: "margin-top:0" }, isNew ? "Nowe zajęcia" : "Edytuj zajęcia"), f);
}
function eventForm(e) {
  const isNew = !e;
  e = e || { subject: S.data.subjects[0]?.id, kind: "kolokwium", date: S.today, time: "", title: "", notes: "" };
  const f = h("form", { class: "form", onsubmit: async (ev) => { ev.preventDefault();
    await api("/api/events", "POST", { ...formData(f), id: e.id }); document.getElementById("modal").close(); toast("Zapisano"); refresh(); } },
    h("label", {}, "Przedmiot", sel("subject", subjectOptions(false), e.subject)),
    h("label", {}, "Rodzaj", sel("kind", S.event_kinds, e.kind)),
    h("label", {}, "Data", h("input", { type: "date", name: "date", value: e.date, required: true })),
    h("label", {}, "Godzina", h("input", { type: "time", name: "time", value: e.time })),
    h("label", { class: "wide" }, "Tytuł", h("input", { name: "title", value: e.title, placeholder: "np. Kolokwium 1 — kinematyka" })),
    h("label", { class: "wide" }, "Notatki (zakres materiału, sala…)", h("textarea", { name: "notes" }, e.notes)),
    h("div", { class: "row wide" }, h("button", { class: "btn" }, "Zapisz")));
  modal(h("h2", { style: "margin-top:0" }, isNew ? "Nowy termin" : "Edytuj termin"), f);
}

// ---------------------------------------------------------------- Nauka
function renderLearn() {
  const out = [h("h1", {}, "Nauka"), h("p", { class: "sub" },
    "„Nauka” otwiera rozmowę z Claude w folderze zajęć (widoczną też na telefonie). „Claude: lekcje” robi lekcje w tle z nowych transkrypcji.")];
  if (CLAUDE && !CLAUDE.installed) out.push(h("div", { class: "hint warn" }, "Nie znaleziono Claude Code. Zainstaluj go i zaloguj się swoim kontem: ",
    h("a", { href: "https://claude.com/claude-code", target: "_blank" }, "claude.com/claude-code")));
  if (!S.data.subjects.length) out.push(h("div", { class: "card empty" }, "Dodaj przedmioty w zakładce Plan zajęć."));
  const grid = h("div", { class: "grid" });
  for (const s of S.data.subjects) {
    const kinds = Object.keys(S.kinds).filter((k) => S.data.schedule.some((e) => e.subject === s.id && e.kind === k) || S.data.recordings.some((r) => r.subject === s.id && r.kind === k));
    grid.append(h("div", { class: "card" },
      h("div", { class: "row between" }, h("h3", {}, h("span", { class: "dot", style: { background: s.color } }), s.name),
        h("a", { href: `/nauka/przedmioty/${s.id}/index.html`, target: "_blank", class: "small" }, "strona ↗")),
      kinds.length ? h("ul", { class: "list" }, kinds.map((k) => {
        const recs = S.data.recordings.filter((r) => r.subject === s.id && r.kind === k);
        const fresh = recs.filter((r) => r.transcript && !r.lessons_made).length;
        return h("li", {},
          h("div", { class: "row between" }, h("b", {}, kindName(k)),
            h("span", { class: "small muted" }, `${recs.filter((r) => r.transcript).length} transkrypcji`, fresh ? h("span", { class: "pill acc", style: "margin-left:6px" }, `${fresh} nowe`) : null)),
          h("div", { class: "row", style: "margin-top:6px" },
            h("button", { class: "btn ghost", onclick: () => openTerminal(s.id, k) }, "Nauka"),
            h("button", { class: "btn", onclick: () => lessonDialog(s.id, k), disabled: !recs.some((r) => r.transcript) }, "Claude: lekcje"),
            h("a", { class: "btn quiet", href: `/nauka/przedmioty/${s.id}/${k}/index.html`, target: "_blank" }, "Lekcje ↗"),
            h("button", { class: "btn quiet", onclick: () => api("/api/open-folder", "POST", { subject: s.id, kind: k }) }, "Folder")));
      })) : h("div", { class: "empty small" }, "Brak zajęć w planie.")));
  }
  out.push(grid);
  out.push(h("div", { class: "card", style: "margin-top:16px" }, h("h3", {}, "📱 Telefon i wiele rozmów naraz"),
    h("p", { class: "small", style: "margin:0" }, "Każdy przycisk „Nauka” otwiera osobną rozmowę z włączonym Remote Control — możesz mieć kilka naraz. ",
      "Przycisk „Remote z telefonem” na górze uruchamia serwer Remote Control dla całego folderu nauki: w aplikacji Claude na telefonie (zakładka Code) zaczynasz tam dowolnie wiele nowych rozmów. ",
      "Komputer musi być włączony, a okno konsoli otwarte.")));
  return out;
}
async function openTerminal(sid, kind) {
  await api("/api/claude/terminal", "POST", { subject: sid, kind });
  toast(`Otworzyłem rozmowę „${subjName(sid)} – ${kindName(kind)}”. Na telefonie znajdziesz ją w aplikacji Claude → Code.`, 6000);
}
function lessonDialog(sid, kind) {
  const recs = S.data.recordings.filter((r) => r.subject === sid && r.kind === kind && r.transcript).sort((a, b) => b.start.localeCompare(a.start));
  const f = h("form", { class: "stack", onsubmit: async (e) => { e.preventDefault();
    const transcripts = [...f.querySelectorAll("input[name=t]:checked")].map((x) => x.value);
    if (!transcripts.length) { toast("Zaznacz co najmniej jedną transkrypcję"); return; }
    await api("/api/claude/lesson", "POST", { subject: sid, kind, transcripts, extra: f.extra.value });
    document.getElementById("modal").close(); toast("Claude robi lekcje w tle — postęp w prawym dolnym rogu.", 6000); refresh(); } },
    h("div", { class: "checks stack" }, recs.map((r) => h("label", {}, h("input", { type: "checkbox", name: "t", value: r.transcript, checked: !r.lessons_made }),
      `${fmtDT(r.start)} · ${fmtDur(r.duration)}`, r.lessons_made ? h("span", { class: "pill ok" }, "lekcje zrobione") : h("span", { class: "pill acc" }, "nowa")))),
    h("label", {}, "Dodatkowe życzenia (opcjonalnie)", h("textarea", { name: "extra", placeholder: "np. skup się na zadaniach obliczeniowych; za tydzień kolokwium z tego działu" })),
    h("div", { class: "row" }, h("button", { class: "btn big" }, "Zrób lekcje")));
  modal(h("h2", { style: "margin-top:0" }, `Lekcje: ${subjName(sid)} — ${kindName(kind)}`),
    h("p", { class: "small muted" }, "Claude (Twoje konto) przeczyta zaznaczone transkrypcje i stworzy lekcje, ściągi i słowniczek. Zużywa limit Twojej subskrypcji."), f);
}

// ---------------------------------------------------------------- Ustawienia
function renderSettings() {
  const st = S.data.settings;
  const out = [h("h1", {}, "Ustawienia")];

  const lang = h("form", { class: "form", onsubmit: async (e) => { e.preventDefault(); await api("/api/settings", "POST", formData(lang)); editing.lang = false; toast("Zapisano"); refresh(); } },
    h("label", {}, "Język zajęć (domyślny)", sel("class_language", S.langs, st.class_language)),
    h("label", {}, "W jakim języku się uczysz", sel("study_language", { pl: "polski", en: "angielski" }, st.study_language)),
    h("label", {}, "Terminologia w lekcjach", sel("terminology", S.terminology, st.terminology)),
    h("button", { class: "btn" }, "Zapisz"));
  lang.addEventListener("focusin", () => (editing.lang = true));
  out.push(h("h2", {}, "Język"), h("div", { class: "card" }, h("p", { class: "small muted", style: "margin-top:0" },
    "Np. studia po angielsku, nauka po polsku z polskimi terminami — albo wszystko po polsku. Każdy przedmiot może to nadpisać (Plan zajęć → przedmiot → Język)."), lang));

  const imp = h("form", { class: "form", onsubmit: async (e) => { e.preventDefault(); await api("/api/settings", "POST", formData(imp)); editing.imp = false; toast("Zapisano"); refresh(); } },
    h("label", { class: "wide" }, "Folder, do którego LocalSend zapisuje pliki (puste = Pobrane)", h("input", { name: "receive_folder", value: st.receive_folder, placeholder: S.receive_folder })),
    h("label", {}, "„Odbieram nagrania” przez (min)", h("input", { type: "number", name: "receive_minutes", value: st.receive_minutes, min: 1, max: 240 })),
    h("label", {}, "Tolerancja dopasowania (min)", h("input", { type: "number", name: "match_tolerance_min", value: st.match_tolerance_min, min: 0, max: 90 })),
    h("label", { class: "inline" }, h("input", { type: "checkbox", name: "auto_transcribe", checked: st.auto_transcribe }), "Transkrybuj od razu po imporcie"),
    h("button", { class: "btn" }, "Zapisz"));
  imp.addEventListener("focusin", () => (editing.imp = true));
  out.push(h("h2", {}, "Import nagrań"), h("div", { class: "card" }, imp));

  out.push(h("h2", {}, "Silnik transkrypcji (WhisperX)"), engineCard());

  // folder danych + token
  const cfg = S.config;
  const df = h("form", { class: "form", onsubmit: async (e) => { e.preventDefault(); const d = formData(df);
    if (d.data_dir !== S.data_dir && !confirm("Zmienić folder danych? Obecne pliki zostaną w starym folderze.")) return;
    await api("/api/config", "POST", { data_dir: d.data_dir }); editing.df = false; toast("Zapisano"); refresh(); } },
    h("label", { class: "wide" }, "Folder danych (przedmioty, lekcje, transkrypcje)", h("input", { name: "data_dir", value: S.data_dir })),
    h("div", { class: "row" }, h("button", { class: "btn" }, "Zapisz"), h("button", { type: "button", class: "btn quiet", onclick: () => api("/api/open-folder", "POST", {}) }, "Otwórz folder")));
  df.addEventListener("focusin", () => (editing.df = true));
  out.push(h("h2", {}, "Folder danych"), h("div", { class: "card" }, df));

  out.push(h("h2", {}, "Claude Code"), h("div", { class: "card" }, CLAUDE ? (CLAUDE.installed
    ? h("dl", { class: "kv" }, h("dt", {}, "Wersja"), h("dd", {}, CLAUDE.version), h("dt", {}, "Program"), h("dd", {}, CLAUDE.path))
    : h("div", {}, "Nie znaleziono polecenia ", h("code", {}, "claude"), ". Zainstaluj Claude Code i zaloguj się swoim kontem (potrzebna subskrypcja Claude do lekcji i Remote Control).")) : "…"));
  out.push(h("p", { class: "small muted" }, `StudyFlow ${S.version}`));
  return out;
}
function engineCard() {
  const e = ENGINE;
  if (!e) return h("div", { class: "card" }, "Sprawdzam…");
  const st = S.data.settings.engine;
  const card = h("div", { class: "card stack" });
  if (!e.installed) {
    card.append(h("p", { style: "margin-top:0" }, "Aplikacja przychodzi bez silnika — zainstaluj go, jeśli chcesz robić transkrypcje na tym komputerze (kilka GB)."),
      h("div", { class: "row" },
        e.nvidia ? h("button", { class: "btn", onclick: () => installEngine("cuda") }, "Zainstaluj (karta NVIDIA — szybko)") : null,
        h("button", { class: e.nvidia ? "btn quiet" : "btn", onclick: () => installEngine("cpu") }, "Zainstaluj (procesor — wolniej)")),
      e.error ? h("div", { class: "small", style: "color:var(--bad)" }, e.error) : null);
    return card;
  }
  card.append(h("dl", { class: "kv" },
    h("dt", {}, "WhisperX"), h("dd", {}, e.whisperx || "?"),
    h("dt", {}, "Urządzenie"), h("dd", {}, e.cuda ? `GPU: ${e.gpu} (${e.vram_gb} GB)` : "procesor (CPU)"),
    h("dt", {}, "Pobrane modele"), h("dd", {}, e.models.length ? e.models.join(", ") : "brak"),
    h("dt", {}, "Podział na mówców"), h("dd", {}, e.diarization_ready ? h("span", { class: "pill ok" }, "gotowy") : h("span", { class: "pill warn" }, "nie pobrany"))));

  const models = {}; for (const [k, v] of Object.entries(e.available_models)) models[k] = `${k}${e.models.includes(k) ? " ✓" : ""} — ${v}`;
  const f = h("form", { class: "form", onsubmit: async (ev) => { ev.preventDefault(); const d = formData(f);
    await api("/api/settings", "POST", { engine: { model: d.model, device: d.device, batch_size: d.batch_size, diarize: d.diarize, denoise: d.denoise } });
    editing.eng = false; toast("Zapisano"); refresh(); } },
    h("label", { class: "wide" }, "Model", sel("model", models, st.model)),
    h("label", {}, "Urządzenie", sel("device", { auto: "automatycznie", cuda: "GPU (CUDA)", cpu: "procesor" }, st.device)),
    h("label", {}, "Batch (mniej = mniej pamięci GPU)", h("input", { type: "number", name: "batch_size", value: st.batch_size, min: 1, max: 32 })),
    h("label", { class: "inline" }, h("input", { type: "checkbox", name: "diarize", checked: st.diarize }), "Podział na mówców"),
    h("label", { class: "inline" }, h("input", { type: "checkbox", name: "denoise", checked: st.denoise }), "Odszumianie (słaba akustyka)"),
    h("div", { class: "row wide" }, h("button", { class: "btn" }, "Zapisz"),
      h("button", { type: "button", class: "btn ghost", onclick: () => api("/api/engine/download", "POST", { model: f.model.value, diarize: false }).then(refresh) }, "Pobierz wybrany model")));
  f.addEventListener("focusin", () => (editing.eng = true));
  card.append(f);

  const tok = h("form", { class: "form", onsubmit: async (ev) => { ev.preventDefault();
    await api("/api/config", "POST", { hf_token: tok.hf_token.value }); tok.hf_token.value = ""; editing.tok = false; toast("Zapisano token"); refresh(); } },
    h("label", { class: "wide" }, `Token Hugging Face ${S.config.hf_token_set ? "(zapisany: " + S.config.hf_token + ")" : "(brak)"}`,
      h("input", { name: "hf_token", type: "password", autocomplete: "off", placeholder: "hf_…" })),
    h("div", { class: "row wide" }, h("button", { class: "btn quiet" }, "Zapisz token"),
      h("button", { type: "button", class: "btn ghost", disabled: !S.config.hf_token_set, onclick: () => api("/api/engine/download", "POST", { model: f.model.value, diarize: true }).then(refresh) }, "Pobierz model podziału na mówców")));
  tok.addEventListener("focusin", () => (editing.tok = true));
  card.append(h("details", { open: !e.diarization_ready }, h("summary", {}, "Podział na mówców — jak włączyć (jednorazowo)"),
    h("ol", { class: "small" },
      h("li", {}, "Załóż darmowe konto na ", h("a", { href: "https://huggingface.co/join", target: "_blank" }, "huggingface.co"), "."),
      h("li", {}, "Wejdź na ", h("a", { href: "https://huggingface.co/pyannote/speaker-diarization-community-1", target: "_blank" }, "pyannote/speaker-diarization-community-1"), " i zaakceptuj warunki."),
      h("li", {}, "Utwórz token (typ „Read”) w ", h("a", { href: "https://huggingface.co/settings/tokens", target: "_blank" }, "ustawieniach tokenów"), " i wklej poniżej."),
      h("li", {}, "Kliknij „Pobierz model podziału na mówców”.")), tok));
  card.append(h("div", { class: "row" }, h("button", { class: "btn quiet", onclick: async () => { ENGINE = await api("/api/status/engine?refresh=true"); render(); } }, "Sprawdź ponownie")));
  return card;
}
async function installEngine(variant) {
  if (!confirm(`Zainstalować silnik (${variant === "cuda" ? "GPU" : "CPU"})? Pobierze kilka GB do ${ENGINE.engine_dir}.`)) return;
  await api("/api/engine/install", "POST", { variant }); refresh();
}

// ---------------------------------------------------------------- zadania (prawy dolny róg)
function renderJobs() {
  const box = document.getElementById("jobs");
  const now = Date.now() / 1000;
  const jobs = S.jobs.filter((j) => ["queued", "running"].includes(j.status) || (j.finished && now - j.finished < 25) || (j.status === "error" && now - j.finished < 600));
  box.replaceChildren(...jobs.slice(0, 5).map((j) => {
    const indet = j.status === "running" && (j.progress == null);
    const icon = { queued: "⏳", running: "⚙️", done: "✅", error: "⚠️", cancelled: "✖" }[j.status];
    return h("div", { class: "job" },
      h("div", { class: "row between" }, h("span", { class: "t" }, `${icon} ${j.title}`),
        h("span", { class: "row" },
          h("a", { href: "#", class: "small", onclick: (e) => { e.preventDefault(); showJob(j.id); } }, "log"),
          ["queued", "running"].includes(j.status) ? h("a", { href: "#", class: "small", onclick: (e) => { e.preventDefault(); if (confirm("Anulować?")) api(`/api/jobs/${j.id}/cancel`, "POST").then(refresh); } }, "anuluj") : null)),
      h("div", { class: "s" }, j.stage),
      ["queued", "running"].includes(j.status) ? h("div", { class: "progress" + (indet ? " indet" : "") }, h("i", { style: { width: `${Math.round((j.progress || 0) * 100)}%` } })) : null);
  }));
}
async function showJob(id) {
  const j = await api(`/api/jobs/${id}`);
  modal(h("h2", { style: "margin-top:0" }, j.title), h("p", { class: "small muted" }, j.stage),
    j.result && j.result.text ? h("div", { class: "card small", style: "white-space:pre-wrap" }, j.result.text) : null,
    h("pre", { class: "log" }, (j.lines || []).join("\n")));
}

// ---------------------------------------------------------------- pętla
let engineJobsRunning = 0;
async function refresh() {
  try { S = await api("/api/state"); } catch { return; /* serwer chwilowo niedostępny */ }
  const running = S.jobs.filter((j) => ["engine", "download"].includes(j.kind) && ["queued", "running"].includes(j.status)).length;
  if (running < engineJobsRunning) refreshStatus();
  engineJobsRunning = running;
  render();
}
async function refreshStatus() {
  try { ENGINE = await api("/api/status/engine"); } catch {}
  try { CLAUDE = await api("/api/status/claude"); } catch {}
  render();
}
document.getElementById("modal").addEventListener("close", () => { editing = {}; });
window.addEventListener("hashchange", () => { tab = (location.hash || "#dzis").slice(1); render(); });
refresh(); refreshStatus();
setInterval(refresh, 2000);
setInterval(refreshStatus, 30000);
