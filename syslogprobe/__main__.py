"""Command line entry point."""

import argparse

DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 514
DEFAULT_PROTOCOL = "both"


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    if argv is None:
        from syslogprobe.macosapp import relaunch_in_app_bundle

        relaunch_in_app_bundle()
    from syslogprobe.app import SyslogProbeApp

    SyslogProbeApp(host=args.host, port=args.port, protocols=args.protocol).run()


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="syslogprobe",
        description="Accept syslog messages and show them in a desktop window.",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help="address to bind (default: %(default)s)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help="port to bind (default: %(default)s)",
    )
    parser.add_argument(
        "--protocol",
        choices=("both", "tcp", "udp"),
        default=DEFAULT_PROTOCOL,
        help="both for TCP+UDP, or tcp / udp (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    return args


if __name__ == "__main__":
    main()
