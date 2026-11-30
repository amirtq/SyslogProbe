# SyslogProbe

SyslogProbe listens for syslog and shows each message as it arrives in a small desktop window. Point a host, device, or application at it when you want to see what is actually being sent. There is no database, dashboard, or collector to set up.

The window opens in the center of the screen, in front of the other windows. After that it is a normal window: other windows can cover it. The listener starts on its own. The newest messages stay in view while you are already at the bottom of the list. Select an older row to hold your place.

On macOS the logo is the application icon everywhere the system shows one: the Dock, Command-Tab, and Alt-Tab.

Author: Amir Fouladvand

## The window

```text
SyslogProbe   ●  0.0.0.0:514  udp+tcp                          Stop
Port 514          Listen TCP+UDP
Filter host, priority, message          Clear logs   Export CSV
12:04:01  local0.err    router-1   link down on ge-0/0/1
12:04:02  auth.info     host       accepted publickey for amir
12:04:08  daemon.warning app       upstream timed out after 2s
local0.err  router-1  linkd  link down on ge-0/0/1
3 received · listening
```

The top row is the listener. **Stop** releases the port. **Start** binds it again. The status line shows the address and whether it is listening on UDP, TCP, or both.

**Port** and **Listen** sit under that. Listen is TCP+UDP, TCP, or UDP. Choosing one restarts the listener immediately. A new port restarts it when you press Return or leave the field. Messages already on screen stay, and the previous port stops receiving. A port outside 1–65535 is rejected and the current listener stays up.

Under that is the filter, **Clear logs**, and **Export CSV**. The table columns are the time the message was received, the priority (`facility.severity`), the host, and the message text. The host column uses the host inside the syslog message. When that field is missing, it shows the sender's IP address.

The line under the table is the highlighted message in full: priority, host, application, and text. You can select and copy it. The bottom line is the count of messages on screen and whether the listener is running.

Colors follow severity. Emergency, alert, critical, and error are red. Warning is amber. Debug is dim.

## Requirements

- Python 3.11 or newer
- Tk, which ships with the standard macOS and Windows Python installers

SyslogProbe has no third-party packages. `requirements.txt` in the repository root records that.

## Run

From a checkout of this repository:

```bash
python ./syslogprobe/app.py
```

The same window opens with:

```bash
python -m syslogprobe
```

After `pip install .`, the `syslogprobe` command does the same thing.

By default it listens on UDP and TCP `0.0.0.0:514`, which is the syslog port. Binding port 514 usually needs an administrator account:

```bash
sudo python ./syslogprobe/app.py
```

Limit the listener to this machine, or choose another port, when you do not want that:

```bash
python ./syslogprobe/app.py --host 127.0.0.1 --port 5514
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--host` | `0.0.0.0` | Address to bind. `0.0.0.0` accepts syslog from other machines. `127.0.0.1` accepts it only from this one. |
| `--port` | `514` | Port to bind. Must be from 1 to 65535. The same control is in the window. |
| `--protocol` | `both` | `both` listens on TCP and UDP. `tcp` or `udp` listens on one. The window can change this while running. |

`--help` prints the same options.

Close the window to stop the listener and quit. The terminal you started it from stays occupied until the window closes.

## Send a test message

With the default listener running:

```bash
python -c 'import socket; s=socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.sendto(b"<13>1 2026-11-30T08:21:00Z router-1 linkd - - - link down on ge-0/0/1\n", ("127.0.0.1", 514))'
```

Or with netcat:

```bash
printf '<13>1 2026-11-30T08:21:00Z router-1 linkd - - - link down on ge-0/0/1\n' | nc -u -w1 127.0.0.1 514
```

A device sends to this machine's address on UDP or TCP port 514. If you started SyslogProbe with `--host 127.0.0.1`, only messages from this computer will arrive.

`<13>` is the priority: facility `user` and severity `notice`. The table shows that as `user.notice`.

## Filter

Type in the filter box. The list keeps a row only when every word you typed appears somewhere in that message: priority, facility, severity, host, application, process id, message id, sender, timestamp, or message text. Matching ignores case.

`router link` keeps a row that contains both words, in any field. An empty filter shows everything again.

**Clear logs** drops every message from this session, including rows hidden by the filter. The listener keeps running, and new messages show up as they arrive.

**Export CSV** writes the rows currently on screen. An active filter limits the file to those rows.

## Export

The file is written in the working directory:

```text
syslogprobe-20261130-082100.csv
```

A second export in the same second is named `syslogprobe-20261130-082100-2.csv`. The status line names the file. The columns are:

| Column | Contents |
| --- | --- |
| `received_at` | Local time when SyslogProbe received the message |
| `timestamp` | Timestamp from the message, or `-` when it had none |
| `facility`, `severity`, `priority` | Parsed priority. `priority` is the numeric value, such as `13` |
| `host`, `app`, `procid`, `msgid` | Fields from the message. Missing fields are `-` |
| `sender` | IP address of the sender |
| `message` | Message text |
| `structured` | RFC 5424 structured data, or `-` |
| `raw` | Message as it was received |

## Keyboard

These keys work while the message list has focus:

| Key | Action |
| --- | --- |
| `s` | Start or stop the listener |
| `/` | Move to the filter |
| `Esc` | Clear the filter and return to the list |
| `c` | Clear every message from this session |
| `e` | Export the visible rows |

## Messages it accepts

- One UDP datagram is one message.
- TCP messages may be separated by a newline, by a NUL, or by octet counting ([RFC 6587](https://www.rfc-editor.org/rfc/rfc6587)).
- BSD syslog ([RFC 3164](https://www.rfc-editor.org/rfc/rfc3164)) and structured syslog ([RFC 5424](https://www.rfc-editor.org/rfc/rfc5424)).
- Messages that only roughly follow either format. The original text is still kept in the `raw` column.

The session keeps the latest 10,000 messages in memory. Older ones drop off the list. SyslogProbe does not index, alert, or forward, and it does not write anything to disk until you export.

## Mac app

```bash
python -m syslogprobe.macosapp
```

That builds `build/SyslogProbe.app`. Open the bundle to run SyslogProbe with its Dock and application-switcher icon. The `build` directory is generated and is not part of the repository.

## Tests

```bash
python -m pytest
```

## License

SyslogProbe is released under the [MIT License](LICENSE). Copyright (c) 2026 Amir Fouladvand.
