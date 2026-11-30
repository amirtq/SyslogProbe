"""The desktop window lists messages, filters them, and exports the visible rows."""

import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from syslogprobe.__main__ import main
from syslogprobe.app import SyslogProbeApp


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_help_and_port_validation(capsys):
    with pytest.raises(SystemExit) as info:
        main(["--help"])
    assert info.value.code == 0
    assert "514" in capsys.readouterr().out

    with pytest.raises(SystemExit) as info:
        main(["--port", "0"])
    assert info.value.code == 2

    with pytest.raises(SystemExit) as info:
        main(["--protocol", "icmp"])
    assert info.value.code == 2


def test_app_script_help():
    script = Path(__file__).resolve().parents[1] / "syslogprobe" / "app.py"
    result = subprocess.run(
        [sys.executable, script, "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "--port" in result.stdout
    assert "--protocol" in result.stdout
    assert "514" in result.stdout


def test_window_is_centered_on_top_and_lists_messages(tmp_path):
    port = free_port()
    app = SyslogProbeApp(host="127.0.0.1", port=port, export_dir=tmp_path)
    app.open()
    try:
        assert app.root is not None
        app.root.update()
        assert app._icon_image is not None
        assert app._icon_image.width() == 512
        _wait(app, lambda: int(app.root.attributes("-topmost")) == 0)
        width, height, x, y = _geometry(app.root.geometry())
        screen_w = app.root.winfo_screenwidth()
        screen_h = app.root.winfo_screenheight()
        assert abs(x - max(0, (screen_w - width) // 2)) <= 2
        assert abs(y - max(0, (screen_h - height) // 2)) <= 2

        _wait(app, lambda: app._server.running)
        _send(port, b"<131>1 2026-11-30T08:21:00Z router-1 linkd - - - link down on ge-0/0/1\n")
        _send(port, b"<38>1 2026-11-30T08:21:01Z host sshd - - - accepted publickey for amir\n")
        _send(port, b"<28>1 2026-11-30T08:21:02Z app app - - - upstream timed out after 2s\n")
        _wait(app, lambda: len(app.tree.get_children()) == 3)

        texts = _rows(app)
        assert any("local0.err" in text and "router-1" in text and "link down" in text for text in texts)
        assert any("auth.info" in text and "publickey" in text for text in texts)
        assert any("daemon.warning" in text for text in texts)
        assert "upstream timed out" in app.detail.get("1.0", "end")

        app.filter_var.set("publickey")
        assert len(app.tree.get_children()) == 1
        assert "publickey" in _rows(app)[0]
        assert "1 of 3" in app.summary.cget("text")

        app._export()
        csv_files = list(tmp_path.glob("syslogprobe-*.csv"))
        assert len(csv_files) == 1
        contents = csv_files[0].read_text(encoding="utf-8")
        assert "publickey" in contents
        assert "link down" not in contents

        app.filter_var.set("")
        assert len(app.tree.get_children()) == 3

        app.toggle_button.invoke()
        _wait(app, lambda: not app._server.running)
        _send(port, b"<13>1 - - - - - - should not arrive\n")
        app.root.update()
        time.sleep(0.1)
        app.root.update()
        assert len(app.tree.get_children()) == 3
        assert app.toggle_button.cget("text") == "Start"

        app.toggle_button.invoke()
        _wait(app, lambda: app._server.running)
        _send(port, b"<13>1 - - - - - - after restart\n")
        _wait(app, lambda: len(app.tree.get_children()) == 4)
        assert app.toggle_button.cget("text") == "Stop"

        app.filter_var.set("after restart")
        assert len(app.tree.get_children()) == 1
        app.clear_button.invoke()
        assert app.messages == []
        assert app.tree.get_children() == ()
        assert "Cleared logs" in app.summary.cget("text")
        app.filter_var.set("")
        assert "0 received" in app.summary.cget("text")
        assert "Waiting for syslog" in app.detail.get("1.0", "end")
        _send(port, b"<13>1 - - - - - - after clear\n")
        _wait(app, lambda: len(app.tree.get_children()) == 1)
        assert "after clear" in _rows(app)[0]
    finally:
        app.close()


def test_port_and_protocol_reload(tmp_path):
    port = free_port()
    app = SyslogProbeApp(host="127.0.0.1", port=port, export_dir=tmp_path)
    app.open()
    try:
        _wait(app, lambda: app._server.running)
        _send(port, b"<13>1 - - - - - - on the first port\n")
        _wait(app, lambda: len(app.messages) == 1)

        other = free_port()
        app.port_var.set(str(other))
        app._commit_port()
        _wait(app, lambda: app.status.cget("text") == f"●  127.0.0.1:{other}  udp+tcp")
        _send(port, b"<13>1 - - - - - - old port\n")
        app.root.update()
        time.sleep(0.1)
        app.root.update()
        assert len(app.messages) == 1
        _send(other, b"<13>1 - - - - - - on the new port\n")
        _wait(app, lambda: len(app.messages) == 2)

        app.protocol_var.set("TCP")
        app._commit_protocol()
        _wait(app, lambda: app.status.cget("text") == f"●  127.0.0.1:{other}  tcp")
        _send(other, b"<13>1 - - - - - - udp ignored\n")
        app.root.update()
        time.sleep(0.1)
        app.root.update()
        assert len(app.messages) == 2
        _send_tcp(other, b"<14>1 - - - - - - tcp accepted\n")
        _wait(app, lambda: len(app.messages) == 3)
        assert "tcp accepted" in _rows(app)[-1]

        app.port_var.set("0")
        app._commit_port()
        assert app._server.port == other
        assert "1 to 65535" in app.summary.cget("text")
        assert app.port_var.get() == str(other)
    finally:
        app.close()


def _send(port: int, payload: bytes) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.sendto(payload, ("127.0.0.1", port))


def _send_tcp(port: int, payload: bytes) -> None:
    with socket.create_connection(("127.0.0.1", port), timeout=1) as sock:
        sock.sendall(payload)


def _rows(app: SyslogProbeApp) -> list[str]:
    return [" ".join(app.tree.item(iid, "values")) for iid in app.tree.get_children()]


def _geometry(value: str) -> tuple[int, int, int, int]:
    found = re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", value)
    assert found is not None
    return tuple(int(part) for part in found.groups())  # type: ignore[return-value]


def _wait(app: SyslogProbeApp, predicate, timeout: float = 2.0) -> None:
    assert app.root is not None
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.root.update()
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("timed out waiting for the window")
