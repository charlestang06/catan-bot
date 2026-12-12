"""Keep Chrome attached while reloading the Colonist gameplay worker."""

from __future__ import annotations

import argparse
import asyncio
import json
import signal
import sys
from contextlib import suppress
from os import environ
from pathlib import Path
from secrets import token_urlsafe
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import Thread

from .bridge_worker import (
    ATTACH_RETRY_EXIT, BLOCKED_INPUT_EXIT, DIRECTORY_ENV, ENDPOINT_ENV, QUEUED_EXIT, RELOAD_EXIT, REPEAT_ENV,
    REQUEUE_RETRY_EXIT, RETRY_ENV, WorkerCheckpoint,
)
from .browser import BrowserConnectionError
from .chrome_relay import LOOPBACK, MAX_MESSAGE, ChromeRelay, chrome_endpoint

_MAC_CHROME = Path.home() / "Library/Application Support/Google/Chrome"
_ATTACH_RETRY_DELAYS = (1, 2, 4)


def _console_commands(loop, commands):
    for line in sys.stdin:
        with suppress(RuntimeError):
            loop.call_soon_threadsafe(commands.put_nowait, line.strip().lower())


def _review_replay(archive):
    try:
        from .archive import gameplay_summary, records

        timeline = records(archive)
        summary = gameplay_summary(next(timeline), timeline)
        if summary["result"] is None:
            raise ValueError("replay lacks a verified game result")
        output = archive.with_name(archive.name.removesuffix(".jsonl.gz") + ".review.json")
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as stream:
            staged = Path(stream.name)
            try:
                json.dump(summary, stream, indent=2)
                stream.write("\n")
                stream.close()
                staged.replace(output)
            finally:
                staged.unlink(missing_ok=True)
        print(json.dumps({"status": "replay_review", "path": str(output)}), flush=True)
    except Exception as error:
        print(json.dumps({"status": "replay_review_failed", "path": str(archive), "reason": str(error)}), flush=True)


async def _run_worker(relay, endpoint, checkpoint, arguments, commands, *, repeat=False):
    if not any(arg == "--policy" or arg.startswith("--policy=") for arg in arguments):
        arguments = ["--policy", "v13", *arguments]
    worker_env = {
        **environ,
        ENDPOINT_ENV: endpoint,
        DIRECTORY_ENV: str(checkpoint.request.parent),
        REPEAT_ENV: str(int(repeat)),
        RETRY_ENV: str(int(repeat)),
    }
    process = process_exit = None
    start = True
    requested = None
    tried_recovery = tried_requeue = False
    attach_attempts = 0
    retry_delay = None
    reviews = set()
    console = asyncio.create_task(commands.get())
    try:
        while True:
            if start:
                await relay.worker_released.wait()
                checkpoint.request.unlink(missing_ok=True)
                process = await asyncio.create_subprocess_exec(
                    sys.executable, "-u", "-m", "catan_bot.adapters.colonist",
                    "--play", *arguments,
                    env=worker_env, stdin=asyncio.subprocess.DEVNULL, start_new_session=True,
                )
                process_exit = asyncio.create_task(process.wait())
                start = False
                requested = None
            listeners = (console,) if process_exit is None else (console, process_exit)
            done, _ = await asyncio.wait(listeners, timeout=retry_delay, return_when=asyncio.FIRST_COMPLETED)
            if not done:
                retry_delay = None
                start = True
                continue
            if console in done:
                command = console.result()
                console = asyncio.create_task(commands.get())
                if command in ("r", "q"):
                    if command == "r":
                        tried_recovery = tried_requeue = False
                        attach_attempts = 0
                    if process_exit is None:
                        if command == "q":
                            return
                        start = True
                        retry_delay = None
                    elif requested != "q":
                        requested = command
                        checkpoint.request.touch()
                        verb = "restart" if command == "r" else "stop"
                        print(f"Worker will {verb} after the next verified action boundary.", flush=True)
                elif command:
                    print("Enter r to reload the worker or q to stop the bridge.", flush=True)
            if process_exit in done:
                code = process_exit.result()
                process = process_exit = None
                if repeat and checkpoint.review.exists():
                    archive = Path(checkpoint.review.read_text())
                    checkpoint.review.unlink()
                    review = asyncio.create_task(asyncio.to_thread(_review_replay, archive))
                    reviews.add(review)
                    review.add_done_callback(reviews.discard)
                if requested == "q":
                    return
                if code == QUEUED_EXIT and repeat:
                    print("Next match queued. Starting the worker on the same Chrome connection.", flush=True)
                    tried_recovery = tried_requeue = False
                    attach_attempts = 0
                    start = True
                elif code == ATTACH_RETRY_EXIT and repeat and attach_attempts < len(_ATTACH_RETRY_DELAYS):
                    retry_delay = _ATTACH_RETRY_DELAYS[attach_attempts]
                    attach_attempts += 1
                    print(
                        f"Next match is still loading. Retrying attachment in {retry_delay}s on the same Chrome connection.",
                        flush=True,
                    )
                elif code == REQUEUE_RETRY_EXIT and repeat and not tried_requeue:
                    print("Retrying postgame matchmaking on the same Chrome connection.", flush=True)
                    tried_requeue = True
                    start = True
                elif code == BLOCKED_INPUT_EXIT and repeat and not tried_recovery:
                    print("The action was blocked before input. Restarting the worker once on the same Chrome connection.", flush=True)
                    tried_recovery = True
                    start = True
                elif code == RELOAD_EXIT and requested == "r":
                    print("Reloading the worker on the same Chrome connection.", flush=True)
                    start = True
                else:
                    print(
                        f"Worker exited with status {code}. Chrome is still attached. "
                        "Enter r to start the worker again or q to quit.",
                        flush=True,
                    )
    finally:
        console.cancel()
        if process is not None and process.returncode is None:
            # Only abnormal bridge shutdown interrupts the worker directly.
            with suppress(ProcessLookupError):
                process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=5)
            except TimeoutError:
                with suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
        if reviews:
            await asyncio.gather(*reviews)


