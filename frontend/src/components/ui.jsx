import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, CircleAlert, CircleCheck, Info, Inbox, RotateCcw, X, ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";

export const LEVEL = {
  low: { ru: "Лёгкий", cls: "b-low", color: "var(--success)" },
  review: { ru: "Простой", cls: "b-review", color: "var(--warning)" },
  suspicious: { ru: "Подозрительный", cls: "b-suspicious", color: "var(--danger)" },
};
// chart colours: mid tones that keep contrast on both themes
export const COLORS = { low: "#12A16B", review: "#E5900B", suspicious: "#E5484D", primary: "#3B63F3", muted: "#8A93A3" };

export const fmt = (n, d = 0) =>
  n === null || n === undefined || Number.isNaN(n) ? "—" : Number(n).toLocaleString("ru-RU", { maximumFractionDigits: d, minimumFractionDigits: d });
export const money = (n) => (n === null || n === undefined ? "—" : `${fmt(n)} сум`);
export const short = (n) => {
  if (n === null || n === undefined) return "—";
  const a = Math.abs(n);
  if (a >= 1e9) return `${fmt(n / 1e9, 2)} млрд`;
  if (a >= 1e6) return `${fmt(n / 1e6, 1)} млн`;
  if (a >= 1e3) return `${fmt(n / 1e3, 1)} тыс`;
  return fmt(n);
};
export const dt = (s) => (s ? String(s).replace("T", " ").slice(0, 19) : "—");
export const reducedMotion = () => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

export function Level({ level }) {
  const l = LEVEL[level] || { ru: level, cls: "b-muted" };
  return <span className={`badge ${l.cls}`}>{l.ru}</span>;
}

export function Score({ value }) {
  const v = Number(value || 0);
  const c = v >= 50 ? COLORS.suspicious : v >= 30 ? COLORS.review : COLORS.low;
  return (
    <span className="score">
      <b>{fmt(v, 1)}</b>
      <span className="bar" aria-hidden="true"><i style={{ width: `${Math.min(100, v)}%`, background: c }} /></span>
    </span>
  );
}

