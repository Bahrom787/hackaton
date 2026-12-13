import { useEffect, useState } from "react";
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid, ReferenceLine } from "recharts";
import { Save, Play, Sun, Moon, Loader2, Upload, Server, Bot, SlidersHorizontal, Layers } from "lucide-react";
import { api } from "../services/api";
import { Card, Loading, ErrorBox, fmt, dt, COLORS, tooltipStyle, useToast } from "../components/ui";

export default function Settings({ theme, setTheme }) {
  const [s, setS] = useState(null);
  const [form, setForm] = useState({ t_review: 30, t_fraud: 50, team: "" });
  const [prev, setPrev] = useState(null);
  const [job, setJob] = useState(null);
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const toast = useToast();
  const setMsg = (m) => m && toast.success(m);
  const [files, setFiles] = useState(null);
  const [upStage, setUpStage] = useState(2);
  const [logs, setLogs] = useState("");

  const load = () => api.settings().then((d) => { setS(d); setForm({ t_review: d.t_review, t_fraud: d.t_fraud, team: d.team }); }).catch(setError);
  useEffect(() => { load(); api.preview().then(setPrev).catch(() => {}); api.logs().then((l) => setLogs(l.log)).catch(() => {}); }, []);
  useEffect(() => {
    const t = setInterval(() => api.status().then((j) => { setJob(j); if (j.running === false && job?.running) { load(); api.preview().then(setPrev); } }).catch(() => {}), 1500);
    return () => clearInterval(t);
  }, [job?.running]);

  const save = async () => {
    setError(null); setSaving(true);
    try { const d = await api.saveSettings({ t_review: +form.t_review, t_fraud: +form.t_fraud, team: form.team }); setS(d); setMsg(`Сохранено. Уровни риска пересчитаны, CSV team_${d.team}_stage${d.stage}.csv обновлён.`); api.preview().then(setPrev).catch(() => {}); }
    catch (e) { toast.error("Настройки не сохранены", e.message); }
    finally { setSaving(false); }
  };
  const analyze = async (stage) => { setError(null); try { await api.analyze(stage); toast.info(`Анализ этапа ${stage} запущен`, "Прогресс — в блоке «Анализ и этапы»"); } catch (e) { toast.error("Анализ не запущен", e.message); } };
  const switchStage = async (stage) => { setError(null); try { const r = await api.stage(stage); setMsg(r.loaded ? `Активен этап ${stage}` : `Запущен анализ этапа ${stage}`); load(); } catch (e) { toast.error("Этап не переключён", e.message); } };
  const upload = async () => {
    const fd = new FormData(); fd.append("stage", upStage); for (const f of files) fd.append("files", f);
    try { const r = await api.post("/api/upload", fd); setMsg(`Загружено в data/stage${r.stage}/: ${r.saved.join(", ")}`); load(); } catch (e) { toast.error("Файлы не загружены", e.message); }
  };

  if (!s) return <Loading />;
  return (
    <>
      <ErrorBox error={error} />
      <div className="grid g2 mt">
        <Card title="Пороговые значения Risk Score" icon={SlidersHorizontal}>
          <div className="row wrap" style={{ alignItems: "flex-end" }}>
            <label className="f">«Простой» (SMS/Push) от<input type="number" min={0} max={100} value={form.t_review} onChange={(e) => setForm({ ...form, t_review: e.target.value })} style={{ width: 110 }} /></label>
            <label className="f">«Подозрительный» (блок, is_fraud=1) от<input type="number" min={0} max={100} value={form.t_fraud} onChange={(e) => setForm({ ...form, t_fraud: e.target.value })} style={{ width: 110 }} /></label>
            <label className="f">Название команды<input value={form.team} onChange={(e) => setForm({ ...form, team: e.target.value })} style={{ width: 150 }} /></label>
            <button className="btn primary" data-loading={saving} onClick={save}><Save size={14} /> Сохранить</button>
          </div>
          <div className="muted" style={{ fontSize: 12, margin: "10px 0" }}>Пересчёт уровней мгновенный (без повторного обучения). Порог блокировки подбирается по лидерборду: F2 сильнее штрафует пропуски, чем ложные срабатывания.</div>
          {prev && (
            <ResponsiveContainer width="100%" height={200}>
              <LineChart data={prev.items}>
                <CartesianGrid stroke="var(--line)" vertical={false} />
                <XAxis dataKey="threshold" tick={{ fontSize: 11, fill: "var(--muted)" }} />
                <YAxis tick={{ fontSize: 11, fill: "var(--muted)" }} width={50} />
                <Tooltip {...tooltipStyle} formatter={(v) => [`${fmt(v)} (${fmt((100 * v) / prev.total, 2)}%)`, "помечено"]} labelFormatter={(l) => `порог ${l}`} />
                <ReferenceLine x={+form.t_fraud} stroke={COLORS.suspicious} strokeDasharray="4 3" />
                <ReferenceLine x={+form.t_review} stroke={COLORS.review} strokeDasharray="4 3" />
                <Line dataKey="flagged" stroke={COLORS.primary} dot={{ r: 2 }} />
              </LineChart>
            </ResponsiveContainer>
          )}
        </Card>
        <Card title="Анализ и этапы хакатона" icon={Layers}>
          <div className="row wrap">
            {s.stages.map((st) => (
              <div key={st.stage} className="card" style={{ padding: 12, flex: 1, minWidth: 180, borderColor: s.stage === st.stage ? "var(--primary)" : undefined }}>
                <b>Этап {st.stage}</b> {s.stage === st.stage && <span className="badge b-info">активен</span>}
                <div className="muted" style={{ fontSize: 12, margin: "4px 0 8px" }}>{st.available ? "данные есть" : `нет data/stage${st.stage}/`} · {st.analyzed ? "проанализирован" : "не проанализирован"}</div>
                <div className="row">
                  <button className="btn sm" disabled={!st.available || s.stage === st.stage} onClick={() => switchStage(st.stage)}>Выбрать</button>
                  <button className="btn sm primary" disabled={!st.available || job?.running} onClick={() => analyze(st.stage)}><Play size={12} /> Анализ</button>
                </div>
              </div>
            ))}
          </div>
          {job && (
            <div className="mt">
              <div className="row" style={{ fontSize: 13 }}>{job.running && <Loader2 size={14} className="spin" />}<b>{job.message}</b><span className="muted">{job.progress}%</span></div>
              <div className="progress" style={{ marginTop: 6 }}><i style={{ width: `${job.progress}%` }} /></div>
              {job.error && <div style={{ color: "var(--red)", fontSize: 12, marginTop: 6 }}>{job.error}</div>}
              <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>Последний анализ: {dt(job.meta?.finished_at)} · {job.meta?.elapsed_s} с · {fmt(job.meta?.n_tx)} операций</div>
            </div>
          )}
          <div className="mt" style={{ borderTop: "1px solid var(--line)", paddingTop: 12 }}>
            <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>Загрузка датасета (transactions.csv, clients.csv, merchants.csv)</div>
            <div className="row wrap">
              <select value={upStage} onChange={(e) => setUpStage(+e.target.value)} aria-label="Этап для загрузки"><option value={1}>Этап 1</option><option value={2}>Этап 2</option></select>
              <input type="file" multiple accept=".csv" onChange={(e) => setFiles(e.target.files)} aria-label="CSV-файлы этапа" />
              <button className="btn" disabled={!files?.length} onClick={upload}><Upload size={14} /> Загрузить</button>
            </div>
          </div>
        </Card>
      </div>
      <div className="grid g3 mt">
        <Card title="Оформление" icon={theme === "light" ? Sun : Moon}>
          <div className="segmented" role="radiogroup" aria-label="Тема интерфейса">
            <button role="radio" aria-checked={theme === "light"} className={`btn ${theme === "light" ? "primary" : ""}`} onClick={() => setTheme("light")}><Sun size={14} /> Светлая</button>
            <button role="radio" aria-checked={theme === "dark"} className={`btn ${theme === "dark" ? "primary" : ""}`} onClick={() => setTheme("dark")}><Moon size={14} /> Тёмная</button>
          </div>
          <p className="muted" style={{ fontSize: 12, margin: "12px 0 0" }}>Выбор сохраняется в браузере. Переключатель также есть в верхней панели.</p>
        </Card>
        <Card title="AI API" icon={Bot}>
          <dl className="kv" style={{ gridTemplateColumns: "130px 1fr" }}>
            <dt>Статус</dt><dd>{s.ai.configured ? <span className="badge b-low">подключён</span> : <span className="badge b-review">резервный режим</span>}</dd>
            <dt>Модель</dt><dd>{s.ai.model}</dd>
            <dt>Хост</dt><dd>{s.ai.url_host || "—"}</dd>
            <dt>Ключ</dt><dd>{s.ai.key_set ? "•••••••• (из .env)" : "не задан"}</dd>
            <dt>Вызовов / кэш</dt><dd>{s.ai.calls} / {s.ai.cache_hits}</dd>
            <dt>Последняя ошибка</dt><dd style={{ fontWeight: 400 }}>{s.ai.last_error || "—"}</dd>
          </dl>
          <div className="muted" style={{ fontSize: 12, marginTop: 8 }}>Ключ задаётся в .env (AI_API_URL, AI_API_KEY, AI_MODEL) и никогда не передаётся во frontend.</div>
        </Card>
        <Card title="Состояние системы" icon={Server}>
          <dl className="kv" style={{ gridTemplateColumns: "130px 1fr" }}>
            <dt>Этап</dt><dd>{s.stage}</dd>
            <dt>Команда</dt><dd>{s.team}</dd>
            <dt>Пороги</dt><dd>{s.t_review} / {s.t_fraud}</dd>
            <dt>Журнал ошибок</dt><dd className="mono">outputs/{s.log_file}</dd>
          </dl>
          <pre className="mono" style={{ maxHeight: 120, overflow: "auto", background: "var(--panel-2)", padding: 8, borderRadius: 6, fontSize: 12, whiteSpace: "pre-wrap" }}>{logs || "Ошибок нет"}</pre>
        </Card>
      </div>
    </>
  );
}
