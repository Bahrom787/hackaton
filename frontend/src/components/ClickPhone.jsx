import { useEffect, useRef, useState } from "react";
import { ShieldAlert, X, Lock, Smartphone, CheckCircle2, XCircle, Wifi, BatteryFull } from "lucide-react";
import { api } from "../services/api";
import { money, dt } from "./ui";

/** Mobile push imitation of the Click app. Receives events from the backend via SSE (/api/click/events). */
export default function ClickPhone() {
  const [n, setN] = useState(null);
  const [done, setDone] = useState(null);
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const esRef = useRef(null);

  useEffect(() => {
    const es = new EventSource(api.base + "/api/click/events");
    esRef.current = es;
    es.addEventListener("click", (e) => {
      try { setN(JSON.parse(e.data)); setDone(null); setCode(""); setErr(""); } catch { /* ignore */ }
    });
    return () => es.close();
  }, []);

  if (!n) return null;
  const close = () => { setN(null); setDone(null); };

  const answer = async (a) => {
    await api.resolve(n.alert_id, { answer: a });
    setDone(a === "me"
      ? { ok: true, text: n.mode === "block" ? "Спасибо! Операция разблокирована и будет проведена." : "Операция подтверждена." }
      : { ok: false, text: "Операция отклонена, карта временно заблокирована. Служба безопасности свяжется с вами." });
  };
  const verify = async () => {
    const r = await api.verify(n.alert_id, code);
    if (r.ok) setDone({ ok: true, text: r.message }); else setErr(r.message);
  };

  return (
    <div className="phone-layer" role="dialog" aria-modal="false" aria-labelledby="click-q" aria-live="assertive">
      <div className={`phone ${done ? "" : "beam"}`}>
        <div className="phone-screen">
          <div className="phone-status"><span>9:41</span><span className="row" style={{ gap: 4 }}><Wifi size={12} /><BatteryFull size={14} /></span></div>
          <div className="click-head">
            <div className="click-logo">click</div>
            <div style={{ flex: 1 }}>
              <b>Click</b> <span className="demo-tag">ДЕМО</span>
              <div style={{ fontSize: 11.5, color: "#64748b" }}>Служба безопасности · сейчас</div>
            </div>
            <button className="x-btn" onClick={close} aria-label="Закрыть уведомление"><X size={16} /></button>
          </div>
          <div className="click-body">
            {n.mode === "block" ? (
              <div className="block-tag"><Lock size={14} /> Операция приостановлена (демо-блокировка)</div>
            ) : (
              <div className="block-tag" style={{ background: "#fef3c7", color: "#92400e" }}><Smartphone size={14} /> Требуется подтверждение</div>
            )}
            <div className="click-q" id="click-q">Это были вы?</div>
            <div style={{ fontSize: 12.5, color: "#475569" }}>
              {n.type === "p2p" ? "Перевод" : "Оплата"} · {n.counterparty} · {dt(n.timestamp)}
            </div>
            <div className="click-amount">{money(n.amount)}</div>
            <div style={{ fontSize: 12, display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              <ShieldAlert size={14} color={n.mode === "block" ? "#dc2626" : "#d97706"} />
              <span>Риск <b>{Math.round(n.risk_score)}/100</b> · {n.risk_level_ru}</span>
            </div>
            <div className="mono" style={{ fontSize: 11, color: "#64748b", marginTop: 2 }}>ID операции: {n.transaction_id}</div>
            <div className="click-expl"><b>{n.explanation_source === "ai" ? "Объяснение ИИ" : "Объяснение системы"}:</b> {n.explanation}</div>
            {done ? (
              <div className="row" style={{ padding: "10px 0", color: done.ok ? "#047857" : "#b91c1c", fontWeight: 650 }}>
                {done.ok ? <CheckCircle2 size={20} /> : <XCircle size={20} />} <span style={{ fontSize: 13 }}>{done.text}</span>
              </div>
            ) : n.mode === "confirm" ? (
              <>
                <div style={{ fontSize: 12, color: "#475569", marginBottom: 6 }}>
                  Введите SMS-код. <span className="demo-tag">демо-код: {n.otp_demo}</span>
                </div>
                <div className="otp"><input aria-label="SMS-код" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} placeholder="••••••" /></div>
                {err && <div style={{ color: "#b91c1c", fontSize: 12, marginTop: 4 }}>{err}</div>}
                <div className="click-btns" style={{ marginTop: 8 }}>
                  <button style={{ background: "#e2e8f0", color: "#0f172a" }} onClick={() => answer("not_me")}>Нет, это не я</button>
                  <button style={{ background: "#00a3ff", color: "#fff" }} disabled={code.length < 6} onClick={verify}>Подтвердить</button>
                </div>
              </>
            ) : (
              <div className="click-btns">
                <button style={{ background: "#00a3ff", color: "#fff" }} onClick={() => answer("me")}>Да, это я</button>
                <button style={{ background: "#fee2e2", color: "#b91c1c" }} onClick={() => answer("not_me")}>Нет, это не я</button>
              </div>
            )}
            <div style={{ fontSize: 10.5, color: "#94a3b8", marginTop: 10, textAlign: "center" }}>
              Демонстрационное уведомление ClickGuard AI. Реальный платёжный шлюз Click не подключён.
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
