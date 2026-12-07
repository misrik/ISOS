"""Скріншоти веб-інтерфейсів Consul і RabbitMQ (Chrome через Playwright)."""
import sys
import time

from PIL import Image
from playwright.sync_api import sync_playwright

OUT = sys.argv[1]
mode = sys.argv[2] if len(sys.argv) > 2 else "all"

with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    pg = b.new_page(viewport={"width": 1400, "height": 640}, device_scale_factor=1.5)

    def consul(path, file, wait_text, h=640):
        pg.set_viewport_size({"width": 1400, "height": h})
        pg.goto("http://localhost:8500" + path)
        pg.get_by_text(wait_text).first.wait_for(timeout=20000)
        time.sleep(1.5)
        pg.screenshot(path=f"{OUT}/{file}")

    if mode in ("all", "consul"):
        consul("/ui/dc1/services", "consul_services.png", "wear-tracking-service", 620)
    if mode == "critical":
        consul("/ui/dc1/services/wear-tracking-service/instances", "consul_wear_critical.png",
               "wear-tracking-service-", 470)
    if mode in ("all", "rabbit"):
        pg.set_viewport_size({"width": 1400, "height": 700})
        pg.goto("http://localhost:15672/")
        pg.fill("input[name=username]", "guest")          # тестові облікові дані локального стенда
        pg.fill("input[name=password]", "guest")
        pg.click("input[type=submit]")
        pg.get_by_text("Overview").first.wait_for()
        pg.goto("http://localhost:15672/#/queues")
        pg.get_by_text("reminder-service.events").first.wait_for()
        time.sleep(2)
        pg.screenshot(path=f"{OUT}/rabbit_queues.png")
        pg.set_viewport_size({"width": 1400, "height": 1300})
        pg.goto("http://localhost:15672/#/exchanges/%2F/prosthesis.events")
        pg.get_by_text("Bindings").first.wait_for()
        time.sleep(1)
        pg.get_by_text("Bindings", exact=True).first.click()
        pg.get_by_text("reporting-service.events").first.wait_for()
        time.sleep(1.5)
        pg.screenshot(path=f"{OUT}/rabbit_exchange.png", full_page=True)
        pg.set_viewport_size({"width": 1400, "height": 900})
        pg.goto("http://localhost:15672/#/queues/%2F/reminder-service.events")
        pg.get_by_text("Consumers").first.wait_for()
        time.sleep(2)
        pg.screenshot(path=f"{OUT}/rabbit_reminder_queue.png")
        for f, box in (("rabbit_exchange", lambda w, h: (0, 0, int(w * 0.55), min(h, 1370))),
                       ("rabbit_reminder_queue", lambda w, h: (0, 0, w, min(h, 1180))),
                       ("rabbit_queues", lambda w, h: (0, 0, w, min(h, 760)))):
            im = Image.open(f"{OUT}/{f}.png")
            im.crop(box(*im.size)).save(f"{OUT}/{f}_c.png")
    b.close()
print("ok", mode)
