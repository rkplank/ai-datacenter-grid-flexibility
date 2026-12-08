"""Run the full pipeline in order: toy -> Michigan core -> sensitivities -> validation -> figures.

Usage:  python run_all.py [--skip-sens] [--skip-validation]
Approximate runtimes with HiGHS on a laptop: toy ~5 s, core ~1 min, sensitivities ~6-12 min,
validation ~3-8 min, figures ~10 s.
"""

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run(*args):
    t0 = time.time()
    print(f"\n>>> python {' '.join(args)}", flush=True)
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)
    print(f"<<< done in {time.time() - t0:.0f} s", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--skip-sens", action="store_true", help="skip run_sensitivities.py")
    ap.add_argument("--skip-validation", action="store_true", help="skip run_validation.py")
    args = ap.parse_args()

    run("run_toy.py")
    run("run_michigan.py")
    if not args.skip_sens:
        run("run_sensitivities.py")
    if not args.skip_validation:
        run("run_validation.py")
    run("-m", "src.plots")
    run("src/slide_assets.py")
    run("-m", "src.key_findings")


if __name__ == "__main__":
    main()
