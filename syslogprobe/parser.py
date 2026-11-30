"""Parse BSD syslog (RFC 3164) and structured syslog (RFC 5424).

Messages that only roughly follow either format still produce a row. The
original text is kept on the message so nothing the sender wrote is dropped.
"""

import re
from datetime import datetime

from syslogprobe.model import SyslogMessage

FACILITIES = (
    "kern",
    "user",
    "mail",
    "daemon",
    "auth",
    "syslog",
    "lpr",
    "news",
    "uucp",
    "cron",
    "authpriv",
    "ftp",
    "ntp",
    "security",
    "console",
    "solaris-cron",
    "local0",
    "local1",
    "local2",
    "local3",
    "local4",
    "local5",
    "local6",
    "local7",
)
SEVERITIES = (
    "emerg",
    "alert",
    "crit",
    "err",
    "warning",
    "notice",
    "info",
    "debug",
)

_PRI = re.compile(r"<(\d{1,3})>")
_VERSION = re.compile(r"[1-9]\d{0,2} ")
_BSD_TIME = re.compile(
    r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
    r" {1,2}\d{1,2} \d{2}:\d{2}:\d{2} "
)
_ISO_TIME = re.compile(
    r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?) "
)
_TAG = re.compile(
    r"^(?P<tag>[^\s:\[\]]{1,48})(?:\[(?P<pid>\d{1,10})\])?: ?(?P<msg>.*)\Z",
    re.DOTALL,
)


def parse_syslog(raw: str, received_at: datetime, sender: str = "") -> SyslogMessage:
    """Parse one syslog payload into a message."""

    text = raw.replace("\x00", "").strip("\r\n")
    priority: int | None = None
    body = text
    found = _PRI.match(text)
    if found:
        value = int(found.group(1))
        if 0 <= value <= 191:
            priority = value
            body = text[found.end() :]
    facility, severity = _priority_names(priority)
    if priority is not None and _VERSION.match(body):
        return _parse_5424(
            body, priority, facility, severity, received_at, sender, text
        )
    return _parse_3164(body, priority, facility, severity, received_at, sender, text)


def _priority_names(priority: int | None) -> tuple[str, str]:
    if priority is None:
        return "-", "-"
    return FACILITIES[priority // 8], SEVERITIES[priority % 8]


def _parse_5424(
    body: str,
    priority: int | None,
    facility: str,
    severity: str,
    received_at: datetime,
    sender: str,
    raw: str,
) -> SyslogMessage:
    _version, index = _token(body, 0)
    timestamp, index = _token(body, index)
    host, index = _token(body, index)
    app, index = _token(body, index)
    procid, index = _token(body, index)
    msgid, index = _token(body, index)
    structured, message = _structured_data(body[index:])
    return SyslogMessage(
        received_at=received_at,
        priority=priority,
        facility=facility,
        severity=severity,
        timestamp=timestamp,
        host=host,
        app=app,
        procid=procid,
        msgid=msgid,
        structured=structured,
        message=message,
        sender=sender,
        raw=raw,
    )


def _parse_3164(
    body: str,
    priority: int | None,
    facility: str,
    severity: str,
    received_at: datetime,
    sender: str,
    raw: str,
) -> SyslogMessage:
    timestamp = "-"
    rest = body
    bsd = _BSD_TIME.match(body)
    iso = None if bsd else _ISO_TIME.match(body)
    if bsd:
        timestamp = bsd.group(0).strip()
        rest = body[bsd.end() :]
    elif iso:
        timestamp = iso.group(1)
        rest = body[iso.end() :]

    host = "-"
    app = "-"
    procid = "-"
    message = rest
    if timestamp != "-":
        host, separator, remainder = rest.partition(" ")
        if separator:
            app, procid, message = _split_tag(remainder)
        elif host == "":
            host = "-"

    return SyslogMessage(
        received_at=received_at,
        priority=priority,
        facility=facility,
        severity=severity,
        timestamp=timestamp,
        host=host or "-",
        app=app,
        procid=procid,
        msgid="-",
        structured="-",
        message=message,
        sender=sender,
        raw=raw,
    )


def _split_tag(text: str) -> tuple[str, str, str]:
    found = _TAG.match(text)
    if not found:
        return "-", "-", text
    return found.group("tag"), found.group("pid") or "-", found.group("msg")


def _token(text: str, index: int) -> tuple[str, int]:
    if index >= len(text):
        return "-", index
    end = text.find(" ", index)
    if end == -1:
        return text[index:], len(text)
    return text[index:end], end + 1


def _structured_data(text: str) -> tuple[str, str]:
    if not text:
        return "-", ""
    if text.startswith("-"):
        rest = text[1:]
        if rest.startswith(" "):
            rest = rest[1:]
        return "-", _strip_bom(rest)
    if not text.startswith("["):
        return "-", _strip_bom(text)

    index = 0
    while index < len(text) and text[index] == "[":
        index += 1
        quoted = False
        while index < len(text):
            char = text[index]
            if char == "\\":
                index += 2
                continue
            if char == '"':
                quoted = not quoted
                index += 1
                continue
            if char == "]" and not quoted:
                index += 1
                break
            index += 1
    structured = text[:index] or "-"
    rest = text[index:]
    if rest.startswith(" "):
        rest = rest[1:]
    return structured, _strip_bom(rest)


def _strip_bom(text: str) -> str:
    return text.lstrip("\ufeff")
