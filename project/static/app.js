"use strict";
// CloudTasks Teams — клієнт: дошки, канбан з перетягуванням, живі оновлення через WebSocket.

const $ = (s, el = document) => el.querySelector(s);
const STATUSES = [["todo", "До виконання"], ["in_progress", "У роботі"], ["done", "Виконано"]];
const STATUS = Object.fromEntries(STATUSES);
const PRIORITY = { high: "Високий", medium: "Середній", low: "Низький" };
const COLORS = ["#2f6fed", "#e0663a", "#12a37f", "#9b51e0", "#d4a017", "#d6457a", "#2b9fc4", "#6b7a1e"];
const ACTIONS = {
  "board.created": (d) => `створив(-ла) дошку «${d.name}»`,
  "board.updated": () => "змінив(-ла) дошку",
  "member.added": (d) => `додав(-ла) учасника ${d.name}`,
  "member.removed": (d) => `прибрав(-ла) учасника ${d.name}`,
  "task.created": (d) => `створив(-ла) задачу «${d.title}»`,
  "task.updated": (d) => `змінив(-ла) задачу «${d.title}»`,
  "task.moved": (d) => `перемістив(-ла) «${d.title}»: ${d.from} → ${d.to}`,
  "task.deleted": (d) => `видалив(-ла) задачу «${d.title}»`,
  "comment.created": (d) => `прокоментував(-ла) «${d.title}»`,
};

const state = { token: localStorage.getItem("teams_token"), me: null, board: null, tasks: [], online: [],
                ws: null, wsRetry: 0, openTask: null, mode: "login" };

// ---------- API ----------
async function api(path, opts = {}) {
  const headers = { "Content-Type": "application/json" };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  const res = await fetch(path, { ...opts, headers, body: opts.body ? JSON.stringify(opts.body) : undefined });
  if (res.status === 401 && state.token) { logout(); throw new Error("Сесія завершилась, увійдіть знову"); }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(errorText(data, res.status));
  return data;
}
function errorText(data, status) {
  if (Array.isArray(data.detail)) return data.detail.map((d) => d.msg).join("; ");
  const known = {
    "Email is already registered": "Цей email уже зареєстровано",
    "Invalid email or password": "Невірний email або пароль",
    "User with this email is not registered": "Користувача з таким email не знайдено",
    "User is already a member": "Користувач уже є учасником",
    "The owner cannot leave the board": "Власник не може залишити дошку",
    "Assignee must be a board member": "Виконавцем може бути лише учасник дошки",
    "Board not found": "Дошку не знайдено",
  };
  return known[data.detail] || data.detail || `Помилка ${status}`;
}
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const initials = (name) => name.split(/\s+/).map((p) => p[0]).join("").slice(0, 2).toUpperCase();
const color = (id) => COLORS[id % COLORS.length];
const avatar = (u, extra = "") => u ? `<span class="avatar ${extra}" style="background:${color(u.id)}" title="${esc(u.name)}">${esc(initials(u.name))}</span>` : "";
const timeAgo = (iso) => {
  const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 60) return "щойно";
  if (s < 3600) return `${Math.floor(s / 60)} хв тому`;
  if (s < 86400) return `${Math.floor(s / 3600)} год тому`;
  return new Date(iso).toLocaleString("uk-UA", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
};
function toast(text) {
  const el = document.createElement("div");
  el.className = "toast"; el.textContent = text;
  $("#toasts").append(el);
  setTimeout(() => el.remove(), 4000);
}
function show(id) { for (const v of ["auth", "boards", "board"]) $("#" + v).hidden = v !== id; }

