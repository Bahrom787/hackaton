import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { forceSimulation, forceLink, forceManyBody, forceCenter, forceCollide } from "d3-force";
import { Search, Share2, ZoomIn, ZoomOut, Maximize2, Users } from "lucide-react";
import { api } from "../services/api";
import { Card, Loading, ErrorBox, fmt, short, COLORS } from "../components/ui";

const riskColor = (r) => (r >= 50 ? COLORS.suspicious : r >= 30 ? COLORS.review : COLORS.low);

function Graph({ data, onSelect, onOpen, selected }) {
  const [nodes, setNodes] = useState([]);
  const [links, setLinks] = useState([]);
  const [view, setView] = useState({ x: 0, y: 0, k: 1 });
  const drag = useRef(null);
  const W = 1000, H = 620;

  useEffect(() => {
    const ns = data.nodes.map((n) => ({ ...n, x: n.center ? W / 2 : undefined, y: n.center ? H / 2 : undefined, fx: n.center ? W / 2 : undefined, fy: n.center ? H / 2 : undefined }));
    const ls = data.edges.map((e) => ({ ...e }));
    const sim = forceSimulation(ns)
      .force("link", forceLink(ls).id((d) => d.id).distance((l) => 50 + 40 / (1 + l.n)).strength(0.6))
      .force("charge", forceManyBody().strength(-120))
      .force("center", forceCenter(W / 2, H / 2))
      .force("collide", forceCollide(12))
      .stop();
    for (let i = 0; i < 260; i++) sim.tick();
    setNodes(ns); setLinks(ls); setView({ x: 0, y: 0, k: 1 });
  }, [data]);

  const onWheel = (e) => {
    const k = Math.min(4, Math.max(0.3, view.k * (e.deltaY < 0 ? 1.12 : 0.89)));
    setView({ ...view, k });
  };
  const down = (e) => { drag.current = { sx: e.clientX, sy: e.clientY, x: view.x, y: view.y }; };
  const move = (e) => { if (drag.current) setView({ ...view, x: drag.current.x + (e.clientX - drag.current.sx), y: drag.current.y + (e.clientY - drag.current.sy) }); };
  const up = () => { drag.current = null; };
  const zoom = (f) => setView({ ...view, k: Math.min(4, Math.max(0.3, view.k * f)) });

  return (
    <div className="graph-wrap" onWheel={onWheel}>
      <svg viewBox={`0 0 ${W} ${H}`} onMouseDown={down} onMouseMove={move} onMouseUp={up} onMouseLeave={up}>
        <defs>
          <marker id="arr" viewBox="0 0 10 10" refX="16" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="var(--muted)" /></marker>
        </defs>
        <g transform={`translate(${view.x + (W / 2) * (1 - view.k)},${view.y + (H / 2) * (1 - view.k)}) scale(${view.k})`}>
          {links.map((l, i) => (
            <line key={i} x1={l.source.x} y1={l.source.y} x2={l.target.x} y2={l.target.y} markerEnd="url(#arr)"
                  stroke={l.fraud > 0 ? COLORS.suspicious : l.max_risk >= 30 ? COLORS.review : "var(--line)"}
                  strokeWidth={Math.min(5, 0.8 + Math.log1p(l.n))} strokeOpacity={l.fraud > 0 ? 0.85 : 0.6} />
          ))}
          {nodes.map((n) => {
            const r = n.center ? 13 : 5 + Math.min(9, Math.sqrt(n.degree) * 1.6);
            return (
              <g key={n.id} transform={`translate(${n.x},${n.y})`} style={{ cursor: "pointer" }}
                 onMouseDown={(e) => e.stopPropagation()} onClick={() => onSelect(n)} onDoubleClick={() => onOpen(n.id)}>
                {n.kind === "merchant"
                  ? <rect x={-r} y={-r} width={2 * r} height={2 * r} rx={3} fill={riskColor(n.max_risk)} stroke={selected === n.id ? "var(--text)" : "var(--panel)"} strokeWidth={selected === n.id ? 3 : 1.5} />
                  : <circle r={r} fill={riskColor(n.max_risk)} stroke={selected === n.id ? "var(--text)" : "var(--panel)"} strokeWidth={selected === n.id ? 3 : 1.5} />}
                {n.center && <circle r={r + 5} fill="none" stroke="var(--primary)" strokeWidth={2} strokeDasharray="3 2" />}
                {(n.center || n.degree > 3 || selected === n.id) && <text y={-r - 4} textAnchor="middle" fontSize={10} fill="var(--text)" style={{ pointerEvents: "none" }}>{n.id}</text>}
              </g>
            );
          })}
        </g>
      </svg>
      <div style={{ position: "absolute", left: 12, bottom: 12, display: "flex", gap: 6 }}>
        <button className="btn sm icon" onClick={() => zoom(1.2)} aria-label="Приблизить"><ZoomIn size={14} /></button>
        <button className="btn sm icon" onClick={() => zoom(0.83)} aria-label="Отдалить"><ZoomOut size={14} /></button>
        <button className="btn sm icon" onClick={() => setView({ x: 0, y: 0, k: 1 })} aria-label="Сбросить масштаб"><Maximize2 size={14} /></button>
      </div>
    </div>
  );
}

