import { Suspense, lazy } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Activity, ShieldAlert, Wallet, Users, Store, Bell, Server, Bot, Flag, Clock, ArrowRight, Smartphone, Download } from "lucide-react";
import { api } from "../services/api";
import { Kpi, Loading, ErrorBox, NumberTicker, Skeleton, useApi, fmt, short, COLORS, dt } from "../components/ui";

const DashboardCharts = lazy(() => import("./DashboardCharts"));

export default function Dashboard({ onDemoClick }) {
  // данные дашборда запрашиваются ещё до загрузки JS страницы (см. main.jsx) — так быстрее первый экран
  const { data: d, error, loading, reload } = useApi(() => {
    const pre = window.__cgDashboard; window.__cgDashboard = null;
    return pre || api.dashboard();
  }, []);
  const nav = useNavigate();
  if (loading && !d) return <Loading variant="grid" text="Загружаю результаты анализа…" />;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  const pct = (x) => (100 * x) / d.total_tx;
  const share = (x) => `${fmt(pct(x), 2)}%`;

  return (
    <>
      {/* Hero: the one number that matters + actions */}
      <section className="hero reveal" aria-labelledby="hero-title">
        <div className="hero-dots" aria-hidden="true" />
        <div className="hero-grid">
          <div>
            <span className="eyebrow"><span className="dot live" style={{ background: "var(--accent)", color: "var(--accent)" }} aria-hidden="true" />
              Этап {d.stage} · {dt(d.period.from).slice(0, 10)} — {dt(d.period.to).slice(0, 10)}</span>
            <h2 id="hero-title"><span className="hl"><NumberTicker value={d.suspicious} /></span> операций заблокировано</h2>
            <p className="lead">
              Из {fmt(d.total_tx)} проанализированных операций ({share(d.suspicious)}) на {short(d.suspicious_amount)} сум.
              Ещё {fmt(d.review)} отправлены на подтверждение по SMS. Решения объясняет ИИ, клиент получает оповещение в Click.
            </p>
            <div className="hero-actions">
              <Link className="btn primary" to="/transactions?level=suspicious">Открыть подозрительные <ArrowRight size={15} /></Link>
              <button className="btn" onClick={onDemoClick}><Smartphone size={15} /> Демо Click-оповещения</button>
              <a className="btn ghost" href={api.exportUrl()} download><Download size={15} /> Итоговый CSV</a>
            </div>
          </div>
          <dl className="facts" aria-label="Состояние системы">
            <div><dt><Server size={12} />Система</dt><dd style={{ color: d.job?.running ? "var(--warning)" : "var(--success)" }}>{d.job?.running ? `Анализ ${d.job.progress}%` : "Работает"}</dd></div>
            <div><dt><Bot size={12} />AI API</dt><dd>{d.ai?.configured ? d.ai.model : "Резервный режим"}</dd></div>
            <div><dt><Clock size={12} />Последний анализ</dt><dd>{dt(d.last_analysis).slice(5, 16)} · {d.elapsed_s ?? "—"} с</dd></div>
            <div><dt><Flag size={12} />Пороги</dt><dd>проверка ≥ {d.thresholds.review} · блок ≥ {d.thresholds.fraud}</dd></div>
            <div><dt><Users size={12} />Клиенты</dt><dd>{fmt(d.clients)} <span className="muted" style={{ fontWeight: 500 }}>· затронуто {fmt(d.clients_flagged)}</span></dd></div>
            <div><dt><Store size={12} />Магазины</dt><dd>{fmt(d.merchants)}</dd></div>
          </dl>
        </div>
        <div className="riskbar" role="img" aria-label={`Лёгкий ${share(d.safe)}, Простой ${share(d.review)}, Подозрительный ${share(d.suspicious)}`}>
          <span style={{ flex: Math.max(pct(d.safe), 0.5), background: COLORS.low }} />
          <span style={{ flex: Math.max(pct(d.review), 0.8), background: COLORS.review, animationDelay: "120ms" }} />
          <span style={{ flex: Math.max(pct(d.suspicious), 0.8), background: COLORS.suspicious, animationDelay: "240ms" }} />
        </div>
        <div className="riskbar-legend">
          <span><i className="dot" style={{ background: COLORS.low }} />Лёгкий <b>{fmt(d.safe)}</b> · {share(d.safe)}</span>
          <span><i className="dot" style={{ background: COLORS.review }} />Простой (SMS/Push) <b>{fmt(d.review)}</b> · {share(d.review)}</span>
          <span><i className="dot" style={{ background: COLORS.suspicious }} />Подозрительный (блок) <b>{fmt(d.suspicious)}</b> · {share(d.suspicious)}</span>
        </div>
      </section>

      {/* Bento grid */}
      <div className="bento">
        <div className="span-3"><Kpi i={1} icon={Activity} label="Всего транзакций" value={d.total_tx} ticker hint={`отказов (failed): ${fmt(d.failed_tx)}`} /></div>
        <div className="span-3"><Kpi i={2} icon={Wallet} label="Сумма операций" value={short(d.total_amount)} hint="сум, с комиссией" /></div>
        <div className="span-3"><Kpi i={3} icon={ShieldAlert} label="Сумма подозрительных" value={short(d.suspicious_amount)} hint={`${fmt((100 * d.suspicious_amount) / d.total_amount, 1)}% объёма`} accent="var(--danger)" /></div>
        <div className="span-3">
          <Link to="/alerts" style={{ textDecoration: "none", color: "inherit", display: "block" }}>
            <Kpi i={4} icon={Bell} label="Активные уведомления" value={d.active_alerts} ticker hint="ожидают обработки — открыть центр" accent="var(--accent)" />
          </Link>
        </div>

      </div>
      <Suspense fallback={<div className="bento mt"><div className="span-8"><Skeleton h={330} r={12} /></div><div className="span-4"><Skeleton h={330} r={12} /></div></div>}>
        <div className="bento mt"><DashboardCharts d={d} nav={nav} /></div>
      </Suspense>
    </>
  );
}
