/* StudyFlow — plan zajęć: formy przedmiotów, siatka tygodnia (klik / przeciągnij), okienko „Co to jest?”.
   Ładowany przed panel.js; korzysta z jego pomocników (h, btn, api, modal…) dopiero w chwili wywołania. */
"use strict";

const LEGACY_FORMS = { wyklad: "Wykład", cwiczenia: "Ćwiczenia", laboratorium: "Laboratorium", ogolny: "Ogólne" };
const DEFAULT_FORM = "ogolny";
let planSel = null;          // zaznaczony blok w siatce (zostaje podświetlony, dopóki okienko jest otwarte)
const weekCache = {};        // dane tygodni z /api/week

// ---------------------------------------------------------------- formy zajęć
const subjForms = (sid) => ((subj(sid) || {}).forms || [{ id: DEFAULT_FORM, name: "Ogólne" }]);
function kindName(sid, k) {
  if (k === undefined) { k = sid; sid = null; }
  const f = sid ? subjForms(sid).find((x) => x.id === k) : null;
  return f ? f.name : LEGACY_FORMS[k] || k;
}
const formOptions = (sid) => Object.fromEntries(subjForms(sid).map((f) => [f.id, f.name]));
// formy pokazywane przy przedmiocie: „Ogólne” zawsze, własne — wszystkie
const kindsOf = (sid) => subjForms(sid).map((f) => f.id);
const ownForms = (sid) => subjForms(sid).filter((f) => f.id !== DEFAULT_FORM);
const subjByName = (name) => { const k = (name || "").trim().toLocaleLowerCase("pl"); return k ? S.data.subjects.find((s) => s.name.trim().toLocaleLowerCase("pl") === k) : null; };
const entryName = (e) => (e.subject ? subjName(e.subject) : e.title || "Wpis");

async function addForm(sid, name) {
  const r = await api(`/api/subjects/${sid}/forms`, "POST", { action: "add", name });
  await refresh();
  return r.form;
}

// ---------------------------------------------------------------- powtarzanie: opis słowami
const WD_ACC = ["poniedziałek", "wtorek", "środę", "czwartek", "piątek", "sobotę", "niedzielę"];
const WD_IN = ["w poniedziałki", "we wtorki", "w środy", "w czwartki", "w piątki", "w soboty", "w niedziele"];
function nthOf(dateStr) { const d = parseISO(dateStr); const n = Math.floor((d.getDate() - 1) / 7) + 1; return n >= 5 ? -1 : n; }
function repeatText(e) {
  const wd = e.date ? (parseISO(e.date).getDay() + 6) % 7 : e.weekday;
  const until = e.until ? `, do ${shortDate(e.until)}` : "";
  switch (e.repeat || "weekly") {
    case "once": return e.date ? `jednorazowo, ${plDate(e.date)}` : "jednorazowo";
    case "odd": return `co 2 tygodnie (nieparzyste), ${WD_IN[wd]}${until}`;
    case "even": return `co 2 tygodnie (parzyste), ${WD_IN[wd]}${until}`;
    case "every_n": return `co ${e.every || 2} tyg., ${WD_IN[wd]}${e.date ? " od " + shortDate(e.date) : ""}${until}`;
    case "monthly": { const n = e.date ? nthOf(e.date) : 1; return `raz w miesiącu, w ${n === -1 ? "ostatni" : n + "."} ${WD_ACC[wd]}${until}`; }
    case "dates": return `w wybrane dni (${(e.dates || []).length})`;
    default: return `co tydzień, ${WD_IN[wd]}${until}`;
  }
}
const slotText = (e) => `${WD_SHORT[e.date && e.repeat !== "weekly" ? (parseISO(e.date).getDay() + 6) % 7 : e.weekday]} ${e.start}–${e.end}${e.room ? " · sala " + e.room : ""}`;

// ---------------------------------------------------------------- dane tygodnia
const toMin = (t) => { const [a, b] = (t || "0:0").split(":").map(Number); return a * 60 + (b || 0); };
const hm = (m) => `${pad(Math.floor(m / 60))}:${pad(m % 60)}`;
function weekStart() {
  const now = new Date(); const d = new Date(now); d.setDate(now.getDate() - ((now.getDay() + 6) % 7) + weekOffset * 7);
  return isoDate(d);
}
const planSig = () => JSON.stringify([S.data.schedule, S.data.events, S.data.days_off, S.data.semester, S.data.settings.polish_holidays]);
async function loadWeek(start) {
  const sig = planSig();
  if (weekCache[start] && weekCache[start].sig === sig) return false;
  try { weekCache[start] = { sig, data: await api(`/api/week?start=${start}`) }; return true; } catch { return false; }
}

