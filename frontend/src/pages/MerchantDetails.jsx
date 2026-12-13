import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Store, Share2, AlertTriangle } from "lucide-react";
import { api } from "../services/api";
import { Card, Kpi, Level, Loading, ErrorBox, useApi, fmt, dt, short, COLORS } from "../components/ui";
import { Activity, TxList } from "./ClientDetails";

export default function MerchantDetails() {
  const { id } = useParams();
  const { data: d, error, loading } = useApi(() => api.merchant(id), [id]);
  if (loading && !d) return <Loading />;
  if (error) return <ErrorBox error={error} />;
  const p = d.profile;
  return (
    <>
      <div className="row" style={{ marginBottom: 14 }}>
        <Link className="btn" to="/merchants"><ArrowLeft size={14} /> Магазины</Link>
        <Store size={18} /><h2 style={{ margin: 0, fontSize: 18 }} className="mono">{p.merchant_id}</h2>
        <Level level={p.merchant_risk} />
        <span style={{ flex: 1 }} />
        <Link className="btn" to={`/network?node=${p.merchant_id}`}><Share2 size={14} /> Граф связей</Link>
      </div>
      <div className="grid g4">
        <Kpi label="Категория" value={p.merchant_category ?? "—"} hint={p.latitude ? `${fmt(p.latitude, 4)}, ${fmt(p.longitude, 4)}` : "без физической точки"} />
        <Kpi label="Подключён" value={dt(p.registration_date).slice(0, 10)} hint={`платежи: ${dt(p.first_tx).slice(0, 10)} — ${dt(p.last_tx).slice(0, 10)}`} />
        <Kpi label="Клиентов / платежей" value={`${fmt(p.clients)} / ${fmt(p.tx_count)}`} hint={`средний чек ${fmt(p.avg_amount)} сум`} />
        <Kpi label="Объём / подозрительных" value={short(p.volume)} hint={`${fmt(p.suspicious)} подозрительных платежей`} accent={p.suspicious ? COLORS.suspicious : COLORS.low} />
      </div>
      <div className="grid g-21 mt">
        <Card title="История активности"><Activity data={d.activity} /></Card>
        <Card title="Обнаруженные аномалии" icon={AlertTriangle}>
          {d.anomalies.length ? d.anomalies.map((a) => <div className="reason" key={a}><AlertTriangle size={14} color="var(--amber)" /> {a}</div>)
            : <div className="muted">Аномалий в деятельности магазина не обнаружено</div>}
          <div className="muted" style={{ fontSize: 12, marginTop: 14 }}>Крупнейшие клиенты</div>
          {d.top_clients.map((c) => (
            <div className="reason" key={c.client_id}><Link className="mono" to={`/clients/${c.client_id}`}>{c.client_id}</Link>
              <span className="muted">{c.n} опер.</span><span className="w" style={{ color: "var(--text)" }}>{short(c.amount)}</span></div>
          ))}
        </Card>
      </div>
      <Card className="mt" title="Платежи магазину" sub="сортировка по риску" bodyClass=""><TxList items={d.transactions} /></Card>
    </>
  );
}