// ---------- автентифікація ----------
document.querySelectorAll("#auth .tab").forEach((b) => b.addEventListener("click", () => {
  state.mode = b.dataset.mode;
  document.querySelectorAll("#auth .tab").forEach((t) => t.classList.toggle("active", t === b));
  $("#name-field").hidden = state.mode === "login";
  $("#auth-form").name.required = state.mode === "register";
  $("#auth-submit").textContent = state.mode === "login" ? "Увійти" : "Зареєструватися";
  $("#auth-form").password.autocomplete = state.mode === "login" ? "current-password" : "new-password";
  $("#auth-error").textContent = "";
}));
$("#auth-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target, body = { email: f.email.value, password: f.password.value };
  if (state.mode === "register") body.name = f.name.value;
  try {
    const r = await api(`/api/auth/${state.mode}`, { method: "POST", body });
    state.token = r.access_token; localStorage.setItem("teams_token", state.token);
    f.reset(); await start();
  } catch (err) { $("#auth-error").textContent = err.message; }
});
function logout() {
  state.token = null; state.me = null; localStorage.removeItem("teams_token");
  closeSocket(); $("#who").hidden = true; show("auth"); location.hash = "";
}
$("#logout").addEventListener("click", logout);

async function start() {
  if (!state.token) { show("auth"); return; }
  try { state.me = await api("/api/auth/me"); } catch { return; }
  $("#who").hidden = false;
  $("#me-avatar").outerHTML = avatar(state.me).replace('class="avatar', 'id="me-avatar" class="avatar');
  $("#me-name").textContent = state.me.name;
  route();
}

