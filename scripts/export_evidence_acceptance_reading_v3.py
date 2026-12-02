"""Build isolated report exports from one bound offline run bundle."""
from __future__ import annotations

import argparse
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from finrun_agent.evidence_reading_acceptance_v3 import build_reading, render_html, render_markdown, zip_bytes


def chart_files(reading):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    from matplotlib.font_manager import FontProperties
    font_path = Path("C:/Windows/Fonts/msyh.ttc")
    font = FontProperties(fname=str(font_path)) if font_path.is_file() else FontProperties()
    result = {}
    for metric in reading["metrics"]:
        if metric["status"] != "available":
            continue
        values = metric["values"]
        numbers = [float(Decimal(str(item.get("value_decimal", item.get("value")))) / Decimal(100000000)) for item in values]
        figure = Figure(figsize=(6.4, 2.8), layout="constrained", facecolor="white")
        axes = figure.subplots()
        bars = axes.barh([1, 0], numbers, color=["#7798aa", "#126a83"], height=0.42)
        axes.set_yticks([1, 0], [item["period_end"] for item in values])
        axes.set_xlabel("亿美元（显示换算）", fontproperties=font)
        axes.set_title(metric["label"], fontproperties=font, loc="left", fontsize=15)
        low, high = min(0, *numbers), max(0, *numbers)
        span = max(high - low, 1)
        axes.set_xlim(low - span * .08, high + span * .38)
        axes.axvline(0, color="#647482", linewidth=.7)
        for bar, item in zip(bars, values):
            axes.annotate(item["display"], (bar.get_width(), bar.get_y() + bar.get_height()/2),
                          xytext=(5 if bar.get_width() >= 0 else -5, 0), textcoords="offset points",
                          va="center", ha="left" if bar.get_width() >= 0 else "right", fontproperties=font, fontsize=12)
        axes.spines[["top", "right", "left"]].set_visible(False)
        axes.tick_params(axis="y", length=0)
        stream = io.BytesIO()
        with matplotlib.rc_context({"svg.hashsalt": reading["reading_sha256"]}):
            figure.savefig(stream, format="svg", metadata={"Date": None, "Creator": "FinRun isolated acceptance report"})
        result["charts/" + metric["field"] + ".svg"] = stream.getvalue()
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    bundle = json.loads(args.bundle.read_text(encoding="utf8"))
    reading = build_reading(bundle)
    import jsonschema
    schema_path = ROOT / "contracts/schemas/financial-evidence-reading.acceptance.v3.schema.json"
    jsonschema.Draft202012Validator(json.loads(schema_path.read_text(encoding="utf8")), format_checker=jsonschema.FormatChecker()).validate(reading)
    charts = chart_files(reading)
    args.output.mkdir(parents=True, exist_ok=False)
    members = {"reading.json": json.dumps(reading, ensure_ascii=False, indent=2).encode("utf8"),
               "report.html": render_html(reading).encode("utf8"), "report.md": render_markdown(reading).encode("utf8"),
               "report.zip": zip_bytes(reading, charts), **charts}
    records = []
    for name, content in members.items():
        target = args.output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(content)
        records.append({"path": name, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()})
    with (args.output / "export-manifest.json").open("x", encoding="utf8") as stream:
        json.dump({"status": "research_acceptance_candidate_not_published", "bundle_sha256": hashlib.sha256(args.bundle.read_bytes()).hexdigest(),
                   "reading_sha256": reading["reading_sha256"], "schema_sha256": hashlib.sha256(schema_path.read_bytes()).hexdigest(),
                   "files": records}, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"company": reading["company"]["ticker"], "claims": len(reading["claims"]), "evidence": len(reading["evidence"])}))


if __name__ == "__main__":
    main()
