"""In-memory application state: cached analysis results for the active stage, background analysis job,
threshold re-levelling without recomputing features."""
from __future__ import annotations
import json, logging, threading, traceback
from datetime import datetime
import numpy as np
import pandas as pd

from .config import load_settings, save_settings
from .services.datasets import DATA, OUT
from .services import fraud_detection, alert_service, risk_scoring
from .services.export_service import write_submission

log = logging.getLogger("clickguard")
LOG_FILE = OUT / "errors.log"
_fh = logging.FileHandler(LOG_FILE, encoding="utf-8")
_fh.setLevel(logging.WARNING)
_fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
logging.getLogger("clickguard").addHandler(_fh)

ACTION = {"suspicious": "Заблокировать операцию, уведомить клиента в Click", "review": "Запросить подтверждение по SMS-коду / Push",
          "low": "Разрешить, записать в журнал"}


class State:
    def __init__(self):
        self.lock = threading.RLock()
        self.settings = load_settings()
        self.res: pd.DataFrame | None = None
        self.clients: pd.DataFrame | None = None
        self.merchants: pd.DataFrame | None = None
        self.complaints: list[dict] = []
        self.rings: list[dict] = []
        self.meta: dict = {}
        self.job = {"running": False, "progress": 0, "message": "Ожидание", "error": None, "stage": None,
                    "started_at": None, "finished_at": None}
        self._dash_cache = None

    # ---------- stages ----------
    @staticmethod
    def stages():
        out = []
        for s in (1, 2):
            p = DATA / f"stage{s}" / "transactions.csv"
            out.append({"stage": s, "available": p.exists(), "analyzed": (OUT / f"results_stage{s}.parquet").exists()})
        return out

    @property
    def stage(self) -> int:
        return int(self.settings.get("stage", 1))

    # ---------- loading ----------
    def load(self, stage: int | None = None) -> bool:
        stage = stage or self.stage
        p = OUT / f"results_stage{stage}.parquet"
        if not p.exists():
            return False
        with self.lock:
            res = pd.read_parquet(p)
            for c in ["client_id", "merchant_id", "recipient_id", "cp", "status", "type"]:
                res[c] = res[c].astype(str)
            res["ts"] = res["timestamp"].values.astype("datetime64[s]").astype("int64")
            res["date"] = res["timestamp"].dt.date.astype(str)
            self.res = res.set_index("transaction_id", drop=False)
            self.clients = pd.read_parquet(OUT / f"clients_stage{stage}.parquet").set_index("client_id", drop=False)
            self.merchants = pd.read_parquet(OUT / f"merchants_stage{stage}.parquet").set_index("merchant_id", drop=False)
            cf = OUT / f"complaints_stage{stage}.json"
            self.complaints = json.loads(cf.read_text()) if cf.exists() else []
            rf = OUT / f"rings_stage{stage}.json"
            self.rings = json.loads(rf.read_text()) if rf.exists() else []
            mf = OUT / f"meta_stage{stage}.json"
            self.meta = json.loads(mf.read_text()) if mf.exists() else {}
            self.settings["stage"] = stage
            self._dash_cache = None
            self.apply_thresholds(self.settings["t_review"], self.settings["t_fraud"], persist=False)
        log.info("state loaded for stage %s (%d tx)", stage, len(self.res))
        return True

    # ---------- thresholds ----------
    def apply_thresholds(self, t_review: float, t_fraud: float, persist: bool = True):
        if t_review >= t_fraud:
            raise ValueError("Порог проверки должен быть меньше порога блокировки")
        with self.lock:
            self.settings["t_review"], self.settings["t_fraud"] = float(t_review), float(t_fraud)
            if self.res is None:
                save_settings(self.settings)
                return
            r = self.res
            r["risk_level"] = risk_scoring.level(r["risk_score"].values, t_review, t_fraud)
            r["is_fraud"] = (r["risk_level"] == "suspicious").astype(int)
            # client/merchant aggregates depending on threshold
            susp = r[r["is_fraud"] == 1]
            cs = susp.groupby("client_id").size()
            self.clients["suspicious"] = self.clients.index.map(cs).fillna(0).astype(int)
            mx = self.clients["max_risk"].fillna(0)
            self.clients["client_risk"] = np.where(self.clients["suspicious"] > 0, "suspicious", np.where(mx >= t_review, "review", "low"))
            ms = susp[susp["type"] == "payment"].groupby("merchant_id").size()
            self.merchants["suspicious"] = self.merchants.index.map(ms).fillna(0).astype(int)
            share = self.merchants["suspicious"] / self.merchants["tx_count"].clip(lower=1)
            self.merchants["merchant_risk"] = np.where((self.merchants["suspicious"] >= 3) & (share >= 0.2), "suspicious",
                                                       np.where(self.merchants["suspicious"] >= 1, "review", "low"))
            self._dash_cache = None
            if persist:
                save_settings(self.settings)
                self.write_csv()
                self.rebuild_alerts()

    def write_csv(self):
        stage = self.stage
        ids = pd.read_csv(DATA / f"stage{stage}" / "transactions.csv", usecols=["transaction_id"])["transaction_id"]
        path, check = write_submission(ids, self.res.reset_index(drop=True), self.settings.get("team", "clickguard"), stage)
        self.meta.update({"submission": path.name, "check": check, "n_fraud": check["fraud"],
                          "n_review": int((self.res["risk_level"] == "review").sum()),
                          "t_review": self.settings["t_review"], "t_fraud": self.settings["t_fraud"]})
        (OUT / f"meta_stage{stage}.json").write_text(json.dumps(self.meta, indent=1))
        return path, check

    # ---------- alerts ----------
    def reasons(self, row) -> list[dict]:
        return risk_scoring.reasons_for(row)

    def rebuild_alerts(self):
        r = self.res[self.res["is_fraud"] == 1]
        rows = []
        for x in r.itertuples(index=False):
            rs = risk_scoring.reasons_for(pd.Series(x._asdict()), top=2)
            rows.append({"transaction_id": x.transaction_id, "tx_time": str(x.timestamp), "amount": float(x.amount),
                         "risk_score": float(x.risk_score), "risk_level": "suspicious",
                         "reason": "; ".join(i["description"] for i in rs) or "Совокупность признаков", "action": ACTION["suspicious"]})
        alert_service.rebuild(self.stage, rows)

    # ---------- background analysis ----------
    def start_analysis(self, stage: int):
        if not (DATA / f"stage{stage}" / "transactions.csv").exists():
            raise FileNotFoundError(f"Нет данных этапа {stage}: положите CSV в data/stage{stage}/")
        with self.lock:     # проверка и захват флага — одним шагом, иначе два запроса запустят два анализа
            if self.job["running"]:
                raise RuntimeError("Анализ уже выполняется")
            self.job.update(running=True, progress=0, message="Запуск", error=None, stage=stage,
                            started_at=datetime.now().isoformat(timespec="seconds"), finished_at=None)

        def prog(p, msg):
            self.job.update(progress=p, message=msg)

        def work():
            try:
                fraud_detection.run(stage, self.settings.get("team", "clickguard"), self.settings["t_review"], self.settings["t_fraud"], progress=prog)
                self.job.update(message="Загрузка результатов в память", progress=96)
                self.load(stage)
                self.rebuild_alerts()
                save_settings(self.settings)
                self.job.update(progress=100, message="Анализ завершён")
            except Exception as e:  # noqa
                log.error("analysis failed: %s\n%s", e, traceback.format_exc())
                self.job.update(error=str(e), message="Ошибка анализа")
            finally:
                self.job.update(running=False, finished_at=datetime.now().isoformat(timespec="seconds"))

        threading.Thread(target=work, daemon=True).start()


S = State()
