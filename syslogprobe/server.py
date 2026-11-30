"""UDP and TCP syslog listeners.

A UDP datagram is one message. TCP uses the framing in `framer`.
"""

import asyncio
from collections.abc import Callable
from datetime import datetime

from syslogprobe.framer import FrameBuffer, FrameTooLarge
from syslogprobe.model import SyslogMessage
from syslogprobe.parser import parse_syslog

MessageHandler = Callable[[SyslogMessage], None]
LISTEN_MODES = ("both", "tcp", "udp")


class SyslogServer:
    """Listen for syslog on one host and port.

    `protocols` is `both` for UDP and TCP, or `tcp` / `udp` for one of them.
    """

    def __init__(self, host: str, port: int, on_message: MessageHandler, protocols: str = "both") -> None:
        if protocols not in LISTEN_MODES:
            raise ValueError(f"protocols must be one of {', '.join(LISTEN_MODES)}")
        self.host = host
        self.port = port
        self.protocols = protocols
        self._on_message = on_message
        self.running = False
        self._udp: asyncio.DatagramTransport | None = None
        self._tcp: asyncio.Server | None = None
        self._clients: set[asyncio.StreamWriter] = set()

    async def start(self) -> None:
        if self.running:
            return
        loop = asyncio.get_running_loop()
        transport: asyncio.DatagramTransport | None = None
        try:
            if self.protocols in ("udp", "both"):
                transport, _protocol = await loop.create_datagram_endpoint(
                    lambda: _UdpProtocol(self._emit),
                    local_addr=(self.host, self.port),
                )
            if self.protocols in ("tcp", "both"):
                self._tcp = await asyncio.start_server(self._handle_tcp, self.host, self.port)
        except OSError:
            if transport is not None:
                await _await_udp_close(transport)
            if self._tcp is not None:
                self._tcp.close()
                await self._tcp.wait_closed()
                self._tcp = None
            raise
        self._udp = transport
        self.running = True

    async def restart(self, port: int, protocols: str) -> None:
        """Stop, then listen again on `port` with `protocols`."""

        await self.stop()
        if protocols not in LISTEN_MODES:
            raise ValueError(f"protocols must be one of {', '.join(LISTEN_MODES)}")
        if not 1 <= port <= 65535:
            raise ValueError("port must be from 1 to 65535")
        self.port = port
        self.protocols = protocols
        await self.start()

    async def stop(self) -> None:
        self.running = False
        udp = self._udp
        self._udp = None
        if udp is not None:
            # close() only schedules the real socket close. Bind again before
            # that runs and the same port is still in use.
            await _await_udp_close(udp)
        writers = list(self._clients)
        for writer in writers:
            writer.close()
        if self._tcp is not None:
            self._tcp.close()
            await self._tcp.wait_closed()
            self._tcp = None
        for writer in writers:
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError, RuntimeError):
                pass
        self._clients.clear()

    def _emit(self, payload: bytes, sender: str) -> None:
        if not self.running:
            return
        text = payload.decode("utf-8", errors="replace").replace("\x00", "").strip("\r\n")
        if not text:
            return
        self._on_message(parse_syslog(text, datetime.now().astimezone(), sender))

    async def _handle_tcp(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self._clients.add(writer)
        peer = writer.get_extra_info("peername")
        sender = peer[0] if isinstance(peer, tuple) and peer else ""
        framer = FrameBuffer()
        try:
            while self.running:
                data = await reader.read(65536)
                if not data:
                    for frame in framer.flush():
                        self._emit(frame, sender)
                    break
                try:
                    frames = framer.feed(data)
                except FrameTooLarge:
                    break
                for frame in frames:
                    self._emit(frame, sender)
        except (ConnectionError, OSError, asyncio.IncompleteReadError):
            pass
        finally:
            self._clients.discard(writer)
            if not writer.is_closing():
                writer.close()


async def _await_udp_close(transport: asyncio.DatagramTransport) -> None:
    """Wait until `transport.close()` has closed the underlying socket."""

    loop = asyncio.get_running_loop()
    closed: asyncio.Future[None] = loop.create_future()
    protocol = transport.get_protocol()

    def connection_lost(_exc: BaseException | None) -> None:
        if not closed.done():
            closed.set_result(None)

    protocol.connection_lost = connection_lost  # type: ignore[method-assign]
    transport.close()
    await closed


class _UdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, emit: Callable[[bytes, str], None]) -> None:
        self._emit = emit

    def datagram_received(self, data: bytes, addr: tuple[str, int] | None) -> None:
        sender = addr[0] if addr else ""
        self._emit(data, sender)
