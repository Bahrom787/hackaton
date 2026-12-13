import { useEffect, useState, useCallback } from "react";
import { ChevronLeft, ChevronRight, Loader2 } from "lucide-react";

export const LEVEL = {
  low: { ru: "Лёгкий", cls: "b-low", color: "var(--green)" },
  review: { ru: "Простой", cls: "b-review", color: "var(--amber)" },
  suspicious: { ru: "Подозрительный", cls: "b-suspicious", color: "var(--red)" },
};
export const COLORS = { low: "#0f9d58", review: "#e08a0b", suspicious: "#dc2626", primary: "#2563eb" };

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

export function Level({ level }) {
  const l = LEVEL[level] || { ru: level, cls: "b-muted" };
  return <span className={`badge ${l.cls}`}>{l.ru}</span>;
}

export function Score({ value }) {
  const v = Number(value || 0);
  const c = v >= 50 ? COLORS.suspicious : v >= 30 ? COLORS.review : COLORS.low;
  return (
    <span className="score">
      <b style={{ minWidth: 34, textAlign: "right" }}>{fmt(v, 1)}</b>
      <span className="bar"><i style={{ width: `${Math.min(100, v)}%`, background: c }} /></span>
    </span>
  );
}

export function Card({ title, sub, icon: Icon, right, children, className = "", bodyClass = "card-b" }) {
  return (
    <div className={`card fade ${className}`}>
      {(title || right) && (
        <div className="card-h">
          {Icon && <Icon size={16} color="var(--primary)" />}
          <h3>{title}</h3>
          {sub && <span className="sub">{sub}</span>}
          <span style={{ flex: 1 }} />
          {right}
        </div>
      )}
      <div className={bodyClass}>{children}</div>
    </div>
  );
}

export function Kpi({ label, value, hint, icon: Icon, accent }) {
  return (
    <div className="card kpi accent fade" style={{ "--accent": accent }}>
      <span className="lbl">{Icon && <Icon size={14} />}{label}</span>
      <span className="val">{value}</span>
      {hint && <span className="hint">{hint}</span>}
    </div>
  );
}

export function Pager({ page, size, total, onPage }) {
  const pages = Math.max(1, Math.ceil(total / size));
  return (
    <div className="pager">
      <span>Всего: <b>{fmt(total)}</b></span>
      <span className="sp" />
      <button className="btn sm" disabled={page <= 1} onClick={() => onPage(page - 1)}><ChevronLeft size={14} /></button>
      <span>стр. {fmt(page)} из {fmt(pages)}</span>
      <button className="btn sm" disabled={page >= pages} onClick={() => onPage(page + 1)}><ChevronRight size={14} /></button>
    </div>
  );
}

export function Loading({ text = "Загрузка…" }) {
  return <div className="empty"><Loader2 className="spin" size={20} /><div>{text}</div></div>;
}

export function ErrorBox({ error }) {
  if (!error) return null;
  return <div className="notice" style={{ background: "var(--red-soft)" }}>⚠ {String(error.message || error)}</div>;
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
  return (
    <th className={`s ${className}`} onClick={() => onSort(k, on && order === "desc" ? "asc" : "desc")}>
      {label} {on ? (order === "desc" ? "↓" : "↑") : ""}
    </th>
  );
}

export const tooltipStyle = {
  contentStyle: { background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8, fontSize: 12, color: "var(--text)" },
  labelStyle: { color: "var(--muted)" },
};
