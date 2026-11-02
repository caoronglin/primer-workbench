#!/usr/bin/env python3
"""Measurement-only asyncio TCP delay proxy (NOT product code).

Listens on ``--listen`` (default 127.0.0.1:8827) and forwards every TCP byte
stream to ``--target`` (default 127.0.0.1:8826).  After every chunk of bytes in
each direction it awaits ``--delay`` seconds, which models one-way propagation
latency.  With the default 0.025 s the modelled round-trip time of a
request/response exchange is ~50 ms.

    docs/optimization/evidence/2026-10-18-remote-rtt-gzip/rtt_proxy.py \
        --listen-port 8827 --target-port 8826 --delay 0.025

The proxy is byte transparent: it never parses HTTP, so it cannot change the
request/response semantics of the measured backend.  It only adds delay.

One loopback socket hop is also added by the proxy itself (127.0.0.1 client ->
proxy -> 127.0.0.1 backend), so the numbers below include roughly one extra
sub-millisecond loopback RTT on top of the injected delay.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import sys
import time

READ_SIZE = 64 * 1024


async def _pump(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, delay: float, counter: dict) -> None:
    """Forward bytes reader -> writer, sleeping ``delay`` after every chunk."""
    try:
        while True:
            data = await reader.read(READ_SIZE)
            if not data:
                break
            if delay:
                await asyncio.sleep(delay)
            writer.write(data)
            await writer.drain()
            counter["bytes"] += len(data)
            counter["chunks"] += 1
    except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError, TimeoutError):
        pass
    finally:
        with contextlib.suppress(Exception):
            writer.close()


async def _handle(local_reader, local_writer, target_host, target_port, delay, stats) -> None:
    try:
        remote_reader, remote_writer = await asyncio.open_connection(target_host, target_port)
    except OSError as exc:  # backend not up yet
        local_writer.close()
        stats["connect_failures"] += 1
        print(f"proxy: connect to {target_host}:{target_port} failed: {exc}", file=sys.stderr)
        return

    stats["connections"] += 1
    up = {"bytes": 0, "chunks": 0}
    down = {"bytes": 0, "chunks": 0}
    started = time.perf_counter()
    try:
        await asyncio.gather(
            _pump(local_reader, remote_writer, delay, up),
            _pump(remote_reader, local_writer, delay, down),
        )
    finally:
        for writer in (local_writer, remote_writer):
            with contextlib.suppress(Exception):
                writer.close()
        elapsed = time.perf_counter() - started
        print(
            f"proxy: conn#{stats['connections']} closed after {elapsed * 1000:.1f} ms "
            f"up={up['bytes']}B/{up['chunks']}chunks down={down['bytes']}B/{down['chunks']}chunks",
            flush=True,
        )


async def _serve(args) -> None:
    stats = {"connections": 0, "connect_failures": 0}
    async def client_cb(local_reader, local_writer):
        await _handle(local_reader, local_writer, args.target_host, args.target_port, args.delay, stats)

    server = await asyncio.start_server(client_cb, args.listen_host, args.listen_port)
    addresses = ", ".join(str(s.getsockname()) for s in server.sockets)
    print(
        f"proxy: listening on {addresses} -> {args.target_host}:{args.target_port} "
        f"delay={args.delay}s per direction (modelled RTT ~{args.delay * 2 * 1000:.0f} ms)",
        flush=True,
    )
    async with server:
        await server.serve_forever()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--listen-host", default="127.0.0.1")
    parser.add_argument("--listen-port", type=int, default=8827)
    parser.add_argument("--target-host", default="127.0.0.1")
    parser.add_argument("--target-port", type=int, default=8826)
    parser.add_argument("--delay", type=float, default=0.025, help="one-way delay per direction, seconds")
    args = parser.parse_args()
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_serve(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
