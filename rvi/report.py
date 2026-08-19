from __future__ import annotations

import base64
import json
from io import BytesIO
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from rvi.config import StoreConfig


def write_executive_pack(config: StoreConfig, result: dict, cert: dict, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    charts = _render_charts(config, result, out_dir)
    _write_tables(result, out_dir)
    payload = {
        "store_id": result["store_id"],
        "store_name": result["store_name"],
        "kpis": result["kpis"],
        "picks_by_zone": result["picks_by_zone"],
        "stops_by_zone": result["stops_by_zone"],
        "ignore_by_zone": result["ignore_by_zone"],
        "zone_rows": result["zone_rows"],
        "journeys": result["journeys"],
        "events": result["events"],
        "certification": cert,
    }
    (out_dir / "kpis.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    html_path = out_dir / "executive_report.html"
    html_path.write_text(_html(config, result, cert, charts), encoding="utf-8")
    return {"html": str(html_path), "kpis": str(out_dir / "kpis.json")}


def _write_tables(result: dict, out_dir: Path) -> None:
    pd.DataFrame(result["zone_rows"]).to_csv(out_dir / "zone_kpis.csv", index=False)
    pd.DataFrame(result["journeys"]).to_csv(out_dir / "customer_journeys.csv", index=False)
    pd.DataFrame(result["events"]).to_csv(out_dir / "events.csv", index=False)


def _render_charts(config: StoreConfig, result: dict, out_dir: Path) -> dict[str, str]:
    encoded: dict[str, str] = {}
    zones = [z.id for z in config.zones if z.kind == "shelf"]
    picks = [int(result["picks_by_zone"].get(z, 0)) for z in zones]
    stops = [int(result["stops_by_zone"].get(z, 0)) for z in zones]
    ignores = [int(result["ignore_by_zone"].get(z, 0)) for z in zones]

    fig, ax = plt.subplots(figsize=(9.2, 4.2))
    x = np.arange(len(zones))
    w = 0.25
    ax.bar(x - w, stops, w, label="Stops (qty)", color="#1f4e79")
    ax.bar(x, picks, w, label="Picks (units)", color="#2e7d4f")
    ax.bar(x + w, ignores, w, label="Ignored (qty)", color="#b45309")
    ax.set_xticks(x, zones)
    ax.set_ylabel("Quantity")
    ax.set_title("Zone performance — stops, picks, ignores")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    encoded["zone"] = _save(fig, out_dir / "chart_zone_performance.png")

    fig, ax = plt.subplots(figsize=(7.2, 4.0))
    labels = ["Filled exit\n(billed)", "Empty-handed\nexit", "Abandoned basket\nat queue"]
    vals = [
        result["kpis"]["filled_exits"],
        result["kpis"]["empty_handed_exits"],
        result["kpis"]["abandoned_baskets_at_queue"],
    ]
    ax.bar(labels, vals, color=["#2e7d4f", "#7a1f1f", "#5b3ea6"])
    for i, v in enumerate(vals):
        ax.text(i, v + 0.05, str(v), ha="center", va="bottom", fontsize=12, fontweight="bold")
    ax.set_ylabel("Customers (qty)")
    ax.set_title("Conversion vs walk-away vs rush abandonment")
    ax.set_ylim(0, max(vals) + 1.4)
    encoded["outcome"] = _save(fig, out_dir / "chart_outcomes.png")

    fig, ax = plt.subplots(figsize=(8.6, 3.6))
    ts = [t for t, _ in result["queue_series"]]
    occ = [o for _, o in result["queue_series"]]
    ax.fill_between(ts, occ, color="#5b8def", alpha=0.35)
    ax.plot(ts, occ, color="#1f4e79", lw=2)
    ax.axhline(config.thresholds.queue_rush_occupancy, color="#b45309", ls="--", label="Rush occupancy")
    ax.set_xlabel("Time (sec)")
    ax.set_ylabel("People in queue")
    ax.set_title(f"Cash-till queue load (abandonment gap = {config.thresholds.queue_rush_gap_seconds:.0f}s)")
    ax.legend()
    ax.grid(alpha=0.3)
    encoded["queue"] = _save(fig, out_dir / "chart_queue.png")

    heat = result["heatmap"]
    fig, ax = plt.subplots(figsize=(9.2, 5.2))
    ax.imshow(np.zeros((config.height, config.width, 3), dtype=np.uint8) + 245)
    overlay = ax.imshow(heat, cmap="hot", alpha=0.85)
    for zone in config.zones:
        ax.add_patch(
            plt.Rectangle(
                (zone.x1, zone.y1),
                zone.x2 - zone.x1,
                zone.y2 - zone.y1,
                fill=False,
                edgecolor="white",
                lw=1.0,
            )
        )
        ax.text(zone.x1 + 6, zone.y1 + 16, zone.id, color="white", fontsize=7)
    fig.colorbar(overlay, ax=ax, fraction=0.03, label="Dwell (frame-hits)")
    ax.set_title("Where customers stopped / spent time")
    ax.set_axis_off()
    encoded["heat"] = _save(fig, out_dir / "chart_heatmap.png")
    return encoded


def _save(fig, path: Path) -> str:
    fig.tight_layout()
    fig.savefig(path, dpi=140)
    buf = BytesIO()
    fig.savefig(buf, format="png", dpi=140)
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _html(config: StoreConfig, result: dict, cert: dict, charts: dict[str, str]) -> str:
    k = result["kpis"]
    badge = cert["status"]
    color = "#166534" if cert["certified"] else "#991b1b"
    rows = "".join(
        f"<tr><td>{r['zone']}</td><td>{r['label']}</td><td class='n'>{r['stops']}</td>"
        f"<td class='n'>{r['picks_units']}</td><td class='n'>{r['ignores']}</td></tr>"
        for r in result["zone_rows"]
    )
    journeys = "".join(
        f"<tr><td>{j['customer']}</td><td class='n'>{j['picks_units']}</td>"
        f"<td>{'Yes' if j['checked_out'] else 'No'}</td>"
        f"<td>{'Yes' if j['abandoned_basket'] else 'No'}</td>"
        f"<td>{j['exit'].replace('_', ' ')}</td><td>{j['path']}</td></tr>"
        for j in result["journeys"]
    )
    mismatches = ""
    if cert["mismatches"]:
        mismatches = "<ul>" + "".join(f"<li>{m}</li>" for m in cert["mismatches"]) + "</ul>"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <title>Executive floor report — {config.store_name}</title>
  <style>
    :root {{ font-family: "Segoe UI", Arial, sans-serif; color: #111827; }}
    body {{ margin: 0; background: #eef2f6; }}
    header {{ background: #102a43; color: #fff; padding: 28px 40px; }}
    header p {{ opacity: .85; margin: 8px 0 0; }}
    main {{ padding: 24px 40px 48px; max-width: 1180px; margin: 0 auto; }}
    .badge {{ display: inline-block; background: {color}; color: #fff; padding: 6px 12px; border-radius: 99px; font-size: 12px; letter-spacing: .04em; }}
    .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin: 20px 0 28px; }}
    .card {{ background: #fff; border-radius: 12px; padding: 16px 18px; box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
    .card .v {{ font-size: 32px; font-weight: 700; }}
    .card .l {{ color: #4b5563; font-size: 13px; margin-top: 4px; }}
    h2 {{ font-size: 18px; margin: 28px 0 10px; }}
    img {{ width: 100%; border-radius: 10px; background: #fff; }}
    table {{ width: 100%; border-collapse: collapse; background: #fff; border-radius: 10px; overflow: hidden; }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid #e5e7eb; text-align: left; font-size: 14px; }}
    th {{ background: #f3f4f6; }}
    td.n {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
    .note {{ background: #fff; padding: 16px 18px; border-radius: 12px; line-height: 1.5; }}
  </style>
</head>
<body>
<header>
  <div class="badge">{badge}</div>
  <h1>Store floor video intelligence</h1>
  <p>{config.store_name} · Store ID {config.store_id} · Queue rush gap {config.thresholds.queue_rush_gap_seconds:.0f}s · Sample technique pack</p>
</header>
<main>
  <section class="kpis">
    <div class="card"><div class="v">{k['customers']}</div><div class="l">Customers tracked (qty)</div></div>
    <div class="card"><div class="v">{k['picks_units']}</div><div class="l">Units picked (qty)</div></div>
    <div class="card"><div class="v">{k['stop_events']}</div><div class="l">Stop / dwell events (qty)</div></div>
    <div class="card"><div class="v">{k['ignore_events']}</div><div class="l">Ignored shelf visits (qty)</div></div>
    <div class="card"><div class="v">{k['filled_exits']}</div><div class="l">Left with billed basket (qty)</div></div>
    <div class="card"><div class="v">{k['empty_handed_exits']}</div><div class="l">Left empty-handed (qty)</div></div>
    <div class="card"><div class="v">{k['abandoned_baskets_at_queue']}</div><div class="l">Filled baskets left in queue (qty)</div></div>
    <div class="card"><div class="v">{k['checkouts']}</div><div class="l">Successful checkouts (qty)</div></div>
  </section>

  <h2>Where they stopped, picked, and ignored</h2>
  <img alt="Zone performance" src="data:image/png;base64,{charts['zone']}"/>

  <div class="grid">
    <div>
      <h2>Outcomes</h2>
      <img alt="Outcomes" src="data:image/png;base64,{charts['outcome']}"/>
    </div>
    <div>
      <h2>Cash-till rush</h2>
      <img alt="Queue" src="data:image/png;base64,{charts['queue']}"/>
    </div>
  </div>

  <h2>Dwell heatmap</h2>
  <img alt="Heatmap" src="data:image/png;base64,{charts['heat']}"/>

  <h2>Zone quantities</h2>
  <table>
    <tr><th>Zone</th><th>Name</th><th>Stops</th><th>Picks (units)</th><th>Ignored</th></tr>
    {rows}
  </table>

  <h2>Customer journeys</h2>
  <table>
    <tr><th>ID</th><th>Picks</th><th>Checkout</th><th>Abandoned basket</th><th>Exit</th><th>Path</th></tr>
    {journeys}
  </table>

  <h2>How to read this (management)</h2>
  <div class="note">
    <p><b>Stop</b> — customer dwell in a shelf zone long enough to consider product (includes pickup dwells).</p>
    <p><b>Pick</b> — unit taken from that zone. Highest pick qty is the hottest fixture.</p>
    <p><b>Ignore</b> — entered the zone and left without a pickup (dead fixture / poor facing).</p>
    <p><b>Empty-handed</b> — exited without a billed basket (includes people who abandoned a filled basket in queue).</p>
    <p><b>Abandoned basket at cash till</b> — waited in queue at least {config.thresholds.queue_rush_gap_seconds:.0f} seconds during rush occupancy, then left the filled basket behind. This is a service-loss event, not a merchandising miss.</p>
    {mismatches}
  </div>
</main>
</body>
</html>
"""
