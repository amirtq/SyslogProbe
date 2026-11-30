"""The macOS bundle uses the logo as the application icon."""

import os
import plistlib
import subprocess
import sys
from pathlib import Path

import pytest

from syslogprobe.macosapp import BUNDLE_ID, bundled_executable, ensure_app

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS application bundle")


def test_bundle_marker_matches_only_this_app(tmp_path):
    contents = tmp_path / "SyslogProbe.app" / "Contents"
    macos = contents / "MacOS"
    macos.mkdir(parents=True)
    executable = macos / "SyslogProbe"
    executable.write_bytes(b"")
    with (contents / "Info.plist").open("wb") as handle:
        plistlib.dump({"CFBundleIdentifier": BUNDLE_ID}, handle)

    assert bundled_executable(executable)
    assert not bundled_executable(Path(sys.executable))


def test_app_bundle_uses_logo(tmp_path):
    application = ensure_app(tmp_path / "SyslogProbe.app")
    executable = application / "Contents" / "MacOS" / "SyslogProbe"
    icon = application / "Contents" / "Resources" / "AppIcon.icns"
    with (application / "Contents" / "Info.plist").open("rb") as handle:
        info = plistlib.load(handle)

    assert info["CFBundleIdentifier"] == BUNDLE_ID
    assert info["CFBundleIconFile"] == "AppIcon"
    assert info["CFBundleExecutable"] == "SyslogProbe"
    assert icon.read_bytes().startswith(b"icns")
    assert (application / "Contents" / "Resources" / "syslogprobe" / "__main__.py").is_file()
    assert bundled_executable(executable)
    built = executable.stat().st_mtime_ns
    assert ensure_app(application) == application
    assert executable.stat().st_mtime_ns == built

    env = {key: os.environ[key] for key in ("PATH", "HOME", "TMPDIR", "LANG", "USER") if key in os.environ}
    result = subprocess.run(
        [executable, "--help"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert result.returncode == 0
    assert "514" in result.stdout