// ---------------------------------------------------------------- wybór godziny (jak w Kalendarzu Google)
// Pole, w które można wpisać godzinę („9”, „930”, „9:30”, „14.15”), a po kliknięciu lista co 15 min.
// Lista „Do” zaczyna się po godzinie „Od” i podaje czas trwania: 11:30 (1,5 godz.).
const TP_STEP = 15;
function parseTime(s) {
  s = (s || "").trim().toLowerCase().replace(/\s+/g, "").replace(/(godz\.?|h)$/, "");
  if (!s) return "";
  const m = s.match(/^(\d{1,2})(?:[:.,h](\d{1,2}))?$/) || s.match(/^(\d{1,2})(\d{2})$/);
  if (!m) return null;
  const hh = Number(m[1]), mm = m[2] ? Number(m[2].length === 1 ? m[2] + "0" : m[2]) : 0;
  return hh > 23 || mm > 59 ? null : hm(hh * 60 + mm);
}
function durText(min) {
  if (min < 60) return `${min} min`;
  const hrs = Math.round(min / 60 * 100) / 100;
  return `${String(hrs).replace(".", ",")} godz.`;
}
// o: { value, optional, from: () => "HH:MM" (dla pola „Do”), onchange(v) }
function timePick(o) {
  let cur = o.value || "";
  const inp = h("input", { class: "tp-in", value: cur, placeholder: o.optional ? "bez godziny" : "np. 10:15", autocomplete: "off", spellcheck: "false",
    role: "combobox", "aria-expanded": "false", "aria-autocomplete": "list" });
  const list = h("div", { class: "tp-list", role: "listbox", hidden: true, onmousedown: (e) => e.preventDefault() });
  const wrap = h("div", { class: "tp" }, inp, list);
  let opts = [], act = -1;

  const fromMin = () => { const f = o.from && o.from(); return f ? toMin(f) : null; };
  const build = () => {
    const from = fromMin();
    opts = o.optional ? [{ v: "", label: "bez godziny" }] : [];
    for (let m = from != null ? from + TP_STEP : 0; m < 24 * 60; m += TP_STEP) opts.push({ v: hm(m), dur: from != null ? m - from : null });
    list.replaceChildren(...opts.map((x) => h("div", { class: "tp-opt" + (x.v === cur ? " on" : ""), role: "option", "aria-selected": x.v === cur ? "true" : "false",
      onclick: (e) => { e.preventDefault(); e.stopPropagation(); pick(x.v); } },
    x.v || x.label, x.dur != null ? h("span", {}, ` (${durText(x.dur)})`) : null)));
  };
  const nearest = (v) => {
    if (!v) return Math.max(0, opts.findIndex((x) => x.v === "08:00"));
    const t = toMin(v);
    const i = opts.findIndex((x) => x.v && toMin(x.v) >= t);
    return i < 0 ? opts.length - 1 : i;
  };
  const highlight = (i, scroll) => {
    act = Math.max(0, Math.min(opts.length - 1, i));
    list.querySelectorAll(".tp-opt").forEach((el, j) => el.classList.toggle("act", j === act));
    const el = list.children[act];
    if (el && scroll) list.scrollTop = el.offsetTop - list.clientHeight / 2 + el.offsetHeight / 2;
    else if (el) el.scrollIntoView({ block: "nearest" });
  };
  const place = () => {
    const r = inp.getBoundingClientRect();
    const below = window.innerHeight - r.bottom - 12;
    list.style.left = r.left + "px";
    list.style.minWidth = Math.max(r.width, 150) + "px";
    if (below >= 180 || below >= r.top) { list.style.top = r.bottom + 4 + "px"; list.style.bottom = ""; list.style.maxHeight = Math.min(260, below) + "px"; }
    else { list.style.top = ""; list.style.bottom = window.innerHeight - r.top + 4 + "px"; list.style.maxHeight = Math.min(260, r.top - 12) + "px"; }
  };
  const onScroll = (e) => { if (e.target !== list) close(); };
  function open() {
    if (!list.hidden) return;
    build(); place(); list.hidden = false; inp.setAttribute("aria-expanded", "true");
    highlight(nearest(cur), true);
    document.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", close);
  }
  function close() {
    if (list.hidden) return;
    list.hidden = true; act = -1; inp.setAttribute("aria-expanded", "false");
    document.removeEventListener("scroll", onScroll, true);
    window.removeEventListener("resize", close);
  }
  function set(v) {
    inp.value = v;
    if (v === cur) return;
    cur = v; o.onchange && o.onchange(v);
  }
  function pick(v) { set(v); close(); inp.select(); }
  function commit() {
    const p = parseTime(inp.value);
    if (p === null || (p === "" && !o.optional)) {
      if (inp.value.trim()) toast("Nie rozumiem tej godziny — wpisz np. 9:30 albo 1415");
      inp.value = cur; return;
    }
    set(p);
  }
  inp.addEventListener("focus", () => { open(); setTimeout(() => inp.select(), 0); });
  inp.addEventListener("click", open);
  inp.addEventListener("blur", () => { commit(); close(); });
  inp.addEventListener("input", () => {
    open();
    const p = parseTime(inp.value);
    if (p) { const i = opts.findIndex((x) => x.v === p); highlight(i >= 0 ? i : nearest(p), true); }
  });
  inp.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (list.hidden) { open(); return; }
      highlight(act + (e.key === "ArrowDown" ? 1 : -1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      const typed = parseTime(inp.value);
      if (!list.hidden && act >= 0 && (typed === null || typed === cur || typed === opts[act].v)) pick(opts[act].v); else { commit(); close(); }
    } else if (e.key === "Escape" && !list.hidden) {
      e.preventDefault(); e.stopPropagation(); inp.value = cur; close();
    } else if (e.key === "Tab") { commit(); close(); }
  });
  wrap.setValue = (v) => { cur = v || ""; inp.value = cur; };
  return wrap;
}

