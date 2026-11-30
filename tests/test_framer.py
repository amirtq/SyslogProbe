"""TCP framing: newlines, NULs, and RFC 6587 octet counting."""

import pytest

from syslogprobe.framer import FrameBuffer, FrameTooLarge


def test_newline_frames_and_split_chunks():
    framer = FrameBuffer()
    assert framer.feed(b"<13>one\n<14>two\r\n") == [b"<13>one", b"<14>two"]
    assert framer.feed(b"<13>par") == []
    assert framer.feed(b"tial\n") == [b"<13>partial"]


def test_nul_trailer_and_flush():
    framer = FrameBuffer()
    assert framer.feed(b"<17>nul\x00") == [b"<17>nul"]
    assert framer.feed(b"tail") == []
    assert framer.flush() == [b"tail"]
    assert framer.flush() == []


def test_octet_counting_back_to_back_and_split():
    framer = FrameBuffer()
    first = b"<15>octet"
    second = b"<16>next\n"
    chunk = f"{len(first)} ".encode() + first + second
    assert framer.feed(chunk) == [first, b"<16>next"]

    payload = b"<15>abcdef"
    prefix = f"{len(payload)} ".encode()
    assert framer.feed(prefix[:1]) == []
    assert framer.feed(prefix[1:] + payload[:3]) == []
    assert framer.feed(payload[3:]) == [payload]


def test_frame_too_large():
    framer = FrameBuffer(max_frame=100)
    with pytest.raises(FrameTooLarge):
        framer.feed(b"2000000 ")
