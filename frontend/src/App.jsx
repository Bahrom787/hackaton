import { useEffect, useState } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { LayoutDashboard, ArrowLeftRight, Users, Store, Share2, MessageSquareWarning, Bot, Bell, Settings as Cog, Shield, Sun, Moon, Smartphone, Download } from "lucide-react";
import { api } from "./services/api";
import ClickPhone from "./components/ClickPhone";
import Dashboard from "./pages/Dashboard";
import Transactions from "./pages/Transactions";
import TransactionDetails from "./pages/TransactionDetails";
import Clients from "./pages/Clients";
import ClientDetails from "./pages/ClientDetails";
import Merchants from "./pages/Merchants";
import MerchantDetails from "./pages/MerchantDetails";
import Network from "./pages/Network";
import Complaints from "./pages/Complaints";
import Assistant from "./pages/Assistant";
import Alerts from "./pages/Alerts";
import Settings from "./pages/Settings";
import { fmt } from "./components/ui";

const NAV = [
  ["/", "Dashboard", LayoutDashboard],
  ["/transactions", "Транзакции", ArrowLeftRight],
  ["/clients", "Клиенты", Users],
  ["/merchants", "Магазины", Store],
  ["/network", "Граф связей", Share2],
  ["/complaints", "Жалобы", MessageSquareWarning],
  ["/assistant", "AI-ассистент", Bot],
  ["/alerts", "Уведомления", Bell],
  ["/settings", "Настройки", Cog],
];
const TITLES = Object.fromEntries(NAV.map(([p, t]) => [p, t]));

export default function App() {
  const [theme, setTheme] = useState(() => localStorage.getItem("cg-theme") || "light");
  const [health, setHealth] = useState(null);
  const loc = useLocation();

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("cg-theme", theme); } catch { /* ignore */ }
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

  const base = "/" + (loc.pathname.split("/")[1] || "");
  const title = TITLES[base] || "ClickGuard AI";
  const up = health?.status === "ok";

  return (
    <div className="layout">
      <aside className="side">
        <div className="brand">
          <div className="brand-mark"><Shield size={18} color="#fff" /></div>
          <div><b>ClickGuard AI</b><small>Антифрод · IHL Hackathon 2026</small></div>
        </div>
        <nav className="nav">
          {NAV.map(([p, t, I]) => (
            <NavLink key={p} to={p} end={p === "/"}><I size={17} />{t}
              {p === "/alerts" && health?.alerts > 0 && <span className="count">{health.alerts > 999 ? "999+" : health.alerts}</span>}
            </NavLink>
          ))}
        </nav>
        <div className="side-foot">
          <div className="row"><span className="dot" style={{ background: up ? "#22c55e" : "#ef4444" }} /> Сервер: {up ? "работает" : "недоступен"}</div>
          <div className="row"><span className="dot" style={{ background: health?.ai?.configured ? "#22c55e" : "#f59e0b" }} /> AI API: {health?.ai?.configured ? "подключён" : "резервный режим"}</div>
          <div className="row"><span className="dot" style={{ background: "#60a5fa" }} /> Этап {health?.stage ?? "—"} · {fmt(health?.rows)} опер.</div>
          {health?.job?.running && <div className="row">⏳ {health.job.message} ({health.job.progress}%)</div>}
        </div>
      </aside>
      <main className="main">
        <div className="topbar">
          <h1>{title}</h1>
          <span className="sp" />
          <button className="btn" title="Демонстрация Click-оповещения о подозрительной операции" onClick={() => api.simulate({ level: "suspicious" })}>
            <Smartphone size={15} /> Демо Click
          </button>
          <a className="btn" href={api.exportUrl()}><Download size={15} /> CSV</a>
          <button className="btn" onClick={() => setTheme(theme === "light" ? "dark" : "light")} title="Тема">
            {theme === "light" ? <Moon size={15} /> : <Sun size={15} />}
          </button>
        </div>
        <div className="content">
          {health && !health.loaded && up ? (
            <div className="notice" style={{ marginBottom: 16 }}>
              Анализ ещё не загружен. {health.job?.running ? `Идёт анализ: ${health.job.message} (${health.job.progress}%)` : "Запустите анализ на странице «Настройки»."}
            </div>
          ) : null}
          <Routes>
            <Route path="/" element={<Dashboard />} />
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
          </Routes>
        </div>
      </main>
      <ClickPhone />
    </div>
  );
}
