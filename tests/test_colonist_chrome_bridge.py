import asyncio
import json
from types import SimpleNamespace

import pytest

from catan_bot.adapters.colonist.autoplay import watch_seat
from catan_bot.adapters.colonist.browser import BrowserConnectionError
from catan_bot.adapters.colonist.chrome_relay import ChromeRelay, chrome_endpoint
from catan_bot.adapters.errors import PerceptionPending


def test_chrome_profile_discovery_stays_on_loopback(tmp_path):
    port_file = tmp_path / "DevToolsActivePort"
    port_file.write_text("9930\n/devtools/browser/approved-session\n")
    assert chrome_endpoint(tmp_path, None) == "ws://127.0.0.1:9930/devtools/browser/approved-session"
    port_file.write_text("9930\n//external.invalid/devtools/browser/approved-session\n")
    with pytest.raises(BrowserConnectionError):
        chrome_endpoint(tmp_path, None)


def test_worker_reloads_keep_one_chrome_connection():
    pytest.importorskip("websockets")
    from websockets.asyncio.client import connect
    from websockets.asyncio.server import serve
    from websockets.exceptions import InvalidStatus

    async def exercise():
        accepted = []
        attached = []
        detached = []

        async def chrome(ws):
            accepted.append(ws)
            async for packet in ws:
                message = json.loads(packet)
                envelope = {"id": message["id"]}
                if session := message.get("sessionId"):
                    envelope["sessionId"] = session
                if message["method"] == "Target.attachToBrowserTarget":
                    session = f"worker-{len(attached) + 1}"
                    attached.append(session)
                    result = {"sessionId": session}
                elif message["method"] == "Target.detachFromTarget":
                    detached.append(message["params"]["sessionId"])
                    result = {}
                else:
                    assert message["method"] == "Browser.getVersion"
                    result = {"product": session}
                await ws.send(json.dumps({**envelope, "result": result}))

        def address(server):
            return f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"

        async with serve(chrome, "127.0.0.1", 0) as chrome_server:
            async with connect(address(chrome_server), proxy=None) as upstream:
                relay = ChromeRelay(upstream, "/worker/test")
                reader = asyncio.create_task(relay.read_chrome())
                async with serve(
                    relay.serve_worker, "127.0.0.1", 0, process_request=relay.authorize,
                ) as worker_server:
                    uri = address(worker_server) + relay.route
                    for number in (1, 2):
                        async with connect(uri, proxy=None) as worker:
                            await worker.send('{"id":1,"method":"Browser.getVersion"}')
                            assert json.loads(await worker.recv()) == {
                                "id": 1, "result": {"product": f"worker-{number}"}
                            }
                            with pytest.raises(InvalidStatus):
                                async with connect(uri, proxy=None):
                                    pytest.fail("a second worker was admitted")
                        await relay.worker_released.wait()
                assert len(accepted) == 1
                assert attached == detached == ["worker-1", "worker-2"]
            await reader

    asyncio.run(asyncio.wait_for(exercise(), timeout=10))


def test_worker_waits_to_reload_if_input_needs_review():
    view = SimpleNamespace(player_id=0, context=SimpleNamespace(kind="PLAY_TURN"))

    class Adapter:
        needs_review = True
        reads = 0

        def observe(self):
            self.reads += 1
            if self.reads == 1:
                raise PerceptionPending("waiting for action evidence")
            self.needs_review = False
            return SimpleNamespace(capture=SimpleNamespace(observation=view))

    adapter = Adapter()
    checkpoints = []

    def reload():
        checkpoints.append(adapter.reads)
        return True

    assert list(watch_seat(
        adapter, None, seat=0, max_actions=1, idle_timeout=2, stop_at_checkpoint=reload,
    )) == []
    assert checkpoints == [2]
