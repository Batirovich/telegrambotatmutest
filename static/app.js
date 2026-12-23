"use strict";
const tg = window.Telegram?.WebApp;
const has = (v) => Boolean(tg?.isVersionAtLeast?.(v));
const view = document.getElementById("view");
const dock = document.getElementById("dock");
const toastEl = document.getElementById("toast");
let me, directory, tab, poll, back = null, dialog = null, asStudent = false, screen = 0;
const cache = new Map();

// ---------- asoslar ----------
// Matn doim textContent orqali qo'yiladi, shuning uchun foydalanuvchi matni HTML bo'lib ishlamaydi
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "checked") el.checked = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat().filter((x) => x != null && x !== false));
  return el;
}

const ICONS = {
  home: "M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z",
  doc: "M7 3h7l5 5v12a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM14 3v5h5M9.5 13h5M9.5 16.5h5",
  chat: "M12 4c5 0 9 3.2 9 7.3s-4 7.3-9 7.3c-1 0-2-.1-2.900-.4L4.500 20.500l1-3.700C3.900 15.400 3 13.500 3 11.300 3 7.200 7 4 12 4z",
  horn: "M4 10v4a1 1 0 0 0 1 1h3l8 4.500V4.500L8 9H5a1 1 0 0 0-1 1zM8 15l1 5M19.500 9.500a4 4 0 0 1 0 5",
  person: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.500 20.500a7.500 7.500 0 0 1 15 0",
  people: "M9 11.500a3.500 3.500 0 1 0 0-7 3.500 3.500 0 0 0 0 7zM2.500 19.500a6.500 6.500 0 0 1 13 0M16 5a3.500 3.500 0 0 1 0 6.500M18 14.500a6.500 6.500 0 0 1 3.500 5",
  phone: "M6.500 3.500h3l1.700 4.500-2.200 1.700a12 12 0 0 0 5.300 5.300l1.700-2.200 4.500 1.700v3a2 2 0 0 1-2.200 2A16.500 16.500 0 0 1 4.500 5.700a2 2 0 0 1 2-2.200z",
  plus: "M12 5v14M5 12h14",
  close: "M6.500 6.500l11 11M17.500 6.500l-11 11",
  next: "M9 5l7 7-7 7",
  prev: "M15 5l-7 7 7 7",
  send: "M12 19V5M6 11l6-6 6 6",
  shield: "M12 3l7.500 2.800v5.700c0 4.600-3.100 8-7.500 9.500-4.400-1.500-7.500-4.900-7.500-9.500V5.800zM8.800 12l2.300 2.300 4.200-4.500",
  clip: "M19 11.500l-7.300 7.300a4.600 4.600 0 0 1-6.500-6.500l7.800-7.800a3 3 0 0 1 4.300 4.300l-7.700 7.700a1.500 1.500 0 0 1-2.100-2.100l7-7",
};
function icon(name) {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(NS, "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

async function api(path, data) {
  const opts = { headers: { Authorization: "tma " + (tg?.initData || "") } };
  if (data !== undefined) {
    opts.method = "POST";
    if (data instanceof FormData) opts.body = data;
    else { opts.body = JSON.stringify(data); opts.headers["Content-Type"] = "application/json"; }
  }
  let res;
  try { res = await fetch("api/" + path, opts); }
  catch { throw new Error("Internet aloqasi yo'q. Qaytadan urinib ko'ring."); }
  const json = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(json.error || "Xatolik yuz berdi. Qaytadan urinib ko'ring.");
  return json;
}

const tick = () => has("6.1") && tg.HapticFeedback.selectionChanged();
const buzz = (kind) => has("6.1") && tg.HapticFeedback.notificationOccurred(kind);

let toastTimer;
function toast(text, failed) {
  (dialog || document.body).append(toastEl); // ochiq varaq ustida ham ko'rinsin
  toastEl.textContent = text;
  void toastEl.offsetWidth;
  toastEl.classList.add("on");
  buzz(failed ? "error" : "success");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toastEl.classList.remove("on"), 3200);
}

const ask = (text) => new Promise((ok) => (has("6.2") ? tg.showConfirm(text, ok) : ok(confirm(text))));

// Tugma so'rov tugaguncha bloklanadi: ikki marta bosilsa ham bir marta yuboriladi
async function run(button, fn) {
  if (button.disabled) return;
  button.disabled = true;
  try { await fn(); } catch (e) { toast(e.message, true); } finally { button.disabled = false; }
}
const press = (fn) => (e) => run(e.currentTarget, fn);
const formSubmit = (fn) => (e) => {
  e.preventDefault();
  run(e.target.querySelector("[type=submit]"), () => fn(new FormData(e.target), e.target));
};

const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Tashkent" }).format(new Date());
const MONTHS = ["yan", "fev", "mar", "apr", "may", "iyn", "iyl", "avg", "sen", "okt", "noy", "dek"];
function when(stamp) {
  const [date, time] = stamp.split(" ");
  if (date === today()) return "Bugun, " + time;
  const [y, m, d] = date.split("-");
  return `${+d}-${MONTHS[m - 1]}${y === today().slice(0, 4) ? "" : " " + y}, ${time}`;
}
const initials = (name) => name.split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
const plain = (label) => label.replace(/^[^A-Za-z]+/, "");

// ---------- umumiy qismlar ----------
const STATUS = { Kutilmoqda: "wait", "Hal qilindi": "done" };
const kind = (s) => STATUS[s] || "work";
const tag = (s) => h("span", { class: "tag " + kind(s) }, s);
const TICKET = { open: ["wait", "Javob kutilmoqda"], answered: ["done", "Javob berilgan"], closed: ["", "Yopilgan"] };
const field = (label, input) => h("label", { class: "field" }, label, input);
const list = (...rows) => h("div", { class: "pane list" }, ...rows);
const face = (name) => h("span", { class: "face", "aria-hidden": "true" }, initials(name));
const section = (title, action) => h("div", { class: "headline" }, h("h2", null, title), action);
const link = (text, onclick) => h("button", { class: "link", onclick }, text);
const button = (text, onclick, cls = "") => h("button", { class: "btn " + cls, type: "button", onclick }, text);
const empty = (ic, title, text, action) => h("div", { class: "pane empty" }, icon(ic), h("b", null, title), h("p", { class: "soft" }, text), action);
const options = (map) => Object.entries(map).map(([value, label]) => h("option", { value }, label));
const call = (phone, name) => h("a", { class: "round", href: "tel:" + phone.replace(/[^+\d]/g, ""), "aria-label": "Qo'ng'iroq: " + name }, icon("phone"));

function filePicker(label, accept) {
  const text = h("span", null, label);
  return h("label", { class: "file" }, icon("clip"), text,
    h("input", { name: "file", type: "file", accept, onchange: (e) => { text.textContent = e.target.files[0]?.name || label; } }));
}

function segments(items, active, onpick) {
  const el = h("div", { class: "seg", style: `--n:${items.length};--i:${active}` });
  el.append(...items.map((label, i) => h("button", { type: "button", "aria-pressed": String(i === active), onclick: () => {
    el.style.setProperty("--i", i);
    [...el.children].forEach((b, n) => b.setAttribute("aria-pressed", String(n === i)));
    tick();
    onpick(i);
  } }, label)));
  return el;
}

// ---------- navigatsiya ----------
function syncBack() {
  if (has("6.1")) (dialog || back) ? tg.BackButton.show() : tg.BackButton.hide();
}
tg?.BackButton?.onClick?.(() => (dialog ? closeSheet() : back?.()));

function render(title, nodes, { backTo = null, animate = true, top = true, action } = {}) {
  clearInterval(poll);
  screen++;
  back = backTo;
  syncBack();
  const needsBack = backTo && !(has("6.1") && tg.initData);
  view.replaceChildren(h("div", { class: animate ? "enter" : "" },
    needsBack && h("button", { class: "round", "aria-label": "Orqaga", onclick: backTo }, icon("prev")),
    h("div", { class: "head" }, h("h1", null, title), action), ...nodes));
  if (top) window.scrollTo(0, 0);
}

// Avval saqlangan ma'lumot ko'rsatiladi, keyin serverdan yangilanadi: bo'limlar bir zumda ochiladi.
// Javob kelguncha foydalanuvchi boshqa ekranga o'tgan bo'lsa, eski javob chizilmaydi.
async function load(key, title, fetcher, draw, opts = {}) {
  const old = cache.get(key);
  const head = (d) => (typeof title === "function" ? title(d) : title);
  if (old) render(head(old), draw(old), opts);
  else render(typeof title === "function" ? "" : title, [1, 2, 3].map(() => h("div", { class: "pane ghost" })), { ...opts, animate: false });
  const mine = screen;
  try {
    const data = await fetcher();
    if (mine !== screen) return;
    if (old && JSON.stringify(old) === JSON.stringify(data)) return;
    cache.set(key, data);
    render(head(data), draw(data), { ...opts, animate: !old, top: !old });
  } catch (e) {
    if (mine !== screen) return;
    if (old) return toast(e.message, true);
    render("Ochilmadi", [empty("close", "Ma'lumot kelmadi", e.message, button("Qayta urinish", () => load(key, title, fetcher, draw, opts)))], opts);
  }
}

function sheet(title, ...nodes) {
  if (dialog) dropSheet();
  const el = h("dialog", { class: "sheet glass", "aria-label": title,
    oncancel: (e) => { e.preventDefault(); closeSheet(); },
    onclick: (e) => {
      // Yozilgan matn tasodifan yo'qolmasligi uchun to'ldirilgan forma faqat tugma bilan yopiladi
      const typed = [...el.querySelectorAll("form input, form textarea")].some((i) => i.value);
      if (e.target === el && !typed) closeSheet();
    } },
    h("div", { class: "sheet-head" }, h("h2", null, title),
      h("button", { class: "round", type: "button", "aria-label": "Yopish", onclick: closeSheet }, icon("close"))),
    h("div", { class: "sheet-body" }, ...nodes));
  dialog = el;
  document.body.append(el);
  document.body.classList.add("locked");
  el.showModal();
  syncBack();
}
function dropSheet() {
  const el = dialog;
  if (!el) return;
  dialog = null;
  document.body.append(toastEl);
  el.close();
  el.remove();
  document.body.classList.remove("locked");
  syncBack();
}
function closeSheet() {
  const el = dialog;
  if (!el || el.classList.contains("closing")) return;
  el.classList.add("closing");
  setTimeout(() => { if (dialog === el) dropSheet(); }, 200);
}

// ---------- talaba ----------
const isWork = () => !asStudent && Boolean(me.coordinator || me.staff);

const loadMine = async () => {
  const [apps, tickets] = await Promise.all([api("applications/mine"), api("tickets/mine")]);
  return { apps, tickets };
};

const studentHome = () => load("home", "Salom, " + me.name.split(" ")[0], loadMine, ({ apps, tickets }) => {
  const a = apps[0];
  const level = a && { wait: 1, work: 2, done: 3 }[kind(a.status)];
  return [
    a ? h("button", { class: "pane hero", onclick: () => appSheet(a) },
      h("div", { class: "soft" }, "Oxirgi ariza " + a.code),
      h("div", { class: "big" }, a.direction),
      h("div", { class: "steps" + (level === 3 ? " done" : ""), "aria-hidden": "true" }, [1, 2, 3].map((n) => h("i", { class: n <= level ? "on" : "" }))),
      h("div", { class: "headline" }, tag(a.status), h("span", { class: "soft num" }, when(a.created_at))))
      : h("div", { class: "pane hero" },
        h("div", { class: "big" }, "Fikringiz yoki savolingiz bormi?"),
        h("p", { class: "soft" }, "Yo'nalishni tanlang, ariza to'g'ri koordinatorga boradi. Javob shu yerda va bot chatida ko'rinadi."),
        h("div", { class: "stack gap" }, button("Ariza topshirish", pickCoordinator))),
    h("div", { class: "duo" },
      h("button", { class: "pane tile", onclick: pickStaff }, icon("chat"), "Xodimga yozish"),
      h("button", { class: "pane tile", onclick: () => screenContacts(() => go("home")) }, icon("people"), "Kontaktlar")),
    tickets.length > 0 && section("Suhbatlar", tickets.length > 3 && link("Hammasi", () => go("tickets"))),
    tickets.length > 0 && ticketRows(tickets.slice(0, 3), "staff", "home"),
  ];
});

const studentApps = () => load("mine", "Arizalarim", () => api("applications/mine"), (rows) => [rows.length
  ? list(rows.map((a) => h("button", { class: "row", onclick: () => appSheet(a) },
    h("div", { class: "main" }, h("div", { class: "title" }, a.direction), h("div", { class: "sub num" }, `${a.code}, ${when(a.created_at)}`), tag(a.status)), icon("next"))))
  : empty("doc", "Hali ariza yo'q", "Yuborgan arizalaringiz va ularning holati shu yerda turadi.", button("Ariza topshirish", pickCoordinator))]);

function appSheet(a) {
  sheet(a.code, h("div", { class: "stack" },
    h("div", { class: "pane note" }, h("b", null, a.direction), h("p", { class: "soft num" }, when(a.created_at)), tag(a.status)),
    h("div", { class: "pane note" }, a.reply ? "Koordinator javobi: " + plain(a.reply) : "Koordinator hali javob bermagan. Javob kelganda bot xabar yuboradi.")));
}

function pickCoordinator() {
  const groups = new Map();
  for (const c of directory.coordinators) groups.set(c.role, [...(groups.get(c.role) || []), c]);
  const blocks = [...groups].map(([role, people]) => h("section", null, h("h2", null, role.replace(/ koordinatori$/, "")),
    list(people.map((c) => h("button", { class: "row with-face", type: "button", onclick: () => applyForm(c) },
      face(c.name), h("div", { class: "main title" }, c.name), icon("next"))))));
  const none = h("p", { class: "soft", hidden: true }, "Hech narsa topilmadi.");
  sheet("Kimga ariza?",
    h("input", { class: "search", type: "search", placeholder: "Yo'nalish yoki ism", "aria-label": "Qidirish", oninput: (e) => {
      const q = e.target.value.trim().toLowerCase();
      for (const b of blocks) b.hidden = !b.textContent.toLowerCase().includes(q);
      none.hidden = blocks.some((b) => !b.hidden);
    } }), none, ...blocks);
}

function applyForm(c) {
  sheet("Yangi ariza", h("form", { class: "stack", onsubmit: formSubmit(async (data) => {
    data.set("coord_key", c.key);
    const r = await api("applications", data);
    dropSheet();
    go("mine");
    toast(`${r.code} yuborildi.` + (r.busy ? " Koordinator darsda, javob kechikishi mumkin." : ""));
  }) },
    h("div", { class: "pane row with-face" }, face(c.name), h("div", { class: "main" }, h("div", { class: "title" }, c.name), h("div", { class: "sub" }, c.role)),
      link("O'zgartirish", pickCoordinator)),
    field("Ariza matni", h("textarea", { name: "note", required: true, maxlength: 3000 })),
    filePicker("Rasm yoki hujjat qo'shish, 10 MB gacha"),
    h("p", { class: "soft" }, "Ismingiz va telefon raqamingiz profildan avtomatik qo'shiladi."),
    h("button", { class: "btn", type: "submit" }, "Arizani yuborish")));
}

// ---------- suhbatlar ----------
const ticketRows = (rows, who, from) => list(rows.map((t) => {
  const [cls, label] = TICKET[t.status] || ["", t.status];
  return h("button", { class: "row with-face", onclick: () => screenThread(t.id, from, t[who]) }, face(t[who]),
    h("div", { class: "main" }, h("div", { class: "title cut" }, t[who]), h("div", { class: "sub cut" }, t.last),
      h("div", { class: "headline" }, h("span", { class: "tag " + cls }, label), h("span", { class: "side num" }, when(t.updated_at)))));
}));

const studentTickets = () => load("tickets", "Suhbatlar", () => api("tickets/mine"), (rows) => [rows.length
  ? ticketRows(rows, "staff", "tickets")
  : empty("chat", "Hali suhbat yo'q", "Dekan, kurator yoki prorektorga savol yuboring.", button("Xodimga yozish", pickStaff))]);

const staffTickets = () => load("staff", "Suhbatlar", () => api("tickets"), (rows) => [rows.length
  ? ticketRows(rows, "student", "staff")
  : empty("chat", "Hammasi javob topgan", "Talaba yozganda suhbat shu yerda paydo bo'ladi.")]);

function pickStaff() {
  sheet("Kimga yozasiz?", ...Object.entries(directory.faculties).map(([key, name]) => h("section", null, h("h2", null, name),
    list(directory.staff.filter((s) => s.faculty === key).map((s) => h("button", { class: "row with-face", type: "button", onclick: () => ticketForm(s) },
      face(s.name), h("div", { class: "main" }, h("div", { class: "title" }, s.name), h("div", { class: "sub" }, s.position)), icon("next")))))));
}

function ticketForm(s) {
  sheet("Yangi xabar", h("form", { class: "stack", onsubmit: formSubmit(async (data) => {
    const r = await api("tickets", { staff_id: s.id, text: data.get("text") });
    dropSheet();
    setTab(isWork() ? tab : "tickets");
    screenThread(r.id, tab, s.name);
  }) },
    h("div", { class: "pane row with-face" }, face(s.name), h("div", { class: "main" }, h("div", { class: "title" }, s.name), h("div", { class: "sub" }, s.position))),
    field("Xabar", h("textarea", { name: "text", required: true, maxlength: 3500 })),
    h("button", { class: "btn", type: "submit" }, "Yuborish")));
}

async function screenThread(id, from, name) {
  const exit = () => go(from);
  const thread = h("div", { class: "thread" });
  const bottom = () => window.scrollTo(0, document.body.scrollHeight);
  const fill = (t) => {
    thread.replaceChildren(...t.messages.map((m) => h("div", { class: "msg " + (m.mine ? "mine" : "pane") }, m.text, h("time", { class: "num" }, when(m.at)))));
    thread.dataset.last = t.messages.at(-1)?.id;
  };
  const show = (t) => {
    const closed = t.status === "closed";
    let current;
    const refresh = async () => {
      const next = await api("tickets/" + id);
      if (screen !== current) return;
      if (next.status === "closed") return show(next);
      if (String(next.messages.at(-1)?.id) === thread.dataset.last) return;
      fill(next);
      bottom();
    };
    fill(t);
    render(name, [thread, closed && h("p", { class: "soft", style: "text-align:center" }, "Bu suhbat yopilgan.")], { backTo: exit,
      action: t.side === "staff" && !closed && link("Yopish", async (e) => {
        const btn = e.currentTarget;
        if (await ask("Suhbatni yopasizmi? Talaba boshqa yoza olmaydi.")) run(btn, async () => { await api(`tickets/${id}/close`, {}); await refresh(); });
      }) });
    current = screen;
    if (closed) setTab(tab);
    else {
      dock.replaceChildren(h("form", { class: "composer glass", onsubmit: formSubmit(async (data, form) => {
        await api(`tickets/${id}/messages`, { text: data.get("text") });
        form.reset();
        form.elements.text.style.height = "";
        await refresh();
      }) },
        h("textarea", { name: "text", required: true, maxlength: 3500, placeholder: "Xabar", "aria-label": "Xabar",
          oninput: (e) => { e.target.style.height = ""; e.target.style.height = Math.min(e.target.scrollHeight, 140) + "px"; } }),
        h("button", { class: "send", type: "submit", "aria-label": "Yuborish" }, icon("send"))));
      poll = setInterval(() => { if (!document.hidden) refresh().catch(() => {}); }, 5000);
    }
    bottom();
  };
  render(name, [h("div", { class: "pane ghost" })], { backTo: exit, animate: false });
  const loading = screen;
  try {
    const t = await api("tickets/" + id);
    if (screen === loading) show(t);
  } catch (e) {
    if (screen === loading) render(name, [empty("chat", "Suhbat ochilmadi", e.message)], { backTo: exit });
  }
}

// ---------- koordinator ----------
const loadDesk = async () => {
  const [apps, stats] = await Promise.all([api("applications"), api("stats")]);
  return { apps, stats };
};

const deskHome = () => load("desk", "Bugun", loadDesk, ({ apps, stats }) => {
  const waiting = apps.items.filter((a) => kind(a.status) === "wait");
  return [
    h("button", { class: "pane hero", onclick: () => { filter = 0; go("apps"); } },
      h("div", { class: "count num" }, String(waiting.length)),
      h("div", { class: "big" }, waiting.length ? "ariza javob kutmoqda" : "Barcha arizalarga javob berilgan")),
    waiting.length > 0 && section("Yangi arizalar", waiting.length > 3 && link("Hammasi", () => { filter = 0; go("apps"); })),
    waiting.length > 0 && appRows(waiting.slice(0, 3), apps.replies),
    section("Universitet bo'yicha"),
    h("div", { class: "duo", style: "margin-top:0" }, [["bugun kelgan", stats.today], ["jami ariza", stats.total], ["javob kutmoqda", stats.waiting], ["talaba", stats.students]]
      .map(([label, n]) => h("div", { class: "pane tile stat" }, h("b", { class: "num" }, String(n)), h("span", { class: "soft" }, label)))),
    stats.top.length > 0 && section("Eng ko'p murojaat"),
    stats.top.length > 0 && list(stats.top.map((t) => h("div", { class: "row" }, h("div", { class: "main" },
      h("div", { class: "headline" }, h("span", null, t.direction), h("b", { class: "num" }, String(t.cnt))),
      h("div", { class: "meter", style: `width:${(100 * t.cnt) / stats.top[0].cnt}%` }))))),
  ];
});

const appRows = (rows, replies) => list(rows.map((a) => h("button", { class: "row with-face", onclick: () => manageApp(a, replies) }, face(a.name),
  h("div", { class: "main" }, h("div", { class: "title" }, a.name), h("div", { class: "sub" }, a.direction),
    h("div", { class: "headline" }, tag(a.status), h("span", { class: "side num" }, when(a.created_at)))))));

let filter = 0;
const FILTERS = [["Yangi", "wait"], ["Jarayonda", "work"], ["Hal qilingan", "done"]];
const deskApps = () => load("apps", "Arizalar", () => api("applications"), (d) => {
  const box = h("div");
  const draw = (i) => {
    filter = i;
    const rows = d.items.filter((a) => kind(a.status) === FILTERS[i][1]);
    box.replaceChildren(rows.length ? appRows(rows, d.replies) : empty("doc", "Bu yerda ariza yo'q", "Holati mos arizalar shu bo'limda ko'rinadi."));
  };
  draw(filter);
  return [segments(FILTERS.map((f) => f[0]), filter, draw), box,
    d.total > d.items.length && h("p", { class: "soft", style: "margin:12px 4px" }, `Oxirgi ${d.items.length} ta ko'rsatilgan, jami ${d.total}. To'liq ro'yxat CSV faylda.`),
    d.total > 0 && h("div", { class: "stack gap" }, button("CSV faylni chatga olish", press(async () => { await api("export", {}); toast("CSV bot chatiga yuborildi."); }), "quiet"))];
});

function manageApp(a, replies) {
  const note = a.note && a.note !== "Yo'nalish: " + a.direction ? a.note : null;
  sheet(a.code, h("div", { class: "stack" },
    h("div", { class: "pane row with-face" }, face(a.name),
      h("div", { class: "main" }, h("div", { class: "title" }, a.name), h("div", { class: "sub num" }, a.phone || "Telefon yo'q"),
        a.student_id && h("div", { class: "sub num" }, "ID " + a.student_id + (a.group ? ", " + a.group : ""))), a.phone && call(a.phone, a.name)),
    h("div", { class: "pane note" }, h("b", null, a.direction), h("p", { class: "soft num" }, when(a.created_at)), tag(a.status),
      a.reply && h("p", { class: "soft" }, "Oxirgi javob: " + plain(a.reply))),
    note && h("div", { class: "pane note" }, note),
    a.has_file && button("Biriktirilgan faylni chatga olish", press(async () => { await api(`applications/${a.id}/file`, {}); toast("Fayl bot chatiga yuborildi."); }), "quiet")),
    h("h2", null, "Talabaga javob"),
    h("div", { class: "replies" }, Object.entries(replies).map(([key, label]) => button(plain(label), press(async () => {
      await api(`applications/${a.id}/reply`, { key });
      dropSheet();
      cache.delete("desk");
      cache.delete("apps");
      go(tab);
      toast("Javob talabaga yuborildi.");
    }), key === "solved" ? "" : "quiet"))));
}

const deskNews = () => load("news", "E'lonlar", () => api("broadcasts"), (rows) => [rows.length
  ? h("div", { class: "stack" }, rows.map((r) => h("div", { class: "pane note" },
    h("div", { class: "headline" }, h("b", { class: "num" }, when(r.send_at)),
      link("Bekor qilish", async (e) => {
        const btn = e.currentTarget;
        if (await ask("Bu e'lonni bekor qilasizmi?")) run(btn, async () => { await api(`broadcasts/${r.id}/cancel`, {}); go("news"); });
      })),
    h("p", { class: "soft" }, `${r.target}, ${r.repeat}`), h("p", { style: "margin-top:8px" }, r.text.slice(0, 200)))))
  : empty("horn", "Rejalashtirilgan e'lon yo'q", "E'lonni hozir yuboring yoki vaqtini belgilab qo'ying.", button("E'lon yozish", newsForm))],
  { action: h("button", { class: "round", "aria-label": "E'lon yozish", onclick: newsForm }, icon("plus")) });

function newsForm() {
  let later = false;
  const schedule = h("div", { class: "stack", hidden: true },
    field("Sana va vaqt (Toshkent)", h("input", { name: "send_at", type: "datetime-local" })),
    field("Takrorlash", h("select", { name: "repeat" }, options({ once: "Bir marta", daily: "Har kuni", weekly: "Har hafta" }))));
  const submit = h("button", { class: "btn", type: "submit" }, "Hozir yuborish");
  sheet("Yangi e'lon", h("form", { class: "stack", onsubmit: formSubmit(async (data) => {
    if (!later) { data.delete("send_at"); data.delete("repeat"); }
    else if (!data.get("send_at")) throw new Error("Sana va vaqtni tanlang.");
    const who = { all: "barcha foydalanuvchilarga", students: "talabalarga", teachers: "o'qituvchilarga", staff: "xodimlarga", coordinators: "koordinatorlarga" }[data.get("target")];
    if (!await ask(later ? `E'lon ${who} rejalashtirilsinmi?` : `E'lon hozir ${who} yuborilsinmi?`)) return;
    await api("broadcasts", data);
    dropSheet();
    go("news");
    toast(later ? "E'lon rejalashtirildi." : "Yuborilmoqda. Natija bot chatiga keladi.");
  }) },
    field("Matn", h("textarea", { name: "text", maxlength: 4096 })),
    filePicker("Rasm qo'shish, JPG yoki PNG", "image/jpeg,image/png"),
    field("Kimga", h("select", { name: "target" }, options({ all: "Hamma foydalanuvchilar", students: "Faqat talabalar", teachers: "Faqat o'qituvchilar", staff: "Faqat xodimlar", coordinators: "Faqat koordinatorlar" }))),
    field("Tugma matni (ixtiyoriy)", h("input", { name: "btn_text", maxlength: 64 })),
    field("Tugma havolasi", h("input", { name: "btn_url", type: "url", placeholder: "https://" })),
    segments(["Hozir", "Keyinroq"], 0, (i) => { later = i === 1; schedule.hidden = !later; submit.textContent = later ? "Rejalashtirish" : "Hozir yuborish"; }),
    schedule, submit));
}

// ---------- kontakt va profil ----------
function screenContacts(backTo) {
  render("Kontaktlar", Object.entries(directory.faculties).flatMap(([key, name]) => [
    h("h2", null, name),
    list(directory.staff.filter((s) => s.faculty === key).map((s) => h("div", { class: "row with-face" }, face(s.name),
      h("div", { class: "main" }, h("div", { class: "title" }, s.name), h("div", { class: "sub" }, s.position),
        s.phone && h("div", { class: "sub num" }, s.phone), s.email && h("div", { class: "sub" }, s.email)),
      s.phone && call(s.phone, s.name)))),
  ]), { backTo });
}

function screenProfile() {
  const c = me.coordinator, s = me.staff;
  const st = !c && !s && me.student;
  const name = c?.name || s?.name || st?.name || me.name;
  render("Profil", [
    h("div", { class: "pane row with-face" }, face(name), h("div", { class: "main" }, h("div", { class: "title" }, name), h("div", { class: "sub" }, roleName()))),
    st && list(...[["Talaba ID", st.student_id], ["Guruh", st.group], ["Fakultet", st.faculty], ["Telefon", me.phone]].filter((x) => x[1])
      .map(([k, v]) => h("div", { class: "row" }, h("div", { class: "main soft" }, k), h("b", { class: "num" }, v)))),
    h("div", { class: "stack gap" },
      c?.linked && h("label", { class: "pane row" }, h("div", { class: "main" }, h("div", { class: "title" }, "Darsdaman"), h("div", { class: "sub" }, "Talabalarga javob kechikishi aytiladi")),
        h("input", { class: "switch", type: "checkbox", checked: c.is_busy, onchange: (e) => {
          const box = e.target, busy = box.checked;
          run(box, async () => { try { await api("busy", { busy }); c.is_busy = busy; tick(); } catch (err) { box.checked = !busy; throw err; } });
        } })),
      isWork() && button("Kontaktlar", () => screenContacts(() => go("profile")), "quiet"),
      (c || s) && button(asStudent ? "Ish rejimiga qaytish" : "Talaba sifatida ko'rish", () => { asStudent = !asStudent; go(tabs()[0]); }, "quiet"),
      (c?.linked || s) && button("Hisobdan chiqish", async (e) => {
        const btn = e.currentTarget;
        if (await ask("Hisobdan chiqasizmi? Qayta kirish uchun shaxsiy kod kerak bo'ladi.")) run(btn, async () => { await api("logout", {}); asStudent = false; cache.clear(); await boot(); });
      }, "quiet red")),
    ...(!c && !s ? codeForm() : []),
  ]);
}

const roleName = () => (me.is_super ? "Super admin" : me.coordinator?.direction || me.staff?.position || "Talaba");

function codeForm() {
  return [section("O'qituvchi, xodim va koordinatorlar"),
    h("form", { class: "stack", onsubmit: formSubmit(async (data) => { await api("login", { code: data.get("code") }); cache.clear(); await boot(); }) },
      field("Administrator bergan shaxsiy kod", h("input", { name: "code", required: true, autocomplete: "off", autocapitalize: "characters" })),
      h("button", { class: "btn quiet", type: "submit" }, "Kod bilan kirish"))];
}

// ---------- ro'yxatdan o'tish ----------
// Telegram raqamni botga yuboradi, bot esa bazaga yozadi: shu yozuv paydo bo'lguncha kutamiz
function sharePhone(btn) {
  run(btn, async () => {
    if (!has("6.9")) throw new Error("Telegram ilovasini yangilang.");
    if (!await new Promise((ok) => tg.requestContact(ok))) throw new Error("Davom etish uchun raqamni ulashish kerak.");
    for (let i = 0; i < 12; i++) {
      me = await api("me");
      if (me.phone) return screenRegister();
      await new Promise((ok) => setTimeout(ok, 1000));
    }
    throw new Error("Raqam kelmadi. Botga /start yuborib, qaytadan urinib ko'ring.");
  });
}

function screenRegister() {
  dock.replaceChildren();
  if (me.registration === "pending") {
    render("Tekshirilmoqda", [empty("shield", "So'rovingiz super adminda", "Tasdiqlangach bot xabar yuboradi va portal ochiladi.", button("Holatni yangilash", press(boot))), ...codeForm()]);
    poll = setInterval(async () => {
      if (document.hidden) return;
      const next = await api("me").catch(() => null);
      if (next && (next.student || next.registration !== "pending")) boot();
    }, 10000);
    return;
  }
  render("Xush kelibsiz", [
    h("p", { class: "soft", style: "margin:-8px 4px 18px" }, me.registration === "rejected"
      ? "Oldingi so'rov rad etildi. Ma'lumotlarni tekshirib, qaytadan yuboring."
      : "Talaba sifatida bir marta ro'yxatdan o'tasiz. Keyin Telegram sizni o'zi taniydi."),
    h("div", { class: "stack" },
      me.phone ? h("div", { class: "pane row" }, h("div", { class: "main" }, h("div", { class: "title num" }, me.phone), h("div", { class: "sub" }, "Telegram raqamingiz")), h("span", { class: "tag done" }, "Tasdiqlandi"))
        : h("div", { class: "pane hero" }, h("b", null, "Telefon raqam"), h("p", { class: "soft" }, "Raqam Telegram hisobingizdan olinadi, qo'lda yozilmaydi."),
          h("div", { class: "stack gap" }, button("Raqamni ulashish", (e) => sharePhone(e.currentTarget)))),
      h("form", { class: "stack", onsubmit: formSubmit(async (data) => {
        const r = await api("register", Object.fromEntries(data));
        await boot();
        toast(r.status === "active" ? "Ro'yxatdan o'tdingiz." : "So'rov super adminga yuborildi.");
      }) },
        field("Talaba ID", h("input", { name: "student_id", required: true, maxlength: 30, autocomplete: "off", autocapitalize: "characters" })),
        field("Ism va familiya", h("input", { name: "full_name", required: true, minlength: 3, maxlength: 100, autocomplete: "name" })),
        h("button", { class: "btn", type: "submit", disabled: !me.phone }, "Ro'yxatdan o'tish"))),
    ...codeForm(),
  ]);
}

// ---------- super admin ----------
const toAdmin = { backTo: () => go("admin") };
const adminHome = () => load("admin", "Boshqaruv", () => api("admin/overview"), (d) => [
  d.pending.length ? section("Tasdiqlash kerak") : null,
  d.pending.length ? list(d.pending.map((p) => h("button", { class: "row with-face", onclick: () => reviewSheet(p) }, face(p.name),
    h("div", { class: "main" }, h("div", { class: "title" }, p.name), h("div", { class: "sub num" }, "ID " + p.student_id), h("span", { class: "tag wait" }, p.reason)), icon("next"))))
    : h("div", { class: "pane note" }, h("b", null, "Yangi so'rov yo'q"), h("p", { class: "soft" }, "ID va telefoni bazaga mos talabalar avtomatik kiradi.")),
  section("Bo'limlar"),
  list([
    ["Talabalar bazasi", `${d.registered} / ${d.students} ro'yxatdan o'tgan`, screenStudents, "doc"],
    ["Xodimlar va rollar", `${d.people} faol hisob`, screenPeople, "people"],
    ["Harakatlar jurnali", "Kim nimani o'zgartirgan", screenLog, "shield"],
  ].map(([title, sub, open, ic]) => h("button", { class: "row with-face", onclick: () => open() }, h("span", { class: "face" }, icon(ic)),
    h("div", { class: "main" }, h("div", { class: "title" }, title), h("div", { class: "sub num" }, sub)), icon("next")))),
].filter(Boolean));

function reviewSheet(p) {
  const decide = (verdict, done) => press(async () => {
    await api(`admin/registrations/${p.id}/${verdict}`, {});
    dropSheet(); cache.delete("admin"); go("admin"); toast(done);
  });
  sheet("So'rov", h("div", { class: "stack" },
    list(...[["Ism", p.name], ["Talaba ID", p.student_id], ["Telefon", p.phone], ["Bazadagi ism", p.known_name || "Yo'q"], ["Yuborilgan", when(p.created_at)]]
      .map(([k, v]) => h("div", { class: "row" }, h("div", { class: "main soft" }, k), h("b", { class: "num" }, v)))),
    h("div", { class: "pane note" }, h("span", { class: "tag wait" }, p.reason)),
    p.blocked ? h("p", { class: "soft" }, "Tasdiqlash uchun avval talabalar bazasida bu ID ni eski akkauntdan uzing.") : button("Tasdiqlash", decide("approve", "Talaba tasdiqlandi.")),
    button("Rad etish", decide("reject", "So'rov rad etildi."), "quiet red")));
}

function screenStudents(q = "") {
  const box = h("div");
  let turn = 0, timer;
  const find = async (text) => {
    const mine = ++turn;
    try {
      const rows = await api("admin/students?q=" + encodeURIComponent(text));
      if (mine !== turn) return;
      box.replaceChildren(rows.length ? list(rows.map((s) => h("button", { class: "row with-face", onclick: () => studentSheet(s) }, face(s.full_name),
        h("div", { class: "main" }, h("div", { class: "title" }, s.full_name), h("div", { class: "sub num" }, [s.student_id, s.group_name].filter(Boolean).join(", ")),
          h("span", { class: "tag " + (s.linked ? "done" : "") }, s.linked ? "Ro'yxatdan o'tgan" : "Hali kirmagan")), icon("next"))))
        : empty("doc", "Talaba topilmadi", "CSV fayl yuklang yoki talabani qo'lda qo'shing."));
    } catch (e) { toast(e.message, true); }
  };
  render("Talabalar", [
    h("div", { class: "replies", style: "margin-bottom:14px" }, button("CSV yuklash", importSheet), button("Qo'shish", () => studentForm(), "quiet")),
    h("input", { class: "search", type: "search", value: q, placeholder: "ID, ism, guruh yoki telefon", "aria-label": "Qidirish", style: "margin-bottom:14px",
      oninput: (e) => { clearTimeout(timer); timer = setTimeout(() => find(e.target.value), 250); } }),
    box,
  ], toAdmin);
  find(q);
}

function studentSheet(s) {
  const act = (action, question, done) => async (e) => {
    const btn = e.currentTarget;
    if (await ask(question)) run(btn, async () => { await api(`admin/students/${s.id}/${action}`, {}); dropSheet(); screenStudents(); toast(done); });
  };
  sheet(s.full_name, h("div", { class: "stack" },
    list(...[["Talaba ID", s.student_id], ["Guruh", s.group_name], ["Fakultet", s.faculty], ["Telefon", s.phone]].map(([k, v]) =>
      h("div", { class: "row" }, h("div", { class: "main soft" }, k), h("b", { class: "num" }, v || "Kiritilmagan")))),
    button("Tahrirlash", () => studentForm(s), "quiet"),
    s.linked ? button("Telegram akkauntini uzish", act("unlink", "Akkaunt uzilsinmi? Talaba qaytadan ro'yxatdan o'tishi kerak bo'ladi.", "Akkaunt uzildi."), "quiet red")
      : button("Bazadan o'chirish", act("delete", "Talaba bazadan butunlay o'chirilsinmi?", "Talaba o'chirildi."), "quiet red")));
}

function studentForm(s) {
  const input = (name, extra) => h("input", { name, value: s?.[name] || "", maxlength: 100, autocomplete: "off", ...extra });
  sheet(s ? "Tahrirlash" : "Yangi talaba", h("form", { class: "stack", onsubmit: formSubmit(async (data) => {
    await api("admin/students", Object.fromEntries(data));
    dropSheet(); screenStudents(); toast("Talaba saqlandi.");
  }) },
    field("Talaba ID", input("student_id", { required: true, readonly: Boolean(s) })), field("Ism va familiya", input("full_name", { required: true, minlength: 3 })),
    field("Telefon (avtomatik tasdiqlash uchun)", input("phone", { type: "tel" })), field("Guruh", input("group_name")), field("Fakultet", input("faculty")),
    h("button", { class: "btn", type: "submit" }, "Saqlash")));
}

function importSheet() {
  sheet("CSV yuklash", h("form", { class: "stack", onsubmit: formSubmit(async (data) => {
    if (!data.get("file")?.size) throw new Error("CSV faylni tanlang.");
    const r = await api("admin/students/import", data);
    screenStudents();
    sheet("Yuklandi", list(...[["Yangi", r.added], ["Yangilangan", r.updated], ["O'tkazib yuborilgan", r.skipped]].map(([k, v]) =>
      h("div", { class: "row" }, h("div", { class: "main" }, k), h("b", { class: "num" }, String(v))))),
      r.bad_rows.length > 0 && h("p", { class: "soft", style: "margin:14px 4px" }, "Xato qatorlar: " + r.bad_rows.join(", ")));
  }) },
    h("div", { class: "pane note" }, h("b", null, "Ustunlar"), h("p", { class: "soft" }, "student_id va full_name shart. phone, group va faculty ixtiyoriy.\nExcelda «CSV UTF-8» formatida saqlang. Mavjud ID lar yangilanadi, hech kim o'chirilmaydi.")),
    filePicker("CSV faylni tanlash", ".csv,text/csv"),
    h("button", { class: "btn", type: "submit" }, "Yuklash")));
}

let people = 0;
const screenPeople = () => load("people", "Xodimlar va rollar", () => api("admin/people"), (d) => {
  const groups = [["Koordinator", (p) => p.kind === "coordinator"], ["O'qituvchi", (p) => p.position === "teacher"], ["Xodim", (p) => p.kind === "staff" && p.position !== "teacher"]];
  const box = h("div");
  const draw = (i) => {
    people = i;
    const rows = d.items.filter(groups[i][1]);
    box.replaceChildren(rows.length ? list(rows.map((p) => h("button", { class: "row with-face", onclick: () => personSheet(p) }, face(p.name),
      h("div", { class: "main" }, h("div", { class: "title" }, p.name), h("div", { class: "sub" }, p.title + (p.is_admin ? ", admin" : "")),
        h("span", { class: "tag " + (!p.active ? "" : p.linked ? "done" : "wait") }, !p.active ? "Bloklangan" : p.linked ? "Kirgan" : "Hali kirmagan")), icon("next"))))
      : empty("people", "Hali hech kim yo'q", "Qo'shilgan odamga shaxsiy kod beriladi.", button("Qo'shish", () => personForm(d.positions))));
  };
  draw(people);
  return [segments(groups.map((g) => g[0]), people, draw), box, h("div", { class: "stack gap" }, button("Yangi odam qo'shish", () => personForm(d.positions)))];
}, toAdmin);

function codeSheet(name, code) {
  sheet("Shaxsiy kod", h("div", { class: "stack" },
    h("div", { class: "pane hero" }, h("div", { class: "soft" }, name), h("div", { class: "big num", style: "user-select:all" }, code)),
    h("p", { class: "soft" }, "Bu parol kabi. Faqat egasiga shaxsiy xabarda yuboring."),
    button("Nusxalash", press(async () => {
      try { await navigator.clipboard.writeText(code); } catch { throw new Error("Nusxalab bo'lmadi. Kodni bosib turib belgilang."); }
      toast("Kod nusxalandi.");
    }))));
}

function personSheet(p) {
  const path = `admin/people/${p.kind}/${p.id}/`;
  const refresh = () => { cache.delete("people"); screenPeople(); };
  const change = (action, value, question, done) => async (e) => {
    const btn = e.currentTarget;
    if (await ask(question)) run(btn, async () => { await api(path + action, { value }); dropSheet(); refresh(); toast(done); });
  };
  sheet(p.name, h("div", { class: "stack" },
    h("div", { class: "pane note" }, h("b", null, p.title), h("p", { class: "soft" }, p.linked ? "Telegram akkaunti bog'langan" : "Hali kod bilan kirmagan")),
    p.active && button("Kodni ko'rsatish", () => codeSheet(p.name, p.code)),
    p.active && button("Yangi kod berish", async (e) => {
      const btn = e.currentTarget;
      if (await ask("Yangi kod berilsinmi? Eski kod va bog'langan akkaunt ishlamay qoladi.")) run(btn, async () => { const r = await api(path + "code", {}); refresh(); codeSheet(p.name, r.code); });
    }, "quiet"),
    p.active && p.kind === "coordinator" && (p.is_admin
      ? button("Admin huquqini olish", change("admin", false, "Admin huquqi olinsinmi?", "Admin huquqi olindi."), "quiet")
      : button("Admin qilish", change("admin", true, "Admin barcha arizalarni ko'radi. Davom etasizmi?", "Admin huquqi berildi."), "quiet")),
    p.active ? button("Bloklash", change("active", false, "Bloklansinmi? Bu odam darhol tizimdan chiqadi.", "Bloklandi."), "quiet red")
      : button("Blokdan chiqarish", change("active", true, "Blokdan chiqarilsinmi?", "Blokdan chiqarildi."))));
}

function personForm(positions) {
  const direction = field("Yo'nalish", h("input", { name: "direction", maxlength: 100 }));
  const work = h("div", { class: "stack" }, field("Fakultet", h("select", { name: "faculty" }, options(directory.faculties))),
    field("Telefon (ixtiyoriy)", h("input", { name: "phone", type: "tel", maxlength: 30 })), field("Email (ixtiyoriy)", h("input", { name: "email", type: "email", maxlength: 100 })));
  direction.hidden = true;
  sheet("Yangi odam", h("form", { class: "stack", onsubmit: formSubmit(async (data) => {
    const r = await api("admin/people", Object.fromEntries(data));
    cache.delete("people");
    directory = await api("directory");
    screenPeople();
    codeSheet(data.get("name"), r.code);
  }) },
    field("Rol", h("select", { name: "role", onchange: (e) => { const c = e.target.value === "coordinator"; direction.hidden = !c; work.hidden = c; } },
      options({ ...positions, coordinator: "Koordinator" }))),
    field("Ism va familiya", h("input", { name: "name", required: true, minlength: 3, maxlength: 100, autocomplete: "off" })),
    direction, work, h("button", { class: "btn", type: "submit" }, "Qo'shish va kod olish")));
}

const screenLog = () => load("log", "Jurnal", () => api("admin/log"), (rows) => [rows.length
  ? list(rows.map((r) => h("div", { class: "row" }, h("div", { class: "main" }, h("div", null, r.action), h("div", { class: "sub num" }, `${r.who}, ${when(r.at)}`)))))
  : empty("shield", "Jurnal bo'sh", "Super admin amallari shu yerda yoziladi.")], toAdmin);

// ---------- pastki panel ----------
const TABS = {
  home: ["Asosiy", "home", studentHome],
  mine: ["Arizalar", "doc", studentApps],
  tickets: ["Suhbatlar", "chat", studentTickets],
  desk: ["Bugun", "home", deskHome],
  apps: ["Arizalar", "doc", deskApps],
  news: ["E'lonlar", "horn", deskNews],
  staff: ["Suhbatlar", "chat", staffTickets],
  admin: ["Boshqaruv", "shield", adminHome],
  profile: ["Profil", "person", screenProfile],
};
function tabs() {
  if (!isWork()) return ["home", "mine", "tickets", "profile"];
  return [...(me.coordinator ? ["desk", "apps", "news"] : []), ...(me.staff ? ["staff"] : []), ...(me.is_super ? ["admin"] : []), "profile"];
}
function setTab(name) {
  tab = name;
  const keys = tabs(), i = keys.indexOf(name);
  let bar = dock.querySelector(".tabs");
  if (!bar || bar.dataset.keys !== keys.join()) {
    bar = h("nav", { class: "tabs glass", style: `--n:${keys.length}`, "data-keys": keys.join() }, keys.map((k) =>
      h("button", { onclick: () => { tick(); go(k); } }, icon(TABS[k][1]), TABS[k][0])));
    const add = !isWork() ? ["Ariza topshirish", pickCoordinator] : me.coordinator && !me.is_super ? ["E'lon yozish", newsForm] : null;
    dock.replaceChildren(bar, ...(add ? [h("button", { class: "plus glass", "aria-label": add[0], onclick: add[1] }, icon("plus"))] : []));
  }
  bar.style.setProperty("--i", i);
  [...bar.children].forEach((b, n) => (n === i ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")));
}
function go(name) { setTab(name); TABS[name][2](); }

// ---------- ishga tushirish ----------
function theme() {
  const dark = tg?.initData ? tg.colorScheme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  const wall = dark ? "#0b2138" : "#c3def3";
  if (has("6.9")) tg.setHeaderColor(wall);
  if (has("6.1")) tg.setBackgroundColor(wall);
}

async function boot() {
  try {
    me = await api("me");
    if (!me.student && !me.coordinator && !me.staff) return screenRegister();
    directory = await api("directory");
    dock.replaceChildren();
    go(tabs()[0]);
  } catch (e) {
    render("ATMU portali", [empty("close", "Ilova ochilmadi", e.message, button("Qayta urinish", boot))]);
  }
}
theme();
tg?.onEvent?.("themeChanged", theme);
tg?.ready?.();
tg?.expand?.();
if (has("7.7")) tg.disableVerticalSwipes(); // varaqni aylantirganda ilova yopilib ketmasin
boot();
