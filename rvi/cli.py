from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rvi.analyze import analyze_video
from rvi.certify import assert_certified, certify, write_certification
from rvi.config import load_store_config
from rvi.report import write_executive_pack
from rvi.synth import generate_sample


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Retail Video Intelligence")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sample = sub.add_parser("sample", help="Build sample reel, analyze, certify, write executive pack")
    p_sample.add_argument("--config", default="configs/sample_store.json")
    p_sample.add_argument("--out", default="outputs/sample")

    p_run = sub.add_parser("analyze", help="Analyze an existing floor video with a zone config")
    p_run.add_argument("--config", required=True)
    p_run.add_argument("--video", required=True)
    p_run.add_argument("--out", required=True)
    p_run.add_argument("--truth", help="Optional ground-truth JSON for certification")

    args = parser.parse_args(argv)
    if args.cmd == "sample":
        return _cmd_sample(Path(args.config), Path(args.out))
    return _cmd_analyze(Path(args.config), Path(args.video), Path(args.out), Path(args.truth) if args.truth else None)


def _cmd_sample(config_path: Path, out_dir: Path) -> int:
    config = load_store_config(config_path)
    sample_dir = out_dir / "footage"
    report_dir = out_dir / "report"
    generated = generate_sample(config, sample_dir)
    observed = analyze_video(config, generated["video"])
    cert = assert_certified(observed, generated["truth"])
    report_dir.mkdir(parents=True, exist_ok=True)
    write_certification(report_dir / "certification.json", cert)
    paths = write_executive_pack(config, observed, cert, report_dir)
    print(json.dumps({"certified": True, "video": generated["video"], **paths}, indent=2))
    return 0


def _cmd_analyze(config_path: Path, video: Path, out_dir: Path, truth_path: Path | None) -> int:
    config = load_store_config(config_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    observed = analyze_video(config, str(video))
    if truth_path:
        truth = json.loads(truth_path.read_text(encoding="utf-8"))
        cert = certify(observed, truth)
        write_certification(out_dir / "certification.json", cert)
        if not cert["certified"]:
            write_executive_pack(config, observed, cert, out_dir)
            print(json.dumps(cert, indent=2), file=sys.stderr)
            return 2
    else:
        cert = {
            "certified": False,
            "status": "UNVALIDATED LIVE RUN — calibrate zones before management circulation",
            "mismatches": [],
        }
        write_certification(out_dir / "certification.json", cert)
    paths = write_executive_pack(config, observed, cert, out_dir)
    print(json.dumps({"report": paths, "kpis": observed["kpis"], "certification": cert["status"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
