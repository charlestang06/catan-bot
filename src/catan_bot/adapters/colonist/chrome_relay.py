"""Keep one approved Chrome socket while individual Playwright workers disconnect."""

from __future__ import annotations

import asyncio
import json
import re
from http import HTTPStatus
from http.client import HTTPConnection, HTTPException
from itertools import count
from pathlib import Path
from urllib.parse import urlsplit

from .browser import BrowserConnectionError

LOOPBACK = "127.0.0.1"
MAX_MESSAGE = 32 * 1024 * 1024
_BROWSER_PATH = re.compile(r"/devtools/browser/[a-zA-Z0-9-]+")


def chrome_endpoint(profile: Path | None, port: int | None) -> str:
    if port is not None:
        connection = HTTPConnection(LOOPBACK, port, timeout=3)
        try:
            connection.request("GET", "/json/version")
            with connection.getresponse() as reply:
                if reply.status != HTTPStatus.OK:
                    raise ValueError("Chrome did not return a debugging endpoint")
                endpoint = json.loads(reply.read(4096))["webSocketDebuggerUrl"]
            parsed = urlsplit(endpoint)
            if (
                parsed.netloc not in (f"{LOOPBACK}:{port}", f"localhost:{port}")
                or parsed.scheme != "ws" or parsed.query or parsed.fragment
            ):
                raise ValueError("unexpected Chrome debugging address")
            route = parsed.path
        except (OSError, ValueError, KeyError, TypeError, HTTPException) as error:
            raise BrowserConnectionError(
                f"Chrome's launch-time debugging endpoint is unavailable on port {port}"
            ) from error
        finally:
            connection.close()
    else:
        try:
            port_text, route = (profile / "DevToolsActivePort").read_text().splitlines()[:2]
            port = int(port_text)
        except (OSError, ValueError) as error:
            raise BrowserConnectionError(
                "Enable remote debugging in Chrome at chrome://inspect/#remote-debugging"
            ) from error
    if not 1 <= port <= 65535 or not _BROWSER_PATH.fullmatch(route):
        raise BrowserConnectionError("Chrome reported an invalid local debugging endpoint")
    return f"ws://{LOOPBACK}:{port}{route}"


class ChromeRelay:
    """Expose one disposable, flattened CDP session per local worker."""

    def __init__(self, chrome, route):
        self.chrome = chrome
        self.route = route
        self.worker = None
        self.worker_root = None
        self.sessions = set()
        self.next_id = count(1)
        self.replies = {}
        self.worker_released = asyncio.Event()
        self.worker_released.set()

    def authorize(self, connection, request):
        if request.path != self.route:
            return connection.respond(HTTPStatus.NOT_FOUND, "Unknown bridge endpoint\n")
        if self.worker is not None:
            return connection.respond(HTTPStatus.CONFLICT, "A worker is already connected\n")
        return None

    async def _command(self, method, **params):
        message_id = next(self.next_id)
        reply = asyncio.get_running_loop().create_future()
        self.replies[message_id] = reply
        try:
            async with asyncio.timeout(10):
                await self.chrome.send(json.dumps({"id": message_id, "method": method, "params": params}))
                message = await reply
            if "error" in message:
                raise BrowserConnectionError(f"Chrome rejected bridge command {method}")
            return message["result"]
        finally:
            self.replies.pop(message_id, None)

    async def read_chrome(self):
        # Import the optional dependency only when starting the bridge.
        from websockets.exceptions import ConnectionClosed

        async for payload in self.chrome:
            message = json.loads(payload)
            session = message.get("sessionId")
            if session is None:
                reply = self.replies.get(message.get("id"))
                if reply is not None and not reply.done():
                    reply.set_result(message)
                continue
            if self.worker is None or session not in self.sessions:
                continue
            if message.get("method") == "Target.attachedToTarget":
                self.sessions.add(message["params"]["sessionId"])
            elif message.get("method") == "Target.detachedFromTarget":
                self.sessions.discard(message["params"]["sessionId"])
            if session == self.worker_root:
                del message["sessionId"]
                payload = json.dumps(message)
            try:
                async with asyncio.timeout(5):
                    await self.worker.send(payload)
            except ConnectionClosed:
                pass
            except TimeoutError:
                await self.worker.close(code=1011, reason="Worker stopped receiving Chrome events")

    async def serve_worker(self, worker):
        from websockets.exceptions import ConnectionClosed

        if self.worker is not None:
            # Two handshakes can finish before the first handler takes ownership.
            await worker.close(code=1008, reason="A worker is already connected")
            return
        self.worker = worker
        self.worker_released.clear()
        try:
            root = (await self._command("Target.attachToBrowserTarget"))["sessionId"]
            self.worker_root = root
            self.sessions.add(root)
            async for payload in worker:
                message = json.loads(payload)
                session = message.get("sessionId", root)
                if session not in self.sessions or message.get("method") in (
                    "Browser.close", "Browser.crash", "Target.attachToBrowserTarget",
                ):
                    await worker.send(json.dumps({
                        "id": message["id"],
                        "error": {"code": -32601, "message": "Command unavailable through the bridge"},
                        **({"sessionId": session} if "sessionId" in message else {}),
                    }))
                    continue
                message["sessionId"] = session
                await self.chrome.send(json.dumps(message))
        except (ConnectionClosed, BrowserConnectionError, KeyError, TimeoutError, ValueError):
            await worker.close(code=1011, reason="Could not maintain the worker's Chrome session")
        finally:
            try:
                if self.worker_root is not None:
                    await self._command("Target.detachFromTarget", sessionId=self.worker_root)
            except (ConnectionClosed, BrowserConnectionError, TimeoutError):
                # If cleanup fails, closing the upstream connection releases all its sessions.
                await self.chrome.close()
            finally:
                self.worker_root = self.worker = None
                self.sessions.clear()
                self.worker_released.set()
