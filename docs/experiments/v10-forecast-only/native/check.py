"""Check the plain desktop V10 selector with the published JSettlers referee and receipt audit."""

import argparse
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
REFEREE = ROOT / "docs/experiments/opponent-hand-forecast/live/native_check.py"
MODEL = (
    "v9-neural-economic-value+robber-forecast+discard-value"
    "+v10-opening-market+v10-race+v10-contingent-market+forecast-hands"
)


def check(output: Path, jar: Path):
    spec = spec_from_file_location("native_forecast_game", REFEREE)
    verifier = module_from_spec(spec)
    spec.loader.exec_module(verifier)
    # Reuse the native game and full public-offer audit with this release's
    # expected worker identity. The original verifier and receipts stay reproducible.
    verifier.MODELS = {"v10": MODEL}
    verifier.run(output.resolve(), jar.resolve(), "v10")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="fresh directory for logs and game artifacts")
    parser.add_argument("--jar", type=Path,
                        default=ROOT / "runs/jsettlers/jsettlers-2.6.10-full.jar")
    args = parser.parse_args()
    check(args.output, args.jar)