// ---------- маршрутизація: #/b/<id> — дошка ----------
window.addEventListener("hashchange", route);
function route() {
  if (!state.me) return;
  const m = location.hash.match(/^#\/b\/(\d+)/);
  if (m) openBoard(+m[1]); else { closeSocket(); loadBoards(); }
}
$("#home").addEventListener("click", (e) => { e.preventDefault(); location.hash = ""; });
$("#back").addEventListener("click", () => { location.hash = ""; });

// ---------- список дошок ----------
async function loadBoards() {
  show("boards");
  const boards = await api("/api/boards");
  $("#no-boards").hidden = boards.length > 0;
  $("#board-list").innerHTML = boards.map((b) => {
    const total = Object.values(b.task_counts).reduce((a, n) => a + n, 0) || 1;
    const bar = STATUSES.map(([k]) => `<i class="${k}" style="width:${100 * b.task_counts[k] / total}%"></i>`).join("");
    const done = b.task_counts.done, all = Object.values(b.task_counts).reduce((a, n) => a + n, 0);
    return `<article class="board-tile card" data-id="${b.id}">
      <h2>${esc(b.name)}</h2><p class="muted small">${esc(b.description) || "&nbsp;"}</p>
      <div class="bar">${bar}</div>
      <div class="tile-foot"><span class="muted small">${done} з ${all} виконано</span>
        <span class="stack">${b.members.slice(0, 5).map((m) => avatar(m.user)).join("")}</span></div>
      ${b.role === "owner" ? '<span class="role">власник</span>' : ""}</article>`;
  }).join("");
  document.querySelectorAll(".board-tile").forEach((t) => t.addEventListener("click", () => { location.hash = `#/b/${t.dataset.id}`; }));
}
$("#new-board").addEventListener("submit", async (e) => {
  e.preventDefault();
  try { const b = await api("/api/boards", { method: "POST", body: { name: e.target.name.value } });
        e.target.reset(); location.hash = `#/b/${b.id}`; } catch (err) { alert(err.message); }
});

// ---------- дошка ----------
async function openBoard(id) {
  try {
    const [board, tasks] = await Promise.all([api(`/api/boards/${id}`), api(`/api/boards/${id}/tasks`)]);
    state.board = board; state.tasks = tasks;
  } catch (err) { toast(err.message); location.hash = ""; return; }
  show("board");
  renderHeader(); renderColumns(); loadActivity();
  connect(id);
}
const member = (id) => state.board?.members.find((m) => m.user.id === id)?.user;
function renderHeader() {
  const b = state.board;
  $("#board-name").textContent = b.name;
  $("#board-desc").textContent = b.description;
  $("#invite-btn").hidden = b.role !== "owner";
  $("#members").innerHTML = b.members.map((m) => avatar(m.user, state.online.includes(m.user.id) ? "online" : "")).join("");
}
function visibleTasks() {
  const q = $("#search").value.trim().toLowerCase(), mine = $("#mine").checked;
  return state.tasks.filter((t) => (!q || t.title.toLowerCase().includes(q) || t.description.toLowerCase().includes(q))
                                   && (!mine || t.assignee_id === state.me.id));
}
function renderColumns() {
  const tasks = visibleTasks();
  $("#columns").innerHTML = STATUSES.map(([key, title]) => {
    const list = tasks.filter((t) => t.status === key).sort((a, b) => a.position - b.position);
    return `<section class="column" data-status="${key}">
      <div class="col-head"><span class="dot" style="background:var(--${key === "in_progress" ? "progress" : key})"></span>${title}<span class="count">${list.length}</span></div>
      <form class="add-task"><input name="title" placeholder="+ Додати задачу" maxlength="200"></form>
      ${list.map(card).join("")}</section>`;
  }).join("");
  document.querySelectorAll(".add-task").forEach((f) => f.addEventListener("submit", addTask));
  document.querySelectorAll(".task").forEach((el) => {
    el.addEventListener("click", () => openTask(+el.dataset.id));
    el.addEventListener("dragstart", (e) => { el.classList.add("dragging"); e.dataTransfer.setData("text/plain", el.dataset.id); });
    el.addEventListener("dragend", () => el.classList.remove("dragging"));
  });
  document.querySelectorAll(".column").forEach((col) => {
    col.addEventListener("dragover", (e) => { e.preventDefault(); col.classList.add("over"); });
    col.addEventListener("dragleave", () => col.classList.remove("over"));
    col.addEventListener("drop", (e) => dropTask(e, col));
  });
}
function card(t) {
  const due = t.due_date ? new Date(t.due_date + "T23:59:59") : null;
  const overdue = due && due < new Date() && t.status !== "done";
  return `<article class="task ${t.priority}" draggable="true" data-id="${t.id}">
    <div class="t-title">${esc(t.title)}</div>
    <div class="t-meta"><span class="pill ${t.priority}">${PRIORITY[t.priority]}</span>
      ${t.due_date ? `<span class="${overdue ? "overdue" : ""}">📅 ${new Date(t.due_date).toLocaleDateString("uk-UA", { day: "numeric", month: "short" })}</span>` : ""}
      ${t.comment_count ? `<span>💬 ${t.comment_count}</span>` : ""}
      ${avatar(member(t.assignee_id))}</div></article>`;
}
async function addTask(e) {
  e.preventDefault();
  const title = e.target.title.value.trim(); if (!title) return;
  const status = e.target.closest(".column").dataset.status;
  e.target.reset();
  try { upsert(await api(`/api/boards/${state.board.id}/tasks`, { method: "POST", body: { title, status } })); }
  catch (err) { toast(err.message); }
}
async function dropTask(e, col) {
  e.preventDefault(); col.classList.remove("over");
  const id = +e.dataTransfer.getData("text/plain"), task = state.tasks.find((t) => t.id === id);
  if (!task) return;
  // Нова позиція — між картками, над якими відпустили задачу.
  const cards = [...col.querySelectorAll(".task:not(.dragging)")];
  const after = cards.find((c) => e.clientY < c.getBoundingClientRect().top + c.offsetHeight / 2);
  const pos = (el) => state.tasks.find((t) => t.id === +el.dataset.id).position;
  const idx = after ? cards.indexOf(after) : cards.length;
  const prev = idx > 0 ? pos(cards[idx - 1]) : null, next = after ? pos(after) : null;
  const position = prev === null && next === null ? 1000 : prev === null ? next - 1000 : next === null ? prev + 1000 : (prev + next) / 2;
  const status = col.dataset.status;
  if (task.status === status && task.position === position) return;
  Object.assign(task, { status, position }); renderColumns();   // оптимістичне оновлення
  try { upsert(await api(`/api/tasks/${id}`, { method: "PATCH", body: { status, position } })); }
  catch (err) { toast(err.message); openBoard(state.board.id); }
}
function upsert(t, flash = false) {
  const i = state.tasks.findIndex((x) => x.id === t.id);
  if (i >= 0) state.tasks[i] = t; else state.tasks.push(t);
  renderColumns();
  if (flash) document.querySelector(`.task[data-id="${t.id}"]`)?.classList.add("flash");
}
$("#search").addEventListener("input", renderColumns);
$("#mine").addEventListener("change", renderColumns);

// ---------- картка задачі ----------
const form = $("#task-form");
form.status.innerHTML = STATUSES.map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
form.priority.innerHTML = Object.entries(PRIORITY).map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
async function openTask(id) {
  const t = state.tasks.find((x) => x.id === id); if (!t) return;
  state.openTask = id;
  $("#task-dialog").returnValue = "";
  form.assignee_id.innerHTML = '<option value="">— не призначено —</option>' +
    state.board.members.map((m) => `<option value="${m.user.id}">${esc(m.user.name)}</option>`).join("");
  fillTask(t);
  $("#task-dialog").showModal();
  loadComments(id);
}
function fillTask(t) {
  form.title.value = t.title; form.status.value = t.status; form.priority.value = t.priority;
  form.assignee_id.value = t.assignee_id ?? ""; form.due_date.value = t.due_date ?? ""; form.description.value = t.description;
  const author = member(t.created_by);
  $("#task-meta").textContent = `${author ? author.name + " · " : ""}оновлено ${timeAgo(t.updated_at)}`;
}
$("#task-dialog").addEventListener("close", async () => {
  const id = state.openTask; state.openTask = null;
  if ($("#task-dialog").returnValue !== "save") return;
  const body = { title: form.title.value, status: form.status.value, priority: form.priority.value,
                 assignee_id: form.assignee_id.value ? +form.assignee_id.value : null,
                 due_date: form.due_date.value || null, description: form.description.value };
  try { upsert(await api(`/api/tasks/${id}`, { method: "PATCH", body })); } catch (err) { toast(err.message); }
});
$("#delete-task").addEventListener("click", async () => {
  const id = state.openTask;
  if (!confirm("Видалити задачу?")) return;
  $("#task-dialog").close();
  try { await api(`/api/tasks/${id}`, { method: "DELETE" }); removeTask(id); } catch (err) { toast(err.message); }
});
function removeTask(id) { state.tasks = state.tasks.filter((t) => t.id !== id); renderColumns(); }
async function loadComments(id) {
  const list = await api(`/api/tasks/${id}/comments`);
  $("#comments").innerHTML = list.map(commentHtml).join("") || '<li class="muted">Коментарів ще немає</li>';
}
const commentHtml = (c) => `<li><b>${esc(c.author?.name ?? "—")}</b><time>${timeAgo(c.created_at)}</time>${esc(c.body)}</li>`;
async function sendComment() {
  const input = $("#comment-input"), body = input.value.trim(); if (!body) return;
  input.value = "";
  try { await api(`/api/tasks/${state.openTask}/comments`, { method: "POST", body: { body } }); loadComments(state.openTask); }
  catch (err) { toast(err.message); }
}
$("#comment-send").addEventListener("click", sendComment);
$("#comment-input").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); sendComment(); } });

