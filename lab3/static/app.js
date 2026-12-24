"use strict";
// CloudTasks — клієнт без фреймворків: fetch + JWT у localStorage.

const $ = (s) => document.querySelector(s);
const STATUS = { todo: "До виконання", in_progress: "У роботі", done: "Виконано" };
const PRIORITY = { low: "Низький", medium: "Середній", high: "Високий" };
const NEXT_STATUS = { todo: "in_progress", in_progress: "done", done: "todo" };
const PAGE = 10;

let token = localStorage.getItem("token");
let mode = "login";
let offset = 0;
let searchTimer;

async function api(path, { method = "GET", body } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  if (res.status === 401 && token) { logout(); throw new Error("Сесія завершилась, увійдіть знову"); }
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
    "Tasks service unavailable": "Сервіс задач тимчасово недоступний",
  };
  if (status === 429 && !data.detail) return "Забагато запитів, спробуйте за хвилину";
  return known[data.detail] || data.detail || `Помилка ${status}`;
}

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// ---------- автентифікація ----------
document.querySelectorAll("#auth .tab").forEach((b) => b.addEventListener("click", () => {
  mode = b.dataset.mode;
  document.querySelectorAll("#auth .tab").forEach((t) => t.classList.toggle("active", t === b));
  $("#auth-submit").textContent = mode === "login" ? "Увійти" : "Зареєструватися";
  $("#auth-form").password.autocomplete = mode === "login" ? "current-password" : "new-password";
  $("#auth-error").textContent = "";
}));

$("#auth-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  $("#auth-error").textContent = "";
  try {
    const r = await api(`/api/auth/${mode}`, { method: "POST", body: { email: f.email.value.trim(), password: f.password.value } });
    token = r.access_token;
    localStorage.setItem("token", token);
    f.reset();
    await start();
  } catch (err) { $("#auth-error").textContent = err.message; }
});

function logout() {
  token = null;
  localStorage.removeItem("token");
  $("#app").hidden = true; $("#who").hidden = true; $("#auth").hidden = false;
}
$("#logout").addEventListener("click", logout);

async function start() {
  const me = await api("/api/auth/me");
  $("#who-email").textContent = me.email;
  $("#who-role").textContent = me.role;
  $("#admin-tab").hidden = me.role !== "admin";
  $("#auth").hidden = true; $("#who").hidden = false; $("#app").hidden = false;
  showView("tasks");
}

// ---------- задачі ----------
async function loadTasks() {
  const p = new URLSearchParams({ limit: PAGE, offset });
  const st = $("#filter-status").value, q = $("#search").value.trim();
  if (st) p.set("status", st);
  if (q) p.set("q", q);
  const page = await api(`/api/tasks?${p}`);
  if (page.total && offset >= page.total) { offset = Math.max(0, offset - PAGE); return loadTasks(); }
  $("#tasks").innerHTML = page.items.map(taskHtml).join("");
  $("#empty").hidden = page.total > 0;
  $("#count").textContent = `Знайдено: ${page.total}`;
  $("#page").textContent = page.total ? `${offset + 1}–${offset + page.items.length} з ${page.total}` : "";
  $("#prev").disabled = offset === 0;
  $("#next").disabled = offset + PAGE >= page.total;
}

function taskHtml(t) {
  const overdue = t.due_date && t.status !== "done" && t.due_date < new Date().toISOString().slice(0, 10);
  return `<li class="task ${t.status}" data-id="${t.id}">
    <button class="status s-${t.status}" data-act="status" title="Змінити статус">${STATUS[t.status]}</button>
    <div class="body">
      <div class="title">${esc(t.title)}</div>
      <div class="meta"><span class="prio p-${t.priority}">${PRIORITY[t.priority]}</span>
        ${t.due_date ? `<span class="${overdue ? "overdue" : ""}">до ${t.due_date}</span>` : ""}</div>
    </div>
    <button class="ghost" data-act="rename" title="Перейменувати">✎</button>
    <button class="ghost danger" data-act="delete" title="Видалити">✕</button>
  </li>`;
}

$("#tasks").addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-act]");
  if (!btn) return;
  const li = btn.closest("li"), id = li.dataset.id;
  try {
    if (btn.dataset.act === "status") {
      const cur = [...li.classList].find((c) => c in STATUS);
      await api(`/api/tasks/${id}`, { method: "PATCH", body: { status: NEXT_STATUS[cur] } });
    } else if (btn.dataset.act === "rename") {
      const title = prompt("Нова назва задачі", li.querySelector(".title").textContent);
      if (!title || !title.trim()) return;
      await api(`/api/tasks/${id}`, { method: "PATCH", body: { title } });
    } else if (btn.dataset.act === "delete") {
      if (!confirm("Видалити задачу?")) return;
      await api(`/api/tasks/${id}`, { method: "DELETE" });
    }
    await loadTasks();
  } catch (err) { alert(err.message); }
});

$("#task-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  try {
    await api("/api/tasks", { method: "POST", body: { title: f.title.value, priority: f.priority.value, due_date: f.due_date.value || null } });
    f.reset(); f.priority.value = "medium";
    offset = 0;
    await loadTasks();
  } catch (err) { alert(err.message); }
});

$("#filter-status").addEventListener("change", () => { offset = 0; loadTasks(); });
$("#search").addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { offset = 0; loadTasks(); }, 300); });
$("#prev").addEventListener("click", () => { offset = Math.max(0, offset - PAGE); loadTasks(); });
$("#next").addEventListener("click", () => { offset += PAGE; loadTasks(); });

// ---------- адміністрування ----------
async function loadAdmin() {
  // allSettled: якщо один із сервісів недоступний, решта даних усе одно показується.
  const [s, users] = await Promise.allSettled([api("/api/admin/stats"), api("/api/admin/users")]);
  $("#stats").innerHTML = s.status === "fulfilled"
    ? [["Користувачів", s.value.users], ["Задач", s.value.tasks],
       ...Object.entries(s.value.by_status).map(([k, v]) => [STATUS[k], v])]
        .map(([k, v]) => `<div class="stat card"><b>${v}</b><span>${k}</span></div>`).join("")
    : `<div class="stat card"><b>—</b><span>${esc(s.reason.message)}</span></div>`;
  if (users.status === "rejected") throw users.reason;
  $("#users").innerHTML = users.value.map((u) => `<tr><td>${u.id}</td><td>${esc(u.email)}</td><td>${u.role}</td>
    <td>${u.task_count ?? "—"}</td><td>${new Date(u.created_at).toLocaleString("uk-UA")}</td></tr>`).join("");
}

function showView(v) {
  document.querySelectorAll("#app .tab").forEach((t) => t.classList.toggle("active", t.dataset.view === v));
  $("#view-tasks").hidden = v !== "tasks";
  $("#view-admin").hidden = v !== "admin";
  (v === "tasks" ? loadTasks() : loadAdmin()).catch((err) => alert(err.message));
}
document.querySelectorAll("#app .tab").forEach((t) => t.addEventListener("click", () => showView(t.dataset.view)));

// ---------- старт ----------
fetch("/health").then((r) => r.json()).then((h) => {
  $("#health").textContent = h.status === "ok"
    ? `${h.architecture === "monolith" ? "моноліт" : "мікросервіси"} · сервер OK · БД ${h.db} · ${h.service}/${h.instance} · v${h.version}`
    : "БД недоступна";
}).catch(() => { $("#health").textContent = "сервер недоступний"; });

if (token) start().catch(logout);
