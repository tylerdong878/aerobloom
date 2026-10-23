import argparse
import sys
from datetime import datetime
from pathlib import Path

from . import frames, plants, report

REPORTS = Path(__file__).resolve().parents[2] / "reports"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="aerobloom-process",
                                 description="Analyse plant health in drone photos and videos.")
    ap.add_argument("inputs", nargs="+", help="photos, videos or folders of them")
    ap.add_argument("-o", "--out", type=Path, help="report folder (default: processing/reports/<time>)")
    ap.add_argument("--interval", type=float, default=1.0, help="seconds of video per analysed frame (default 1)")
    ap.add_argument("--min-sharpness", type=float, default=20.0, help="drop blurrier video frames (default 20)")
    ap.add_argument("--dedupe", type=float, default=4.0, help="drop video frames this similar to the last (default 4, 0 keeps all)")
    ap.add_argument("--min-plant-area", type=float, default=0.002, help="smallest plant, as a fraction of the frame")
    ap.add_argument("--max-plant-area", type=float, default=0.3,
                    help="bigger green areas count as lawn/ground cover (default 0.3; raise for close-ups)")
    ap.add_argument("--white-balance", action="store_true", help="grey-world white balance first (warm indoor light)")
    args = ap.parse_args(argv)

    settings = plants.Settings(min_plant_area=args.min_plant_area, max_plant_area=args.max_plant_area,
                               white_balance=args.white_balance)
    out = args.out or REPORTS / f"{datetime.now():%Y%m%d-%H%M%S}"
    rep = report.Report(out, settings)
    try:
        for frame in frames.frames(args.inputs, args.interval, args.min_sharpness, args.dedupe):
            a = plants.analyse(frame.image, settings)
            rep.add(frame, a)
            where = frame.source.name + (f" @ {frame.time_s:.1f}s" if frame.time_s is not None else "")
            result = f"{len(a.plants)} plants, score {a.score:.0f} ({a.label})" if a.plants else "no plants"
            print(f"{where}: {result}")
    except ValueError as e:
        sys.exit(f"error: {e}")

    s = rep.write()
    print(f"\n{s['frames']} frames, {s['plants']} plants ({', '.join(f'{v} {k}' for k, v in s['labels'].items())})")
    if s["mean_score"] is not None:
        print(f"mean score {s['mean_score']:.0f}")
    print(f"report: {out / 'index.html'}")


if __name__ == "__main__":
    main()
