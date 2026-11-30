"""CSV export writes the rows it is given and does not overwrite."""

import csv
from datetime import datetime, timezone

from syslogprobe.export import write_csv
from syslogprobe.parser import parse_syslog

WHEN = datetime(2026, 11, 30, 8, 21, 5, tzinfo=timezone.utc)


def test_csv_quotes_and_unique_names(tmp_path):
    message = parse_syslog(
        '<13>1 2026-11-30T08:21:00Z router-1 linkd - - - link down, "ge-0/0/1"',
        WHEN,
        "127.0.0.1",
    )
    first = write_csv([message], tmp_path, now=WHEN)
    second = write_csv([message], tmp_path, now=WHEN)
    assert first.name == "syslogprobe-20261130-082105.csv"
    assert second.name == "syslogprobe-20261130-082105-2.csv"

    with first.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["message"] == 'link down, "ge-0/0/1"'
    assert rows[0]["host"] == "router-1"
    assert rows[0]["sender"] == "127.0.0.1"
    assert rows[0]["priority"] == "13"
    assert rows[0]["received_at"] == "2026-11-30T08:21:05+00:00"
