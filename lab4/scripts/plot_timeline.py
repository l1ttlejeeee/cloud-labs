"""Графік з hpa-timeline.csv: кількість подів tasks і завантаження CPU відносно запиту."""
import csv
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

rows = list(csv.DictReader(open(sys.argv[1])))
num = lambda v: float(v) if v not in ("", None, "0") else None  # noqa: E731  (0 — HPA ще без метрик)
t = [int(r["t_s"]) for r in rows]
fig, (a0, a1, a2) = plt.subplots(3, 1, figsize=(9, 6.8), dpi=160, sharex=True, gridspec_kw={"height_ratios": [1, 1.6, 1.6]})
# Заданий темп k6 (bench/load.js, MODE=ramp): (тривалість етапу, цільовий темп)
stages, rate, x, prof_t, prof_r = [(30, 20), (30, 100), (90, 100), (30, 200), (90, 200), (20, 20), (150, 20)], 20, 0, [0], [20]
for d, target in stages:
    x += d; prof_t.append(x); prof_r.append(target)
off = int(sys.argv[3]) if len(sys.argv) > 3 else 0   # зсув початку k6 відносно журналу HPA
a0.plot([v + off for v in prof_t], prof_r, color="#555", lw=2)
a0.set_ylabel("запитів/с"); a0.set_title("Заданий темп навантаження k6", fontsize=9, loc="left")
a1.step(t, [num(r["tasks_current"]) for r in rows], where="post", color="#257de0", lw=2, label="tasks — поточна")
a1.step(t, [num(r["tasks_desired"]) for r in rows], where="post", color="#f47230", lw=2, ls="--", label="tasks — бажана")
a1.step(t, [num(r["auth_current"]) for r in rows], where="post", color="#00b894", lw=2, label="auth — поточна")
a1.set_ylabel("подів"); a1.set_ylim(0, 7); a1.legend(frameon=False, ncol=3, fontsize=8, loc="upper right")
a2.plot(t, [num(r["tasks_cpu_pct"]) for r in rows], color="#257de0", lw=2, label="CPU tasks, % від запиту")
a2.axhline(60, color="#999", lw=1, ls=":"); a2.text(t[0], 63, "ціль HPA 60%", fontsize=8, color="#666")
a2.set_ylabel("% CPU"); a2.set_xlabel("час від початку навантаження, с"); a2.legend(frameon=False, fontsize=8, loc="upper right")
for ax in (a0, a1, a2):
    ax.grid(axis="y", color="#e6e6e6"); [ax.spines[s].set_visible(False) for s in ("top", "right")]
plt.tight_layout(); plt.savefig(sys.argv[2])
