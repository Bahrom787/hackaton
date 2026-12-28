"""Проверка редизайна: адаптивность (нет горизонтального скролла), мобильное меню, поиск по ID, toast-уведомления,
клавиатура и reduced motion. Запуск: сервер на :8000 с собранным frontend, затем  python tests/ui_responsive_test.py"""
import asyncio, sys
from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
import json, urllib.request
_dash = json.load(urllib.request.urlopen(BASE + "/api/dashboard"))
_top = json.load(urllib.request.urlopen(BASE + "/api/transactions?size=1"))["items"][0]   # самая рискованная операция набора
DEMO, CLIENT = _top["transaction_id"], _top["client_id"]
FIRST_DIGIT = f"{_dash['suspicious']:,}".replace(",", " ")[0]
PAGES = ["/", "/transactions", f"/transactions/{DEMO}", "/clients", "/merchants", "/network", "/complaints", "/assistant", "/alerts", "/settings"]
WIDTHS = [320, 375, 768, 1024, 1280, 1440, 1920, 2560]
res = []
def ok(name, cond, info=""): res.append((name, bool(cond), info))

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        errs = []
        # 1. no horizontal overflow on every page × width
        overflow = []
        for w in WIDTHS:
            pg = await b.new_page(viewport={"width": w, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            for path in PAGES:
                await pg.goto(BASE + path); await pg.wait_for_timeout(1400)
                sw = await pg.evaluate("document.documentElement.scrollWidth")
                if sw > w + 1:
                    overflow.append(f"{path}@{w}: {sw}")
            await pg.close()
        ok("no horizontal scroll on 10 pages × 8 widths", not overflow, overflow[:6])

        # 2. mobile drawer
        pg = await b.new_page(viewport={"width": 375, "height": 800})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(BASE + "/"); await pg.wait_for_timeout(1500)
        side_hidden = await pg.evaluate("getComputedStyle(document.querySelector('.side')).visibility")
        ok("mobile: sidebar hidden by default", side_hidden == "hidden")
        await pg.click(".menu-btn"); await pg.wait_for_timeout(500)
        ok("mobile: drawer opens", await pg.evaluate("document.querySelector('.side').classList.contains('open')"))
        ok("mobile: focus moves into drawer", await pg.evaluate("document.activeElement.closest('.side') !== null"))
        await pg.keyboard.press("Escape"); await pg.wait_for_timeout(300)
        ok("mobile: Esc closes drawer", not await pg.evaluate("document.querySelector('.side').classList.contains('open')"))
        await pg.click(".menu-btn"); await pg.wait_for_timeout(400)
        await pg.click(".side a[href='/clients']"); await pg.wait_for_timeout(1500)
        ok("mobile: nav link navigates and closes", pg.url.endswith("/clients") and not await pg.evaluate("document.querySelector('.side').classList.contains('open')"))
        mh = await pg.evaluate("Math.min(...[...document.querySelectorAll('.btn')].filter(b=>b.offsetParent).map(b=>b.getBoundingClientRect().height))")
        ok("mobile: tap targets ≥ 28px", mh >= 28, mh)
        await pg.close()

        # 3. desktop: search, toasts, keyboard, indicator, theme
        pg = await b.new_page(viewport={"width": 1440, "height": 900})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        # 404 на /api/transactions/T000000000000 ожидаем: тест сам проверяет состояние ошибки
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "404" not in m.text else None)
        await pg.goto(BASE + "/"); await pg.wait_for_timeout(1800)
        await pg.keyboard.press("/")
        ok("'/' focuses global search", await pg.evaluate("document.activeElement.getAttribute('role') === null && document.activeElement.closest('.search') !== null"))
        await pg.keyboard.type(DEMO.lower()); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(1800)
        ok("search by transaction ID", pg.url.endswith(f"/transactions/{DEMO}") and await pg.locator("text=Оценка риска").count() > 0)
        await pg.fill(".search input", CLIENT); await pg.press(".search input", "Enter"); await pg.wait_for_timeout(1600)
        ok("search by client ID", pg.url.endswith(f"/clients/{CLIENT}"))
        await pg.goto(BASE + "/transactions/T000000000000"); await pg.wait_for_timeout(1500)
        ok("unknown ID → error state with retry", await pg.locator(".notice.err").count() == 1 and await pg.locator("button:has-text('Повторить')").count() == 1)
        await pg.goto(BASE + "/transactions"); await pg.wait_for_timeout(1500)
        ind = await pg.evaluate("getComputedStyle(document.querySelector('.nav-indicator')).transform")
        ok("nav indicator moves to active item", ind not in ("none", "matrix(1, 0, 0, 1, 0, 0)"), ind)
        await pg.fill("input[placeholder='T…']", "NOTHING"); await pg.click("button:has-text('Найти')"); await pg.wait_for_timeout(1200)
        ok("empty state with reset", await pg.locator("text=Операции не найдены").count() == 1)
        await pg.click("button:has-text('Сбросить фильтры')"); await pg.wait_for_timeout(1200)
        ok("reset restores rows", await pg.locator("tbody tr.click").count() > 0)
        th = pg.locator("th.s:has-text('Сумма')"); await th.focus(); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(1200)
        ok("sort by keyboard", await th.get_attribute("aria-sort") == "descending")
        await pg.click("button:has-text('Демо Click')"); await pg.wait_for_timeout(2500)
        ok("toast after Click demo", await pg.locator(".toast:has-text('Оповещение отправлено в Click')").count() == 1)
        ok("phone dialog with beam", await pg.locator(".phone-layer[role='dialog'] .phone.beam").count() == 1)
        await pg.click(".phone .x-btn")
        await pg.click(".theme-toggle"); await pg.wait_for_timeout(300)
        ok("theme switch", await pg.evaluate("document.documentElement.dataset.theme") == "dark" and await pg.get_attribute(".theme-toggle", "aria-checked") == "true")
        await pg.click(".theme-toggle")
        await pg.goto(BASE + "/settings"); await pg.wait_for_timeout(1500)
        await pg.click("button:has-text('Сохранить')"); await pg.wait_for_selector(".toast.success", timeout=20000)
        ok("settings save → success toast", await pg.locator(".toast.success").count() >= 1)
        await pg.close()

        # 4. reduced motion: no running animations on dashboard
        ctx = await b.new_context(reduced_motion="reduce", viewport={"width": 1440, "height": 900})
        pg = await ctx.new_page()
        await pg.goto(BASE + "/"); await pg.wait_for_timeout(1500)
        long_anims = await pg.evaluate("document.getAnimations().filter(a => (a.effect?.getTiming().duration||0) > 50).length")
        ok("prefers-reduced-motion: no long animations", long_anims == 0, long_anims)
        hero = await pg.inner_text(".hero h2")
        ok("reduced motion: ticker shows final value", FIRST_DIGIT in hero and "операций" in hero)
        await ctx.close()

        ok("no JS errors", not errs, errs[:3])
        await b.close()

asyncio.run(main())
bad = [(n, i) for n, c, i in res if not c]
for n, i in bad:
    print("FAIL", n, i)
print(f"{len(res) - len(bad)}/{len(res)} responsive/UX checks passed")
