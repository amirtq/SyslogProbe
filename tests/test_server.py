"""The listener accepts UDP and TCP, and stays quiet after it stops."""

import asyncio
import socket

from syslogprobe.server import SyslogServer


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_udp_and_tcp_round_trip():
    asyncio.run(_round_trip())


async def _round_trip() -> None:
    received = []
    port = free_port()
    server = SyslogServer("127.0.0.1", port, received.append)
    await server.start()
    try:
        _send_udp(port, b"<13>hello from udp\n")
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"<14>hello from tcp\n")
        payload = b"<15>octet counted"
        writer.write(f"{len(payload)} ".encode() + payload)
        await writer.drain()
        writer.close()
        await writer.wait_closed()
        await _wait(lambda: len(received) >= 3)
        texts = {message.message for message in received}
        assert texts == {"hello from udp", "hello from tcp", "octet counted"}
        assert {message.sender for message in received} == {"127.0.0.1"}

        before = len(received)
        await server.stop()
        _send_udp(port, b"<13>after stop\n")
        await asyncio.sleep(0.05)
        assert len(received) == before

        await server.start()
        _send_udp(port, b"<13>after restart\n")
        await _wait(lambda: any(message.message == "after restart" for message in received))
    finally:
        await server.stop()


def _send_udp(port: int, payload: bytes) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.sendto(payload, ("127.0.0.1", port))


async def _wait(predicate, timeout: float = 2.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("timed out waiting for syslog")
