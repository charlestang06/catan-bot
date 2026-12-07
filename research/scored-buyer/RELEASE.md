# V13.0.0 Compact256 scored buyer

This source distribution runs V13 in the four-seat production simulator. V13 uses native Compact256 for physical play, offers and seller replies. When native and V11 choose different final prices, V13 evaluates their choices on the same two plausible assignments of hidden cards. It switches only if V11’s choice has the highest mean win probability by more than 0.000001.

Unzip the release and open a terminal in the extracted directory. Install the locked Python dependencies once, then replay the recorded buyer decisions. The replay works without Git, a GPU or external model weights.

```sh
uv sync --frozen --no-install-project
.venv/bin/python -B v13.py replay --show 902689203 2 32
.venv/bin/python -B v13.py compare
```

For live games, use Apple Silicon macOS with Metal, the authorized Compact256 worker and model, the CPU value and opening services, and the eight fingerprinted local study inputs. Run `v13.py materials` to list the required files. The original 16-board repeat manifest is included. The V13 guide gives the environment, restore, verification and match commands. [V13 guide](https://charlestang06.github.io/colonist-rl/v13/) · [Third-party terms](https://github.com/charlestang06/colonist-rl/blob/v13.0.0/THIRD_PARTY.md)
