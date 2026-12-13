import { useNavigate } from "react-router-dom";
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, CartesianGrid, BarChart, Bar, PieChart, Pie, Cell, LineChart, Line, Legend } from "recharts";
import { Activity, ShieldCheck, ShieldAlert, ShieldQuestion, Wallet, Users, Store, Bell, Server, Bot, Flag, Clock, AlertTriangle, FileCheck2, Share2 } from "lucide-react";
import { api } from "../services/api";
import { Card, Kpi, Loading, ErrorBox, useApi, fmt, short, COLORS, tooltipStyle, dt } from "../components/ui";

const ax = { fontSize: 11, fill: "var(--muted)" };

export default function Dashboard() {
  const { data: d, error, loading } = useApi(() => api.dashboard(), []);
  const nav = useNavigate();
  if (loading && !d) return <Loading text="Загружаю результаты анализа…" />;
  if (error) return <ErrorBox error={error} />;
  const pie = [
    { name: "Лёгкий", key: "low", value: d.safe },
    { name: "Простой", key: "review", value: d.review },
    { name: "Подозрительный", key: "suspicious", value: d.suspicious },
  ];
  const share = (x) => `${fmt((100 * x) / d.total_tx, 2)}%`;
  return (
    <>
      <div className="grid g4">
        <Kpi icon={Activity} label="Всего транзакций" value={fmt(d.total_tx)} hint={`${dt(d.period.from).slice(0, 10)} — ${dt(d.period.to).slice(0, 10)}`} accent={COLORS.primary} />
        <Kpi icon={ShieldCheck} label="Безопасные (Лёгкий)" value={fmt(d.safe)} hint={share(d.safe)} accent={COLORS.low} />
        <Kpi icon={ShieldQuestion} label="Требуют проверки (Простой)" value={fmt(d.review)} hint={`${share(d.review)} · SMS/Push`} accent={COLORS.review} />
        <Kpi icon={ShieldAlert} label="Подозрительные (блок)" value={fmt(d.suspicious)} hint={`${share(d.suspicious)} · is_fraud = 1`} accent={COLORS.suspicious} />
        <Kpi icon={Wallet} label="Сумма операций" value={short(d.total_amount)} hint="сум, с комиссией" />
        <Kpi icon={AlertTriangle} label="Сумма подозрительных" value={short(d.suspicious_amount)} hint={`${fmt((100 * d.suspicious_amount) / d.total_amount, 1)}% объёма`} accent={COLORS.suspicious} />
        <Kpi icon={Users} label="Клиенты" value={fmt(d.clients)} hint={`с подозрит. операциями: ${fmt(d.clients_flagged)}`} />
        <Kpi icon={Store} label="Магазины" value={fmt(d.merchants)} hint={`отказов (failed): ${fmt(d.failed_tx)}`} />
      </div>

      <div className="grid g4 mt">
        <Kpi icon={Bell} label="Активные уведомления" value={fmt(d.active_alerts)} hint="ожидают обработки" accent={COLORS.suspicious} />
        <Kpi icon={Server} label="Статус системы" value={d.job?.running ? "Анализ…" : "Работает"} hint={d.job?.running ? `${d.job.message} ${d.job.progress}%` : `анализ за ${d.elapsed_s ?? "—"} с`} accent={COLORS.low} />
        <Kpi icon={Bot} label="AI API" value={d.ai?.configured ? "Подключён" : "Резервный режим"} hint={d.ai?.configured ? `${d.ai.model} · вызовов ${d.ai.calls}` : "объяснения строятся локально"} accent={d.ai?.configured ? COLORS.low : COLORS.review} />
        <Kpi icon={Flag} label="Этап хакатона" value={`Этап ${d.stage}`} hint={`Пороги: проверка ≥ ${d.thresholds.review}, блок ≥ ${d.thresholds.fraud}`} />
      </div>

      <div className="grid g-21 mt">
        <Card title="Операции по дням" sub="по уровням риска" icon={Activity}>
          <ResponsiveContainer width="100%" height={260}>
            <AreaChart data={d.by_day}>
              <CartesianGrid stroke="var(--line)" vertical={false} />
              <XAxis dataKey="date" tick={ax} tickFormatter={(v) => v.slice(5)} minTickGap={24} />
              <YAxis tick={ax} width={44} />
              <Tooltip {...tooltipStyle} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Area type="monotone" dataKey="low" name="Лёгкий" stackId="1" stroke={COLORS.low} fill={COLORS.low} fillOpacity={0.18} />
              <Area type="monotone" dataKey="review" name="Простой" stackId="1" stroke={COLORS.review} fill={COLORS.review} fillOpacity={0.35} />
              <Area type="monotone" dataKey="suspicious" name="Подозрительный" stackId="1" stroke={COLORS.suspicious} fill={COLORS.suspicious} fillOpacity={0.5} />
            </AreaChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Распределение по уровням риска" icon={ShieldCheck}>
          <ResponsiveContainer width="100%" height={260}>
            <PieChart>
              <Pie data={pie} dataKey="value" nameKey="name" innerRadius={62} outerRadius={96} paddingAngle={2}
                   onClick={(e) => nav(`/transactions?level=${e.key}`)} style={{ cursor: "pointer" }}>
                {pie.map((p) => <Cell key={p.key} fill={COLORS[p.key]} />)}
              </Pie>
              <Tooltip {...tooltipStyle} formatter={(v) => fmt(v)} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
            </PieChart>
          </ResponsiveContainer>
        </Card>
      </div>

      <div className="grid g2 mt">
        <Card title="Динамика подозрительной активности" sub="количество и сумма заблокированных операций" icon={ShieldAlert}>
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={d.by_day}>
              <CartesianGrid stroke="var(--line)" vertical={false} />
              <XAxis dataKey="date" tick={ax} tickFormatter={(v) => v.slice(5)} minTickGap={24} />
              <YAxis yAxisId="l" tick={ax} width={36} />
              <YAxis yAxisId="r" orientation="right" tick={ax} width={52} tickFormatter={short} />
              <Tooltip {...tooltipStyle} formatter={(v, n) => (n === "Сумма, сум" ? fmt(v) : v)} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line yAxisId="l" type="monotone" dataKey="suspicious" name="Операций" stroke={COLORS.suspicious} dot={false} strokeWidth={2} />
              <Line yAxisId="r" type="monotone" dataKey="suspicious_amount" name="Сумма, сум" stroke={COLORS.primary} dot={false} strokeWidth={1.5} strokeDasharray="4 3" />
            </LineChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Распределение Risk Score" sub="лог-шкала" icon={Activity}>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={d.risk_hist}>
              <CartesianGrid stroke="var(--line)" vertical={false} />
              <XAxis dataKey="bin" tick={ax} interval={1} />
              <YAxis tick={ax} scale="log" domain={[1, "auto"]} allowDataOverflow width={44} tickFormatter={short} />
              <Tooltip {...tooltipStyle} formatter={(v) => fmt(v)} />
              <Bar dataKey="count" name="Операций" radius={[3, 3, 0, 0]}>
                {d.risk_hist.map((b) => <Cell key={b.bin} fill={b.from >= d.thresholds.fraud ? COLORS.suspicious : b.from >= d.thresholds.review ? COLORS.review : COLORS.low} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </Card>
      </div>

      <div className="grid g2 mt">
        <Card title="Операции по времени суток" icon={Clock}>
          <ResponsiveContainer width="100%" height={230}>
            <BarChart data={d.by_hour}>
              <CartesianGrid stroke="var(--line)" vertical={false} />
              <XAxis dataKey="hour" tick={ax} />
              <YAxis yAxisId="l" tick={ax} width={44} tickFormatter={short} />
              <YAxis yAxisId="r" orientation="right" tick={ax} width={36} />
              <Tooltip {...tooltipStyle} formatter={(v) => fmt(v)} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar yAxisId="l" dataKey="low" name="Все (лёгкий)" fill={COLORS.primary} fillOpacity={0.35} />
              <Bar yAxisId="r" dataKey="suspicious" name="Подозрительные (правая ось)" fill={COLORS.suspicious} />
            </BarChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Операции по типам" icon={ArrowIcon}>
          <ResponsiveContainer width="100%" height={230}>
            <BarChart data={d.by_type} layout="vertical">
              <CartesianGrid stroke="var(--line)" horizontal={false} />
              <XAxis type="number" tick={ax} tickFormatter={short} />
              <YAxis type="category" dataKey="type" tick={ax} width={70} tickFormatter={(t) => (t === "p2p" ? "P2P-перевод" : "Оплата")} />
              <Tooltip {...tooltipStyle} formatter={(v) => fmt(v)} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="low" name="Лёгкий" stackId="a" fill={COLORS.low} />
              <Bar dataKey="review" name="Простой" stackId="a" fill={COLORS.review} />
              <Bar dataKey="suspicious" name="Подозрительный" stackId="a" fill={COLORS.suspicious} />
            </BarChart>
          </ResponsiveContainer>
        </Card>
      </div>

      <div className="grid g-21 mt">
        <Card title="Наиболее значимые обнаруженные аномалии" sub="сигналы, сработавшие в подозрительных операциях" icon={AlertTriangle} bodyClass="card-b">
          <ResponsiveContainer width="100%" height={330}>
            <BarChart data={d.anomalies.filter((a) => a.count > 0)} layout="vertical" margin={{ left: 10 }}>
              <CartesianGrid stroke="var(--line)" horizontal={false} />
              <XAxis type="number" tick={ax} />
              <YAxis type="category" dataKey="description" tick={{ ...ax, fontSize: 10.5 }} width={290} />
              <Tooltip {...tooltipStyle} formatter={(v) => fmt(v)} />
              <Bar dataKey="count" name="Операций" fill={COLORS.suspicious} radius={[0, 3, 3, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Итоговый CSV" icon={FileCheck2}>
          <dl className="kv">
            <dt>Файл</dt><dd className="mono">{d.submission}</dd>
            <dt>Строк</dt><dd>{fmt(d.check?.rows)}</dd>
            <dt>is_fraud = 1</dt><dd>{fmt(d.check?.fraud)}</dd>
            <dt>Столбцы</dt><dd>{d.check?.columns_ok ? "✓ transaction_id,is_fraud" : "✗"}</dd>
            <dt>Все ID на месте</dt><dd>{d.check?.all_ids_present ? "✓" : "✗"}</dd>
            <dt>Пропуски / дубли</dt><dd>{d.check?.no_missing && d.check?.no_duplicates ? "✓ нет" : "✗"}</dd>
            <dt>Последний анализ</dt><dd>{dt(d.last_analysis)}</dd>
            <dt>Групп в графе</dt><dd><a href="/network">{fmt(d.rings)} <Share2 size={12} /></a></dd>
          </dl>
          <div className="row mt">
            <a className="btn primary" href={api.exportUrl()}>Скачать CSV</a>
            <span className={`badge ${d.check?.valid ? "b-low" : "b-suspicious"}`}>{d.check?.valid ? "Формат корректен" : "Ошибка формата"}</span>
          </div>
        </Card>
      </div>
    </>
  );
}

function ArrowIcon(p) {
  return <Activity {...p} />;
}
