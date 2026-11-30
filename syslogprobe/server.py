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


class SyslogServer:
    """Listen for syslog on one host and port, over both UDP and TCP."""

    def __init__(self, host: str, port: int, on_message: MessageHandler) -> None:
        self.host = host
        self.port = port
        self._on_message = on_message
        self.running = False
        self._udp: asyncio.DatagramTransport | None = None
        self._tcp: asyncio.Server | None = None
        self._clients: set[asyncio.StreamWriter] = set()

    async def start(self) -> None:
        if self.running:
            return
        loop = asyncio.get_running_loop()
        transport, _protocol = await loop.create_datagram_endpoint(
            lambda: _UdpProtocol(self._emit),
            local_addr=(self.host, self.port),
        )
        try:
            tcp = await asyncio.start_server(self._handle_tcp, self.host, self.port)
        except OSError:
            transport.close()
            raise
        self._udp = transport
        self._tcp = tcp
        self.running = True

    async def stop(self) -> None:
        self.running = False
        if self._udp is not None:
            self._udp.close()
            self._udp = None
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


class _UdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, emit: Callable[[bytes, str], None]) -> None:
        self._emit = emit

    def datagram_received(self, data: bytes, addr: tuple[str, int] | None) -> None:
        sender = addr[0] if addr else ""
        self._emit(data, sender)