// ---------------------------------------------------------------- siatka tygodnia
// opts: { subject, kind, compact }
function weekGrid(opts = {}) {
  const start = weekStart();
  const wrap = h("div", { class: "weekwrap" });
  const draw = () => wrap.replaceChildren(drawWeek(start, (weekCache[start] || {}).data, opts));
  draw();
  loadWeek(start).then((changed) => { if (changed && wrap.isConnected) draw(); });
  return wrap;
}

function drawWeek(start, wk, opts) {
  const items = wk ? wk.items : [];
  const timed = items.filter((x) => (x.type === "class" ? x.start : x.time));
  const allDay = items.filter((x) => x.type === "event" && !x.time);
  const weekend = items.some((x) => { const d = (parseISO(x.on).getDay() + 6) % 7; return d >= 5; }) || S.data.schedule.some((e) => e.weekday >= 5 && e.repeat !== "once");
  const days = weekend ? 7 : 5;
  let h0 = 8, h1 = 18;
  for (const x of timed) {
    const s = toMin(x.type === "class" ? x.start : x.time), e = x.type === "class" ? toMin(x.end) : (x.end ? toMin(x.end) : s + 60);
    h0 = Math.min(h0, Math.floor(s / 60)); h1 = Math.max(h1, Math.ceil(e / 60));
  }
  h1 = Math.min(24, h1);
  const PX = opts.compact ? 34 : 52, height = (h1 - h0) * PX;
  const monday = parseISO(start);
  const today = S.today;
  const nav = (d) => (ev) => { ev.stopPropagation(); weekOffset = d === 0 ? 0 : weekOffset + d; render(true); };

  const grid = h("div", { class: "week" + (opts.compact ? " compact" : ""), style: { gridTemplateColumns: `${opts.compact ? 40 : 52}px repeat(${days}, minmax(0, 1fr))` } },
    h("div", { class: "wh wnav" }, h("button", { title: "Poprzedni tydzień", onclick: nav(-1) }, "‹"), h("button", { title: "Następny tydzień", onclick: nav(1) }, "›")));
  const dates = [];
  for (let d = 0; d < days; d++) {
    const dt = new Date(monday); dt.setDate(monday.getDate() + d);
    const iso = isoDate(dt); dates.push(iso);
    const hol = wk && wk.holidays.find((x) => x.date === iso);
    const off = wk && wk.days_off.find((x) => x.date === iso);
    const chips = allDay.filter((x) => x.on === iso).map((x) => h("button", { type: "button", class: "evchip", title: "Termin bez godziny — kliknij, żeby zmienić",
      onclick: (ev) => { ev.stopPropagation(); planDialog({ event: S.data.events.find((e) => e.id === x.id) || x }); } }, `${S.event_kinds[x.kind] || x.kind}: ${entryName(x)}`));
    grid.append(h("div", { class: "wh" + (iso === today ? " today" : "") + (hol || off ? " holiday" : ""), title: hol ? hol.name : off ? off.note || "Dzień wolny" : null },
      `${WD_SHORT[d]} `, h("span", { class: "muted", style: "font-weight:400" }, dt.getDate()),
      hol || off ? h("small", {}, hol ? hol.name : off.note || "wolne") : null, chips));
  }
  const gut = h("div", { class: "gut", style: { height: height + "px" } });
  for (let hh = h0; hh < h1; hh++) gut.append(h("span", { style: { top: (hh - h0) * PX + 3 + "px" } }, `${hh}:00`));
  grid.append(gut);

  for (let d = 0; d < days; d++) {
    const iso = dates[d];
    const free = wk && (wk.holidays.some((x) => x.date === iso) || wk.days_off.some((x) => x.date === iso));
    const col = h("div", { class: "col" + (iso === today ? " today" : "") + (free ? " holiday" : ""), style: { height: height + "px" }, "data-date": iso });
    for (let hh = 1; hh < h1 - h0; hh++) col.append(h("div", { class: "hl", style: { top: hh * PX + "px" } }));
    attachSelect(col, iso, h0, h1, PX, opts);
    const dayItems = timed.filter((t) => t.on === iso);
    const lanes = layoutLanes(dayItems);
    for (const x of dayItems) col.append(itemBlock(x, h0, PX, opts, lanes.get(x)));
    if (planSel && planSel.date === iso) col.append(selBox(planSel.start, planSel.end, h0, PX));
    grid.append(col);
  }
  return grid;
}

