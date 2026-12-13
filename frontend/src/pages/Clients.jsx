import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Search } from "lucide-react";
import { api } from "../services/api";
import { Card, Level, Score, Pager, Loading, ErrorBox, SortTh, fmt, dt } from "../components/ui";

export default function Clients() {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [applied, setApplied] = useState({ q: "", risk: "" });
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState({ sort: "suspicious", order: "desc" });
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api.clients({ ...applied, page, size: 25, ...sort }).then((d) => { setData(d); setError(null); }).catch(setError);
  }, [applied, page, sort]);
  const onSort = (k, o) => { setSort({ sort: k, order: o }); setPage(1); };

  return (
    <>
      <Card bodyClass="">
        <form className="filters" onSubmit={(e) => { e.preventDefault(); setPage(1); setApplied({ ...applied, q }); }}>
          <label className="f">ID клиента<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="C…" /></label>
          <label className="f">Уровень риска клиента
            <select value={applied.risk} onChange={(e) => { setPage(1); setApplied({ ...applied, risk: e.target.value }); }}>
              <option value="">Все</option><option value="suspicious">Подозрительный</option><option value="review">Простой</option><option value="low">Лёгкий</option>
            </select>
          </label>
          <button className="btn primary"><Search size={14} /> Найти</button>
          <span style={{ flex: 1 }} />
          {data?.counts && <span className="row muted" style={{ fontSize: 12.5 }}>
            <span className="badge b-suspicious">{fmt(data.counts.suspicious)}</span><span className="badge b-review">{fmt(data.counts.review)}</span><span className="badge b-low">{fmt(data.counts.low)}</span>
          </span>}
        </form>
      </Card>
      <ErrorBox error={error} />
      <Card className="mt" bodyClass="">
        {!data ? <Loading /> : (
          <>
            <div className="tablewrap">
              <table className="t">
                <thead><tr>
                  <th>Клиент</th>
                  <SortTh k="registration_date" label="Регистрация" {...sort} onSort={onSort} />
                  <SortTh k="tx_count" label="Операций" {...sort} onSort={onSort} className="num" />
                  <SortTh k="total_amount" label="Общая сумма" {...sort} onSort={onSort} className="num" />
                  <SortTh k="avg_amount" label="Средняя сумма" {...sort} onSort={onSort} className="num" />
                  <SortTh k="suspicious" label="Подозрит." {...sort} onSort={onSort} className="num" />
                  <SortTh k="max_risk" label="Макс. риск" {...sort} onSort={onSort} />
                  <th>Уровень клиента</th><th>Последняя операция</th>
                </tr></thead>
                <tbody>{data.items.map((c) => (
                  <tr key={c.client_id} className="click" onClick={() => nav(`/clients/${c.client_id}`)}>
                    <td className="mono">{c.client_id}</td><td>{dt(c.registration_date).slice(0, 10)}</td>
                    <td className="num">{fmt(c.tx_count)}</td><td className="num">{fmt(c.total_amount)}</td><td className="num">{fmt(c.avg_amount)}</td>
                    <td className="num"><b style={{ color: c.suspicious ? "var(--red)" : undefined }}>{fmt(c.suspicious)}</b></td>
                    <td><Score value={c.max_risk} /></td><td><Level level={c.client_risk} /></td><td>{dt(c.last_tx)}</td>
                  </tr>))}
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
