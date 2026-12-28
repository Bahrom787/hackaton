import json, os

from .services.datasets import DATA, DEMO, OUT   # заодно читает .env

SETTINGS_FILE = OUT / "settings.json"

DEFAULTS = {
    # финальная сдача — по этапу 2: если его данные на месте, он открывается по умолчанию
    "stage": int(os.getenv("STAGE", "2" if DEMO or (DATA / "stage2" / "transactions.csv").exists() else "1")),
    "team": os.getenv("TEAM_NAME", "clickguard"),
    "t_review": float(os.getenv("RISK_REVIEW_THRESHOLD", "30")),
    "t_fraud": float(os.getenv("RISK_FRAUD_THRESHOLD", "50")),
}


def load_settings() -> dict:
    s = dict(DEFAULTS)
    if SETTINGS_FILE.exists():
        try:
            s.update(json.loads(SETTINGS_FILE.read_text()))
        except Exception:
            pass
    return s


def save_settings(s: dict):
    SETTINGS_FILE.parent.mkdir(exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(s, indent=1))