const itemSpan = (x) => {
  const isClass = x.type === "class";
  const s = toMin(isClass ? x.start : x.time);
  return [s, isClass ? toMin(x.end) : (x.end ? toMin(x.end) : s + 60)];
};

// Zajęcia nachodzące na siebie stoją obok siebie (jak w Kalendarzu Google), zamiast się zasłaniać.
// Zwraca Map: wpis → { lane, lanes }.
function layoutLanes(items) {
  const out = new Map();
  const sorted = [...items].sort((a, b) => itemSpan(a)[0] - itemSpan(b)[0] || itemSpan(b)[1] - itemSpan(a)[1]);
  let group = [], laneEnds = [], groupEnd = -1;
  const flush = () => { for (const x of group) out.get(x).lanes = laneEnds.length; group = []; laneEnds = []; };
  for (const x of sorted) {
    const [s, e] = itemSpan(x);
    if (s >= groupEnd) flush();
    let lane = laneEnds.findIndex((end) => end <= s);
    if (lane < 0) { lane = laneEnds.length; laneEnds.push(e); } else laneEnds[lane] = e;
    out.set(x, { lane, lanes: 1 });
    group.push(x);
    groupEnd = Math.max(groupEnd, e);
  }
  flush();
  return out;
}

function itemBlock(x, h0, PX, opts, place = { lane: 0, lanes: 1 }) {
  const isClass = x.type === "class";
  const [s, e] = itemSpan(x);
  const top = (s - h0 * 60) / 60 * PX, ht = Math.max(opts.compact ? 18 : 24, (e - s) / 60 * PX - 3);
  const mine = !opts.subject || x.subject === opts.subject;
  const cls = "slot" + (isClass ? (x.subject ? "" : " cal") : " ev") + (mine ? "" : " dim");
  const title = isClass ? entryName(x) : `${S.event_kinds[x.kind] || x.kind} · ${entryName(x)}`;
  const form = isClass && x.subject && x.kind !== DEFAULT_FORM ? kindName(x.subject, x.kind) : "";
  const open = (ev) => {
    ev.stopPropagation();
    if (isClass) planDialog({ entry: S.data.schedule.find((z) => z.id === x.id) || x, on: x.on });
    else planDialog({ event: S.data.events.find((z) => z.id === x.id) || x });
  };
  const side = place.lanes > 1
    ? { left: `calc(4px + (100% - 8px) * ${place.lane / place.lanes})`, right: "auto", width: `calc((100% - 8px) / ${place.lanes} - 2px)` }
    : {};
  return h("div", { class: cls, style: { top: top + "px", height: ht + "px", ...side, "--c": x.subject ? subjColor(x.subject) : "#8a8f99" }, onclick: open,
    title: [title, form, `${hm(s)}–${hm(e)}`, x.room ? "sala " + x.room : "", x.notes || ""].filter(Boolean).join("\n") },
  h("b", {}, title),
  opts.compact && ht < 40 ? null : h("span", {}, [form, `${hm(s)}–${hm(e)}`].filter(Boolean).join(" · ")),
  !opts.compact && ht > 60 && (x.room || (isClass && x.repeat && x.repeat !== "weekly")) ? h("div", {}, h("span", { class: "muted" },
    [x.room ? "sala " + x.room : null, isClass && x.repeat === "odd" ? "tyg. nieparzyste" : isClass && x.repeat === "even" ? "tyg. parzyste" : null].filter(Boolean).join(" · "))) : null);
}

