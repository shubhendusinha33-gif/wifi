from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_sample_pack_is_certified() -> None:
    out = ROOT / "outputs" / "pytest-sample"
    cmd = [sys.executable, "-m", "rvi.cli", "sample", "--config", str(ROOT / "configs" / "sample_store.json"), "--out", str(out)]
    proc = subprocess.run(cmd, cwd=ROOT, check=True, capture_output=True, text=True)
    payload = json.loads(proc.stdout)
    assert payload["certified"] is True
    cert = json.loads((out / "report" / "certification.json").read_text(encoding="utf-8"))
    assert cert["certified"] is True
    kpis = json.loads((out / "report" / "kpis.json").read_text(encoding="utf-8"))["kpis"]
    assert kpis["customers"] == 5
    assert kpis["picks_units"] == 6
    assert kpis["empty_handed_exits"] == 3
    assert kpis["filled_exits"] == 2
    assert kpis["abandoned_baskets_at_queue"] == 1
    assert kpis["checkouts"] == 2
    html = (out / "report" / "executive_report.html").read_text(encoding="utf-8")
    assert "CERTIFIED FOR MANAGEMENT" in html
    assert (out / "footage" / "sample_floor.mp4").stat().st_size > 10000
