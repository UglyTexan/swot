"""Scan registry. Add a scan by creating scans/<name>/ and registering it here."""

from __future__ import annotations

from scanlab.scans.antifragile.scan import AntifragileScan
from scanlab.scans.base import Scan

REGISTRY: dict[str, type[Scan]] = {
    AntifragileScan.name: AntifragileScan,
}


def get_scan(name: str) -> type[Scan]:
    try:
        return REGISTRY[name]
    except KeyError:
        raise SystemExit(f"unknown scan '{name}'. Available: {', '.join(sorted(REGISTRY))}") from None
