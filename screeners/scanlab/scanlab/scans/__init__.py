"""Scan registry. Add a scan by creating scans/<name>/ and registering it here."""

from __future__ import annotations

from scanlab.scans.antifragile.scan import AntifragileScan
from scanlab.scans.base import Scan
from scanlab.scans.pocket_pivot.scan import PocketPivotScan
from scanlab.scans.sector_rotation.scan import SectorRotationScan
from scanlab.scans.volatility_compression.scan import VolatilityCompressionScan

REGISTRY: dict[str, type[Scan]] = {
    AntifragileScan.name: AntifragileScan,
    PocketPivotScan.name: PocketPivotScan,
    VolatilityCompressionScan.name: VolatilityCompressionScan,
    SectorRotationScan.name: SectorRotationScan,
}


def get_scan(name: str) -> type[Scan]:
    try:
        return REGISTRY[name]
    except KeyError:
        raise SystemExit(f"unknown scan '{name}'. Available: {', '.join(sorted(REGISTRY))}") from None