function selBox(start, end, h0, PX) {
  const s = toMin(start), e = toMin(end);
  return h("div", { class: "sel", style: { top: (s - h0 * 60) / 60 * PX + "px", height: Math.max(12, (e - s) / 60 * PX - 2) + "px" } }, h("span", {}, `${start}–${end}`));
}

// klik = cały blok godzinowy; przeciągnięcie = dowolny zakres co 15 min
function attachSelect(col, iso, h0, h1, PX, opts) {
  const minAt = (y) => h0 * 60 + Math.max(0, Math.min(h1 * 60 - h0 * 60, y / PX * 60));
  const hover = h("div", { class: "hov" });
  let drag = null;
  const yOf = (ev) => ev.clientY - col.getBoundingClientRect().top;
  const free = (ev) => ev.target === col || ev.target.classList.contains("hl") || ev.target.classList.contains("hov");
  col.addEventListener("pointermove", (ev) => {
    if (drag) {
      const m = minAt(yOf(ev));
      const a = Math.min(drag.from, m), b = Math.max(drag.from, m);
      drag.s = Math.floor(a / 15) * 15; drag.e = Math.max(drag.s + 15, Math.ceil(b / 15) * 15);
      drag.moved = drag.moved || Math.abs(yOf(ev) - drag.y) > 6;
      if (drag.moved) { drag.box.style.top = (drag.s - h0 * 60) / 60 * PX + "px"; drag.box.style.height = (drag.e - drag.s) / 60 * PX - 2 + "px"; drag.box.firstChild.textContent = `${hm(drag.s)}–${hm(drag.e)}`; }
      return;
    }
    if (!free(ev)) { hover.remove(); return; }
    const hr = Math.floor(minAt(yOf(ev)) / 60);
    hover.style.top = (hr - h0) * PX + "px"; hover.style.height = PX - 2 + "px";
    hover.textContent = `${pad(hr)}:00`;
    if (!hover.isConnected) col.append(hover);
  });
  col.addEventListener("pointerleave", () => hover.remove());
  col.addEventListener("pointerdown", (ev) => {
    if (ev.button !== 0 || !free(ev)) return;
    ev.preventDefault();
    col.setPointerCapture(ev.pointerId);
    hover.remove();
    const m = minAt(yOf(ev));
    drag = { from: m, y: yOf(ev), s: m, e: m + 15, moved: false, box: selBox(hm(Math.floor(m / 15) * 15), hm(Math.floor(m / 15) * 15 + 15), h0, PX) };
    drag.box.style.visibility = "hidden";
    col.append(drag.box);
    drag.box.style.visibility = "";
  });
  col.addEventListener("pointerup", () => {
    if (!drag) return;
    let s, e;
    if (drag.moved) { s = drag.s; e = drag.e; } else { s = Math.floor(drag.from / 60) * 60; e = Math.min(24 * 60 - 1, s + 60); }
    drag.box.remove(); drag = null;
    planSel = { date: iso, start: hm(s), end: hm(e) };
    col.append(selBox(planSel.start, planSel.end, h0, PX));
    planDialog({ date: iso, start: planSel.start, end: planSel.end, subject: opts.subject, kind: opts.kind });
  });
}

// ---------------------------------------------------------------- okienko „Co to jest?”
const PLAN_TYPES = [["class", "Zajęcia / spotkanie"], ["kolokwium", "Kolokwium"], ["egzamin", "Egzamin"], ["termin", "Termin oddania"], ["inne", "Inne"]];

