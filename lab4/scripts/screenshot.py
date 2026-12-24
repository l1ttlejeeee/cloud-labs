"""Скриншоти дашборда Grafana за проміжки навантаження та оновлення (анонімний перегляд)."""
import sys

from playwright.sync_api import sync_playwright

out, load_from, load_to, roll_from, roll_to = sys.argv[1:6]
URL = "http://localhost:3000/d/cloudtasks/cloudtasks?orgId=1&kiosk&from={}&to={}"
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=1.5)
    for name, a, b in (("grafana-autoscaling", load_from, load_to), ("grafana-rollout", roll_from, roll_to)):
        page.goto(URL.format(a, b), wait_until="networkidle")
        page.wait_for_timeout(6000)
        page.screenshot(path=f"{out}/{name}.png", full_page=True)
    browser.close()
