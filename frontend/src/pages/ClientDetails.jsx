import { Link, useNavigate, useParams } from "react-router-dom";
import { ResponsiveContainer, ComposedChart, Bar, Line, XAxis, YAxis, Tooltip, CartesianGrid, Legend, BarChart } from "recharts";
import { ArrowLeft, Share2, User } from "lucide-react";
import { api } from "../services/api";
import { Card, Kpi, Level, Score, Loading, ErrorBox, useApi, fmt, money, dt, short, COLORS, tooltipStyle } from "../components/ui";

const ax = { fontSize: 11, fill: "var(--muted)" };

export function Activity({ data }) {
  return (
    <ResponsiveContainer width="100%" height={240}>
      <ComposedChart data={data}>
        <CartesianGrid stroke="var(--line)" vertical={false} />
        <XAxis dataKey="date" tick={ax} tickFormatter={(v) => v.slice(5)} minTickGap={20} />
        <YAxis yAxisId="l" tick={ax} width={52} tickFormatter={short} />
        <YAxis yAxisId="r" orientation="right" tick={ax} width={30} />
        <Tooltip {...tooltipStyle} formatter={(v, n) => (n === "Сумма" ? money(v) : v)} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <Bar yAxisId="l" dataKey="amount" name="Сумма" fill={COLORS.primary} fillOpacity={0.5} />
        <Line yAxisId="r" type="monotone" dataKey="count" name="Операций" stroke="var(--muted)" dot={false} />
        <Line yAxisId="r" type="monotone" dataKey="suspicious" name="Подозрительных" stroke={COLORS.suspicious} strokeWidth={2} dot={{ r: 2 }} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

export function TxList({ items }) {
  const nav = useNavigate();
  return (
    <div className="tablewrap" style={{ maxHeight: 420, overflowY: "auto" }}>
      <table className="t">
        <thead><tr><th>ID</th><th>Время</th><th>Отправитель → получатель</th><th className="num">Сумма</th><th>Тип</th><th>Статус</th><th>Риск</th><th>Уровень</th></tr></thead>
        <tbody>{items.map((t) => (
          <tr key={t.transaction_id} className="click" onClick={() => nav(`/transactions/${t.transaction_id}`)}>
            <td className="mono">{t.transaction_id}</td><td>{dt(t.timestamp)}</td><td className="mono">{t.client_id} → {t.cp}</td>
            <td className="num">{fmt(t.amount)}</td><td>{t.type}</td><td>{t.status}</td><td><Score value={t.risk_score} /></td><td><Level level={t.risk_level} /></td>
          </tr>))}
        </tbody>
      </table>
    </div>
  );
}

export default function ClientDetails() {
  const { id } = useParams();
  const { data: d, error, loading } = useApi(() => api.client(id), [id]);
  if (loading && !d) return <Loading />;
  if (error) return <ErrorBox error={error} />;
  const p = d.profile;
  return (
    <>
      <div className="row" style={{ marginBottom: 14 }}>
        <Link className="btn" to="/clients"><ArrowLeft size={14} /> Клиенты</Link>
        <User size={18} /><h2 style={{ margin: 0, fontSize: 18 }} className="mono">{p.client_id}</h2>
        <Level level={p.client_risk} />
        <span style={{ flex: 1 }} />
        <Link className="btn" to={`/network?node=${p.client_id}`}><Share2 size={14} /> Граф связей</Link>
        <Link className="btn" to={`/transactions?client=${p.client_id}`}>Все операции</Link>
      </div>
      <div className="grid g4">
        <Kpi label="Дата регистрации" value={dt(p.registration_date).slice(0, 10)} hint={`активность: ${dt(p.first_tx).slice(0, 10)} — ${dt(p.last_tx).slice(0, 10)}`} />
        <Kpi label="Операций" value={fmt(p.tx_count)} hint={`отказов: ${fmt(p.failed)} · ночью: ${fmt(p.night_share * 100)}%`} />
        <Kpi label="Общая сумма" value={short(p.total_amount)} hint={`средняя ${fmt(p.avg_amount)} · медиана ${fmt(p.median_amount)}`} />
        <Kpi label="Подозрительных операций" value={fmt(p.suspicious)} hint={`на проверку: ${fmt(p.review_ops)} · макс. риск ${fmt(p.max_risk, 1)}`} accent={p.suspicious ? COLORS.suspicious : COLORS.low} />
        <Kpi label="Уникальных получателей" value={fmt(p.unique_recipients)} hint={`магазинов: ${fmt(p.unique_merchants)}`} />
        <Kpi label="Доля P2P" value={`${fmt((p.p2p_share || 0) * 100)}%`} />
        <Kpi label="Входящие переводы" value={fmt(p.incoming_tx)} hint={`от ${fmt(p.incoming_senders)} отправителей · ${short(p.incoming_amount)} сум`} />
        <Kpi label="Входящих подозрительных" value={fmt(p.incoming_suspicious)} hint="признак «дропа», если много" accent={p.incoming_suspicious > 2 ? COLORS.suspicious : undefined} />
      </div>
      <div className="grid g-21 mt">
        <Card title="История финансовой активности" sub="по дням"><Activity data={d.activity} /></Card>
        <Card title="Обычное время активности" sub="операций по часам">
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={d.hours}><XAxis dataKey="hour" tick={ax} /><YAxis tick={ax} width={28} /><Tooltip {...tooltipStyle} />
              <Bar dataKey="count" name="Операций" fill={COLORS.primary} radius={[3, 3, 0, 0]} /></BarChart>
          </ResponsiveContainer>
        </Card>
      </div>
      <Card className="mt" title="Операции клиента" sub="сортировка по риску" bodyClass=""><TxList items={d.transactions} /></Card>
      {d.incoming.length > 0 && <Card className="mt" title="Входящие переводы клиенту" bodyClass=""><TxList items={d.incoming} /></Card>}
    </>
  );
}
