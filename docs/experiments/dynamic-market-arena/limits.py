"""Prepare the registered trading restrictions as isolated, fingerprinted arena overlays."""

import argparse
import hashlib
from pathlib import Path

EXPECTED = {
    "dynamic_market.py": "4148b057366b8a1431093f4bd0de2d89ac4f2fd5fb01aa1199eb7d60ecbc2415",
    "dynamic_trade_policy.py": "35d1bcfdbbcb02847cf38687a86290098fa20906399b66f110738d1cbd7861fa",
}

# These additions run inside each variant's isolated package. The standard arena
# fingerprints the whole resulting module, including the unchanged price evaluator.
ADDITIONS = {
    "first_invited": """

class _FirstInvited(DynamicTradePolicy):
    def propose_quote(self, view, history):
        quote = super().propose_quote(view, history)
        if quote is None:
            return None
        return QuoteRequest(quote.audience[:1], quote.give, quote.receive)


DynamicTradePolicy = _FirstInvited
""",
    "one_submission": """

class _OneSubmission(DynamicTradePolicy):
    def propose_quote(self, view, history):
        if history.remaining != 3:
            return None
        return super().propose_quote(view, TurnHistory(1, history.declined, history.settled))


DynamicTradePolicy = _OneSubmission
""",
    "one_requested_card": """

_all_prices_for_goals = _prices_for_goals


@lru_cache(maxsize=4096)
def _prices_for_goals(hand, costs):
    return tuple(p for p in _all_prices_for_goals(hand, costs) if sum(p.receive) == 1)
""",
}


def variant_sources(base, variant):
    files = {name: (base / name).read_bytes() for name in EXPECTED}
    if any(hashlib.sha256(data).hexdigest() != EXPECTED[name] for name, data in files.items()):
        raise ValueError("base overlay differs from the frozen candidate")
    files["dynamic_trade_policy.py"] += ADDITIONS[variant].encode()
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    for variant in ADDITIONS:
        target = args.output / variant
        target.mkdir(parents=True, exist_ok=True)
        for name, data in variant_sources(args.base, variant).items():
            path = target / name
            if path.exists() and path.read_bytes() != data:
                raise ValueError(f"existing overlay differs: {path}")
            if not path.exists():
                path.write_bytes(data)
            print(variant, name, hashlib.sha256(data).hexdigest())