// o: { entry, on } | { event } | { date, start, end, subject, kind, type }
function planDialog(o = {}) {
  const entry = o.entry || null, event = o.event || null;
  const isNew = !entry && !event;
  const st = {
    type: event ? event.kind : o.type || "class",
    name: entry ? entryName(entry) : event ? (event.subject ? subjName(event.subject) : event.title) : (o.subject ? subjName(o.subject) : ""),
    title: event && event.subject ? event.title : "",
    kind: entry ? entry.kind : o.kind || DEFAULT_FORM,
    newForm: "",
    date: (entry && (entry.date || o.on)) || (event && event.date) || o.date || S.today,
    start: (entry && entry.start) || (event && event.time) || o.start || "10:00",
    end: (entry && entry.end) || (event && event.end) || o.end || "11:30",
    room: (entry || event || {}).room || "",
    notes: (entry || event || {}).notes || "",
    repeat: entry ? entry.repeat || "weekly" : "weekly",
    every: entry ? entry.every || 2 : 2,
    dates: entry ? [...(entry.dates || [])] : [],
    until: entry ? entry.until || "" : "",
  };
  if (isNew && o.date && !st.dates.length) st.dates = [o.date];
  if (o.type && o.type !== "class") st.repeat = "once";

  const body = h("div", { class: "plan-dlg" });
  const draw = () => {
    const s = subjByName(st.name);
    const isClass = st.type === "class";
    // 1. co to jest
    const types = h("div", { class: "seg wrap" }, PLAN_TYPES.map(([k, l]) => h("button", { type: "button", class: st.type === k ? "on" : "", onclick: () => { st.type = k; if (k !== "class") st.repeat = "once"; draw(); } }, l)));
    // 2. przedmiot albo nazwa
    const nameIn = h("input", { value: st.name, list: "plan-subjects", placeholder: isClass ? "np. Fizyka albo „Spotkanie koła naukowego”" : "np. Fizyka", autocomplete: "off",
      oninput: (e) => { st.name = e.target.value; const was = !!hint.dataset.s; const now = !!subjByName(st.name); if (was !== now || !st.name) redrawSoon(); else updateHint(); } });
    const hint = h("div", { class: "small muted plan-hint" });
    const updateHint = () => {
      const m = subjByName(st.name);
      hint.dataset.s = m ? "1" : "";
      hint.replaceChildren(...(!st.name.trim() ? [] : m ? [h("span", { class: "dot", style: { background: m.color } }), " Przedmiot z Twojej listy"]
        : [icon("info"), " Nowa nazwa — wpis tylko w kalendarzu, bez nagrań i lekcji. ",
          h("a", { href: "#", onclick: async (e) => { e.preventDefault(); await api("/api/subjects", "POST", { name: st.name.trim() }); await refresh(); toast(`Dodano przedmiot „${st.name.trim()}”`); draw(); } }, "Utwórz z tego przedmiot")]));
    };
    updateHint();
    const dl = h("datalist", { id: "plan-subjects" }, activeSubjects().map((x) => h("option", { value: x.name })));
    // formy przedmiotu
    let forms = null;
    if (isClass && s) {
      forms = h("div", { class: "field wide" }, "Forma zajęć",
        h("div", { class: "kind-pick" },
          subjForms(s.id).map((f) => h("button", { type: "button", class: "kchip-btn" + (st.kind === f.id && !st.newForm ? " on" : ""), onclick: () => { st.kind = f.id; st.newForm = ""; draw(); } }, f.name)),
          h("input", { class: "kchip-new" + (st.newForm ? " on" : ""), placeholder: "+ własna forma", value: st.newForm, title: "Np. Wykład, Ćwiczenia, Konwersatorium, Seminarium…",
            oninput: (e) => { st.newForm = e.target.value; e.target.classList.toggle("on", !!st.newForm); body.querySelectorAll(".kchip-btn").forEach((b) => b.classList.toggle("on", !st.newForm && b.textContent === kindName(s.id, st.kind))); } })),
        h("span", { class: "hint" }, "Forma jest opcjonalna — „Ogólne” wystarczy."));
    }
    // 3. powtarzanie
    let repeat = null;
    if (isClass) {
      const wd = (parseISO(st.date).getDay() + 6) % 7;
      const n = nthOf(st.date);
      const opts = { once: "Jednorazowo", weekly: `Co tydzień (${WD_IN[wd]})`, odd: "Co 2 tygodnie — nieparzyste", even: "Co 2 tygodnie — parzyste",
        every_n: "Co kilka tygodni…", monthly: `Raz w miesiącu (w ${n === -1 ? "ostatni" : n + "."} ${WD_ACC[wd]})`, dates: "W wybrane dni…" };
      const extra = [];
      if (st.repeat === "every_n") extra.push(field("Co ile tygodni", h("input", { type: "number", min: 1, max: 52, value: st.every, oninput: (e) => { st.every = Number(e.target.value) || 2; sum.textContent = cap(repeatText(cur())); } })));
      if (st.repeat === "dates") {
        const add = h("input", { type: "date", value: "" });
        extra.push(h("div", { class: "field wide" }, "Dni",
          h("div", { class: "row" }, st.dates.sort().map((d) => h("span", { class: "chip" }, shortDate(d), h("button", { type: "button", class: "x", title: "Usuń", onclick: () => { st.dates = st.dates.filter((x) => x !== d); draw(); } }, "×"))),
            add, btn("Dodaj dzień", () => { if (add.value && !st.dates.includes(add.value)) { st.dates.push(add.value); draw(); } }, "ghost sm", "plus"))));
      }
      if (!["once", "dates"].includes(st.repeat)) extra.push(field("Do kiedy (opcjonalnie)", h("input", { type: "date", value: st.until, oninput: (e) => { st.until = e.target.value; sum.textContent = cap(repeatText(cur())); } }), "", S.data.semester.end ? `Puste = do końca semestru (${shortDate(S.data.semester.end)})` : "Puste = bez końca"));
      const sum = h("div", { class: "plan-sum" }, cap(repeatText(cur())));
      repeat = h("div", { class: "wide stack", style: "gap:10px" },
        field("Powtarzanie", sel("_repeat", opts, st.repeat, { onchange: (e) => { st.repeat = e.target.value; draw(); } })),
        extra.length ? h("div", { class: "form" }, extra) : null, sum);
    }
    // 4. kiedy i gdzie — zmiana „Od” przesuwa „Do” o ten sam czas trwania (jak w Kalendarzu Google)
    const endPick = timePick({ value: st.end, optional: !isClass, from: () => st.start, onchange: (v) => (st.end = v) });
    const startPick = timePick({ value: st.start, optional: !isClass, onchange: (v) => {
      const dur = st.start && st.end && toMin(st.end) > toMin(st.start) ? toMin(st.end) - toMin(st.start) : 90;
      st.start = v;
      if (v && (isClass || st.end)) { st.end = hm(Math.min(24 * 60 - 1, toMin(v) + dur)); endPick.setValue(st.end); }
    } });
    const when = h("div", { class: "form", style: "grid-template-columns: 1.3fr 1fr 1fr" },
      st.repeat === "dates" && isClass ? null : field(isClass && !["once", "every_n", "monthly"].includes(st.repeat) ? "Dzień (wyznacza dzień tygodnia)" : "Dzień",
        h("input", { type: "date", value: st.date, required: true, onchange: (e) => { if (e.target.value) { st.date = e.target.value; draw(); } } })),
      h("div", { class: "field" }, isClass ? "Od" : "Od (opcjonalnie)", startPick),
      h("div", { class: "field" }, isClass ? "Do" : "Do (opcjonalnie)", endPick));
    const where = h("div", { class: "form" },
      isClass ? null : field("Tytuł (opcjonalnie)", h("input", { value: st.title, placeholder: "np. Kolokwium 1 — kinematyka", oninput: (e) => (st.title = e.target.value) }), "wide"),
      field("Sala (opcjonalnie)", h("input", { value: st.room, oninput: (e) => (st.room = e.target.value) })),
      field("Informacje (opcjonalnie)", h("textarea", { rows: 2, placeholder: isClass ? "np. prowadzący, link do Teams, co przynieść" : "Zakres materiału, co można mieć ze sobą…", oninput: (e) => (st.notes = e.target.value) }, st.notes), "wide",
        isClass ? null : "Claude bierze to pod uwagę, przygotowując lekcje."));

    // przyciski
    const left = [];
    if (entry) {
      const rep = entry.repeat && entry.repeat !== "once";
      if (rep && o.on) left.push(btn(`Odwołaj ${shortDate(o.on)}`, async () => { await api(`/api/schedule/${entry.id}/skip`, "POST", { date: o.on }); closeModal(); toast(`Odwołano zajęcia ${shortDate(o.on)}`); refresh(); }, "ghost left", "calendar"));
      left.push(btn(rep ? "Usuń całą serię" : "Usuń", async () => {
        if (rep && !(await ask("Usunąć całą serię?", `„${entryName(entry)}” zniknie z planu we wszystkich tygodniach.`, "Usuń", true))) return;
        await api(`/api/schedule/${entry.id}`, "DELETE"); closeModal(); refresh(); }, "ghost danger" + (left.length ? "" : " left"), "trash"));
    }
    if (event) left.push(btn("Usuń", async () => { await api(`/api/events/${event.id}`, "DELETE"); closeModal(); refresh(); }, "ghost danger left", "trash"));

    body.replaceChildren(
      field("Co to jest?", types),
      h("div", { class: "form" }, field(isClass ? "Przedmiot lub nazwa" : "Z czego (przedmiot lub nazwa)", nameIn, "wide"), h("div", { class: "wide", style: "margin-top:-8px" }, hint), dl, forms),
      repeat ? h("div", { class: "form" }, repeat) : null,
      when, where,
      acts(...left, btn("Anuluj", closeModal, "ghost"), btn(isNew ? "Dodaj do planu" : "Zapisz", save, "primary")));
  };
  let t = null;
  const redrawSoon = () => { clearTimeout(t); t = setTimeout(() => { const a = document.activeElement; const pos = a && a.selectionStart; draw(); const ni = body.querySelector("input[list=plan-subjects]"); if (ni) { ni.focus(); try { ni.setSelectionRange(pos, pos); } catch { /* */ } } }, 250); };
  const cur = () => ({ repeat: st.repeat, date: st.date, weekday: (parseISO(st.date).getDay() + 6) % 7, every: st.every, until: st.until, dates: st.dates });

  async function save() {
    const name = st.name.trim();
    if (!name) { toast("Wpisz przedmiot albo nazwę"); return; }
    const s = subjByName(name);
    try {
      if (st.type === "class") {
        if (!st.start || !st.end) { toast("Podaj godziny od–do"); return; }
        if (toMin(st.end) <= toMin(st.start)) { toast("Godzina „Do” musi być późniejsza niż „Od”"); return; }
        let kind = st.kind;
        if (s && st.newForm.trim()) kind = (await addForm(s.id, st.newForm.trim())).id;
        if (s && !subjForms(s.id).some((f) => f.id === kind)) kind = DEFAULT_FORM;
        const fixed = ["once", "every_n", "monthly"].includes(st.repeat);
        await api("/api/schedule", "POST", {
          id: entry ? entry.id : undefined, subject: s ? s.id : null, title: s ? "" : name, kind,
          date: fixed ? st.date : "", weekday: (parseISO(st.date).getDay() + 6) % 7, start: st.start, end: st.end,
          room: st.room, notes: st.notes, repeat: st.repeat, every: st.every, dates: st.repeat === "dates" ? st.dates : [], until: st.until,
        });
        if (event) await api(`/api/events/${event.id}`, "DELETE");
      } else {
        await api("/api/events", "POST", {
          id: event ? event.id : undefined, subject: s ? s.id : "", title: s ? st.title : [name, st.title].filter(Boolean).join(" — "),
          kind: st.type, date: st.date, time: st.start || "", end: st.end || "", room: st.room, notes: st.notes,
        });
        if (entry) await api(`/api/schedule/${entry.id}`, "DELETE");
      }
    } catch { return; }
    closeModal(); toast(isNew ? "Dodano do planu" : "Zapisano"); refresh();
  }

  draw();
  modal(h("h2", {}, isNew ? "Dodaj do planu" : entry ? "Zajęcia w planie" : "Termin"), body);
  modalEl().addEventListener("close", () => { planSel = null; document.querySelectorAll(".week .sel").forEach((x) => x.remove()); }, { once: true });
  if (isNew) setTimeout(() => { const ni = body.querySelector("input[list=plan-subjects]"); if (ni && !ni.value) ni.focus(); }, 40);
}
// zgodność ze starszymi wywołaniami
const eventDialog = (e, sid) => planDialog(e ? { event: e } : { type: "kolokwium", subject: sid });