async def _run(endpoint, match, arguments, *, repeat=False):
    from websockets.asyncio.client import connect
    from websockets.asyncio.server import serve

    route = f"/worker/{token_urlsafe(24)}"
    print("Connecting to Chrome. Approve the debugging request if Chrome prompts you.", flush=True)
    async with connect(
        endpoint, proxy=None, open_timeout=120, close_timeout=3, max_size=MAX_MESSAGE,
    ) as chrome:
        relay = ChromeRelay(chrome, route)
        reader = asyncio.create_task(relay.read_chrome())
        try:
            async with serve(
                relay.serve_worker, LOOPBACK, 0, origins=[None],
                process_request=relay.authorize, close_timeout=3, max_size=MAX_MESSAGE,
            ) as server:
                port = server.sockets[0].getsockname()[1]
                commands = asyncio.Queue()
                loop = asyncio.get_running_loop()
                loop.add_signal_handler(signal.SIGHUP, commands.put_nowait, "r")
                Thread(target=_console_commands, args=(loop, commands), daemon=True).start()
                with TemporaryDirectory(prefix="catan-chrome-bridge-") as state:
                    checkpoint = WorkerCheckpoint(Path(state))
                    if match is not None:
                        checkpoint.match.write_text(match)
                    print("Chrome connected. Enter r to reload the worker or q to quit.", flush=True)
                    worker = asyncio.create_task(_run_worker(
                        relay, f"ws://{LOOPBACK}:{port}{route}", checkpoint, arguments, commands, repeat=repeat,
                    ))
                    try:
                        done, _ = await asyncio.wait((reader, worker), return_when=asyncio.FIRST_COMPLETED)
                        if reader in done:
                            reader.result()
                            raise BrowserConnectionError("Chrome closed the debugging connection")
                        worker.result()
                    finally:
                        worker.cancel()
                        with suppress(asyncio.CancelledError):
                            await worker
                        loop.remove_signal_handler(signal.SIGHUP)
        finally:
            reader.cancel()
            with suppress(asyncio.CancelledError):
                await reader


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--chrome-profile", type=Path, default=_MAC_CHROME,
        help="Chrome user data directory with a DevToolsActivePort file (default: full Chrome on macOS)",
    )
    source.add_argument(
        "--chrome-port", type=int, help="launch-time debugging port with an HTTP discovery endpoint",
    )
    parser.add_argument("--policy", choices=("v13", "v13.1"), help="worker strategy (default: v13)")
    parser.add_argument("--match-url", help="select a specific open Colonist match")
    parser.add_argument("--repeat", action="store_true", help="queue another game after each verified final score")
    parser.add_argument("worker_options", nargs=argparse.REMAINDER, help="worker options after --")
    args = parser.parse_args(argv)
    options = args.worker_options
    if options and options[0] == "--":
        options = options[1:]
    if args.policy:
        if any(arg == "--policy" or arg.startswith("--policy=") for arg in options):
            parser.error("provide --policy only once")
        options = ["--policy", args.policy, *options]
    if args.chrome_port is not None and not 1 <= args.chrome_port <= 65535:
        parser.error("--chrome-port must be in the range 1–65535")
    try:
        from websockets.exceptions import WebSocketException
    except ImportError:
        parser.error("Install the browser extra with uv sync --extra browser")
    try:
        endpoint = chrome_endpoint(args.chrome_profile.expanduser(), args.chrome_port)
        asyncio.run(_run(endpoint, args.match_url, options, repeat=args.repeat))
    except (BrowserConnectionError, OSError, TimeoutError, WebSocketException) as error:
        parser.error(f"Chrome bridge stopped: {error}")
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
