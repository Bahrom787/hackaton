import { useState } from "react";
import { useNavigate, useParams, Link } from "react-router-dom";
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, Cell } from "recharts";
import { ArrowLeft, Bot, CheckCircle2, XCircle, Search, Sparkles, Smartphone, User, Store, Loader2, ListChecks } from "lucide-react";
import { api } from "../services/api";
import { Card, Level, Score, Loading, ErrorBox, useApi, useToast, fmt, money, dt, COLORS, tooltipStyle } from "../components/ui";

const REVIEW_LABEL = { confirm: "Подтверждена (легитимна)", reject: "Отклонена / заблокирована", escalate: "На дополнительной проверке" };

function TxTable({ items, current }) {
  const nav = useNavigate();
  return (
    <div className="tablewrap" style={{ maxHeight: 320, overflowY: "auto" }}>
      <table className="t">
        <thead><tr><th>ID</th><th>Время</th><th>Отправитель → получатель</th><th className="num">Сумма</th><th>Тип</th><th>Статус</th><th>Риск</th><th>Уровень</th></tr></thead>
        <tbody>
          {items.map((t) => (
            <tr key={t.transaction_id} className="click" onClick={() => nav(`/transactions/${t.transaction_id}`)}
                style={t.transaction_id === current ? { outline: "2px solid var(--primary)", outlineOffset: -2 } : undefined}>
              <td className="mono">{t.transaction_id}</td><td>{dt(t.timestamp)}</td><td className="mono">{t.client_id} → {t.cp}</td>
              <td className="num">{fmt(t.amount)}</td><td>{t.type}</td><td>{t.status}</td><td><Score value={t.risk_score} /></td><td><Level level={t.risk_level} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function TransactionDetails() {
  const { id } = useParams();
  const { data: d, error, loading, setData, reload } = useApi(() => api.transaction(id), [id]);
  const [ai, setAi] = useState(false);
  const [busy, setBusy] = useState("");
  const toast = useToast();
  if (loading && !d) return <Loading rows={10} />;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  const t = d.transaction;
  const ex = d.explanation;

  const askAI = async () => {
    setAi(true);
    try {
      const e = await api.explain(id); setData({ ...d, explanation: e });
      toast.success(e.source === "ai" ? "Объяснение получено от AI" : "AI недоступен — объяснение построено локально");
    } catch (e) { toast.error("Не удалось получить объяснение", e.message); } finally { setAi(false); }
  };
  const review = async (decision) => {
    setBusy(decision);
    try {
      const r = await api.review(id, decision);
      setData({ ...d, review: r.review });
      toast.success(r.label, `Операция ${id}`);
    } catch (e) { toast.error("Не удалось сохранить решение", e.message); } finally { setBusy(""); }
  };
  const click = async () => {
    setBusy("click");
    try {
      await api.simulate({ transaction_id: id });
      toast.info("Оповещение отправлено в Click", "Окно демо-приложения — в правом нижнем углу");
    } catch (e) { toast.error("Не удалось отправить оповещение", e.message); } finally { setBusy(""); }
  };

  return (
    <>
      <div className="row wrap" style={{ marginBottom: 20 }}>
        <Link className="btn" to="/transactions"><ArrowLeft size={14} /> К списку</Link>
        <h2 style={{ fontSize: "var(--fs-xl)" }} className="mono">{t.transaction_id}</h2>
        <Level level={t.risk_level} />
        <span className="badge b-muted">is_fraud = {t.is_fraud}</span>
        <span style={{ flex: 1 }} />
        <button className="btn green" data-loading={busy === "confirm"} onClick={() => review("confirm")}><CheckCircle2 size={14} /> Подтвердить</button>
        <button className="btn red" data-loading={busy === "reject"} onClick={() => review("reject")}><XCircle size={14} /> Отклонить</button>
        <button className="btn amber" data-loading={busy === "escalate"} onClick={() => review("escalate")}><Search size={14} /> На доп. проверку</button>
        <button className="btn primary" data-loading={busy === "click"} onClick={click}><Smartphone size={14} /> Отправить в Click</button>
      </div>

      <div className="grid g3">
        <Card title="Операция">
          <dl className="kv">
            <dt>Дата и время</dt><dd>{dt(t.timestamp)}</dd>
            <dt>Сумма</dt><dd style={{ fontSize: 18 }}>{money(t.amount)}</dd>
            <dt>Тип</dt><dd>{t.type === "p2p" ? "P2P-перевод" : "Оплата магазину/сервису"}</dd>
            <dt>Статус</dt><dd>{t.status}</dd>
            <dt>Отправитель</dt><dd><Link to={`/clients/${t.client_id}`}>{t.client_id}</Link></dd>
            <dt>Получатель</dt><dd>{t.type === "p2p" ? <Link to={`/clients/${t.cp}`}>{t.cp}</Link> : <Link to={`/merchants/${t.cp}`}>{t.cp}</Link>}</dd>
            <dt>Операций клиента за 1 ч / 24 ч</dt><dd>{t.n_1h} / {t.n_24h}</dd>
            <dt>Статус проверки</dt><dd>{d.review ? <span className="badge b-info">{REVIEW_LABEL[d.review.decision] || d.review.decision}</span> : <span className="muted">не проверялась</span>}</dd>
          </dl>
        </Card>
        <Card title="Оценка риска">
          <div className="row" style={{ alignItems: "baseline", gap: 8 }}>
            <span style={{ fontSize: 44, fontWeight: 750, color: t.risk_score >= 50 ? COLORS.suspicious : t.risk_score >= 30 ? COLORS.review : COLORS.low }}>{fmt(t.risk_score, 1)}</span>
            <span className="muted">/ 100 · сигналов: {t.n_signals}</span>
          </div>
          <div className="progress" style={{ margin: "8px 0 14px" }}><i style={{ width: `${t.risk_score}%`, background: t.risk_score >= 50 ? COLORS.suspicious : t.risk_score >= 30 ? COLORS.review : COLORS.low }} /></div>
          <div className="muted" style={{ fontSize: 12, marginBottom: 4 }}>Рекомендуемое действие</div>
          <b>{d.recommended_action}</b>
          <div className="muted" style={{ fontSize: 12, margin: "12px 0 4px" }}>Обнаруженные аномалии</div>
          {d.reasons.length ? d.reasons.map((r) => (
            <div className="reason" key={r.code}><ListChecks size={14} color="var(--red)" /> <span>{r.description}</span><span className="w">+{fmt(r.weight, 1)}</span></div>
          )) : <div className="muted">Существенных отклонений нет</div>}
        </Card>
        <Card title="Объяснение искусственного интеллекта" icon={Bot} right={<button className="btn sm primary" onClick={askAI} disabled={ai}>{ai ? <Loader2 size={13} className="spin" /> : <Sparkles size={13} />} Запросить AI</button>}>
          <div className="ai-box">
            <div className="row" style={{ gap: 6 }}>
              <span className={`badge ${ex.source === "ai" ? "b-info" : "b-muted"}`}>{ex.source === "ai" ? "AI API" : "локальные правила (резерв)"}</span>
              <span className="muted" style={{ fontSize: 12 }}>уверенность {fmt(ex.confidence * 100)}%</span>
            </div>
            <p>{ex.explanation}</p>
            <p className="muted" style={{ fontSize: 12.5 }}>Рекомендация: <b style={{ color: "var(--text)" }}>{ex.recommended_action}</b></p>
            <div>{(ex.detected_anomalies || []).map((a) => <span className="chip mono" key={a}>{a}</span>)}</div>
          </div>
          <div className="muted" style={{ fontSize: 11.5, marginTop: 8 }}>AI получает только фактические признаки операции и не может изменить Risk Score и уровень риска.</div>
        </Card>
      </div>

      <div className="grid g2 mt">
        <Card title="Сравнение с обычным поведением клиента">
          <div className="tablewrap"><table className="t">
            <thead><tr><th>Показатель</th><th className="num">Эта операция</th><th className="num">Норма клиента</th><th>Вывод</th></tr></thead>
            <tbody>{d.comparison.map((c) => (
              <tr key={c.metric}><td>{c.metric}</td><td className="num"><b>{typeof c.value === "number" ? fmt(c.value) : c.value}</b></td>
                <td className="num" style={{ whiteSpace: "normal" }}>{typeof c.usual === "number" ? fmt(c.usual, c.usual < 10 ? 2 : 0) : c.usual}</td><td className="muted" style={{ whiteSpace: "normal" }}>{c.note}</td></tr>
            ))}</tbody>
          </table></div>
        </Card>
        <Card title="Вклад компонентов в Risk Score" sub="правила · Isolation Forest · граф">
          <ResponsiveContainer width="100%" height={250}>
            <BarChart data={d.components.filter((c) => c.contribution > 0.05)} layout="vertical" margin={{ left: 4 }}>
              <XAxis type="number" tick={{ fontSize: 11, fill: "var(--muted)" }} />
              <YAxis type="category" dataKey="description" width={250} tick={{ fontSize: 10.5, fill: "var(--muted)" }} />
              <Tooltip {...tooltipStyle} formatter={(v, n, p) => [`${v} (сигнал ${p.payload.value}, вес ${p.payload.weight})`, "вклад"]} />
              <Bar dataKey="contribution" radius={[0, 3, 3, 0]}>{d.components.filter((c) => c.contribution > 0.05).map((c) => <Cell key={c.code} fill={c.value >= 0.5 ? COLORS.suspicious : COLORS.review} />)}</Bar>
            </BarChart>
          </ResponsiveContainer>
        </Card>
      </div>

      <div className="grid g2 mt">
        <Card title="Отправитель" icon={User}>
          <dl className="kv">
            <dt>Клиент</dt><dd><Link to={`/clients/${d.sender.client_id}`}>{d.sender.client_id}</Link></dd>
            <dt>Дата регистрации</dt><dd>{dt(d.sender.registration_date)}</dd>
            <dt>Операций всего</dt><dd>{fmt(d.sender.tx_count)}</dd>
            <dt>Медианная сумма</dt><dd>{money(d.sender.median_amount_success)}</dd>
            <dt>Подозрительных операций</dt><dd>{fmt(d.sender.suspicious)}</dd>
            <dt>Доля P2P</dt><dd>{fmt((d.sender.p2p_share || 0) * 100)}%</dd>
          </dl>
        </Card>
        <Card title={d.recipient.kind === "merchant" ? "Магазин / сервис" : "Получатель перевода"} icon={d.recipient.kind === "merchant" ? Store : User}>
          {d.recipient.kind === "merchant" ? (
            <dl className="kv">
              <dt>Магазин</dt><dd><Link to={`/merchants/${d.recipient.merchant_id}`}>{d.recipient.merchant_id}</Link></dd>
              <dt>Категория</dt><dd>{d.recipient.merchant_category ?? "—"}</dd>
              <dt>Подключён</dt><dd>{dt(d.recipient.registration_date)}</dd>
              <dt>Клиентов / платежей</dt><dd>{fmt(d.recipient.clients)} / {fmt(d.recipient.tx_count)}</dd>
              <dt>Подозрительных платежей</dt><dd>{fmt(d.recipient.suspicious)}</dd>
              <dt>Координаты</dt><dd>{d.recipient.latitude ? `${fmt(d.recipient.latitude, 4)}, ${fmt(d.recipient.longitude, 4)}` : "нет физической точки"}</dd>
            </dl>
          ) : (
            <dl className="kv">
              <dt>Клиент</dt><dd><Link to={`/clients/${d.recipient.client_id}`}>{d.recipient.client_id}</Link></dd>
              <dt>Дата регистрации</dt><dd>{dt(d.recipient.registration_date)}</dd>
              <dt>Входящих переводов</dt><dd>{fmt(d.recipient.incoming_tx)} от {fmt(d.recipient.incoming_senders)} отправителей</dd>
              <dt>Из них подозрительных</dt><dd>{fmt(d.recipient.incoming_suspicious)}</dd>
              <dt>Собственных операций</dt><dd>{fmt(d.recipient.tx_count)}</dd>
              <dt>Граф</dt><dd><Link to={`/network?node=${d.recipient.client_id}`}>Открыть связи →</Link></dd>
            </dl>
          )}
        </Card>
      </div>

      <Card className="mt" title="История связанных операций" sub="операции клиента ±3 дня" bodyClass=""><TxTable items={d.related} current={t.transaction_id} /></Card>
      <Card className="mt" title="Операции с тем же контрагентом" sub="наибольший риск" bodyClass=""><TxTable items={d.same_counterparty} current={t.transaction_id} /></Card>
    </>
  );
}
