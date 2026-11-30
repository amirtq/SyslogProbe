"""Parser coverage for the formats devices actually send."""

from datetime import datetime, timezone

from syslogprobe.model import matches
from syslogprobe.parser import parse_syslog

WHEN = datetime(2026, 11, 30, 8, 21, tzinfo=timezone.utc)


def test_rfc3164_example():
    message = parse_syslog(
        "<34>Oct 11 22:14:15 mymachine su: 'su root' failed for lonvick on /dev/pts/8",
        WHEN,
        "10.0.0.8",
    )
    assert message.priority == 34
    assert message.priority_name == "auth.crit"
    assert message.timestamp == "Oct 11 22:14:15"
    assert message.host == "mymachine"
    assert message.app == "su"
    assert message.message == "'su root' failed for lonvick on /dev/pts/8"
    assert message.display_host == "mymachine"
    assert matches(message, "auth crit su")
    assert not matches(message, "kernel")


def test_rfc3164_space_padded_day_and_pid():
    message = parse_syslog(
        "<131>Oct  1 02:03:04 router-1 linkd[44]: link down on ge-0/0/1",
        WHEN,
        "10.0.0.1",
    )
    assert message.priority_name == "local0.err"
    assert message.timestamp == "Oct  1 02:03:04"
    assert message.host == "router-1"
    assert message.app == "linkd"
    assert message.procid == "44"
    assert message.message == "link down on ge-0/0/1"


def test_iso_timestamp_without_version():
    message = parse_syslog(
        "<28>2026-11-30T08:21:00+03:30 app-host app: upstream timed out after 2s",
        WHEN,
        "10.0.0.2",
    )
    assert message.priority_name == "daemon.warning"
    assert message.timestamp == "2026-11-30T08:21:00+03:30"
    assert message.host == "app-host"
    assert message.app == "app"
    assert message.message == "upstream timed out after 2s"


def test_rfc5424_with_structured_data_and_bom():
    raw = (
        "<165>1 2003-10-11T22:14:15.003Z mymachine.example.com evntslog - ID47 "
        '[exampleSDID@32473 iut="3" eventSource="Application" eventID="1011"] '
        "\ufeffAn application event log entry"
    )
    message = parse_syslog(raw, WHEN, "10.0.0.3")
    assert message.priority_name == "local4.notice"
    assert message.timestamp == "2003-10-11T22:14:15.003Z"
    assert message.host == "mymachine.example.com"
    assert message.app == "evntslog"
    assert message.procid == "-"
    assert message.msgid == "ID47"
    assert message.structured.startswith("[exampleSDID@32473")
    assert message.message == "An application event log entry"


def test_rfc5424_nil_values():
    message = parse_syslog("<13>1 - - - - - - hello from nil", WHEN, "127.0.0.1")
    assert message.priority_name == "user.notice"
    assert message.host == "-"
    assert message.app == "-"
    assert message.message == "hello from nil"
    assert message.display_host == "127.0.0.1"


def test_priority_only_and_bare_text_and_invalid_priority():
    bare = parse_syslog("just a line", WHEN, "10.1.1.1")
    assert bare.priority is None
    assert bare.message == "just a line"
    assert bare.display_host == "10.1.1.1"

    short = parse_syslog("<13>hello there", WHEN, "")
    assert short.priority_name == "user.notice"
    assert short.message == "hello there"
    assert short.timestamp == "-"

    invalid = parse_syslog("<999>nope", WHEN, "")
    assert invalid.priority is None
    assert invalid.message == "<999>nope"

    assert matches(bare, "")
    assert matches(bare, "   ")
    assert matches(short, "user hello")
