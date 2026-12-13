"""Проверка интерфейса в браузере (Playwright): все страницы, ключевые кнопки и фильтры, отсутствие ошибок JS.
Запуск: сервер на :8000 с собранным frontend, затем  python tests/ui_test.py"""
import asyncio, sys
from playwright.async_api import async_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
res = []
def ok(name, cond): res.append((name, bool(cond)))

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); pg = await b.new_page(viewport={"width": 1440, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "EventSource" not in m.text else None)
        async def visit(path, wait="body"):
            await pg.goto(BASE + path); await pg.wait_for_timeout(1800)
        for path, sel in [("/", ".recharts-surface"), ("/transactions", "table.t tbody tr"), ("/clients", "table.t tbody tr"),
                          ("/merchants", "table.t tbody tr"), ("/network", ".graph-wrap svg circle"), ("/complaints", "blockquote"),
                          ("/assistant", ".msg"), ("/alerts", "table.t tbody tr"), ("/settings", "input")]:
            await visit(path)
            ok(f"page {path} renders", await pg.locator(sel).count() > 0)
        await visit("/")
        for _ in range(6):   # графики ниже первого экрана монтируются при прокрутке (LazyMount)
            await pg.mouse.wheel(0, 900); await pg.wait_for_timeout(500)
        await pg.wait_for_timeout(800)
        ok("dashboard 7 charts", await pg.locator(".recharts-surface").count() >= 7)
        await visit("/transactions")
        await pg.select_option("select >> nth=0", "suspicious"); await pg.click("button:has-text('Найти')"); await pg.wait_for_timeout(1500)
        lv = await pg.locator("tbody tr .badge.b-suspicious").count()
        ok("filter by level in UI", lv > 0 and lv == await pg.locator("tbody tr").count())
        await pg.click("th:has-text('Сумма')"); await pg.wait_for_timeout(1200)
        await pg.click("button:has(svg.lucide-chevron-right)"); await pg.wait_for_timeout(1200)
        ok("pagination page 2", "стр. 2" in await pg.inner_text(".pager"))
        await pg.locator("tbody tr").first.click(); await pg.wait_for_timeout(2000)
        ok("open tx details", "/transactions/T" in pg.url and await pg.locator("text=Оценка риска").count() > 0)
        await pg.click("button:has-text('На доп. проверку')"); await pg.wait_for_timeout(800)
        ok("review button", await pg.locator("text=Отправлена на доп. проверку").count() > 0)
        await pg.click("button:has-text('Отправить в Click')"); await pg.wait_for_timeout(3000)
        ok("click phone appears (SSE)", await pg.locator(".phone").count() == 1)
        await pg.click(".phone >> text=Нет, это не я"); await pg.wait_for_timeout(1000)
        ok("click answer handled", await pg.locator(".phone >> text=заблокирована").count() > 0)
        await pg.click(".phone button:has(svg.lucide-x)")
        await pg.click("button:has-text('Запросить AI')"); await pg.wait_for_timeout(1500)
        ok("AI explain button", await pg.locator(".ai-box p").count() > 0)
        await visit("/network")
        await pg.locator(".graph-wrap svg g g").nth(1).click(); await pg.wait_for_timeout(600)
        ok("network node info", await pg.locator(".graph-tip").count() == 1)
        await visit("/complaints")
        await pg.locator("button:has-text('Анализировать')").first.click(); await pg.wait_for_timeout(1500)
        ok("complaint analyze", await pg.locator("text=Схема:").count() > 0)
        await visit("/assistant")
        await pg.click("button:has-text('Сформируй краткий отчёт')"); await pg.wait_for_timeout(2500)
        ok("assistant answers", await pg.locator(".msg.a").count() >= 2)
        await visit("/alerts")
        await pg.click("button:has-text('Демо: подтверждение SMS')"); await pg.wait_for_timeout(3000)
        code = (await pg.inner_text(".phone .demo-tag >> nth=1")).split(":")[-1].strip()
        await pg.fill(".otp input", code); await pg.click(".phone >> text=Подтвердить"); await pg.wait_for_timeout(1000)
        ok("OTP confirm flow", await pg.locator(".phone >> text=подтверждена").count() > 0)
        await visit("/settings")
        ok("threshold chart", await pg.locator(".recharts-surface").count() >= 1)
        await pg.click("button:has-text('Тёмная')"); await pg.wait_for_timeout(300)
        ok("dark theme", await pg.evaluate("document.documentElement.dataset.theme") == "dark")
        await pg.click("button:has-text('Светлая')")
        ok("no JS errors", not errs)
        if errs: print("JS errors:", errs[:5])
        await b.close()
asyncio.run(main())
bad = [n for n, c in res if not c]
print("FAIL:", bad) if bad else None
print(f"{len(res)-len(bad)}/{len(res)} UI checks passed")
