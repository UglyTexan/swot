"""Persistence: approved settings per scan, and the full record of every run.

Layout (all committed to git so scheduled cloud sessions share one history):
  settings/<scan>.json                 approved settings + who/when/why
  runs/<scan>/<as_of>/settings.json    settings used by that run
  runs/<scan>/<as_of>/briefing.json    market briefing at run time
  runs/<scan>/<as_of>/results.csv.gz   every symbol, every metric, pass/fail per criterion
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from scanlab.scans.base import settings_from_dict, settings_to_dict


class SettingsStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    def path(self, scan_name: str) -> Path:
        return self._root / f"{scan_name}.json"

    def load(self, scan_name: str, settings_type: type) -> tuple[Any, dict]:
        """(settings, metadata). Falls back to the scan's defaults when nothing is approved yet."""
        p = self.path(scan_name)
        if not p.exists():
            return settings_type(), {"source": "defaults (nothing approved yet)"}
        doc = json.loads(p.read_text())
        return settings_from_dict(settings_type, doc["values"]), {k: v for k, v in doc.items() if k != "values"}

    def approve(self, scan_name: str, settings: Any, source: str, note: str = "") -> Path:
        p = self.path(scan_name)
        p.parent.mkdir(parents=True, exist_ok=True)
        doc = {"approved_at": datetime.now().isoformat(timespec="seconds"), "source": source,
               "note": note, "values": settings_to_dict(settings)}
        p.write_text(json.dumps(doc, indent=2) + "\n")
        return p


@dataclass
class RunRecord:
    as_of: str
    settings: dict
    briefing: dict | None
    frame: pd.DataFrame


class RunStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    def save(self, scan_name: str, as_of: str, settings: Any, briefing: dict | None,
             frame: pd.DataFrame, meta: dict | None = None) -> Path:
        """Idempotent per (scan, as_of): re-running on the same data date overwrites."""
        d = self._root / scan_name / as_of
        d.mkdir(parents=True, exist_ok=True)
        (d / "settings.json").write_text(json.dumps(
            {"values": settings_to_dict(settings), **(meta or {})}, indent=2) + "\n")
        (d / "briefing.json").write_text(json.dumps(briefing, indent=2) + "\n")
        frame.to_csv(d / "results.csv.gz", index=False)
        return d

    def load_all(self, scan_name: str) -> list[RunRecord]:
        base = self._root / scan_name
        if not base.exists():
            return []
        records = []
        for d in sorted(p for p in base.iterdir() if (p / "results.csv.gz").exists()):
            records.append(RunRecord(
                as_of=d.name,
                settings=json.loads((d / "settings.json").read_text()),
                briefing=json.loads((d / "briefing.json").read_text()),
                frame=pd.read_csv(d / "results.csv.gz"),
            ))
        return records
