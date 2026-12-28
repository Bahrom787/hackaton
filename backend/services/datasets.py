"""Какой набор данных открыт и куда пишутся результаты.

Правила выбора (переменные окружения или .env):
  DATA_DIR=<папка>  — брать CSV из этой папки (относительный путь считается от корня проекта);
  DEMO_MODE=1       — только синтетика: DATA_DIR или data/demo, другие данные в этом режиме не открываются;
  ничего не задано  — data/, если там есть CSV этапов; иначе синтетика из data/demo.

Синтетический набор узнаётся по файлу dataset.json, который пишет генератор (services/synthetic_data.py).
У каждого набора своя папка результатов, поэтому демо никогда не покажет результаты по другим данным."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DEFAULT_DIR = ROOT / "data"
DEMO_DIR = DEFAULT_DIR / "demo"
MARKER = "dataset.json"
STAGES = (1, 2)


def _flag(name: str) -> bool | None:
    v = os.getenv(name, "").strip().lower()
    return None if not v else v in ("1", "true", "yes", "on")


def _path(value: str) -> Path:
    p = Path(value.strip()).expanduser()
    return (p if p.is_absolute() else ROOT / p).resolve()


def has_transactions(d: Path) -> bool:
    return any((d / f"stage{s}" / "transactions.csv").exists() for s in STAGES)


def read_marker(d: Path) -> dict | None:
    """Описание синтетического набора или None, если папка создана не генератором."""
    try:
        m = json.loads((d / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return m if isinstance(m, dict) and m.get("synthetic") is True else None


def resolve() -> tuple[Path, bool]:
    """(папка данных, демо-режим)."""
    explicit = os.getenv("DATA_DIR", "").strip()
    demo = _flag("DEMO_MODE")
    if explicit:
        d = _path(explicit)
        if demo and has_transactions(d) and read_marker(d) is None:
            raise RuntimeError(f"DEMO_MODE=1, но в {d} лежат не синтетические данные. Уберите DATA_DIR или DEMO_MODE.")
        return d, bool(demo) or read_marker(d) is not None
    if demo or (demo is None and not has_transactions(DEFAULT_DIR)):
        if has_transactions(DEMO_DIR) and read_marker(DEMO_DIR) is None:
            raise RuntimeError(f"В {DEMO_DIR} лежат не синтетические данные: демо-режим их не открывает.")
        return DEMO_DIR, True
    return DEFAULT_DIR, False


def output_dir(data: Path) -> Path:
    if data == DEFAULT_DIR:
        return ROOT / "outputs"
    if data == DEMO_DIR:
        return ROOT / "outputs" / "demo"
    return ROOT / "outputs" / f"{data.name}-{hashlib.sha256(str(data).encode()).hexdigest()[:8]}"


DATA, DEMO = resolve()
OUT = output_dir(DATA)
OUT.mkdir(parents=True, exist_ok=True)


def complaints_file() -> Path:
    """Жалобы лежат рядом с данными. Корневой complaints.csv относится только к папке data/."""
    p = DATA / "complaints.csv"
    return ROOT / "complaints.csv" if DATA == DEFAULT_DIR and not p.exists() else p


def ensure_demo_data() -> None:
    """В демо-режиме создаёт синтетику при первом запуске."""
    if DEMO and not has_transactions(DATA):
        from .synthetic_data import generate, write
        write(generate(), DATA)