export default function Network() {
  const [sp, setSp] = useSearchParams();
  const [node, setNode] = useState(sp.get("node") || "");
  const [depth, setDepth] = useState(1);
  const [minRisk, setMinRisk] = useState(0);
  const [data, setData] = useState(null);
  const [rings, setRings] = useState([]);
  const [sel, setSel] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  const load = (n = node, d = depth, m = minRisk) => {
    setLoading(true);
    api.network({ node: n, depth: d, min_risk: m }).then((g) => { setData(g); setError(null); setSel(null); if (!n) setNode(g.center); })
      .catch(setError).finally(() => setLoading(false));
  };
  useEffect(() => { load(sp.get("node") || ""); api.rings().then((r) => setRings(r.items)).catch(() => {}); /* eslint-disable-next-line */ }, []);
  const open = (id) => { setNode(id); setSp({ node: id }); load(id); };
  const selNode = useMemo(() => sel && data?.nodes.find((n) => n.id === sel.id), [sel, data]);

  return (
    <div className="net-layout">
      <Card title="Группы подозрительных связей" sub="NetworkX" icon={Users} bodyClass="side-list" className="">
        <div style={{ maxHeight: 700, overflowY: "auto" }}>
          {rings.map((r) => (
            <div key={r.hub} className={`reason ${data?.center === r.hub ? "on" : ""}`} role="button" tabIndex={0} onClick={() => open(r.hub)} onKeyDown={(e) => e.key === "Enter" && open(r.hub)}>
              <div style={{ minWidth: 0 }}>
                <div className="row" style={{ gap: 6 }}><b className="mono">{r.hub}</b><span className={`badge ${r.pattern === "star" ? "b-suspicious" : "b-review"}`}>{r.pattern === "star" ? "звезда" : "группа"}</span></div>
                <div className="muted" style={{ fontSize: 12 }}>{r.hub_kind === "merchant" ? "магазин" : "клиент"} · {r.size} узлов · {fmt(r.tx)} опер. · {short(r.amount)} сум</div>
              </div>
            </div>
          ))}
          {!rings.length && <div className="empty">Нет групп</div>}
        </div>
      </Card>
      <div>
        <Card bodyClass="">
          <form className="filters" onSubmit={(e) => { e.preventDefault(); open(node.trim()); }}>
            <label className="f">Клиент или магазин<input value={node} onChange={(e) => setNode(e.target.value)} placeholder="C… / M…" /></label>
            <label className="f">Глубина
              <select value={depth} onChange={(e) => { setDepth(+e.target.value); load(node, +e.target.value, minRisk); }}>
                <option value={1}>1 шаг</option><option value={2}>2 шага</option><option value={3}>3 шага</option>
              </select>
            </label>
            <label className="f">Мин. риск связи
              <select value={minRisk} onChange={(e) => { setMinRisk(+e.target.value); load(node, depth, +e.target.value); }}>
                <option value={0}>все</option><option value={30}>≥ 30</option><option value={50}>≥ 50</option>
              </select>
            </label>
            <button className="btn primary"><Search size={14} /> Показать</button>
            <span style={{ flex: 1 }} />
            <div className="legend">
              <span><span className="dot" style={{ background: COLORS.low }} />низкий</span>
              <span><span className="dot" style={{ background: COLORS.review }} />проверка</span>
              <span><span className="dot" style={{ background: COLORS.suspicious }} />подозрит.</span>
              <span><i className="ci" aria-hidden="true" />клиент</span><span><i className="sq" aria-hidden="true" />магазин</span>
            </div>
          </form>
        </Card>
        <ErrorBox error={error} />
        <Card className="mt" bodyClass="" title={data ? `Сеть вокруг ${data.center}` : "Сеть"} icon={Share2}
              sub={data ? `${data.stats.nodes} узлов · ${data.stats.edges} связей · входящих ${fmt(data.summary.incoming_tx)} от ${fmt(data.summary.senders)} отправителей` : ""}>
          <div style={{ position: "relative" }}>
            {loading && !data ? <Loading /> : data && <Graph data={data} onSelect={setSel} onOpen={open} selected={sel?.id} />}
            {selNode && (
              <div className="card graph-tip fade" style={{ padding: 14 }}>
                <div className="row"><b className="mono">{selNode.id}</b><span className="badge b-muted">{selNode.kind === "merchant" ? "магазин" : "клиент"}</span></div>
                <dl className="kv" style={{ gridTemplateColumns: "120px 1fr", marginTop: 8 }}>
                  <dt>Связей</dt><dd>{selNode.degree}</dd>
                  <dt>Макс. риск</dt><dd>{selNode.max_risk}</dd>
                  <dt>Подозр. операций</dt><dd>{selNode.fraud_edges}</dd>
                  <dt>PageRank</dt><dd>{selNode.pagerank}</dd>
                </dl>
                <div className="row mt">
                  <button className="btn sm primary" onClick={() => open(selNode.id)}>В центр</button>
                  <Link className="btn sm" to={selNode.kind === "merchant" ? `/merchants/${selNode.id}` : `/clients/${selNode.id}`}>Профиль</Link>
                  <Link className="btn sm" to={`/transactions?client=${selNode.id}`}>Операции</Link>
                </div>
              </div>
            )}
          </div>
        </Card>
        <div className="muted" style={{ fontSize: 12, marginTop: 8 }}>Колесо — масштаб, перетаскивание — перемещение, клик — информация об узле, двойной клик — сделать центром. Показывается не более 120 узлов с наибольшим риском.</div>
      </div>
    </div>
  );
}