// ---------------------------------------------------------------- przedmiot: formy i plan
function formsBar(s, kind) {
  const plus = h("button", { type: "button", class: "seg-add", title: "Dodaj własną formę zajęć (np. Wykład, Konwersatorium)",
    onclick: () => {
      const inp = h("input", { class: "seg-input", placeholder: "Nazwa formy, Enter", onkeydown: async (e) => {
        if (e.key === "Escape") { inp.replaceWith(plus); return; }
        if (e.key !== "Enter" || !inp.value.trim()) return;
        e.preventDefault();
        const f = await addForm(s.id, inp.value.trim());
        if (f) go(`#przedmiot/${s.id}/${f.id}`);
      }, onblur: () => setTimeout(() => inp.isConnected && !inp.value && inp.replaceWith(plus), 150) });
      plus.replaceWith(inp); inp.focus();
    } }, icon("plus"));
  return h("div", { class: "row", style: "gap:6px" },
    h("div", { class: "seg" }, subjForms(s.id).map((f) => h("button", { class: f.id === kind ? "on" : "", onclick: () => go(`#przedmiot/${s.id}/${f.id}`) }, f.name))), plus);
}

function subjectPlanCard(s, kind) {
  const mine = curSchedule().filter((e) => e.subject === s.id).sort((a, b) => a.weekday - b.weekday || a.start.localeCompare(b.start));
  return h("div", {},
    sec("Plan zajęć", h("span", { class: "muted small" }, "kliknij godzinę")),
    weekGrid({ subject: s.id, kind, compact: true }),
    mine.length ? h("div", { class: "plan-list" }, mine.map((e) => h("button", { type: "button", class: "chip", onclick: () => planDialog({ entry: e }), title: cap(repeatText(e)) },
      h("span", { class: "dot", style: { background: s.color } }), `${slotText(e)}${e.kind !== DEFAULT_FORM ? " · " + kindName(s.id, e.kind) : ""}`)))
      : h("p", { class: "small muted", style: "margin:8px 2px 0" }, "Zaznacz w tygodniu godziny tego przedmiotu — nagrania z tych godzin przypiszą się same."));
}
