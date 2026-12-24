// Навантажувальний тест CloudTasks (k6). Однаковий для моноліту і мікросервісів:
// обидві версії мають той самий публічний API.
//   k6 run -e BASE_URL=http://localhost:8081 -e LABEL=monolith bench/k6.js
import http from "k6/http";
import { check, sleep } from "k6";

const BASE = __ENV.BASE_URL || "http://localhost:8081";
const LABEL = __ENV.LABEL || "run";
const VUS = Number(__ENV.VUS || 20);
const DUR = Number(__ENV.DURATION || 20);           // секунд на сценарій
const ONLY = (__ENV.SCENARIOS || "list,get,create,stats,mixed,login").split(",");
const ADMIN_EMAIL = __ENV.ADMIN_EMAIL || "admin@cloudtasks.dev";
const PASSWORD = __ENV.BENCH_PASSWORD;              // тестовий пароль, генерується скриптом запуску

const scenarios = {};
const thresholds = {};
ONLY.forEach((name, i) => {
  scenarios[name] = { executor: "constant-vus", vus: VUS, duration: `${DUR}s`,
                      startTime: `${i * (DUR + 2)}s`, gracefulStop: "2s", exec: name };
  // Пороги на підметриках — щоб k6 порахував їх окремо для кожного сценарію.
  thresholds[`http_req_duration{scenario:${name}}`] = ["max>=0"];
  thresholds[`http_reqs{scenario:${name}}`] = ["count>=0"];
  thresholds[`http_req_failed{scenario:${name}}`] = ["rate<0.01"];
});
export const options = { scenarios, thresholds, summaryTrendStats: ["avg", "med", "p(95)", "p(99)", "max"],
                         discardResponseBodies: false };

const json = (body, token) => ({ headers: Object.assign({ "Content-Type": "application/json" },
                                                       token ? { Authorization: `Bearer ${token}` } : {}),
                                 timeout: "30s" });

function account(email) {
  let r = http.post(`${BASE}/api/auth/register`, JSON.stringify({ email, password: PASSWORD }), json());
  if (r.status === 409) r = http.post(`${BASE}/api/auth/login`, JSON.stringify({ email, password: PASSWORD }), json());
  if (r.status !== 200 && r.status !== 201) throw new Error(`auth ${email}: ${r.status} ${r.body}`);
  return r.json("access_token");
}

export function setup() {
  if (!PASSWORD) throw new Error("BENCH_PASSWORD is required");
  const user = account(`bench-${Date.now()}@example.com`);
  // Адміністратор: якщо його вже зареєстровано з іншим паролем — сценарій stats пропускається.
  let admin = null;
  try { admin = account(ADMIN_EMAIL); } catch (e) { console.warn(`admin unavailable, stats skipped: ${e}`); }
  const ids = [];
  for (let i = 0; i < 30; i++) {
    const r = http.post(`${BASE}/api/tasks`, JSON.stringify({ title: `Задача ${i}`, priority: ["low", "medium", "high"][i % 3] }), json(null, user));
    ids.push(r.json("id"));
  }
  return { user, admin, ids, email: `bench-login@example.com`, loginToken: account("bench-login@example.com") };
}

// Читання списку (найчастіша операція): лише tasks-service.
export function list(d) {
  check(http.get(`${BASE}/api/tasks?limit=20`, json(null, d.user)), { "list 200": (r) => r.status === 200 });
}
// Читання однієї задачі.
export function get(d) {
  const id = d.ids[Math.floor(Math.random() * d.ids.length)];
  check(http.get(`${BASE}/api/tasks/${id}`, json(null, d.user)), { "get 200": (r) => r.status === 200 });
}
// Запис.
export function create(d) {
  check(http.post(`${BASE}/api/tasks`, JSON.stringify({ title: "bench", priority: "low" }), json(null, d.user)),
        { "create 201": (r) => r.status === 201 });
}
// Агрегація даних обох доменів: у мікросервісах — auth → tasks (міжсервісний виклик).
export function stats(d) {
  if (!d.admin) { sleep(1); return; }
  check(http.get(`${BASE}/api/admin/stats`, json(null, d.admin)), { "stats 200": (r) => r.status === 200 });
}
// Вхід: CPU-важке хешування scrypt.
export function login(d) {
  check(http.post(`${BASE}/api/auth/login`, JSON.stringify({ email: d.email, password: PASSWORD }), json()),
        { "login 200": (r) => r.status === 200 });
}
// Змішане навантаження: 70% читання списку, 20% запис, 10% статистика.
export function mixed(d) {
  const x = Math.random();
  if (x < 0.7 || (x >= 0.9 && !d.admin)) list(d); else if (x < 0.9) create(d); else stats(d);
}

export function handleSummary(data) {
  const out = { label: LABEL, base: BASE, vus: VUS, duration_s: DUR, scenarios: {} };
  for (const name of ONLY) {
    const dur = data.metrics[`http_req_duration{scenario:${name}}`];
    const reqs = data.metrics[`http_reqs{scenario:${name}}`];
    const failed = data.metrics[`http_req_failed{scenario:${name}}`];
    if (!dur || !reqs) continue;
    const v = dur.values;
    out.scenarios[name] = { requests: reqs.values.count, rps: +(reqs.values.count / DUR).toFixed(1),
      avg_ms: +v.avg.toFixed(1), p50_ms: +v.med.toFixed(1), p95_ms: +v["p(95)"].toFixed(1),
      p99_ms: +v["p(99)"].toFixed(1), failed_rate: failed ? +failed.values.rate.toFixed(4) : 0 };
  }
  const lines = [`${LABEL}: ${BASE}, ${VUS} VU × ${DUR} с на сценарій`,
    "сценарій   запитів   RPS     avg, мс  p50, мс  p95, мс  p99, мс  помилки"];
  for (const [n, s] of Object.entries(out.scenarios)) {
    lines.push(`${n.padEnd(10)} ${String(s.requests).padStart(7)} ${String(s.rps).padStart(7)} ${String(s.avg_ms).padStart(9)} ${String(s.p50_ms).padStart(8)} ${String(s.p95_ms).padStart(8)} ${String(s.p99_ms).padStart(8)} ${(s.failed_rate * 100).toFixed(2).padStart(7)}%`);
  }
  return { stdout: lines.join("\n") + "\n", [`${__ENV.OUT_DIR || "."}/${LABEL}.json`]: JSON.stringify(out, null, 2) };
}
