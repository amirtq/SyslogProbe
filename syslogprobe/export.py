"""Write the messages currently on screen to a CSV file."""

import csv
from datetime import datetime
from pathlib import Path

from syslogprobe.model import SyslogMessage

CSV_FIELDS = (
    "received_at",
    "timestamp",
    "facility",
    "severity",
    "priority",
    "host",
    "app",
    "procid",
    "msgid",
    "sender",
    "message",
    "structured",
    "raw",
)


def write_csv(
    messages: list[SyslogMessage],
    directory: Path,
    *,
    now: datetime | None = None,
) -> Path:
    """Write `messages` to a new timestamped CSV file and return its path."""

    directory.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    path = directory / f"syslogprobe-{stamp}.csv"
    suffix = 2
    while path.exists():
        path = directory / f"syslogprobe-{stamp}-{suffix}.csv"
        suffix += 1
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for message in messages:
            writer.writerow(
                {
                    "received_at": message.received_at.isoformat(timespec="seconds"),
                    "timestamp": message.timestamp,
                    "facility": message.facility,
                    "severity": message.severity,
                    "priority": "" if message.priority is None else str(message.priority),
                    "host": message.host,
                    "app": message.app,
                    "procid": message.procid,
                    "msgid": message.msgid,
                    "sender": message.sender,
                    "message": message.message,
                    "structured": message.structured,
                    "raw": message.raw,
                }
            )
    return path
