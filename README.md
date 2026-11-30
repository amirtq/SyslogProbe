# SyslogProbe

SyslogProbe listens for syslog and shows each message in a small window.

![SyslogProbe](docs/window.png)

Author: Amir Fouladvand

## Run

Python 3.11 or newer. No extra packages.

```bash
python ./syslogprobe/app.py
```

It listens on UDP and TCP port 514. Binding that port usually needs an administrator:

```bash
sudo python ./syslogprobe/app.py
```

Choose another address or port when you do not want that:

```bash
python ./syslogprobe/app.py --host 127.0.0.1 --port 5514
```

On macOS you can build an app and open it:

```bash
python -m syslogprobe.macosapp
open build/SyslogProbe.app
```

Close the window to quit.

## Use

**Stop** and **Start** release and bind the port. Change **Port** and press Return, or pick **TCP+UDP**, **TCP**, or **UDP**. The listener restarts on its own, and messages already on screen stay.

Type in the filter to keep matching rows. **Clear logs** empties the list. **Export CSV** writes the visible rows to the working directory.

With the list focused, `s` starts or stops, `/` jumps to the filter, `Esc` clears it, `c` clears the logs, and `e` exports.

## License

MIT. Copyright (c) 2026 Amir Fouladvand.
