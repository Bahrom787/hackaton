import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Bell, Eye, Check, CheckCheck, Smartphone, Play, Pause } from "lucide-react";
import { api } from "../services/api";
import { Card, Level, Score, Pager, Loading, ErrorBox, Empty, fmt, dt, useToast } from "../components/ui";

const ST = {
  new: ["b-suspicious", "Новое"], resolved: ["b-low", "Проверка завершена"],
  approved_by_client: ["b-low", "Клиент подтвердил"], blocked_fraud_confirmed: ["b-suspicious", "Блок: клиент не подтвердил"],
};

export default function Alerts() {
  const nav = useNavigate();
  const [status, setStatus] = useState("new");
  const [kind, setKind] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [auto, setAuto] = useState(false);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    api.alerts({ status, kind, page, size: 30 }).then((d) => { setData(d); setError(null); }).catch(setError);
  }, [status, kind, page, tick]);
  useEffect(() => {
    if (!auto) return;
    const t = setInterval(() => { api.simulate({ level: Math.random() < 0.65 ? "suspicious" : "review" }).then(() => setTick((x) => x + 1)); }, 9000);
    return () => clearInterval(t);
  }, [auto]);

  const toast = useToast();
  const act = async (id, body) => {
    try { await api.resolve(id, body); toast.success(body.read_only ? "Отмечено как прочитанное" : "Проверка завершена", `Уведомление #${id}`); setTick((x) => x + 1); }
    catch (e) { toast.error("Действие не выполнено", e.message); }
  };
  const sim = async (level) => {
    try { const n = await api.simulate({ level }); toast.info(level === "review" ? "Запрошено подтверждение по SMS" : "Оповещение о подозрительной операции", `${n.transaction_id} · ${fmt(n.amount)} сум`); setTick((x) => x + 1); }
    catch (e) { toast.error("Не удалось отправить оповещение", e.message); }
  };

  return (
    <>
      <Card bodyClass="">
        <div className="filters">
          <label className="f">Статус
            <select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
              <option value="">Все</option><option value="new">Новые</option><option value="resolved">Проверка завершена</option>
              <option value="approved_by_client">Подтверждены клиентом</option><option value="blocked_fraud_confirmed">Заблокированы</option>
            </select>
          </label>
          <label className="f">Источник
            <select value={kind} onChange={(e) => { setKind(e.target.value); setPage(1); }}>
              <option value="">Все</option><option value="batch">Пакетный анализ</option><option value="live">Онлайн (Click)</option>
            </select>
          </label>
          <span style={{ flex: 1 }} />
          <button className="btn primary" onClick={() => sim("suspicious")}><Smartphone size={14} /> Демо: подозрительная операция</button>
          <button className="btn amber" onClick={() => sim("review")}><Smartphone size={14} /> Демо: подтверждение SMS</button>
          <button className={`btn ${auto ? "primary" : ""}`} onClick={() => setAuto(!auto)}>{auto ? <Pause size={14} /> : <Play size={14} />} Поток операций</button>
        </div>
      </Card>
      <div className="notice mt" style={{ background: "var(--primary-soft)" }}>
        <Bell size={16} /> Уведомления создаются автоматически для каждой операции уровня «Подозрительный». Онлайн-уведомления передаются из backend во frontend (SSE) и показываются как push в демо-приложении Click. Всё — демонстрация, без подключения к банковской инфраструктуре.
      </div>
      <ErrorBox error={error} />
      <Card className="mt" bodyClass="" title="Центр уведомлений" icon={Bell} sub={data ? `активных: ${fmt(data.active)}` : ""}>
        {!data ? <Loading /> : (
          <>
            <div className="tablewrap">
              <table className="t">
                <thead><tr><th>#</th><th>Операция</th><th>Создано</th><th>Время операции</th><th className="num">Сумма</th><th>Риск</th><th>Уровень</th><th>Причина срабатывания</th><th>Рекомендуемое действие</th><th>Статус</th><th><span className="sr-only">Действия</span></th></tr></thead>
                <tbody>{data.items.map((a) => (
                  <tr key={a.id} style={{ fontWeight: a.is_read ? 400 : 600 }}>
                    <td>{a.id}{a.kind === "live" && <span className="badge b-info" style={{ marginLeft: 6 }}>live</span>}</td>
                    <td className="mono"><Link to={`/transactions/${a.transaction_id}`}>{a.transaction_id}</Link></td>
                    <td>{dt(a.created_at)}</td><td>{dt(a.tx_time)}</td><td className="num">{fmt(a.amount)}</td>
                    <td><Score value={a.risk_score} /></td><td><Level level={a.risk_level} /></td>
                    <td style={{ whiteSpace: "normal", minWidth: 240, fontSize: 12.5 }}>{a.reason}</td>
                    <td style={{ whiteSpace: "normal", minWidth: 170, fontSize: 12.5 }}>{a.action}</td>
                    <td><span className={`badge ${(ST[a.status] || ["b-muted"])[0]}`}>{(ST[a.status] || [a.status, a.status])[1]}</span></td>
                    <td>
                      <div className="row" style={{ gap: 4 }}>
                        <button className="btn sm" title="Открыть операцию" onClick={() => nav(`/transactions/${a.transaction_id}`)}><Eye size={13} /></button>
                        {!a.is_read && <button className="btn sm" title="Отметить прочитанным" onClick={() => act(a.id, { read_only: true })}><Check size={13} /></button>}
                        {a.status === "new" && <button className="btn sm" title="Завершить проверку" onClick={() => act(a.id, {})}><CheckCheck size={13} /></button>}
                      </div>
                    </td>
                  </tr>))}
                  {!data.items.length && <tr><td colSpan={11}><Empty title="Уведомлений нет" hint="Все проверки по выбранному фильтру завершены" /></td></tr>}
                </tbody>
              </table>
            </div>
            <Pager page={page} size={30} total={data.total} onPage={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
