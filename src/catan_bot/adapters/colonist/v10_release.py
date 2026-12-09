"""Load the exact V10.0.0 policy for the shared Colonist seat."""

from __future__ import annotations

import io
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import asdict
from importlib import import_module, util
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from ...contracts import Action, Observation
from ...dynamic_market import Quote, QuoteRequest, TurnHistory
from ..errors import PerceptionError
from ..observation_io import observation_to_dict

REPOSITORY = Path(__file__).resolve().parents[4]
RELEASE = "v10.0.0"
REVISION = "f73adf2405f77bc3398ee50053d16b693cec1f3d"
SELECTOR = "v10-ladder"


@contextmanager
def v10_seat_policy(repository: Path = REPOSITORY):
    """Yield a factory for independent V10 seat policies using the pinned release checkout."""
    try:
        archive = subprocess.run(
            ["git", "-C", str(repository), "archive", "--format=zip", REVISION, "src/colonist_rl"],
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise PerceptionError(
            f"V10 release {REVISION} is unavailable. Fetch it with git fetch origin tag {RELEASE}"
        ) from error

    with TemporaryDirectory(prefix="catan-v10-") as temporary:
        directory = Path(temporary)
        with ZipFile(io.BytesIO(archive.stdout)) as release:
            release.extractall(directory)

        root = directory / "src/colonist_rl"
        name = "_" + directory.name.replace("-", "_")
        spec = util.spec_from_file_location(name, root / "__init__.py")
        if spec is None or spec.loader is None:
            raise PerceptionError("cannot load the pinned V10 package")
        package = util.module_from_spec(spec)
        sys.modules[name] = package

        try:
            spec.loader.exec_module(package)
            contracts = import_module(f"{name}.contracts")
            market = import_module(f"{name}.dynamic_market")
            play = import_module(f"{name}.dynamic_play")
            read_view = import_module(f"{name}.adapters.observation_io").view_from_dict

            class V10SeatPolicy:
                revision = REVISION

                def __init__(self):
                    self._policy = play.dynamic_v9_player(SELECTOR)
                    self.identity = f"{self._policy.stock.identity}+{self._policy.trade_identity}"

                def act(self, view: Observation) -> Action:
                    selected = self._policy.act(read_view(observation_to_dict(view)))
                    return Action(**asdict(selected))

                def propose_quote(
                    self, view: Observation, history: TurnHistory
                ) -> QuoteRequest | None:
                    release_history = market.TurnHistory(
                        history.remaining,
                        declined=history.declined,
                        settled=tuple(
                            contracts.TradeOffer(**asdict(deal)) for deal in history.settled
                        ),
                        attempted=history.attempted,
                    )
                    terms = self._policy.propose_quote(
                        read_view(observation_to_dict(view)), release_history
                    )
                    return QuoteRequest(**asdict(terms)) if terms is not None else None

                def choose_partner(self, view: Observation, quote: Quote, willing) -> int | None:
                    return self._policy.choose_partner(
                        read_view(observation_to_dict(view)), market.Quote(**asdict(quote)), willing
                    )

            yield V10SeatPolicy
        finally:
            for module in tuple(sys.modules):
                if module == name or module.startswith(f"{name}."):
                    del sys.modules[module]
