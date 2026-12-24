// Навантаження для демонстрації автомасштабування (MODE=ramp) і оновлення без простою (MODE=steady).
import http from "k6/http";
import { check } from "k6";

const BASE = __ENV.BASE_URL || "http://localhost:8080";
const MODE = __ENV.MODE || "ramp";
const PASSWORD = __ENV.BENCH_PASSWORD;   // тестовий пароль, генерується скриптом запуску

const scenarios = {
  // Заданий темп запитів незалежно від швидкості сервера: 20 → 100 → 200 → 20 запитів/с.
  ramp: { executor: "ramping-arrival-rate", startRate: 20, timeUnit: "1s", preAllocatedVUs: 50, maxVUs: 300,
          stages: [{ target: 20, duration: "30s" }, { target: 100, duration: "30s" }, { target: 100, duration: "90s" },
                   { target: 200, duration: "30s" }, { target: 200, duration: "90s" }, { target: 20, duration: "20s" },
                   { target: 20, duration: "150s" }] },
  steady: { executor: "constant-arrival-rate", rate: 50, timeUnit: "1s", duration: __ENV.DURATION || "90s",
            preAllocatedVUs: 30, maxVUs: 100 },
};
export const options = { scenarios: { [MODE]: scenarios[MODE] }, summaryTrendStats: ["avg", "med", "p(95)", "p(99)", "max"] };

const json = (body, token) => ({ headers: Object.assign({ "Content-Type": "application/json" },
  token ? { Authorization: `Bearer ${token}` } : {}), timeout: "30s" });

export function setup() {
  if (!PASSWORD) throw new Error("BENCH_PASSWORD is required");
  const email = `load-${Date.now()}@example.com`;
  const r = http.post(`${BASE}/api/auth/register`, JSON.stringify({ email, password: PASSWORD }), json());
  if (r.status !== 201) throw new Error(`register: ${r.status} ${r.body}`);
  const token = r.json("access_token");
  const ids = [];
  for (let i = 0; i < 20; i++) ids.push(http.post(`${BASE}/api/tasks`, JSON.stringify({ title: `Задача ${i}` }), json(null, token)).json("id"));
  return { token, ids };
}

export default function (d) {
  const r = Math.random() < 0.8
    ? http.get(`${BASE}/api/tasks?limit=20`, json(null, d.token))
    : http.get(`${BASE}/api/tasks/${d.ids[Math.floor(Math.random() * d.ids.length)]}`, json(null, d.token));
  check(r, { "status 200": (x) => x.status === 200 });
}

export function handleSummary(data) {
  const m = data.metrics, dur = m.http_req_duration.values;
  const out = { mode: MODE, requests: m.http_reqs.values.count, rps: +m.http_reqs.values.rate.toFixed(1),
    failed: m.http_req_failed.values.passes, failed_rate: +m.http_req_failed.values.rate.toFixed(4),
    p50_ms: +dur.med.toFixed(1), p95_ms: +dur["p(95)"].toFixed(1), p99_ms: +dur["p(99)"].toFixed(1), max_ms: +dur.max.toFixed(1),
    dropped: m.dropped_iterations ? m.dropped_iterations.values.count : 0 };
  return { stdout: JSON.stringify(out, null, 2) + "\n", [`${__ENV.OUT_DIR || "."}/k6-${MODE}.json`]: JSON.stringify(out, null, 2) };
}
