import { useState } from "react";
import { Link } from "react-router-dom";
import { Bot, Sparkles, Loader2, MessageSquareWarning } from "lucide-react";
import { api } from "../services/api";
import { Card, Level, Score, Loading, ErrorBox, useApi, fmt, dt } from "../components/ui";

const STATUS = {
  confirmed_pattern: ["b-suspicious", "Схема подтверждена моделью"],
  needs_review: ["b-review", "Требует расследования"],
  no_match: ["b-muted", "Операций не найдено"],
};

function ComplaintCard({ c }) {
  const [ai, setAi] = useState(c.ai);
  const [busy, setBusy] = useState(false);
  const run = async () => { setBusy(true); try { setAi(await api.complaintAI(c.complaint_id)); } finally { setBusy(false); } };
  const st = STATUS[c.status];
  return (
    <Card title={`${c.complaint_id} · ${c.client_id}`} icon={MessageSquareWarning} sub={`обращение от ${c.complaint_date}`}
          right={<span className={`badge ${st[0]}`}>{st[1]}</span>}>
      <blockquote style={{ margin: "0 0 12px", padding: "10px 14px", borderLeft: "3px solid var(--primary)", background: "var(--panel-2)", borderRadius: 6 }}>{c.text}</blockquote>
      <div className="row wrap" style={{ marginBottom: 8 }}>
        <span className="muted" style={{ fontSize: 12 }}>Обнаруженные особенности:</span>
        {c.schemes.map((s) => <span className="chip" key={s.code} title={s.code}>{s.description}</span>)}
      </div>
      <div className="muted" style={{ fontSize: 12.5, marginBottom: 8 }}>
        Операций клиента: {fmt(c.client_tx_total)} · за 30 дней до жалобы: {fmt(c.window_tx)} · медианная сумма {fmt(c.client_median_amount)} сум ·
        модель пометила <b style={{ color: "var(--red)" }}>{c.found_by_model}</b> из {c.related.length} вероятных связанных операций
      </div>
      {c.related.length > 0 && (
        <div className="tablewrap" style={{ maxHeight: 230, overflowY: "auto", border: "1px solid var(--line)", borderRadius: 8 }}>
          <table className="t">
            <thead><tr><th>Операция</th><th>Время</th><th>Контрагент</th><th className="num">Сумма</th><th>Тип</th><th>Статус</th><th>Риск</th><th>Уровень</th></tr></thead>
            <tbody>{c.related.map((r) => (
              <tr key={r.transaction_id}>
                <td className="mono"><Link to={`/transactions/${r.transaction_id}`}>{r.transaction_id}</Link></td><td>{dt(r.timestamp)}</td>
                <td className="mono">{r.counterparty}</td><td className="num">{fmt(r.amount)}</td><td>{r.type}</td><td>{r.status}</td>
                <td><Score value={r.risk_score} /></td><td><Level level={r.risk_level || (r.is_fraud ? "suspicious" : "review")} /></td>
              </tr>))}</tbody>
          </table>
        </div>
      )}
      <div className="ai-box mt">
        <div className="row">
          <Bot size={16} color="var(--primary)" /><b>Анализ искусственным интеллектом</b>
          {ai && <span className={`badge ${ai.source === "ai" ? "b-info" : "b-muted"}`}>{ai.source === "ai" ? "AI API" : "локально"}</span>}
          <span style={{ flex: 1 }} />
          <button className="btn sm primary" onClick={run} disabled={busy}>{busy ? <Loader2 size={13} className="spin" /> : <Sparkles size={13} />} Анализировать</button>
        </div>
        {ai ? (
          <>
            <p><b>Схема:</b> {ai.scheme}</p>
            <p>{ai.summary}</p>
            {ai.likely_fraud_transactions?.length > 0 && <p className="mono" style={{ fontSize: 12 }}>Вероятно мошеннические: {ai.likely_fraud_transactions.join(", ")}</p>}
            {ai.features?.length > 0 && <div>{ai.features.map((f) => <span className="chip" key={f}>{f}</span>)}</div>}
          </>
        ) : <p className="muted">Нажмите «Анализировать», чтобы получить разбор обращения.</p>}
      </div>
    </Card>
  );
}

export default function Complaints() {
  const { data, error, loading } = useApi(() => api.complaints(), []);
  if (loading && !data) return <Loading />;
  if (error) return <ErrorBox error={error} />;
  const found = data.items.filter((c) => c.found_by_model > 0).length;
  return (
    <>
      <div className="notice" style={{ background: "var(--primary-soft)", marginBottom: 16 }}>
        Жалобы — дополнительный источник информации, а не разметка: для каждой найдены операции клиента с повышенным риском за 30 дней до обращения.
        Модель независимо пометила операции по {found} из {data.items.length} жалоб. Идентификаторы из жалоб в алгоритме не используются.
      </div>
      <div className="grid g2">{data.items.map((c) => <ComplaintCard key={c.complaint_id} c={c} />)}</div>
    </>
  );
}
