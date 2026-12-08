"""Local CPU inference with the pinned aru1cjq2 prior and a player-visible observation."""

from __future__ import annotations

import base64
import json
import os
import platform
import select
import subprocess
import threading
import time
import weakref
from dataclasses import dataclass
from functools import lru_cache
from hashlib import file_digest, sha256
from pathlib import Path

import numpy as np

from .._environment import setting
from ..adapters.lanzenbrecher import MODEL, MODEL_SHA256
from .projection import request

_BRIDGE_FILES = (
    "NeuralPrior.dll",
    "NeuralPrior.runtimeconfig.json",
    "NeuralPrior.deps.json",
    "Agents.dll",
    "Common.dll",
    "Microsoft.ML.OnnxRuntime.dll",
    "System.Numerics.Tensors.dll",
    "YamlDotNet.dll",
)


@lru_cache(maxsize=64)
def _hash_revision(path, revision):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _sha(path):
    stat = path.stat()
    return _hash_revision(path, (stat.st_ino, stat.st_ctime_ns, stat.st_mtime_ns, stat.st_size))


def _bridge_hashes(bridge):
    hashes = {p.name: _sha(p) for p in bridge.iterdir() if p.is_file()}
    expected = sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    if bridge.name != expected or not set(_BRIDGE_FILES) <= hashes.keys():
        raise ValueError(
            "Local neural prior bridge differs from its installed content digest. Rebuild it with integrations/neural-policy/install.sh."
        )
    return hashes


@dataclass(frozen=True)
class _Installation:
    dotnet: Path
    assembly: Path
    model: Path
    native: Path
    identity: dict


def _installation():
    root = Path(
        setting(
            "CATAN_BOT_LANZENBRECHER_HOME",
            Path(__file__).resolve().parents[3] / "runs/lanzenbrecher",
        )
    )
    root = root.expanduser().resolve()
    bridge = (
        Path(setting("CATAN_BOT_NEURAL_PRIOR_DIR", root / "neural-prior")).expanduser()
        / "current"
    ).resolve()
    system = {"Darwin": "osx", "Linux": "linux"}.get(platform.system())
    arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x64", "AMD64": "x64"}.get(
        platform.machine()
    )
    if not system or not arch:
        raise RuntimeError(
            "The experimental neural CPU bridge requires macOS or Linux on ARM64 or x86-64."
        )
    rid = f"{system}-{arch}"
    native = root / "arena/runtimes" / rid / "native"
    model = root / "arena" / MODEL
    dotnet = root / "dotnet/dotnet"
    files = {f"bridge/{name}": bridge / name for name in _BRIDGE_FILES}
    library = "libonnxruntime.dylib" if system == "osx" else "libonnxruntime.so"
    files.update({"model": model, "dotnet": dotnet, f"{rid}/{library}": native / library})
    files.update({f"{rid}/{p.name}": p for p in native.glob("libonnxruntime_providers*")})
    # Bind the installed host and framework that execute this worker.
    for pattern in (
        "host/fxr/*/libhostfxr.*",
        "shared/Microsoft.NETCore.App/*/libcoreclr.*",
        "shared/Microsoft.NETCore.App/*/System.Private.CoreLib.dll",
    ):
        matches = sorted((root / "dotnet").glob(pattern))
        if not matches:
            missing_runtime = root / "dotnet" / pattern
            raise FileNotFoundError(
                f"Missing .NET runtime {missing_runtime}. Run integrations/neural-policy/install.sh."
            )
        for p in matches:
            files[str(p.relative_to(root))] = p
    missing = [str(p) for p in files.values() if not p.is_file()]
    if missing:
        raise FileNotFoundError(
            f"Missing neural prior component {missing[0]}. Run integrations/neural-policy/install.sh."
        )
    verified_bridge = _bridge_hashes(bridge)
    hashes = {k: _sha(p) for k, p in files.items() if not k.startswith("bridge/")}
    hashes.update({f"bridge/{name}": digest for name, digest in verified_bridge.items()})
    if hashes["model"] != MODEL_SHA256:
        raise ValueError("The external checkpoint differs from the pinned aru1cjq2 SHA-256.")
    return _Installation(
        dotnet,
        bridge / _BRIDGE_FILES[0],
        model,
        native,
        {"model": "aru1cjq2", "device": "CPU", "runtime": rid, "sha256": hashes},
    )


def prior_identity():
    """Return the cache identity of the local prior, without starting a worker."""
    return _installation().identity


def _stop(proc):
    if proc.stdin:
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    finally:
        if proc.stdout:
            proc.stdout.close()


def _reply(stream):
    data = bytearray()
    deadline = time.monotonic() + 30
    while len(data) < 65536:
        ready, _, _ = select.select([stream], [], [], max(0, deadline - time.monotonic()))
        if not ready:
            raise TimeoutError("Timed out waiting for the neural CPU prior.")
        chunk = os.read(stream.fileno(), 16384)
        if not chunk:
            raise RuntimeError("Neural CPU prior closed its output before sending a decision.")
        data.extend(chunk)
        if data.endswith(b"\n"):
            return json.loads(data)
    raise ValueError("Neural prior response exceeds the expected message size.")


class NeuralPrior:
    """A single observation stream with a lazily started, explicitly closable worker."""

    def __init__(self, installation):
        self._install = installation
        self._process = self._cleanup = self._board = None
        self._lock = threading.Lock()

    def _close(self):
        if self._cleanup is not None:
            self._cleanup()
        self._process = self._cleanup = self._board = None

    def close(self):
        with self._lock:
            self._close()

    def forward(self, view):
        with self._lock:
            payload = request(view, self._board is not view.board)
            if self._process is None:
                config = self._install
                env = os.environ.copy()
                key = "DYLD_LIBRARY_PATH" if platform.system() == "Darwin" else "LD_LIBRARY_PATH"
                env[key] = os.pathsep.join(filter(None, (str(config.native), env.get(key))))
                self._process = subprocess.Popen(
                    [config.dotnet, config.assembly, config.model],
                    env=env,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                )
                self._cleanup = weakref.finalize(self, _stop, self._process)
            try:
                packet = json.dumps(payload, separators=(",", ":")).encode() + b"\n"
                self._process.stdin.write(packet)
                self._process.stdin.flush()
                response = _reply(self._process.stdout)
                scores = np.asarray(response["scores"], dtype=np.float32)
                query = np.frombuffer(
                    base64.b64decode(response["query"], validate=True), dtype="<f4"
                )
                wins = np.asarray(response["wins"], dtype=np.float32)
                if (
                    scores.shape != (len(view.legal_actions),)
                    or query.shape != (1216,)
                    or wins.shape != (4,)
                ):
                    raise ValueError("Neural prior returned an unexpected output shape.")
                if any(not np.isfinite(x).all() for x in (scores, query, wins)):
                    raise ValueError("Neural prior returned a non-finite output.")
            except (OSError, RuntimeError, ValueError, TypeError, KeyError):
                self._close()
                raise
            self._board = view.board
            return scores, query, wins

    def logits(self, view):
        return self.forward(view)[0]


def load_prior():
    return NeuralPrior(_installation())
