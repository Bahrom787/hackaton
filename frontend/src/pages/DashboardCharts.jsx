import { Link } from "react-router-dom";
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, CartesianGrid, BarChart, Bar, PieChart, Pie, Cell, LineChart, Line, Legend } from "recharts";
import { Activity, ShieldAlert, Clock, AlertTriangle, FileCheck2, Share2, Download, CircleCheck, CircleX, Layers, BarChart3, PieChart as PieIc } from "lucide-react";
import { api } from "../services/api";
import { Card, LazyMount, fmt, short, COLORS, tooltipStyle, axisTick } from "../components/ui";

// legend text stays neutral (series colours alone are below 4.5:1 on light cards)
const legend = { wrapperStyle: { fontSize: 12 }, iconType: "circle", iconSize: 8, formatter: (v) => <span style={{ color: "var(--text-2)" }}>{v}</span> };
const grid = <CartesianGrid stroke="var(--border)" vertical={false} />;

function Check({ ok, children }) {
  return <dd style={{ display: "flex", alignItems: "center", gap: 6, color: ok ? "var(--success)" : "var(--danger)" }}>
    {ok ? <CircleCheck size={14} aria-hidden="true" /> : <CircleX size={14} aria-hidden="true" />}<span style={{ color: "var(--text)" }}>{children}</span>
  </dd>;
}

