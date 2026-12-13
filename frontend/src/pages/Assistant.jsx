import { useEffect, useRef, useState } from "react";
import { Bot, Send, Loader2 } from "lucide-react";
import { api } from "../services/api";
import { Card } from "../components/ui";

const EXAMPLES = [
  "Сформируй краткий отчёт о результатах анализа",
  "Какие клиенты требуют дополнительной проверки?",
  "Какие аномалии обнаружила система?",
  "Как изменялась финансовая активность по неделям?",
  "Какие операции связаны с жалобой K02?",
  "Почему операция T577663406418 считается подозрительной?",
  "Покажи группы подозрительных связей в графе",
];

export default function Assistant() {
  const [msgs, setMsgs] = useState([{ role: "a", text: "Здравствуйте! Я AI-ассистент аналитика ClickGuard. Отвечаю только по реальным результатам анализа: можно спрашивать про операции (T…), клиентов (C…), магазины (M…) и жалобы (K…).", source: "" }]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);

  const ask = async (text) => {
    const question = (text ?? q).trim();
    if (!question || busy) return;
    setQ("");
    setMsgs((m) => [...m, { role: "u", text: question }]);
    setBusy(true);
    try {
      const r = await api.chat(question);
      setMsgs((m) => [...m, { role: "a", text: r.answer, source: r.source, note: r.note }]);
    } catch (e) {
      setMsgs((m) => [...m, { role: "a", text: "Ошибка: " + e.message, source: "error" }]);
    } finally { setBusy(false); }
  };

  return (
    <div className="grid g-21" style={{ gridTemplateColumns: "1fr 300px" }}>
      <Card bodyClass="chat" title="AI-ассистент аналитика" icon={Bot}>
        <div className="msgs">
          {msgs.map((m, i) => (
            <div key={i} className={`msg ${m.role} fade`}>
              {m.text}
              {m.role === "a" && m.source && (
                <div style={{ fontSize: 11, marginTop: 6, color: "var(--muted)" }}>
                  {m.source === "ai" ? "Ответ AI API по данным backend" : "Ответ сформирован локально по данным backend"}{m.note ? ` · ${m.note}` : ""}
                </div>
              )}
            </div>
          ))}
          {busy && <div className="msg a"><Loader2 size={14} className="spin" /> анализирую данные…</div>}
          <div ref={end} />
        </div>
        <form className="chat-in" onSubmit={(e) => { e.preventDefault(); ask(); }}>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Задайте вопрос о данных и результатах анализа…" />
          <button className="btn primary" disabled={busy}><Send size={14} /> Спросить</button>
        </form>
      </Card>
      <Card title="Примеры вопросов">
        {EXAMPLES.map((e) => <button key={e} className="btn" style={{ width: "100%", justifyContent: "flex-start", whiteSpace: "normal", textAlign: "left", marginBottom: 8 }} onClick={() => ask(e)}>{e}</button>)}
      </Card>
    </div>
  );
}
