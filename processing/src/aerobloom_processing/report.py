"""Annotated frames plus JSON, CSV and HTML reports."""
import csv
import html
import json
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

COLOURS = {"healthy": (90, 200, 60), "watch": (0, 190, 255), "stressed": (60, 60, 235)}  # BGR


def frame_name(frame):
    stem = frame.source.stem
    return f"{stem}_{frame.time_s:07.2f}s" if frame.time_s is not None else stem


def overlay(bgr, analysis):
    """Dims everything that isn't plant, tints yellow/brown foliage, outlines each plant by health."""
    out = bgr.copy()
    out[~analysis.masks["plant"] & ~analysis.masks["ground"]] //= 3
    out[analysis.masks["ground"]] //= 2
    m = analysis.masks
    out[m["yellow"]] = (0.4 * out[m["yellow"]] + 0.6 * np.array([0, 230, 255])).astype(np.uint8)
    out[m["brown"]] = (0.4 * out[m["brown"]] + 0.6 * np.array([30, 60, 140])).astype(np.uint8)
    k = bgr.shape[0] / 720
    for i, p in enumerate(analysis.plants, 1):
        colour = COLOURS[p.label]
        cv2.drawContours(out, [p.contour], -1, colour, max(2, round(3 * k)), cv2.LINE_AA)
        x, y, _, _ = p.bbox
        tag = f"#{i} {p.score:.0f} {p.label}"
        org = (x, max(int(22 * k), y - int(8 * k)))
        cv2.putText(out, tag, org, cv2.FONT_HERSHEY_SIMPLEX, 0.7 * k, (0, 0, 0), max(1, round(4 * k)), cv2.LINE_AA)
        cv2.putText(out, tag, org, cv2.FONT_HERSHEY_SIMPLEX, 0.7 * k, colour, max(1, round(2 * k)), cv2.LINE_AA)
    return out


class Report:
    def __init__(self, out_dir, settings):
        self.dir = Path(out_dir)
        (self.dir / "frames").mkdir(parents=True, exist_ok=True)
        self.settings = settings
        self.rows = []

    def add(self, frame, analysis):
        name = frame_name(frame)
        cv2.imwrite(str(self.dir / "frames" / f"{name}.jpg"), overlay(frame.image, analysis),
                    [cv2.IMWRITE_JPEG_QUALITY, 90])
        self.rows.append({
            "source": str(frame.source), "time_s": None if frame.time_s is None else round(frame.time_s, 2),
            "image": f"frames/{name}.jpg", "sharpness": round(frame.sharpness, 1),
            "cover": round(analysis.cover, 4), "ground_cover": round(analysis.ground_cover, 4),
            "score": None if analysis.score is None else round(analysis.score, 1), "label": analysis.label,
            "plants": [p.to_dict() for p in analysis.plants],
        })

    def summary(self):
        scored = [r for r in self.rows if r["score"] is not None]
        plants = [p for r in self.rows for p in r["plants"]]
        counts = {k: sum(p["label"] == k for p in plants) for k in COLOURS}
        return {
            "frames": len(self.rows), "frames_with_plants": len(scored), "plants": len(plants),
            "labels": counts,
            "mean_score": round(sum(r["score"] for r in scored) / len(scored), 1) if scored else None,
            "worst": sorted(scored, key=lambda r: r["score"])[0]["image"] if scored else None,
        }

    def write(self):
        summary = self.summary()
        data = {"generated": datetime.now().isoformat(timespec="seconds"), "settings": vars(self.settings),
                "summary": summary, "frames": self.rows}
        (self.dir / "report.json").write_text(json.dumps(data, indent=2))
        with open(self.dir / "plants.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["source", "time_s", "image", "plant", "score", "label", "area_frac", "green_frac",
                        "yellow_frac", "brown_frac", "exg", "vari"])
            for r in self.rows:
                for i, p in enumerate(r["plants"], 1):
                    w.writerow([r["source"], r["time_s"], r["image"], i, p["score"], p["label"], p["area_frac"],
                                p["green_frac"], p["yellow_frac"], p["brown_frac"], p["exg"], p["vari"]])
        (self.dir / "index.html").write_text(_html(data))
        return summary


def _html(data):
    s = data["summary"]
    esc = html.escape
    rows = sorted(data["frames"], key=lambda r: (r["score"] is None, r["score"] if r["score"] is not None else 0))
    cards = []
    for r in rows:
        where = esc(Path(r["source"]).name) + (f" @ {r['time_s']:.1f}s" if r["time_s"] is not None else "")
        score = "no plants" if r["score"] is None else f"{r['score']:.0f} · {r['label']}"
        cls = r["label"] or "none"
        plants = "".join(
            f"<li>#{i} <b>{p['score']:.0f}</b> {p['label']}: green {p['green_frac']:.0%}, "
            f"yellow {p['yellow_frac']:.0%}, brown {p['brown_frac']:.0%}</li>"
            for i, p in enumerate(r["plants"], 1))
        cards.append(f"""<figure class="{cls}"><a href="{esc(r['image'])}"><img src="{esc(r['image'])}" loading="lazy"></a>
<figcaption><span class="score">{score}</span><span class="where">{where}</span><ul>{plants}</ul></figcaption></figure>""")
    counts = " · ".join(f"{v} {k}" for k, v in s["labels"].items())
    mean = "–" if s["mean_score"] is None else f"{s['mean_score']:.0f}"
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Plant health report</title><style>
:root{{--bg:#f6f7f5;--fg:#1d2420;--card:#fff;--muted:#66706a;--line:#dde2de}}
@media (prefers-color-scheme:dark){{:root{{--bg:#151917;--fg:#e4e9e5;--card:#1e2421;--muted:#9aa49e;--line:#2c3430}}}}
body{{margin:0;padding:24px 16px;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,sans-serif}}
main{{max-width:1200px;margin:auto}} h1{{margin:0 0 4px;font-size:22px}} .meta{{color:var(--muted);margin-bottom:20px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:14px}}
figure{{margin:0;background:var(--card);border:1px solid var(--line);border-left:4px solid var(--muted);border-radius:8px;overflow:hidden}}
figure.healthy{{border-left-color:#3cc85a}} figure.watch{{border-left-color:#ffbe00}} figure.stressed{{border-left-color:#eb3c3c}}
img{{width:100%;display:block}} figcaption{{padding:10px 12px}} .score{{font-weight:600;display:block}}
.where{{color:var(--muted);font-size:13px}} ul{{margin:6px 0 0;padding-left:18px;font-size:13px}}
</style></head><body><main><h1>Plant health report</h1>
<div class="meta">{data['generated']} · {s['frames']} frames, {s['plants']} plants ({counts}) · mean score {mean}. Worst first.</div>
<div class="grid">{''.join(cards)}</div></main></body></html>"""
