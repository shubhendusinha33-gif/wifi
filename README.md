# Retail Video Intelligence

Executive tool for recorded store-floor video. It answers, in **quantities**, where customers **stopped**, **picked**, **ignored**, left **empty-handed**, or **abandoned a filled basket** in the cash-till queue because of rush (a configurable time gap).

This repository ships a **sample technique first**. The sample reel is generated with known ground truth. Analysis must match that truth **exactly** or the pack is marked `FAILED — DO NOT CIRCULATE`. Top management should only open a report that shows **CERTIFIED FOR MANAGEMENT**.

## Setup with your restrictions (no admin, no installer, no scheduler)

Read **NO-ADMIN-SETUP.txt**. Short version: copy this folder to USB or Documents, double-click `run-sample.bat`. Packages stay in `.venv` inside the folder. Nothing is installed, nothing is scheduled.

## Sample technique (after the folder is in place)

```bash
python3 -m pip install -r requirements.txt
python3 -m rvi.cli sample --config configs/sample_store.json --out outputs/sample
```

Open `outputs/sample/report/executive_report.html`.

| KPI | Qty in sample |
| --- | ---: |
| Customers | 5 |
| Units picked | 6 |
| Empty-handed exits | 3 |
| Billed / filled exits | 2 |
| Filled baskets left in queue | 1 |
| Checkouts | 2 |

What the five scripted shoppers demonstrate:

- **C01** — stopped in Aisle A, picked 3 units, billed, left with basket.
- **C02** — ignored Aisle B, left empty-handed.
- **C03** — picked 2 at promo, waited through the **queue rush gap (6s in the sample)**, left the filled basket at the till queue, exited empty-handed.
- **C04** — picked 1 in Aisle C, ignored Aisle B, billed, left with basket.
- **C05** — stopped in Aisle A with **no** pickup, ignored promo, left empty-handed.

Hottest fixture in the sample: **Aisle A (3 units)**. Dead fixture: **Aisle B (2 ignores, 0 picks)**.

## Scale to real recorded footage

1. Copy `configs/sample_store.json` to `configs/<store>_cam1.json`.
2. Set `video.width`, `video.height`, `fps` to the camera file (must match exactly).
3. Draw zone rectangles in pixel coordinates: entrance, each shelf, queue, till, exit.
4. Set `queue_rush_gap_seconds` to the real walk-away threshold (operations usually use **90 seconds** — see `configs/live_store.example.json`). The sample uses 6s so a 42s reel can demonstrate the event.
5. Run:

```bash
python3 -m rvi.cli analyze --config configs/<store>_cam1.json --video /path/to/recording.mp4 --out outputs/<store>
```

Live files without the sample colour identities are **not auto-certified**. Do not send those HTML packs to management until a labelled calibration pass has been signed off.

## Definitions (locked)

- **Stop** — dwell in a shelf zone ≥ `stop_seconds` (pickup dwells count as stops).
- **Pick** — one unit taken at that fixture.
- **Ignore** — shelf visit 0.70s–`stop_seconds` with no pickup (corridor clips shorter than 0.70s are discarded so walkways do not pollute the ignore qty).
- **Empty-handed** — exit without a billed basket.
- **Abandoned basket** — filled basket remains in the queue after a wait ≥ `queue_rush_gap_seconds` during rush occupancy, and the customer does not complete till billing.

## Quality rule

If any certified KPI disagrees with ground truth, the CLI exits non-zero and the badge is red. Wrong numbers are not emitted as a silent success.
