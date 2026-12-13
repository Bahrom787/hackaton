import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ResponsiveContainer, ScatterChart, Scatter, XAxis, YAxis, ZAxis, Tooltip, CartesianGrid } from "recharts";
import { Search, MapPin } from "lucide-react";
import { api } from "../services/api";
import { Card, Level, Score, Pager, Loading, ErrorBox, SortTh, fmt, dt, COLORS, tooltipStyle } from "../components/ui";

export default function Merchants() {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [applied, setApplied] = useState({ q: "", risk: "", category: "" });
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState({ sort: "suspicious", order: "desc" });
  const [data, setData] = useState(null);
  const [geo, setGeo] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api.merchants({ ...applied, page, size: 25, ...sort }).then((d) => { setData(d); setError(null); }).catch(setError);
  }, [applied, page, sort]);
  useEffect(() => { api.merchantsGeo().then((g) => setGeo(g.items)).catch(() => {}); }, []);
  const onSort = (k, o) => { setSort({ sort: k, order: o }); setPage(1); };
  const pts = (lvl) => (geo || []).filter((m) => m.merchant_risk === lvl).map((m) => ({ ...m, x: m.longitude, y: m.latitude, z: Math.max(1, m.tx_count) }));

  return (
    <>
      <Card bodyClass="">
        <form className="filters" onSubmit={(e) => { e.preventDefault(); setPage(1); setApplied({ ...applied, q }); }}>
          <label className="f">ID магазина<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="M…" /></label>
          <label className="f">Категория
            <select value={applied.category} onChange={(e) => { setPage(1); setApplied({ ...applied, category: e.target.value }); }}>
              <option value="">Все</option>
              {data?.categories?.map((c) => <option key={c.category} value={c.category}>{c.category} ({c.count})</option>)}
            </select>
          </label>
          <label className="f">Уровень риска
            <select value={applied.risk} onChange={(e) => { setPage(1); setApplied({ ...applied, risk: e.target.value }); }}>
              <option value="">Все</option><option value="suspicious">Подозрительный</option><option value="review">Простой</option><option value="low">Лёгкий</option>
            </select>
          </label>
          <button className="btn primary"><Search size={14} /> Найти</button>
        </form>
      </Card>
      <ErrorBox error={error} />
      <Card className="mt" bodyClass="">
        {!data ? <Loading /> : (
          <>
            <div className="tablewrap">
              <table className="t">
                <thead><tr>
                  <th>Магазин</th><th>Категория</th>
                  <SortTh k="registration_date" label="Подключён" {...sort} onSort={onSort} />
                  <SortTh k="clients" label="Клиентов" {...sort} onSort={onSort} className="num" />
                  <SortTh k="tx_count" label="Платежей" {...sort} onSort={onSort} className="num" />
                  <SortTh k="volume" label="Объём, сум" {...sort} onSort={onSort} className="num" />
                  <SortTh k="suspicious" label="Подозрит." {...sort} onSort={onSort} className="num" />
                  <SortTh k="mean_risk" label="Средний риск" {...sort} onSort={onSort} />
                  <th>Уровень</th><th>Гео</th>
                </tr></thead>
                <tbody>{data.items.map((m) => (
                  <tr key={m.merchant_id} className="click" onClick={() => nav(`/merchants/${m.merchant_id}`)}>
                    <td className="mono">{m.merchant_id}</td><td>{m.merchant_category ?? "—"}</td><td>{dt(m.registration_date).slice(0, 10)}</td>
                    <td className="num">{fmt(m.clients)}</td><td className="num">{fmt(m.tx_count)}</td><td className="num">{fmt(m.volume)}</td>
                    <td className="num"><b style={{ color: m.suspicious ? "var(--red)" : undefined }}>{fmt(m.suspicious)}</b></td>
                    <td><Score value={m.mean_risk} /></td><td><Level level={m.merchant_risk} /></td>
                    <td>{m.latitude ? <MapPin size={14} color="var(--primary)" /> : <span className="muted">онлайн</span>}</td>
                  </tr>))}
                </tbody>
              </table>
            </div>
            <Pager page={page} size={25} total={data.total} onPage={setPage} />
          </>
        )}
      </Card>
      {geo && geo.length > 0 && (
        <Card className="mt" title="Географическое распределение магазинов" sub={`${fmt(geo.length)} точек с координатами · размер = число платежей`} icon={MapPin}>
          <ResponsiveContainer width="100%" height={380}>
            <ScatterChart>
              <CartesianGrid stroke="var(--line)" />
              <XAxis type="number" dataKey="x" name="Долгота" domain={["auto", "auto"]} tick={{ fontSize: 11, fill: "var(--muted)" }} />
              <YAxis type="number" dataKey="y" name="Широта" domain={["auto", "auto"]} tick={{ fontSize: 11, fill: "var(--muted)" }} width={44} />
              <ZAxis type="number" dataKey="z" range={[12, 220]} />
              <Tooltip {...tooltipStyle} cursor={{ strokeDasharray: "3 3" }}
                       content={({ payload }) => payload?.[0] ? <div className="card" style={{ padding: 8, fontSize: 12 }}><b>{payload[0].payload.merchant_id}</b><br />платежей {fmt(payload[0].payload.tx_count)}, подозр. {payload[0].payload.suspicious}</div> : null} />
              <Scatter name="Лёгкий" data={pts("low")} fill={COLORS.low} fillOpacity={0.5} onClick={(p) => nav(`/merchants/${p.merchant_id}`)} />
              <Scatter name="Простой" data={pts("review")} fill={COLORS.review} onClick={(p) => nav(`/merchants/${p.merchant_id}`)} />
              <Scatter name="Подозрительный" data={pts("suspicious")} fill={COLORS.suspicious} onClick={(p) => nav(`/merchants/${p.merchant_id}`)} />
            </ScatterChart>
          </ResponsiveContainer>
        </Card>
      )}
    </>
  );
}
