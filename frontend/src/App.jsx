import { Suspense, lazy, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import {
  LayoutDashboard, ArrowLeftRight, Users, Store, Share2, MessageSquareWarning, Bot, Bell, Settings as Cog,
  ShieldCheck, Sun, Moon, Smartphone, Download, Search, Menu, X, ChevronRight, Loader2,
} from "lucide-react";
import { api } from "./services/api";
import ClickPhone from "./components/ClickPhone";
import { Loading, ToastProvider, fmt, useToast } from "./components/ui";

const Dashboard = lazy(() => import("./pages/Dashboard"));
const Transactions = lazy(() => import("./pages/Transactions"));
const TransactionDetails = lazy(() => import("./pages/TransactionDetails"));
const Clients = lazy(() => import("./pages/Clients"));
const ClientDetails = lazy(() => import("./pages/ClientDetails"));
const Merchants = lazy(() => import("./pages/Merchants"));
const MerchantDetails = lazy(() => import("./pages/MerchantDetails"));
const Network = lazy(() => import("./pages/Network"));
const Complaints = lazy(() => import("./pages/Complaints"));
const Assistant = lazy(() => import("./pages/Assistant"));
const Alerts = lazy(() => import("./pages/Alerts"));
const Settings = lazy(() => import("./pages/Settings"));

const NAV = [
  { group: "Мониторинг", items: [["/", "Обзор", LayoutDashboard], ["/transactions", "Транзакции", ArrowLeftRight], ["/alerts", "Уведомления", Bell]] },
  { group: "Расследование", items: [["/clients", "Клиенты", Users], ["/merchants", "Магазины", Store], ["/network", "Граф связей", Share2], ["/complaints", "Жалобы", MessageSquareWarning], ["/assistant", "AI-ассистент", Bot]] },
  { group: "Система", items: [["/settings", "Настройки", Cog]] },
];
const ALL = NAV.flatMap((g) => g.items.map((x) => [...x, g.group]));
const titleFor = (path) => {
  const base = "/" + (path.split("/")[1] || "");
  const hit = ALL.find(([p]) => p === base);
  const detail = path.split("/")[2];
  return { title: hit ? hit[1] : "ClickGuard AI", group: hit ? hit[3] : "", detail, base };
};

function Shell() {
  const [theme, setTheme] = useState(() => {
    try { return localStorage.getItem("cg-theme") || "light"; } catch { return "light"; }
  });
  const [health, setHealth] = useState(null);
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [clickBusy, setClickBusy] = useState(false);
  const loc = useLocation();
  const nav = useNavigate();
  const toast = useToast();
  const navRef = useRef(null);
  const indRef = useRef(null);
  const menuBtn = useRef(null);
  const searchRef = useRef(null);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#0A0C11" : "#F6F7F9");
    try { localStorage.setItem("cg-theme", theme); } catch { /* storage unavailable */ }
  }, [theme]);

  useEffect(() => {
    let alive = true;
    const tick = () =>
      api.health().then(async (h) => {
        let alerts = null;
        if (h.loaded) alerts = (await api.alerts({ size: 1, status: "new" }).catch(() => null))?.active;
        alive && setHealth({ ...h, alerts });
      }).catch(() => alive && setHealth({ status: "down" }));
    tick();
    const t = setInterval(tick, 5000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  // sliding active indicator (Aceternity-style hover/active highlight)
  useLayoutEffect(() => {
    const el = navRef.current?.querySelector("a.active");
    const ind = indRef.current;
    if (!ind) return;
    if (!el) { ind.style.opacity = "0"; return; }
    ind.style.opacity = "1";
    ind.style.transform = `translateY(${el.offsetTop}px)`;
  }, [loc.pathname]);

  // mobile drawer: close on navigation, Esc, focus management, scroll lock
  useEffect(() => { setOpen(false); window.scrollTo?.(0, 0); }, [loc.pathname]);
  useEffect(() => {
    if (!open) return;
    document.body.style.overflow = "hidden";
    navRef.current?.querySelector("a")?.focus();
    const onKey = (e) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => { document.body.style.overflow = ""; window.removeEventListener("keydown", onKey); menuBtn.current?.focus(); };
  }, [open]);

  // "/" focuses global search
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "/" && !/input|textarea|select/i.test(document.activeElement?.tagName || "")) { e.preventDefault(); searchRef.current?.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const search = (e) => {
    e.preventDefault();
    const v = q.trim().toUpperCase();
    if (!v) return;
    if (/^T\d+$/.test(v)) nav(`/transactions/${v}`);
    else if (/^C\d+$/.test(v)) nav(`/clients/${v}`);
    else if (/^M\d+$/.test(v)) nav(`/merchants/${v}`);
    else if (/^K\d+$/.test(v)) nav(`/complaints`);
    else nav(`/transactions?client=${encodeURIComponent(q.trim())}`);
    setQ(""); searchRef.current?.blur();
  };

  const demoClick = useCallback(async () => {
    setClickBusy(true);
    try {
      const n = await api.simulate({ level: "suspicious" });
      toast.info("Оповещение отправлено в Click", `Операция ${n.transaction_id} · ${fmt(n.amount)} сум`);
    } catch (e) { toast.error("Не удалось отправить оповещение", e.message); }
    finally { setClickBusy(false); }
  }, [toast]);

  const { title, group, detail } = titleFor(loc.pathname);
  const up = health?.status === "ok";

  return (
    <div className="layout">
      <a className="skip-link" href="#main">Перейти к содержимому</a>
      <aside className={`side ${open ? "open" : ""}`} aria-label="Основная навигация">
        <NavLink to="/" className="brand">
          <span className="brand-mark" aria-hidden="true"><ShieldCheck size={18} /></span>
          <span><b>ClickGuard AI</b><small>Антифрод для Click</small></span>
        </NavLink>
        <nav className="nav" ref={navRef}>
          <span className="nav-indicator" ref={indRef} aria-hidden="true" />
          {NAV.map((g) => (
            <div key={g.group} role="group" aria-label={g.group} style={{ display: "contents" }}>
              <span className="nav-label">{g.group}</span>
              {g.items.map(([p, t, I]) => (
                <NavLink key={p} to={p} end={p === "/"}>
                  <I size={16} aria-hidden="true" />{t}
                  {p === "/alerts" && health?.alerts > 0 && <span className="count" aria-label={`${health.alerts} новых`}>{health.alerts > 999 ? "999+" : health.alerts}</span>}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="side-foot" aria-label="Состояние системы">
          <div className="status-line"><span className={`dot ${up ? "live" : ""}`} style={{ background: up ? "var(--success)" : "var(--danger)", color: "var(--success)" }} />Сервер: {up ? "работает" : "недоступен"}</div>
          <div className="status-line"><span className="dot" style={{ background: health?.ai?.configured ? "var(--success)" : "var(--warning)" }} />AI API: {health?.ai?.configured ? "подключён" : "резервный режим"}</div>
          <div className="status-line"><span className="dot" style={{ background: "var(--primary)" }} />Этап {health?.stage ?? "—"} · {fmt(health?.rows)} опер.</div>
          {health?.job?.running && <div className="status-line"><Loader2 size={12} className="spin" /> {health.job.message} ({health.job.progress}%)</div>}
        </div>
      </aside>
      {open && <button className="scrim" aria-label="Закрыть меню" onClick={() => setOpen(false)} />}

      <div className="main">
        <header className="topbar">
          <button ref={menuBtn} className="btn ghost icon menu-btn" onClick={() => setOpen(!open)} aria-label={open ? "Закрыть меню" : "Открыть меню"} aria-expanded={open}>
            {open ? <X size={18} /> : <Menu size={18} />}
          </button>
          <div className="crumbs">
            {group && <span className="hide-sm">{group}</span>}
            {group && <ChevronRight size={13} className="hide-sm" aria-hidden="true" />}
            <h1>{title}{detail ? <span className="muted mono" style={{ fontWeight: 500 }}> / {decodeURIComponent(detail)}</span> : null}</h1>
          </div>
          <span className="sp" />
          <form className="search" role="search" onSubmit={search}>
            <Search size={15} aria-hidden="true" />
            <input ref={searchRef} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Поиск: T…, C…, M…" aria-label="Поиск по ID операции, клиента или магазина" />
            <kbd aria-hidden="true">/</kbd>
          </form>
          <button className="btn primary hide-sm" onClick={demoClick} data-loading={clickBusy} title="Демонстрация Click-оповещения о подозрительной операции">
            <Smartphone size={15} /> Демо Click
          </button>
          <a className="btn hide-sm" href={api.exportUrl()} download><Download size={15} /> CSV</a>
          <button className="theme-toggle" onClick={() => setTheme(theme === "light" ? "dark" : "light")} role="switch" aria-checked={theme === "dark"} aria-label="Тёмная тема">
            <span className="knob">{theme === "light" ? <Sun size={13} /> : <Moon size={13} />}</span>
          </button>
        </header>

        <main id="main" className="content" tabIndex={-1}>
          {health && !health.loaded && up ? (
            <div className="notice warn" style={{ marginBottom: 16 }} role="status">
              <Loader2 size={16} className={health.job?.running ? "spin" : ""} />
              <div>Анализ ещё не загружен. {health.job?.running ? `Идёт анализ: ${health.job.message} (${health.job.progress}%)` : "Запустите анализ на странице «Настройки»."}</div>
            </div>
          ) : null}
          {health?.status === "down" && (
            <div className="notice err" style={{ marginBottom: 16 }} role="alert">
              <X size={16} /><div><b>Сервер недоступен.</b> <span className="muted">Запустите backend: uvicorn backend.main:app --port 8000</span></div>
            </div>
          )}
          <Suspense fallback={<Loading variant="grid" />}>
            <div className="page" key={loc.pathname}>
              <Routes location={loc}>
                <Route path="/" element={<Dashboard onDemoClick={demoClick} />} />
                <Route path="/transactions" element={<Transactions />} />
                <Route path="/transactions/:id" element={<TransactionDetails />} />
                <Route path="/clients" element={<Clients />} />
                <Route path="/clients/:id" element={<ClientDetails />} />
                <Route path="/merchants" element={<Merchants />} />
                <Route path="/merchants/:id" element={<MerchantDetails />} />
                <Route path="/network" element={<Network />} />
                <Route path="/complaints" element={<Complaints />} />
                <Route path="/assistant" element={<Assistant />} />
                <Route path="/alerts" element={<Alerts />} />
                <Route path="/settings" element={<Settings theme={theme} setTheme={setTheme} />} />
                <Route path="*" element={<div className="empty"><b>Страница не найдена</b><NavLink className="btn" to="/">На главную</NavLink></div>} />
              </Routes>
            </div>
          </Suspense>
        </main>

        <footer className="footer">
          <span><b style={{ color: "var(--text)" }}>ClickGuard AI</b> · IHL Hackathon 2026</span>
          <nav aria-label="Ссылки">
            <a href="/docs" target="_blank" rel="noreferrer">API (Swagger)</a>
            <a href="https://github.com/Bahrom787/hackaton" target="_blank" rel="noreferrer">GitHub</a>
            <a href={api.exportUrl()} download>Итоговый CSV</a>
          </nav>
          <span className="sp" />
          <span>Демо-интерфейс: реальный платёжный шлюз Click не подключён</span>
        </footer>
      </div>
      <ClickPhone />
    </div>
  );
}

export default function App() {
  return <ToastProvider><Shell /></ToastProvider>;
}
