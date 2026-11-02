#!/usr/bin/env python3
"""Measurement-only RTT injector for real sockets (NOT product code).

Derived from ``docs/optimization/evidence/2026-10-18-remote-rtt-gzip/rtt_proxy.py``
but with two clearly separated link models, because "RTT" and "bandwidth" are
different things and the previous round conflated them:

``--mode chunk``  (default)
    The payload is delivered in fixed ``--chunk-bytes`` segments and **each
    segment costs ``--delay`` seconds of one-way propagation**.  This is a
    *bandwidth-limited + serialised* link: its effective bandwidth is
    ``chunk_bytes / delay`` and the transfer time of B bytes is
    ``ceil(B / chunk_bytes) * delay``.  It is the model the previous round
    used (there, ``delay`` was applied per ``read()`` call, which made the
    segment count depend on TCP fragmentation; here the segmentation is
    deterministic).

``--mode latency``
    Only the **first byte of the request and the first byte of the response**
    are delayed by ``--delay``; the body then streams at full speed.  This is
    a *pure latency* link with (effectively) unlimited bandwidth.

Both modes are application-layer ``asyncio.sleep`` injections.  **They are not
``tc``/``netem``**: no packet loss, no reordering, no jitter distribution, no
congestion control, no TCP slow start, no MTU effects, no TLS.

The proxy is byte transparent for HTTP semantics: it never rewrites headers or
bodies.  It does need to see the request/response header terminator in
``latency`` mode, so that mode is HTTP/1.1 specific (no TLS, no HTTP/2).

Usage::

    rtt_proxy_real.py --listen-host 10.133.20.92 --listen-port 8841 \\
        --target-host 10.133.20.92 --target-port 8832 --delay 0.02 --mode chunk
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import signal
import sys
import time
from pathlib import Path

CHUNK_DEFAULT = 64 * 1024


class Stats:
    def __init__(self) -> None:
        self.connections = 0
        self.up_bytes = 0
        self.up_chunks = 0
        self.down_bytes = 0
        self.down_chunks = 0
        self.delay_s = 0.0

    def as_dict(self) -> dict:
        return {
            "connections": self.connections,
            "up_bytes": self.up_bytes,
            "up_chunks": self.up_chunks,
            "down_bytes": self.down_bytes,
            "down_chunks": self.down_chunks,
            "delay_s_total": round(self.delay_s, 4),
        }


async def _pump_chunked(reader, writer, delay: float, chunk_bytes: int, stats: Stats, down: bool,
                        idle: float = 0.05) -> None:
    """Forward the stream in fixed-size segments, ``delay`` seconds each.

    A partial segment is flushed as soon as the peer goes ``idle`` seconds
    without sending more.  Without that flush a request head (far below
    64 KiB) would sit in the buffer until EOF -- which, on a keep-alive
    connection, is only reached after the response is already done, and the
    upstream delay would then be paid at completely the wrong moment.  The
    idle flush adds a constant ~``idle`` to every response; it hits the gzip
    and identity cells identically, so it cancels in the delta.
    """
    buffer = bytearray()

    def emit(segment: bytes) -> None:
        writer.write(segment)
        if down:
            stats.down_bytes += len(segment)
            stats.down_chunks += 1
        else:
            stats.up_bytes += len(segment)
            stats.up_chunks += 1

    try:
        while True:
            try:
                data = await asyncio.wait_for(reader.read(64 * 1024), timeout=idle)
            except TimeoutError:
                if buffer:
                    if delay:
                        await asyncio.sleep(delay)
                        stats.delay_s += delay
                    emit(bytes(buffer))
                    buffer.clear()
                    await writer.drain()
                continue
            if not data:
                break
            buffer.extend(data)
            while len(buffer) >= chunk_bytes:
                segment = bytes(buffer[:chunk_bytes])
                del buffer[:chunk_bytes]
                if delay:
                    await asyncio.sleep(delay)
                    stats.delay_s += delay
                emit(segment)
                await writer.drain()
        if buffer:
            if delay:
                await asyncio.sleep(delay)
                stats.delay_s += delay
            emit(bytes(buffer))
            buffer.clear()
        with contextlib.suppress(Exception):
            await writer.drain()
    except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError, TimeoutError, OSError):
        pass
    finally:
        with contextlib.suppress(Exception):
            writer.close()


async def _pump_latency(reader, writer, delay: float, stats: Stats, down: bool) -> None:
    """Delay the first header block only; stream everything else at full speed."""
    head = bytearray()
    try:
        while b"\r\n\r\n" not in head:
            data = await reader.read(4096)
            if not data:
                break
            head.extend(data)
        if head and delay:
            await asyncio.sleep(delay)
            stats.delay_s += delay
        if head:
            writer.write(bytes(head))
            await writer.drain()
            if down:
                stats.down_bytes += len(head)
                stats.down_chunks += 1
            else:
                stats.up_bytes += len(head)
                stats.up_chunks += 1
        while True:
            data = await reader.read(64 * 1024)
            if not data:
                break
            writer.write(data)
            await writer.drain()
            if down:
                stats.down_bytes += len(data)
            else:
                stats.up_bytes += len(data)
    except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError, TimeoutError, OSError):
        pass
    finally:
        with contextlib.suppress(Exception):
            writer.close()


async def _handle(local_reader, local_writer, args, stats: Stats) -> None:
    try:
        remote_reader, remote_writer = await asyncio.open_connection(
            args.target_host, args.target_port
        )
    except OSError as exc:
        local_writer.close()
        print(f"proxy: connect failed: {exc}", file=sys.stderr, flush=True)
        return
    stats.connections += 1
    pump = _pump_chunked if args.mode == "chunk" else _pump_latency
    try:
        await asyncio.gather(
            pump(local_reader, remote_writer, args.delay, args.chunk_bytes, stats, down=False),
            pump(remote_reader, local_writer, args.delay, args.chunk_bytes, stats, down=True),
        )
    finally:
        for writer in (local_writer, remote_writer):
            with contextlib.suppress(Exception):
                writer.close()


async def _serve(args) -> None:
    stats = Stats()

    async def client_cb(local_reader, local_writer):
        await _handle(local_reader, local_writer, args, stats)

    server = await asyncio.start_server(client_cb, args.listen_host, args.listen_port)
    addresses = ", ".join(str(s.getsockname()) for s in server.sockets)
    print(
        f"proxy[{args.mode}]: listening on {addresses} -> {args.target_host}:{args.target_port} "
        f"delay={args.delay * 1000:.0f} ms/segment chunk={args.chunk_bytes}B "
        f"stats={args.stats_path}",
        flush=True,
    )

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)

    async def dump_stats() -> None:
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=0.5)
            except TimeoutError:
                pass
            payload = stats.as_dict()
            payload["mode"] = args.mode
            payload["delay_s"] = args.delay
            payload["chunk_bytes"] = args.chunk_bytes
            payload["updated_at"] = time.time()
            with contextlib.suppress(OSError):
                Path(args.stats_path).write_text(
                    json.dumps(payload, indent=2), encoding="utf-8"
                )

    dumper = asyncio.create_task(dump_stats())
    try:
        async with server:
            await stop.wait()
    finally:
        dumper.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await dumper
        payload = stats.as_dict()
        payload["mode"] = args.mode
        payload["delay_s"] = args.delay
        payload["chunk_bytes"] = args.chunk_bytes
        with contextlib.suppress(OSError):
            Path(args.stats_path).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"proxy: stopped {payload}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--listen-host", default="127.0.0.1")
    parser.add_argument("--listen-port", type=int, default=8841)
    parser.add_argument("--target-host", default="127.0.0.1")
    parser.add_argument("--target-port", type=int, default=8832)
    parser.add_argument("--delay", type=float, default=0.02, help="one-way delay per segment, seconds")
    parser.add_argument("--mode", choices=("chunk", "latency"), default="chunk")
    parser.add_argument("--chunk-bytes", type=int, default=CHUNK_DEFAULT)
    parser.add_argument("--stats-path", default="proxy-stats.json")
    args = parser.parse_args()
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_serve(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
