"""Split a TCP byte stream into syslog frames.

RFC 6587 allows octet-counting (`LEN SP MSG`) and non-transparent framing,
where each message ends in a line feed or a NUL.
"""

_NEED_MORE = object()
_NOT_OCTET = object()


class FrameTooLarge(Exception):
    """A frame claimed, or grew to, more bytes than this probe will buffer."""

    def __init__(self, size: int) -> None:
        super().__init__(f"syslog frame of {size} bytes exceeds the limit")
        self.size = size


class FrameBuffer:
    """Incremental TCP framer. Feed bytes, take complete messages back."""

    def __init__(self, max_frame: int = 1_048_576) -> None:
        self._buf = bytearray()
        self._max = max_frame

    def feed(self, data: bytes) -> list[bytes]:
        if data:
            self._buf.extend(data)
        return self._drain()

    def flush(self) -> list[bytes]:
        """Return whatever remains when the sender closes the connection."""

        frames = self._drain()
        tail = bytes(self._buf).strip(b"\r\n\x00")
        self._buf.clear()
        if tail:
            frames.append(tail)
        return frames

    def _drain(self) -> list[bytes]:
        frames: list[bytes] = []
        while self._buf:
            frame = self._next()
            if frame is None:
                break
            if frame:
                frames.append(frame)
        return frames

    def _next(self) -> bytes | None:
        if not self._buf:
            return None
        if self._buf[:1].isdigit():
            got = self._try_octet()
            if got is _NEED_MORE:
                return None
            if isinstance(got, bytes):
                return got
        return self._try_trailer()

    def _try_octet(self) -> bytes | object:
        space = self._buf.find(b" ")
        if space == -1:
            if len(self._buf) > 10:
                return _NOT_OCTET
            return _NEED_MORE
        if not 1 <= space <= 10 or not self._buf[:space].isdigit():
            return _NOT_OCTET
        length = int(self._buf[:space])
        if length > self._max:
            raise FrameTooLarge(length)
        total = space + 1 + length
        if len(self._buf) < total:
            return _NEED_MORE
        frame = bytes(self._buf[space + 1 : total])
        del self._buf[:total]
        return frame

    def _try_trailer(self) -> bytes | None:
        newline = self._buf.find(b"\n")
        nul = self._buf.find(b"\x00")
        cuts = [index for index in (newline, nul) if index >= 0]
        if not cuts:
            if len(self._buf) > self._max:
                raise FrameTooLarge(len(self._buf))
            return None
        cut = min(cuts)
        frame = bytes(self._buf[:cut]).rstrip(b"\r")
        del self._buf[: cut + 1]
        return frame