export default function DashboardCharts({ d, nav }) {
  const pie = [
    { name: "Лёгкий", key: "low", value: d.safe },
    { name: "Простой", key: "review", value: d.review },
    { name: "Подозрительный", key: "suspicious", value: d.suspicious },
  ];
  const narrow = typeof window !== "undefined" && window.innerWidth < 700;
  return (
    <>
        <Card i={5} className="span-8" title="Операции по дням" sub="по уровням риска" icon={Activity}>
          <LazyMount height={260}><ResponsiveContainer width="100%" height={260}>
            <AreaChart data={d.by_day}>
              {grid}
              <XAxis dataKey="date" tick={axisTick} tickFormatter={(v) => v.slice(5)} minTickGap={24} axisLine={false} tickLine={false} />
              <YAxis tick={axisTick} width={44} axisLine={false} tickLine={false} tickFormatter={short} />
              <Tooltip {...tooltipStyle} formatter={(v) => fmt(v)} />
              <Legend {...legend} />
              <Area type="monotone" dataKey="low" name="Лёгкий" stackId="1" stroke={COLORS.low} fill={COLORS.low} fillOpacity={0.14} strokeWidth={1.5} />
              <Area type="monotone" dataKey="review" name="Простой" stackId="1" stroke={COLORS.review} fill={COLORS.review} fillOpacity={0.3} strokeWidth={1.5} />
              <Area type="monotone" dataKey="suspicious" name="Подозрительный" stackId="1" stroke={COLORS.suspicious} fill={COLORS.suspicious} fillOpacity={0.45} strokeWidth={1.5} />
            </AreaChart>
          </ResponsiveContainer></LazyMount>
        </Card>
        <Card i={6} className="span-4" title="Уровни риска" sub="клик — открыть операции" icon={PieIc}>
          <LazyMount height={260}><ResponsiveContainer width="100%" height={260}>
            <PieChart>
              <Pie data={pie} dataKey="value" nameKey="name" innerRadius={64} outerRadius={94} paddingAngle={2} stroke="var(--surface)" strokeWidth={2}
                   onClick={(e) => nav(`/transactions?level=${e.key}`)} style={{ cursor: "pointer" }}>
                {pie.map((p) => <Cell key={p.key} fill={COLORS[p.key]} />)}
              </Pie>
              <Tooltip {...tooltipStyle} formatter={(v) => fmt(v)} />
              <Legend {...legend} />
            </PieChart>
          </ResponsiveContainer></LazyMount>
        </Card>

        <Card i={7} className="span-6" title="Динамика подозрительной активности" sub="количество и сумма блокировок" icon={ShieldAlert}>
          <LazyMount height={240}><ResponsiveContainer width="100%" height={240}>
            <LineChart data={d.by_day}>
              {grid}
              <XAxis dataKey="date" tick={axisTick} tickFormatter={(v) => v.slice(5)} minTickGap={24} axisLine={false} tickLine={false} />
              <YAxis yAxisId="l" tick={axisTick} width={36} axisLine={false} tickLine={false} />
              <YAxis yAxisId="r" orientation="right" tick={axisTick} width={52} tickFormatter={short} axisLine={false} tickLine={false} />
              <Tooltip {...tooltipStyle} formatter={(v, n) => (n === "Сумма, сум" ? fmt(v) : v)} />
              <Legend {...legend} />
              <Line yAxisId="l" type="monotone" dataKey="suspicious" name="Операций" stroke={COLORS.suspicious} dot={false} strokeWidth={2} />
              <Line yAxisId="r" type="monotone" dataKey="suspicious_amount" name="Сумма, сум" stroke={COLORS.primary} dot={false} strokeWidth={1.5} strokeDasharray="4 3" />
            </LineChart>
          </ResponsiveContainer></LazyMount>
        </Card>
        <Card i={8} className="span-6" title="Распределение Risk Score" sub="логарифмическая шкала" icon={BarChart3}>
          <LazyMount height={240}><ResponsiveContainer width="100%" height={240}>
            <BarChart data={d.risk_hist}>
              {grid}
              <XAxis dataKey="bin" tick={axisTick} interval={1} axisLine={false} tickLine={false} />
              <YAxis tick={axisTick} scale="log" domain={[1, "auto"]} allowDataOverflow width={44} tickFormatter={short} axisLine={false} tickLine={false} />
              <Tooltip {...tooltipStyle} formatter={(v) => fmt(v)} />
              <Bar dataKey="count" name="Операций" radius={[3, 3, 0, 0]}>
                {d.risk_hist.map((b) => <Cell key={b.bin} fill={b.from >= d.thresholds.fraud ? COLORS.suspicious : b.from >= d.thresholds.review ? COLORS.review : COLORS.low} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer></LazyMount>
        </Card>

        <Card i={9} className="span-7" title="Операции по времени суток" sub="подозрительные — на правой оси" icon={Clock}>
          <LazyMount height={230}><ResponsiveContainer width="100%" height={230}>
            <BarChart data={d.by_hour}>
              {grid}
              <XAxis dataKey="hour" tick={axisTick} axisLine={false} tickLine={false} />
              <YAxis yAxisId="l" tick={axisTick} width={44} tickFormatter={short} axisLine={false} tickLine={false} />
              <YAxis yAxisId="r" orientation="right" tick={axisTick} width={36} axisLine={false} tickLine={false} />
              <Tooltip {...tooltipStyle} formatter={(v) => fmt(v)} />
              <Legend {...legend} />
              <Bar yAxisId="l" dataKey="low" name="Лёгкий" fill={COLORS.primary} fillOpacity={0.28} radius={[2, 2, 0, 0]} />
              <Bar yAxisId="r" dataKey="suspicious" name="Подозрительные" fill={COLORS.suspicious} radius={[2, 2, 0, 0]} />
            </BarChart>
          </ResponsiveContainer></LazyMount>
        </Card>
        <Card i={10} className="span-5" title="Операции по типам" icon={Layers}>
          <LazyMount height={230}><ResponsiveContainer width="100%" height={230}>
            <BarChart data={d.by_type} layout="vertical">
              <CartesianGrid stroke="var(--border)" horizontal={false} />
              <XAxis type="number" tick={axisTick} tickFormatter={short} axisLine={false} tickLine={false} />
              <YAxis type="category" dataKey="type" tick={axisTick} width={86} tickFormatter={(t) => (t === "p2p" ? "P2P-перевод" : "Оплата")} axisLine={false} tickLine={false} />
              <Tooltip {...tooltipStyle} formatter={(v) => fmt(v)} />
              <Legend {...legend} />
              <Bar dataKey="low" name="Лёгкий" stackId="a" fill={COLORS.low} />
              <Bar dataKey="review" name="Простой" stackId="a" fill={COLORS.review} />
              <Bar dataKey="suspicious" name="Подозрительный" stackId="a" fill={COLORS.suspicious} radius={[0, 3, 3, 0]} />
            </BarChart>
          </ResponsiveContainer></LazyMount>
        </Card>

        <Card i={11} className="span-8" title="Наиболее значимые аномалии" sub="сигналы в подозрительных операциях" icon={AlertTriangle}>
          <LazyMount height={360}><ResponsiveContainer width="100%" height={360}>
            <BarChart data={d.anomalies.filter((a) => a.count > 0).slice(0, 12)} layout="vertical" margin={{ left: 0, right: 12 }}>
              <CartesianGrid stroke="var(--border)" horizontal={false} />
              <XAxis type="number" tick={axisTick} axisLine={false} tickLine={false} />
              <YAxis type="category" dataKey="description" tick={{ ...axisTick, fontSize: narrow ? 9.5 : 10.5 }} width={narrow ? 150 : 300}
                     tickFormatter={(v) => (narrow && v.length > 34 ? v.slice(0, 32) + "…" : v)} axisLine={false} tickLine={false} />
              <Tooltip {...tooltipStyle} formatter={(v) => fmt(v)} />
              <Bar dataKey="count" name="Операций" fill={COLORS.suspicious} radius={[0, 3, 3, 0]} barSize={14} />
            </BarChart>
          </ResponsiveContainer></LazyMount>
        </Card>
        <Card i={12} className="span-4" title="Итоговый CSV" icon={FileCheck2}
              right={<span className={`badge ${d.check?.valid ? "b-low" : "b-suspicious"}`}>{d.check?.valid ? "Формат корректен" : "Ошибка формата"}</span>}>
          <dl className="kv">
            <dt>Файл</dt><dd className="mono">{d.submission}</dd>
            <dt>Строк</dt><dd>{fmt(d.check?.rows)}</dd>
            <dt>is_fraud = 1</dt><dd>{fmt(d.check?.fraud)}</dd>
            <dt>Столбцы</dt><Check ok={d.check?.columns_ok}>transaction_id, is_fraud</Check>
            <dt>Все ID на месте</dt><Check ok={d.check?.all_ids_present}>{d.check?.all_ids_present ? "да" : "нет"}</Check>
            <dt>Пропуски и дубли</dt><Check ok={d.check?.no_missing && d.check?.no_duplicates}>{d.check?.no_missing && d.check?.no_duplicates ? "нет" : "есть"}</Check>
            <dt>Групп в графе</dt><dd><Link to="/network">{fmt(d.rings)} <Share2 size={12} style={{ verticalAlign: "-1px" }} /></Link></dd>
          </dl>
          <a className="btn primary mt" style={{ width: "100%" }} href={api.exportUrl()} download><Download size={15} /> Скачать CSV</a>
        </Card>
    </>
  );
}
