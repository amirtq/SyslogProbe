"""Launch SyslogProbe as a macOS application bundle.

The Dock and the application switcher take their icon from the bundle of the
running executable. A process started as ``python`` keeps Python's icon.
Replacing that process with a launcher inside ``SyslogProbe.app`` makes the
logo the icon in the Dock, Command-Tab, and Alt-Tab.
"""

from __future__ import annotations

import hashlib
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

BUNDLE_ID = "com.amirfouladvand.syslogprobe"
EXECUTABLE_NAME = "SyslogProbe"

_ICON_SIZES = (
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
)

_STUB_SOURCE = r"""
#define PY_SSIZE_T_CLEAN
#include <Python.h>

static const char *BOOT =
    "import os, sys\n"
    "root = os.environ.get('SYSLOGPROBE_ROOT', '')\n"
    "if root and root not in sys.path:\n"
    "    sys.path.insert(0, root)\n"
    "from syslogprobe.__main__ import main\n"
    "code = 0\n"
    "try:\n"
    "    main()\n"
    "except SystemExit as exc:\n"
    "    if isinstance(exc.code, int):\n"
    "        code = exc.code\n"
    "    elif exc.code not in (None, ''):\n"
    "        sys.stderr.write(str(exc.code) + chr(10))\n"
    "        code = 1\n"
    "sys.stdout.flush()\n"
    "sys.stderr.flush()\n"
    "os._exit(code)\n";

int main(int argc, char **argv) {
    PyConfig config;
    PyStatus status;
    PyConfig_InitPythonConfig(&config);
    config.parse_argv = 0;
    status = PyConfig_SetBytesArgv(&config, argc, argv);
    if (PyStatus_Exception(status)) {
        goto fail;
    }
    status = Py_InitializeFromConfig(&config);
    if (PyStatus_Exception(status)) {
        goto fail;
    }
    PyConfig_Clear(&config);
    PyRun_SimpleString(BOOT);
    return 1;
fail:
    PyConfig_Clear(&config);
    Py_ExitStatusException(status);
}
"""


def relaunch_in_app_bundle() -> None:
    """Replace this process with the SyslogProbe bundle when that is possible."""

    if sys.platform != "darwin" or bundled_executable(Path(sys.executable)):
        return
    try:
        application = ensure_app(app_bundle_path())
    except (OSError, subprocess.CalledProcessError, RuntimeError) as exc:
        detail = getattr(exc, "stderr", None) or str(exc)
        lines = str(detail).strip().splitlines()
        message = lines[-1] if lines else str(exc)
        print(f"SyslogProbe could not install its application icon: {message}", file=sys.stderr)
        return
    root = Path(__file__).resolve().parents[1]
    os.environ["SYSLOGPROBE_ROOT"] = str(root)
    os.environ.setdefault("PYTHONHOME", sys.prefix)
    stub = application / "Contents" / "MacOS" / EXECUTABLE_NAME
    os.execv(stub, [str(stub), *sys.argv[1:]])


def app_bundle_path() -> Path:
    """Where the generated application bundle is stored."""

    root = Path(__file__).resolve().parents[1]
    if (root / "pyproject.toml").is_file():
        return root / "build" / "SyslogProbe.app"
    return Path.home() / "Library" / "Application Support" / "SyslogProbe" / "SyslogProbe.app"


def bundled_executable(executable: Path) -> bool:
    """True when this executable is the SyslogProbe application launcher."""

    resolved = executable.resolve()
    contents = resolved.parent.parent
    info = contents / "Info.plist"
    if resolved.parent.name != "MacOS" or not info.is_file():
        return False
    try:
        with info.open("rb") as handle:
            data = plistlib.load(handle)
    except (OSError, plistlib.InvalidFileException, ValueError):
        return False
    return data.get("CFBundleIdentifier") == BUNDLE_ID


def ensure_app(destination: Path) -> Path:
    """Build the application bundle, reusing it while the logo and Python are unchanged."""

    logo = Path(__file__).resolve().parent / "assets" / "logo.png"
    if not logo.is_file():
        raise FileNotFoundError(logo)
    if not sysconfig.get_config_var("PYTHONFRAMEWORK"):
        raise RuntimeError("this Python is not a framework build")
    stamp = _stamp(logo)
    current = destination / "Contents" / "Resources" / "build-stamp"
    executable = destination / "Contents" / "MacOS" / EXECUTABLE_NAME
    if current.is_file() and executable.is_file() and current.read_text(encoding="utf-8") == stamp:
        return destination

    staging = destination.parent / f"{destination.name}.building"
    if staging.exists():
        shutil.rmtree(staging)
    contents = staging / "Contents"
    macos = contents / "MacOS"
    resources = contents / "Resources"
    macos.mkdir(parents=True)
    resources.mkdir()
    with (contents / "Info.plist").open("wb") as handle:
        plistlib.dump(_info_plist(), handle, fmt=plistlib.FMT_XML)
    _write_icns(logo, resources / "AppIcon.icns")
    _compile_launcher(macos / EXECUTABLE_NAME)
    (resources / "build-stamp").write_text(stamp, encoding="utf-8")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        shutil.rmtree(destination)
    staging.rename(destination)
    subprocess.run(
        ["codesign", "--force", "--sign", "-", str(destination)],
        check=False,
        capture_output=True,
        text=True,
    )
    return destination


def _stamp(logo: Path) -> str:
    logo_hash = hashlib.sha256(logo.read_bytes()).hexdigest()
    stub_hash = hashlib.sha256(_STUB_SOURCE.encode()).hexdigest()
    return f"{sys.version}\n{logo_hash}\n{stub_hash}\n"


def _info_plist() -> dict[str, object]:
    return {
        "CFBundleName": "SyslogProbe",
        "CFBundleDisplayName": "SyslogProbe",
        "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleExecutable": EXECUTABLE_NAME,
        "CFBundleIconFile": "AppIcon",
        "CFBundlePackageType": "APPL",
        "CFBundleVersion": "0.1.0",
        "CFBundleShortVersionString": "0.1.0",
        "CFBundleInfoDictionaryVersion": "6.0",
        "LSMinimumSystemVersion": "11.0",
        "NSHighResolutionCapable": True,
    }


def _write_icns(logo: Path, destination: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "AppIcon.iconset"
        iconset.mkdir()
        for name, size in _ICON_SIZES:
            _run(
                [
                    "sips",
                    "-z",
                    str(size),
                    str(size),
                    str(logo),
                    "--out",
                    str(iconset / name),
                ]
            )
        _run(["iconutil", "-c", "icns", str(iconset), "-o", str(destination)])


def _compile_launcher(destination: Path) -> None:
    arch = platform.machine()
    if arch == "aarch64":
        arch = "arm64"
    include = sysconfig.get_path("include")
    framework = sysconfig.get_config_var("PYTHONFRAMEWORKPREFIX") or "/Library/Frameworks"
    source_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".c", delete=False) as handle:
            handle.write(_STUB_SOURCE.encode())
            source_path = Path(handle.name)
        _run(
            [
                "clang",
                "-arch",
                arch,
                "-I",
                include,
                str(source_path),
                "-F",
                framework,
                "-framework",
                "Python",
                "-o",
                str(destination),
            ]
        )
    finally:
        if source_path is not None:
            source_path.unlink(missing_ok=True)
    destination.chmod(0o755)


def _run(command: list[str]) -> None:
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        raise subprocess.CalledProcessError(exc.returncode, exc.cmd, exc.output, detail) from exc
