import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Search, Download, Eye, RotateCcw } from "lucide-react";
import { api } from "../services/api";
import { Card, Level, Score, Pager, Loading, ErrorBox, Empty, SortTh, fmt, dt } from "../components/ui";

const EMPTY = { q: "", client: "", min_amount: "", max_amount: "", date_from: "", date_to: "", level: "", type: "", status: "" };

export default function Transactions() {
  const [sp] = useSearchParams();
  const nav = useNavigate();
  const [f, setF] = useState({ ...EMPTY, level: sp.get("level") || "", client: sp.get("client") || "" });
  const [applied, setApplied] = useState(f);
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState({ sort: "risk_score", order: "desc" });
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    setLoading(true);
    api.transactions({ ...applied, page, size: 25, ...sort })
      .then((d) => { setData(d); setError(null); })
      .catch(setError)
      .finally(() => setLoading(false));
  }, [applied, page, sort]);

  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const apply = (e) => { e?.preventDefault(); setPage(1); setApplied(f); };
  const reset = () => { setF(EMPTY); setApplied(EMPTY); setPage(1); };
  const onSort = (k, o) => { setSort({ sort: k, order: o }); setPage(1); };

  return (
    <>
      <Card bodyClass="">
        <form className="filters" onSubmit={apply}>
          <label className="f">Transaction ID<input placeholder="T…" value={f.q} onChange={set("q")} style={{ width: 150 }} /></label>
          <label className="f">Клиент / получатель<input placeholder="C… или M…" value={f.client} onChange={set("client")} style={{ width: 140 }} /></label>
          <label className="f">Сумма от<input type="number" value={f.min_amount} onChange={set("min_amount")} style={{ width: 110 }} /></label>
          <label className="f">до<input type="number" value={f.max_amount} onChange={set("max_amount")} style={{ width: 110 }} /></label>
          <label className="f">Период с<input type="date" value={f.date_from} onChange={set("date_from")} /></label>
          <label className="f">по<input type="date" value={f.date_to} onChange={set("date_to")} /></label>
          <label className="f">Уровень риска
            <select value={f.level} onChange={set("level")}>
              <option value="">Все</option><option value="low">Лёгкий</option><option value="review">Простой</option>
              <option value="suspicious">Подозрительный</option><option value="review,suspicious">Простой + Подозрительный</option>
            </select>
          </label>
          <label className="f">Тип
            <select value={f.type} onChange={set("type")}><option value="">Все</option><option value="payment">Оплата</option><option value="p2p">P2P</option></select>
          </label>
          <label className="f">Статус
            <select value={f.status} onChange={set("status")}><option value="">Все</option><option value="success">success</option><option value="failed">failed</option></select>
          </label>
          <button className="btn primary" type="submit"><Search size={14} /> Найти</button>
          <button className="btn" type="button" onClick={reset}><RotateCcw size={14} /> Сброс</button>
          <span style={{ flex: 1 }} />
          <a className="btn" href={api.filteredExportUrl(applied)} title="Экспорт отфильтрованных операций с Risk Score и причинами (до 50 000 строк)"><Download size={14} /> Экспорт</a>
        </form>
      </Card>
      <ErrorBox error={error} />
      <Card className="mt" bodyClass="">
        {!data ? <Loading /> : (
          <>
            <div className="tablewrap" style={{ opacity: loading ? 0.55 : 1, transition: "opacity .2s" }}>
              <table className="t">
                <thead>
                  <tr>
                    <th>Transaction ID</th>
                    <SortTh k="timestamp" label="Дата и время" {...sort} onSort={onSort} />
                    <SortTh k="client_id" label="Отправитель" {...sort} onSort={onSort} />
                    <th>Получатель / магазин</th>
                    <SortTh k="amount" label="Сумма, сум" {...sort} onSort={onSort} className="num" />
                    <SortTh k="type" label="Тип" {...sort} onSort={onSort} />
                    <SortTh k="status" label="Статус" {...sort} onSort={onSort} />
                    <SortTh k="risk_score" label="Risk Score" {...sort} onSort={onSort} />
                    <th>Уровень</th>
                    <th>Fraud</th>
                    <th><span className="sr-only">Действия</span></th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((t) => (
                    <tr key={t.transaction_id} className="click" onClick={() => nav(`/transactions/${t.transaction_id}`)}>
                      <td className="mono">{t.transaction_id}</td>
                      <td>{dt(t.timestamp)}</td>
                      <td className="mono"><Link to={`/clients/${t.client_id}`} onClick={(e) => e.stopPropagation()}>{t.client_id}</Link></td>
                      <td className="mono">{t.cp}</td>
                      <td className="num"><b>{fmt(t.amount)}</b></td>
                      <td>{t.type === "p2p" ? "P2P" : "Оплата"}</td>
                      <td><span className={`badge ${t.status === "failed" ? "b-muted" : "b-info"}`}>{t.status}</span></td>
                      <td><Score value={t.risk_score} /></td>
                      <td><Level level={t.risk_level} /></td>
                      <td><b style={{ color: t.is_fraud ? "var(--red)" : "var(--muted)" }}>{t.is_fraud}</b></td>
                      <td><button className="btn sm"><Eye size={13} /> Детали</button></td>
                    </tr>
                  ))}
                  {!data.items.length && <tr><td colSpan={11}><Empty title="Операции не найдены" hint="Измените условия поиска или сбросьте фильтры" action={<button className="btn sm" onClick={reset}><RotateCcw size={13} /> Сбросить фильтры</button>} /></td></tr>}
                </tbody>
              </table>
            </div>
            <Pager page={page} size={25} total={data.total} onPage={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
