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


def test_protocol_limits_and_restart():
    asyncio.run(_protocol_limits_and_restart())


def test_same_port_udp_rebind_waits_for_the_old_socket():
    asyncio.run(_same_port_udp_rebind())


async def _protocol_limits_and_restart() -> None:
    received = []
    port = free_port()
    server = SyslogServer("127.0.0.1", port, received.append, protocols="udp")
    await server.start()
    try:
        _send_udp(port, b"<13>udp only\n")
        await _wait(lambda: any(message.message == "udp only" for message in received))
        await _refuse_tcp(port)

        other = free_port()
        await server.restart(other, "tcp")
        assert server.port == other
        assert server.protocols == "tcp"
        before = len(received)
        _send_udp(other, b"<13>ignored udp\n")
        await asyncio.sleep(0.05)
        assert len(received) == before
        await _send_tcp(other, b"<14>tcp only\n")
        await _wait(lambda: any(message.message == "tcp only" for message in received))
        await _refuse_tcp(port)
    finally:
        await server.stop()


async def _same_port_udp_rebind() -> None:
    received = []
    port = free_port()
    server = SyslogServer("127.0.0.1", port, received.append, protocols="both")
    await server.start()
    try:
        for _ in range(5):
            await server.restart(port, "udp")
            assert server.running
            assert server.protocols == "udp"
            _send_udp(port, b"<13>still udp\n")
            await _wait(lambda: any(message.message == "still udp" for message in received))
            await _refuse_tcp(port)
            received.clear()
            await server.restart(port, "both")
            assert server.protocols == "both"
    finally:
        await server.stop()


async def _send_tcp(port: int, payload: bytes) -> None:
    _reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(payload)
    await writer.drain()
    writer.close()
    await writer.wait_closed()


async def _refuse_tcp(port: int) -> None:
    try:
        _reader, writer = await asyncio.open_connection("127.0.0.1", port)
    except OSError:
        return
    writer.close()
    await writer.wait_closed()
    raise AssertionError(f"tcp port {port} accepted a connection")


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
