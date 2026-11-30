"""A parsed syslog message and the filter applied to the list."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(slots=True)
class SyslogMessage:
    """One syslog message, plus when and from where this process received it."""

    received_at: datetime
    priority: int | None
    facility: str
    severity: str
    timestamp: str
    host: str
    app: str
    procid: str
    msgid: str
    structured: str
    message: str
    sender: str
    raw: str
    id: str = ""

    @property
    def priority_name(self) -> str:
        if self.priority is None:
            return "-"
        return f"{self.facility}.{self.severity}"

    @property
    def display_host(self) -> str:
        if self.host and self.host != "-":
            return self.host
        return self.sender or "-"


def matches(message: SyslogMessage, query: str) -> bool:
    """True when every word in `query` appears somewhere in the message."""

    words = query.split()
    if not words:
        return True
    haystack = " ".join(
        (
            message.priority_name,
            message.facility,
            message.severity,
            message.host,
            message.display_host,
            message.app,
            message.procid,
            message.msgid,
            message.sender,
            message.timestamp,
            message.message,
        )
    ).casefold()
    return all(word.casefold() in haystack for word in words)
