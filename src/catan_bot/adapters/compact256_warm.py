"""One warm Compact256 inference session with private Open Seat routes."""

import json
import queue
import runpy
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from contextvars import ContextVar

from .._environment import setting
from .compact256_runtime import ASSETS, GRAPH, VISITS, _sha256


HOST = ASSETS / "WarmSeats.dll"
TRANSPORT_VARIABLE = "CATAN_BOT_COMPACT256_TRANSPORT"
_hosts = ContextVar("compact256_warm_hosts", default=None)


def transport_identity():
    mode = setting(TRANSPORT_VARIABLE, "warm")
    if mode == "isolated":
        return {"mode": mode}
    if mode != "warm":
        raise ValueError(f"{TRANSPORT_VARIABLE} must be warm or isolated")
    return {"mode": mode, "host_sha256": _sha256(HOST)}


@contextmanager
def warm_compact256():
    """Own native hosts for an evaluation, or borrow the enclosing runner's hosts."""
    if _hosts.get() is not None:
        yield
        return
    hosts = {}
    token = _hosts.set(hosts)
    try:
        yield
    finally:
        _hosts.reset(token)
        for host in hosts.values():
            host.close()


def open_peer(package, osp, log, isolated_command, transport):
    hosts = _hosts.get()
    if transport["mode"] == "isolated":
        return osp.OpenSeatAgent(isolated_command, log)
    if hosts is None:
        raise RuntimeError("warm Compact256 seats require an evaluation scope")
    host = hosts.get(package)
    if host is None:
        host = hosts[package] = WarmHost(package)
    return WarmPeer(host, osp, log)


class WarmHost:
    def __init__(self, package):
        launcher = runpy.run_path(str(package / "run.py"))
        stock, env = launcher["launch"](package, VISITS, None)
        worker = package / "worker"
        args = [stock[0], "exec", "--runtimeconfig", worker / "OpenSeat.runtimeconfig.json",
                "--depsfile", worker / "OpenSeat.deps.json", HOST, worker, package / GRAPH,
                package / launcher["PROFILE"]]
        self.log = tempfile.TemporaryFile(mode="w+t", encoding="utf-8")
        try:
            self.process = subprocess.Popen(
                args, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=self.log, encoding="utf-8",
            )
        except BaseException:
            self.log.close()
            raise
        self.lines = queue.Queue()
        self.closed = False
        self.next_route = 0
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            for line in self.process.stdout:
                self.lines.put(line)
        finally:
            self.lines.put(None)

    def exchange(self, route, timeout, **payload):
        if self.closed:
            raise RuntimeError("Compact256 host is closed")
        try:
            self.process.stdin.write(json.dumps({"route": route, **payload}) + "\n")
            self.process.stdin.flush()
            line = self.lines.get(timeout=timeout)
            if line is None:
                self.log.seek(0)
                raise RuntimeError(f"Compact256 host exited: {self.log.read()[-4000:]}")
            result = json.loads(line)
            if result["route"] != route:
                raise RuntimeError("Compact256 host answered a different seat route")
            return result
        except queue.Empty as error:
            self.close(kill=True)
            raise RuntimeError(f"Compact256 host timed out after {timeout:g}s") from error
        except BaseException:
            self.close(kill=True)
            raise

    def close(self, *, kill=False):
        if self.closed:
            return
        self.closed = True
        if kill and self.process.poll() is None:
            self.process.kill()
        try:
            self.process.stdin.close()
        except OSError:
            pass
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.reader.join()
        self.process.stdout.close()
        self.log.close()


class WarmPeer:
    def __init__(self, host, osp, log):
        self.host = host
        self.log = log
        self.route = str(host.next_route)
        host.next_route += 1
        self.pending = None
        self.closed = False
        try:
            self.send({"type": "handshake", "protocol": osp.PROTOCOL, "version": osp.VERSION})
            hello = self.receive(osp.ANSWER_SECONDS)
            if (hello.get("type"), hello.get("protocol"), hello.get("version")) != (
                "handshake", osp.PROTOCOL, osp.VERSION,
            ) or hello.get("lean") or "catanatron" not in hello.get("rulesets", ()):
                raise RuntimeError(f"Invalid Compact256 handshake: {hello}")
            self.name, self.needs, self.observe = hello["name"], hello["needs"], hello["observe"]
        except BaseException:
            self.close(wait=2)
            raise

    def _exchange(self, message, seconds):
        packet = self.host.exchange(self.route, seconds, message=message)
        self.log.write(packet["stderr"])
        return packet["answer"]

    def send(self, message):
        if self.closed or self.pending is not None:
            raise RuntimeError("Compact256 route is closed or awaiting a reply")
        if message["type"] in {"handshake", "before", "decide"}:
            self.pending = message
        elif self._exchange(message, 60) is not None:
            raise RuntimeError("Unexpected answer to a Compact256 notification")

    def receive(self, seconds):
        message, self.pending = self.pending, None
        if message is None:
            raise RuntimeError("No outstanding Compact256 request")
        answer = self._exchange(message, seconds)
        if not isinstance(answer, dict):
            raise RuntimeError("Compact256 host did not return an Open Seat message")
        return answer

    def close(self, wait=3):
        if not self.closed and not self.host.closed:
            self.host.exchange(self.route, wait, op="drop")
        self.closed = True