/** Magic UI «Number Ticker» / React Bits «Count Up»: animates from 0 to value once, respects reduced motion. */
export function NumberTicker({ value, format = fmt, duration = 900 }) {
  const [v, setV] = useState(() => (reducedMotion() ? value : 0));
  const from = useRef(0);
  useEffect(() => {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return;
    if (reducedMotion()) { setV(value); return; }
    const start = performance.now(), a = from.current, b = Number(value);
    let raf;
    const step = (t) => {
      const p = Math.min(1, (t - start) / duration);
      const e = 1 - Math.pow(2, -10 * p);
      setV(a + (b - a) * (p === 1 ? 1 : e));
      if (p < 1) raf = requestAnimationFrame(step); else from.current = b;
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);
  return <><span className="sr-only">{format(value)}</span><span aria-hidden="true">{format(Math.round(v))}</span></>;
}

/** React Bits «Spotlight Card»: pointer position → CSS vars used by .spot::before */
export function useSpotlight() {
  return useCallback((e) => {
    const r = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty("--mx", `${e.clientX - r.left}px`);
    e.currentTarget.style.setProperty("--my", `${e.clientY - r.top}px`);
  }, []);
}

export function Card({ title, sub, icon: Icon, right, children, className = "", bodyClass = "card-b", i, spot = false, as: Tag = "section" }) {
  const onMove = useSpotlight();
  return (
    <Tag className={`card reveal ${spot ? "spot" : ""} ${className}`} style={i !== undefined ? { "--i": i } : undefined} onMouseMove={spot ? onMove : undefined}>
      {(title || right) && (
        <div className="card-h">
          {Icon && <span className="ico" aria-hidden="true"><Icon size={15} /></span>}
          <h2 className="card-title">{title}</h2>
          {sub && <span className="sub">{sub}</span>}
          <span style={{ flex: 1 }} />
          {right}
        </div>
      )}
      <div className={bodyClass}>{children}</div>
    </Tag>
  );
}

export function Kpi({ label, value, hint, icon: Icon, accent, i = 0, ticker = false, format }) {
  const onMove = useSpotlight();
  return (
    <div className="card kpi accent spot reveal" style={{ "--accent-c": accent, "--i": i }} onMouseMove={onMove}>
      <span className="lbl">{Icon && <Icon size={14} aria-hidden="true" />}{label}</span>
      <span className="val">{ticker && typeof value === "number" ? <NumberTicker value={value} format={format} /> : value}</span>
      {hint && <span className="hint">{hint}</span>}
    </div>
  );
}

export function PageHead({ title, desc, children }) {
  return (
    <div className="page-head">
      <div><h2>{title}</h2>{desc && <p>{desc}</p>}</div>
      <span className="sp" />
      {children && <div className="row wrap">{children}</div>}
    </div>
  );
}

export function Pager({ page, size, total, onPage }) {
  const pages = Math.max(1, Math.ceil(total / size));
  return (
    <nav className="pager" aria-label="Пагинация">
      <span>Всего: <b style={{ color: "var(--text)" }}>{fmt(total)}</b></span>
      <span className="sp" />
      <button className="btn sm icon" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Предыдущая страница"><ChevronLeft size={15} /></button>
      <span aria-live="polite">стр. {fmt(page)} из {fmt(pages)}</span>
      <button className="btn sm icon" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Следующая страница"><ChevronRight size={15} /></button>
    </nav>
  );
}

/** Mounts children when the block approaches the viewport (Intersection Observer). Keeps the height to avoid layout shift. */
export function LazyMount({ height, children, margin = "200px" }) {
  const ref = useRef(null);
  const [shown, setShown] = useState(false);
  useEffect(() => {
    if (shown || !ref.current) return;
    if (!("IntersectionObserver" in window)) { setShown(true); return; }
    const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { setShown(true); io.disconnect(); } }, { rootMargin: margin });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [shown, margin]);
  return <div ref={ref} style={{ minHeight: height }}>{shown ? children : <Skeleton h={height} r={8} />}</div>;
}

export function Skeleton({ h = 14, w = "100%", r }) {
  return <span className="skel" style={{ height: h, width: w, borderRadius: r }} aria-hidden="true" />;
}

/** Skeleton loading: table-like rows by default, or a dashboard-like grid. */
export function Loading({ text = "Загрузка…", rows = 6, variant = "rows" }) {
  if (variant === "grid") {
    return (
      <div role="status" aria-label={text}>
        <Skeleton h={180} r={16} />
        <div className="grid g4 mt">{[0, 1, 2, 3].map((k) => <Skeleton key={k} h={96} r={12} />)}</div>
        <div className="grid g-21 mt"><Skeleton h={280} r={12} /><Skeleton h={280} r={12} /></div>
        <span className="sr-only">{text}</span>
      </div>
    );
  }
  return (
    <div className="skel-stack" role="status" aria-label={text}>
      {Array.from({ length: rows }).map((_, k) => <Skeleton key={k} h={k === 0 ? 18 : 14} w={k === 0 ? "40%" : `${92 - (k % 3) * 9}%`} />)}
      <span className="sr-only">{text}</span>
    </div>
  );
}

export function Empty({ title = "Ничего не найдено", hint, action }) {
  return (
    <div className="empty">
      <span className="ic" aria-hidden="true"><Inbox size={20} /></span>
      <b>{title}</b>
      {hint && <span>{hint}</span>}
      {action}
    </div>
  );
}

export function ErrorBox({ error, onRetry }) {
  if (!error) return null;
  const msg = String(error.message || error);
  return (
    <div className="notice err mt" role="alert">
      <CircleAlert size={16} />
      <div style={{ flex: 1 }}><b>{error.status === 404 ? "Не найдено" : "Не удалось загрузить данные"}</b><div className="muted">{msg}</div></div>
      {onRetry && <button className="btn sm" onClick={onRetry}><RotateCcw size={13} /> Повторить</button>}
    </div>
  );
}

export function useApi(fn, deps = []) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const load = useCallback(() => {
    setLoading(true);
    return fn()
      .then((d) => { setData(d); setError(null); })
      .catch(setError)
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => { load(); }, [load]);
  return { data, error, loading, reload: load, setData };
}

export function SortTh({ k, label, sort, order, onSort, className = "" }) {
  const on = sort === k;
  const Ic = on ? (order === "desc" ? ArrowDown : ArrowUp) : ChevronsUpDown;
  return (
    <th className={`s ${on ? "on" : ""} ${className}`} aria-sort={on ? (order === "desc" ? "descending" : "ascending") : "none"}
        tabIndex={0} onClick={() => onSort(k, on && order === "desc" ? "asc" : "desc")}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSort(k, on && order === "desc" ? "asc" : "desc"); } }}>
      {label} <Ic size={12} style={{ verticalAlign: "-2px", opacity: on ? 1 : 0.45 }} aria-hidden="true" />
    </th>
  );
}

export const tooltipStyle = {
  contentStyle: { background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 10, fontSize: 12, color: "var(--text)", boxShadow: "var(--sh-2)" },
  labelStyle: { color: "var(--text-3)" },
  cursor: { fill: "var(--surface-3)", opacity: 0.6 },
};
export const axisTick = { fontSize: 11, fill: "var(--text-3)" };

/* ---------- toasts (Sonner-like, no dependency) ---------- */
const ToastCtx = createContext({ push: () => {} });
export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const remove = useCallback((id) => setItems((xs) => xs.filter((x) => x.id !== id)), []);
  const push = useCallback((t) => {
    const id = Math.random().toString(36).slice(2);
    setItems((xs) => [...xs.slice(-3), { id, type: "info", ...t }]);
    setTimeout(() => remove(id), t.duration || 4500);
  }, [remove]);
  const ICON = { success: CircleCheck, error: CircleAlert, info: Info };
  return (
    <ToastCtx.Provider value={{ push }}>
      {children}
      <div className="toasts" role="region" aria-label="Уведомления" aria-live="polite">
        {items.map((t) => {
          const I = ICON[t.type] || Info;
          return (
            <div key={t.id} className={`toast ${t.type}`} role={t.type === "error" ? "alert" : "status"}>
              <I size={16} />
              <div className="t-body"><div className="t-title">{t.title}</div>{t.desc && <div className="t-desc">{t.desc}</div>}</div>
              <button onClick={() => remove(t.id)} aria-label="Закрыть уведомление"><X size={14} /></button>
            </div>
          );
        })}
      </div>
    </ToastCtx.Provider>
  );
}
export function useToast() {
  const { push } = useContext(ToastCtx);
  return {
    success: (title, desc) => push({ type: "success", title, desc }),
    error: (title, desc) => push({ type: "error", title, desc, duration: 6500 }),
    info: (title, desc) => push({ type: "info", title, desc }),
  };
}