// ---------- учасники ----------
$("#invite-btn").addEventListener("click", () => { $("#invite-error").textContent = ""; $("#invite-form").reset(); $("#invite-dialog").showModal(); });
$("#invite-form").addEventListener("submit", async (e) => {
  if (e.submitter?.value !== "ok") return;
  e.preventDefault();
  try { await api(`/api/boards/${state.board.id}/members`, { method: "POST", body: { email: e.target.email.value } });
        $("#invite-dialog").close(); } catch (err) { $("#invite-error").textContent = err.message; }
});

// ---------- журнал дій ----------
$("#activity-btn").addEventListener("click", () => { $("#activity").hidden = !$("#activity").hidden; });
async function loadActivity() {
  const items = await api(`/api/boards/${state.board.id}/activity?limit=40`);
  $("#activity-list").innerHTML = items.map((a) => `<li>${avatar(a.actor)}<div><b>${esc(a.actor?.name ?? "—")}</b>
    ${esc((ACTIONS[a.action] || (() => a.action))(a.details))}<time>${timeAgo(a.created_at)}</time></div></li>`).join("");
}

// ---------- WebSocket ----------
function closeSocket() {
  if (state.ws) { state.ws.onclose = null; state.ws.close(); state.ws = null; }
  setLive(false, "не підключено");
}
function setLive(on, text) { $("#live").classList.toggle("on", on); $("#live span").textContent = text; }
function connect(boardId) {
  closeSocket();
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/boards/${boardId}?token=${encodeURIComponent(state.token)}`);
  state.ws = ws;
  const ping = setInterval(() => ws.readyState === 1 && ws.send("ping"), 20000);
  ws.onmessage = (m) => onEvent(JSON.parse(m.data));
  ws.onclose = () => {
    clearInterval(ping);
    if (state.ws !== ws) return;
    setLive(false, "перепідключення…");
    const delay = Math.min(30000, 1000 * 2 ** state.wsRetry++);
    setTimeout(() => { if (state.ws === ws && state.board?.id === boardId) openBoard(boardId); }, delay);
  };
}
function onEvent(ev) {
  if (ev.type === "hello") { state.wsRetry = 0; setLive(true, `наживо · ${ev.data.instance.slice(0, 12)}`); return; }
  if (ev.type === "presence") { state.online = ev.data.online; renderHeader(); return; }
  const mine = ev.actor?.id === state.me.id, who = ev.actor?.name;
  switch (ev.type) {
    case "task.created": case "task.updated": case "task.moved":
      upsert(ev.data, !mine);
      if (state.openTask === ev.data.id && !mine) fillTask(ev.data);
      if (!mine) toast(`${who}: ${ev.type === "task.created" ? "нова задача" : ev.type === "task.moved" ? STATUS[ev.data.status] : "зміни"} «${ev.data.title}»`);
      break;
    case "task.deleted":
      removeTask(ev.data.id);
      if (state.openTask === ev.data.id) $("#task-dialog").close();
      if (!mine) toast(`${who} видалив(-ла) задачу`);
      break;
    case "comment.created": {
      const t = state.tasks.find((x) => x.id === ev.data.task_id);
      if (t) { t.comment_count += 1; renderColumns(); }
      if (state.openTask === ev.data.task_id) loadComments(ev.data.task_id);
      if (!mine) toast(`${who} прокоментував(-ла) «${t?.title ?? ""}»`);
      break;
    }
    case "member.added": case "member.removed": case "board.updated":
      if (ev.type === "member.removed" && ev.data.user_id === state.me.id) { toast("Вас прибрали з дошки"); location.hash = ""; return; }
      api(`/api/boards/${state.board.id}`).then((b) => { state.board = b; renderHeader(); renderColumns(); });
      break;
    case "board.deleted":
      toast("Дошку видалено"); location.hash = ""; return;
  }
  loadActivity();
}

// ---------- стан сервера ----------
fetch("/health").then((r) => r.json()).then((h) => {
  $("#health").textContent = h.status === "ok" ? `сервер OK · БД ${h.db} · події ${h.broker} · ${h.instance}` : "БД недоступна";
}).catch(() => { $("#health").textContent = "сервер недоступний"; });

start();
