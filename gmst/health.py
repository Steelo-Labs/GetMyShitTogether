"""How this computer is doing: its drives, memory, what starts with it, and what was left running.

It only looks and explains. It ends no program, turns nothing off and changes no setting: each finding says in plain
words what to do and where. It needs no administrator, starts no other program and tells nobody anything.

look() gathers the facts, and judge() says what they mean. So the tests can put another computer in.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import sqlite3
import sys
import time
from collections import defaultdict
from collections.abc import Callable, Mapping
from pathlib import Path

from . import paths as P
from . import running, work
from .scan import Cancelled

GB = 1 << 30
DAY = 86_400
WORSE = {"act": 0, "look": 1, "good": 2, "unknown": 3}
# What developer tools start and sometimes forget. Not the ones that are meant to stay: databases, Docker, adb, build daemons.
LEFT = {
    "node",
    "bun",
    "deno",
    "python",
    "python3",
    "pythonw",
    "py",
    "ruby",
    "php",
    "dart",
    "dartvm",
    "flutter_tester",
    "esbuild",
    "tsserver",
    "vite",
    "webpack",
    "pytest",
    "jest",
    "playwright",
    "chrome-headless-shell",
    "headless_shell",
    "chromedriver",
    "geckodriver",
    "git",
    "gh",
    "rg",
    "tail",
    "bash",
    "sh",
    "zsh",
    "cmd",
    "powershell",
    "pwsh",
    "conhost",
}
FORGOTTEN = 6 * 3600  # seconds that such a program must have run
SEVERAL = ("python", "python3", "node", "npm", "pnpm", "git", "java", "dotnet", "ruby", "go", "cargo", "flutter")


# ---- the facts ----


def look(progress: Callable[..., None] = lambda **_: None, cancelled: Callable[[], bool] = lambda: False) -> dict:
    """Everything that can be asked here. What cannot be told is left out, so nothing is called good without being seen."""
    facts: dict = {"at": time.time(), "system": sys.platform}
    for stage, name, ask in (
        ("Looking at the drives", "drives", _drives),
        ("Asking the drives how they are", "disks", _disks),
        ("Looking at the memory", "memory", _memory),
        ("Looking at what runs", "programs", _programs),
        ("Looking at what starts with the computer", "starts", _starts),
        ("Looking at the last restart", "restart", _restart),
        ("Looking at the protection", "guards", _guards),
        ("Looking where commands come from", "path", _path),
    ):
        if cancelled():
            raise Cancelled
        progress(stage=stage)
        try:
            facts[name] = ask()
        except Exception:  # one question that this computer cannot answer must not hide the others
            facts[name] = None
    try:
        facts["before"] = _remember(facts)
    except Exception:  # a drive without any room cannot take a note, and that is when the answer matters most
        facts["before"] = []
    result = {"at": facts["at"], "found": judge(facts)}
    try:
        work.save("health", result)
    except (
        OSError,
        sqlite3.Error,
    ):  # no room for it, or another gmst writes: this answer is on the screen all the same
        pass
    return result


def _remember(facts: dict) -> list[dict]:
    """How much was free on earlier days, one note a day, for three months."""
    past = work.load("health-past", [])
    today = time.strftime("%Y-%m-%d", time.localtime(facts["at"]))
    now = {
        "day": today,
        "at": facts["at"],
        "free": {
            f"{d['path']} {d['total']}": d["free"] for d in facts["drives"] or []
        },  # with its size, as another drive may get its letter
        "errors": {
            d["name"]: max(o.get("errors", 0) for o in facts["disks"] if o["name"] == d["name"])
            for d in facts["disks"] or []
            if "errors" in d
        },
    }  # two may have one name
    past = [x for x in past if x["day"] != today and x["at"] > facts["at"] - 92 * DAY]
    work.save("health-past", [*past, now])
    return past


def _drives() -> list[dict]:
    """The drives that are fixed in this computer. A stick may well be full."""
    if P.WINDOWS:
        import ctypes

        k = ctypes.WinDLL("kernel32")
        there = k.GetLogicalDrives()
        places = [
            f"{c}:\\"
            for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
            if there >> i & 1 and k.GetDriveTypeW(f"{c}:\\") == 3
        ]
        main = os.environ.get("SystemDrive", "C:").lower() + "\\"
    else:
        main = next((p for p in ("/home", "/var") if os.path.isdir(p)), "/") if _sealed() else "/"
        places = [main]
        if (
            os.stat(Path.home()).st_dev != os.stat(main).st_dev and sys.platform != "darwin"
        ):  # a Mac shows its one drive as several
            places.append(str(Path.home()))
    out = []
    for p in places:
        try:
            u = shutil.disk_usage(p)
        except OSError:
            continue
        if u.total and not any(
            u.total == o["total"] and abs(u.free - o["free"]) < 1 << 26 for o in out if not P.WINDOWS
        ):  # / and /home may be two names for one place
            out.append({"path": p, "free": u.free, "total": u.total, "main": p.lower() == main})
    return out


def _sealed(mounts: str = "/proc/mounts") -> bool:
    """Some Linuxes, such as Fedora Silverblue, run from a picture of a drive that is always full, or from one that only updates may write to. What a person has is elsewhere then."""
    try:
        with open(mounts, encoding="utf-8", errors="replace") as f:
            root = [(p[2], p[3].split(",")) for p in (line.split() for line in f) if len(p) > 3 and p[1] == "/"]
    except OSError:
        return False
    return bool(root) and (
        root[-1][0] in ("composefs", "erofs", "squashfs")
        or "ro" in root[-1][1]
        or root[-1][0] == "overlay"
        and os.path.isdir("/ostree")
    )


def _disks() -> list[dict] | None:
    """What each drive says of its own health. Windows lets anyone ask it. None elsewhere, as there it takes an administrator."""
    if not P.WINDOWS:
        return None
    import ctypes
    import struct

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p

    def ask(h, code: int, said: bytes, size: int) -> bytes:
        box, got = ctypes.create_string_buffer(said, max(len(said), size)), ctypes.c_ulong()
        return (
            box.raw[: got.value]
            if k.DeviceIoControl(ctypes.c_void_p(h), code, box, len(said), box, size, ctypes.byref(got), None)
            else b""
        )

    out = []
    for n in range(32):
        h = k.CreateFileW(f"\\\\.\\PhysicalDrive{n}", 0, 3, None, 3, 0, None)  # 0: not even to read, only to ask
        if h in (None, ctypes.c_void_p(-1).value):
            continue
        try:
            about = ask(h, 0x2D1400, struct.pack("<III", 0, 0, 0), 1024)
            if len(about) < 32:
                continue
            at, bus = struct.unpack_from("<I", about, 16)[0], struct.unpack_from("<I", about, 28)[0]
            disk: dict = {
                "name": (about[at:].split(b"\0")[0].decode("ascii", "replace").strip() if at else "") or f"Drive {n}"
            }
            says = ask(h, 0x2D1100, b"", 516)
            if len(says) >= 4:
                disk["failing"] = says[:4] != bytes(4)
            page = (
                ask(h, 0x2D1400, struct.pack("<12I", 50, 0, 3, 2, 2, 0, 40, 512, 0, 0, 0, 0), 560) if bus == 17 else b""
            )  # an SSD on the NVMe bus keeps a page about itself
            if len(page) >= 560 and any(
                page[48:]
            ):  # its own page says more than the warning, which may only mean that it is hot
                disk |= smart(page[48:])
            out.append(disk)
        finally:
            k.CloseHandle(ctypes.c_void_p(h))
    return out or None


def smart(page: bytes) -> dict:
    """The health page of an NVMe drive, as its standard lays it down. 13: the spare room ran out, it is not reliable any more, or it only lets itself be read."""

    def number(at: int, long: int) -> int:
        return int.from_bytes(page[at : at + long], "little")

    return {
        "failing": bool(page[0] & 13),
        "used": page[5],
        "spare": page[3],
        "least": page[4],
        "errors": number(160, 16),
        "heat": number(1, 2) - 273,
        "hours": number(128, 16),
    }


def _memory() -> dict:
    import psutil

    m = psutil.virtual_memory()
    out = {"total": m.total, "free": m.available}
    if (
        P.WINDOWS
    ):  # what was promised to programs. When that runs out, new ones cannot start, however much memory is free
        import ctypes

        box = (
            ctypes.c_size_t * 14
        )()  # its size, promised, the limit, the most ever, and in the eleventh place how big a page is
        box[0] = ctypes.sizeof(box)
        if ctypes.WinDLL("psapi").GetPerformanceInfo(box, ctypes.sizeof(box)):
            out |= {"promised": box[1] * box[10], "limit": max(box[2] * box[10], m.total + _page_file(m.total))}
    else:
        s = psutil.swap_memory()
        out |= {"swap": s.used}
    return out


def _page_file(memory: int) -> int:
    """How big Windows may make the file that it uses as more memory. It grows when needed, so the limit of this moment is not the end."""
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management"
        ) as k:
            lines = winreg.QueryValueEx(k, "PagingFiles")[0]
    except OSError:
        return 0
    return sum(
        _grows(line, memory, shutil.disk_usage)
        for line in ([lines] if isinstance(lines, str) else lines)
        if line.strip()
    )


def _grows(line: str, memory: int, room: Callable) -> int:
    """A line such as "C:\\pagefile.sys 8192 40960": the least and the most, in MB. Without them, or with 0, Windows chooses: up to three times the memory, and an eighth of the drive."""
    m = re.match(r"(?i)\s*(.*?\.sys)\s*(\d+)?\s*(\d+)?\s*$", line)
    if not m:
        return 0
    drive = (os.environ.get("SystemDrive", "C:") if m[1].startswith("?") else os.path.splitdrive(m[1])[0]) + "\\"
    try:
        u = room(drive)
    except OSError:
        return 0
    have = int(m[2] or 0) << 20
    most = int(m[3] or 0) << 20 or min(max(3 * memory, 4 * GB), u.total // 8)
    return min(most, have + u.free)


def _programs() -> list[dict]:
    """Name, age, memory and folder of each program, and whether the one that started it is still there. Never its command, as that can hold a password."""
    import psutil

    now, out = time.time(), []
    for p in psutil.process_iter(["name", "memory_info", "create_time"]):
        i = p.info
        if not i["name"]:
            continue
        name = i["name"][:-4] if i["name"].lower().endswith(".exe") else i["name"]
        if name == "MainThread":  # what newer versions of Node call themselves on Linux
            try:
                name = os.path.basename(p.exe()) or name
            except (psutil.Error, OSError):
                pass
        e = {
            "pid": p.pid,
            "name": name,
            "memory": i["memory_info"].rss if i["memory_info"] else 0,
            "age": now - (i["create_time"] or now),
        }
        if name.lower() in LEFT and e["age"] > FORGOTTEN and p.pid != os.getpid():
            try:
                e["alone"] = _alone(p)
                e["folder"] = p.cwd()
            except (psutil.Error, OSError):
                pass
        out.append(e)
    return out


def _alone(p) -> bool:
    """Has what started it ended, and is it no service that somebody wanted?"""
    parent = p.parent()  # psutil sees when a newer program got the number of the parent
    if P.WINDOWS:
        return parent is None
    if parent is not None and parent.pid != 1 and parent.name() != "systemd":  # who takes in the ones that lost theirs
        return False
    if sys.platform == "darwin":
        return not _agent(p.environ().get("XPC_SERVICE_NAME", ""))
    try:
        with open(f"/proc/{p.pid}/cgroup", encoding="utf-8", errors="replace") as f:
            return not _service(f.read())
    except OSError:
        return True


def _agent(name: str) -> bool:
    """Mac: what the system starts by itself is told its own name. What comes from a terminal or an app is told 0, or that app."""
    return name not in ("", "0") and not name.startswith("application.")


def _service(groups: str) -> bool:
    """Linux: a program of a service is under name.service, and one from a terminal or the desktop under name.scope."""
    units = [
        x
        for line in groups.splitlines()
        for x in line.rsplit(":", 1)[-1].split("/")
        if x.endswith((".service", ".scope"))
    ]
    return (
        bool(units)
        and units[-1].endswith(".service")
        and not units[-1].startswith(("user@", "app-", "vte-", "gnome-terminal", "konsole"))
    )


def _far(path: str) -> bool:
    """On a share, which can take long to answer or not be there now."""
    if path.startswith(("\\\\", "//")):
        return True
    if not P.WINDOWS or path[1:2] != ":":
        return False
    import ctypes

    return ctypes.WinDLL("kernel32").GetDriveTypeW(path[:2] + "\\") == 4


def _target(command: str) -> str:
    """The program in a line that starts one, or nothing when that cannot be told."""
    command = os.path.expandvars(command.strip())
    if command.startswith('"'):
        return command[1:].split('"')[0]
    m = re.match(r"(?i)(.+?\.(?:exe|cmd|bat|com|vbs|ps1))(?=\s|$)", command)
    return m[1] if m else ""


def _gone(program: str) -> bool:
    """Only when it is surely not there: a share that does not answer says nothing."""
    return (
        os.path.isabs(program)
        and not _far(program)
        and "%" not in program
        and not os.path.exists(program)
        and os.path.exists(os.path.splitdrive(program)[0] + os.sep)
    )


def _starts() -> list[dict]:
    """What starts when a person signs in: its name, whether it is on, and whether the program is gone."""
    if P.WINDOWS:
        return _starts_windows()
    out = []
    if sys.platform == "darwin":
        import plistlib

        for folder in (Path.home() / "Library/LaunchAgents", Path("/Library/LaunchAgents")):
            for f in sorted(folder.glob("*.plist")) if folder.is_dir() else []:
                try:
                    d = plistlib.loads(f.read_bytes())
                    if not d.get("RunAtLoad") and not d.get(
                        "KeepAlive"
                    ):  # it waits for a time or for something to happen
                        continue
                    out.append(
                        {
                            "name": str(d.get("Label") or f.stem),
                            "on": not d.get("Disabled"),
                            "gone": _gone(str(d.get("Program") or next(iter(d.get("ProgramArguments") or []), ""))),
                        }
                    )
                except Exception:  # not a list that can be read
                    continue
        return out
    folder = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart"
    for f in sorted(folder.glob("*.desktop")) if folder.is_dir() else []:
        said = dict(
            line.split("=", 1) for line in reversed(f.read_text("utf-8", "replace").splitlines()) if "=" in line
        )  # the first one counts
        try:
            program = next(iter(shlex.split(said.get("Exec", ""))), "")
        except ValueError:
            program = ""
        out.append(
            {
                "name": said.get("Name", f.stem),
                "on": said.get("Hidden", "").strip().lower() != "true"
                and said.get("X-GNOME-Autostart-enabled", "").strip().lower() != "false",
                "gone": _gone(program),
            }
        )
    return out


def _starts_windows() -> list[dict]:
    import winreg

    run, state = (
        r"Software\Microsoft\Windows\CurrentVersion\Run",
        r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved",
    )
    out = []

    def values(root: int, key: str) -> dict:
        try:
            with winreg.OpenKey(root, key) as k:
                return {
                    name: value for name, value, _ in (winreg.EnumValue(k, i) for i in range(winreg.QueryInfoKey(k)[1]))
                }
        except OSError:
            return {}

    def on(said: dict, name: str) -> bool:
        v = said.get(name)
        return not (isinstance(v, bytes) and v and v[0] & 1)  # an odd first byte: switched off

    for root, key, about in (
        (winreg.HKEY_CURRENT_USER, run, "Run"),
        (winreg.HKEY_LOCAL_MACHINE, run, "Run"),
        (winreg.HKEY_LOCAL_MACHINE, run.replace("Microsoft", r"WOW6432Node\Microsoft", 1), "Run32"),
    ):
        said = values(root, rf"{state}\{about}")
        out += [
            {"name": name or "(no name)", "on": on(said, name), "gone": _gone(_target(str(command)))}
            for name, command in values(root, key).items()
        ]
    for root, base in (
        (winreg.HKEY_CURRENT_USER, os.environ.get("APPDATA")),
        (winreg.HKEY_LOCAL_MACHINE, os.environ.get("PROGRAMDATA")),
    ):
        folder = Path(base or "") / "Microsoft/Windows/Start Menu/Programs/Startup"
        if base and folder.is_dir():
            said = values(root, rf"{state}\StartupFolder")
            out += [
                {"name": f.stem, "on": on(said, f.name), "gone": False}
                for f in sorted(folder.iterdir())
                if f.name.lower() != "desktop.ini"
            ]
    apps = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\SystemAppData"  # those from the store

    def under(key: str) -> list[str]:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                return [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
        except OSError:
            return []

    for app in under(apps):  # one app may have several of them
        states = [
            s
            for task in under(rf"{apps}\{app}")
            if (s := values(winreg.HKEY_CURRENT_USER, rf"{apps}\{app}\{task}").get("State")) is not None
        ]
        if states:
            out.append({"name": app.split("_")[0].split(".", 1)[-1], "on": bool({2, 4} & set(states)), "gone": False})
    return out


def _restart() -> dict:
    if P.WINDOWS:
        import ctypes
        import winreg

        tick = ctypes.WinDLL("kernel32").GetTickCount64
        tick.restype = ctypes.c_ulonglong
        out = {"up": tick() / 1000, "wanted": False}
        for key in (
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired",
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending",
        ):
            try:
                winreg.CloseKey(
                    winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
                )
                out["wanted"] = True
            except OSError:
                pass
        return out
    import psutil

    return {"up": time.time() - psutil.boot_time(), "wanted": os.path.exists("/run/reboot-required")}


def _guards() -> dict | None:
    """What Windows Security says of the virus protection and the firewall."""
    if not P.WINDOWS:
        return None
    import ctypes

    out = {}
    for name, n in (("Virus protection", 4), ("The firewall", 1)):
        said = ctypes.c_int(-1)
        if ctypes.WinDLL("wscapi").WscGetSecurityProviderHealth(n, ctypes.byref(said)) == 0:
            out[name] = {0: "good", 2: "poor", 3: "snooze"}.get(said.value, "unknown")
    return out or None


def _path(env: Mapping[str, str] | None = None) -> dict:
    """The folders where a terminal looks for commands: which are gone, and which commands exist in several."""
    listed = [
        x.strip().strip('"')
        for x in (os.environ if env is None else env).get("PATH", "").split(os.pathsep)
        if x.strip()
    ]
    seen, gone, have = set(), [], defaultdict(list)
    ends = [e.lower() for e in os.environ.get("PATHEXT", ".EXE;.CMD;.BAT").split(";")] if P.WINDOWS else [""]
    packed = getattr(sys, "_MEIPASS", None)  # the tool's own folder while it runs
    for folder in listed:
        key = running.plain(os.path.normpath(folder))
        if key in seen or packed and key.startswith(running.plain(packed)) or _far(folder):
            continue
        seen.add(key)
        if not os.path.isdir(folder):
            gone.append(folder)
            continue
        for name in SEVERAL:
            if any(os.path.isfile(os.path.join(folder, name + e)) for e in ends):
                have[name].append(folder)
    return {"gone": gone, "several": {k: v for k, v in have.items() if len({os.path.realpath(x) for x in v}) > 1}}


# ---- what they mean ----


def size(n: float) -> str:
    return f"{n / GB:,.0f} GB" if n >= 10 * GB else f"{n / GB:.1f} GB" if n >= GB / 10 else f"{n / (1 << 20):.0f} MB"


def _span(s: float) -> str:
    n, word = (s / DAY, "day") if s >= 2 * DAY else (s / 3600, "hour") if s >= 7200 else (s / 60, "minute")
    return many(round(n), word)


def many(n: int, one: str, more: str = "") -> str:
    return f"{n:,} {one if n == 1 else more or one + 's'}"


def judge(f: dict) -> list[dict]:
    """The findings, what needs doing first. level: act, look, good, or unknown for what could not be told."""
    out: list[dict] = []

    def say(
        area: str, level: str, title: str, says: str = "", todo: str = "", more: list[str] | None = None, go: str = ""
    ) -> None:
        out.append(
            {"area": area, "level": level, "title": title, "says": says, "todo": todo, "more": more or [], "go": go}
        )

    windows, mac = f["system"] == "win32", f["system"] == "darwin"
    manager = "Task Manager (Ctrl+Shift+Esc)" if windows else "Activity Monitor" if mac else "your system monitor"
    _room(f, say)
    _wear(f, say, windows, mac)
    _use(f, say, manager)
    _forgotten(f, say, manager)
    _startup(
        f,
        say,
        mac,
        "Settings, Apps, Startup"
        if windows
        else "System Settings, General, Login Items"
        if mac
        else "your system's list of startup programs",
    )

    r = f.get("restart") or {}
    if r.get("wanted"):
        say(
            "Updates",
            "look",
            "An update waits for a restart",
            "Until then, the holes that it closes stay open.",
            "Save your work and restart.",
        )
    elif r.get("up", 0) > 30 * DAY:
        say(
            "Updates",
            "look",
            f"No restart for {_span(r['up'])}",
            "Many updates only work after one, and some programs grow slowly.",
            "Restart when it suits you.",
        )
    elif "up" in r:
        say("Updates", "good", f"Restarted {_span(r['up'])} ago")
    else:
        say("Updates", "unknown", "The last restart could not be read")

    if windows and not f.get("guards"):
        say(
            "Protection",
            "unknown",
            "Windows Security did not say whether the protection is on",
            "",
            "Open Windows Security to see it.",
        )
    for name, state in (f.get("guards") or {}).items():
        if state in ("poor", "snooze"):
            say(
                "Protection",
                "act",
                f"{name} {'needs you' if state == 'poor' else 'is switched off for now'}",
                "",
                "Open Windows Security and follow what it says.",
            )
        elif state == "good":
            say("Protection", "good", f"{name} is on")
        else:
            say(
                "Protection",
                "unknown",
                f"{name}: Windows Security does not say",
                "",
                "Open Windows Security to see it.",
            )

    if p := f.get("path"):
        if p["gone"]:
            say(
                "Terminal",
                "look" if len(p["gone"]) > 2 else "good",
                f"{many(len(p['gone']), 'folder')} in PATH {'is' if len(p['gone']) == 1 else 'are'} gone",
                "PATH lists where a terminal looks for commands. These do nothing any more.",
                "Take them out of PATH." if len(p["gone"]) > 2 else "",
                p["gone"][:20],
            )
        for name, places in p["several"].items():
            say("Terminal", "good", f"There are {len(places)} of {name}", "A terminal takes the first one.", "", places)
        if not p["gone"] and not p["several"]:
            say("Terminal", "good", "PATH is in order")
    out.sort(key=lambda x: WORSE[x["level"]])
    return out


def _room(f: dict, say: Callable) -> None:
    if f.get("drives") is None:
        say("Room", "unknown", "The room on the drives could not be read")
    for d in f.get("drives") or []:
        share, name, soon = d["free"] / d["total"], d["path"].rstrip("\\") or "/", ""
        past = sorted(
            (x["at"], x["free"][key])
            for x in f.get("before") or []
            if (key := f"{d['path']} {d['total']}") in x["free"]
        )
        if len(past) >= 3 and (over := f["at"] - past[0][0]) >= 5 * DAY and share < 0.5:
            steps = [a - b for (_, a), (_, b) in zip(past, [*past[1:], (0, d["free"])])]
            lost = sum(steps) - max(
                steps
            )  # without the biggest one: a film that was copied once says nothing about tomorrow
            if lost > GB and (days := d["free"] / lost * over / DAY) < 60:
                soon = f" If it goes on as in the last {_span(over)}, it is full in about {many(max(1, round(days)), 'day')}."
        tight = share < 0.05 and d["free"] < 50 * GB or d["main"] and d["free"] < 10 * GB and share < 0.15
        low = tight or share < 0.1 and d["free"] < 100 * GB or bool(soon)
        say(
            "Room",
            "act" if tight else "look" if low else "good",
            f"{name} {'is nearly full' if tight else 'is getting full' if low else 'has room'}",
            f"{size(d['free'])} of {size(d['total'])} is free.{soon}"
            + (" Updates and programs need room to work on this one." if low and d["main"] else ""),
            "See what is on it, what is there twice, and what your tools can make again." if low else "",
            go="map" if low else "",
        )


def _wear(f: dict, say: Callable, windows: bool, mac: bool) -> None:
    if not f.get("disks"):
        say(
            "Drives",
            "unknown",
            "The drives' own health could not be read",
            ""
            if windows
            else "On this system only an administrator may ask a drive how it is. "
            + ("Disk Utility shows it, as S.M.A.R.T. status." if mac else "The command smartctl shows it."),
        )
    for d in f.get("disks") or []:
        facts = [
            *([f"{d['used']}% of its writing life is used"] if "used" in d else []),
            *([f"it ran for {many(d['hours'], 'hour')}"] if d.get("hours") else []),
            *([f"it is {d['heat']} °C now"] if 0 < d.get("heat", 0) < 150 else []),
        ]
        says = ", ".join(facts)
        says = says[:1].upper() + says[1:] + ("." if says else "")
        if d.get("failing") or d.get("spare", 100) < d.get("least", 0):
            say(
                "Drives",
                "act",
                f"{d['name']} says that it is failing",
                says,
                "Copy what matters to another drive today, before anything else. Then replace it.",
            )
        elif d.get("errors"):
            earlier = [x["errors"][d["name"]] for x in f.get("before") or [] if d["name"] in x.get("errors", {})]
            more = bool(earlier) and d["errors"] > min(earlier)  # the number never goes down, so an old one is no news
            say(
                "Drives",
                "act" if more else "look",
                f"{d['name']} lost data {many(d['errors'], 'time')}"
                + (f", and it was {min(earlier)} before" if more else ""),
                says,
                "Make sure that everything on it is also somewhere else"
                + (", and replace it." if more else ". If the number grows, replace it."),
            )
        elif d.get("used", 0) >= 80:
            say(
                "Drives",
                "look",
                f"{d['name']} is nearly worn out",
                says,
                "It still works. Plan to replace it, and keep a copy of what matters.",
            )
        elif d.get("heat", 0) >= 75:
            say(
                "Drives",
                "look",
                f"{d['name']} is hot",
                says,
                "It slows down when it is this hot. See whether air can get to it.",
            )
        elif "failing" in d:
            say("Drives", "good", f"{d['name']} reports no problem", says)
        else:
            say("Drives", "unknown", f"{d['name']} does not say how it is")


def _use(f: dict, say: Callable, manager: str) -> None:
    if not (m := f.get("memory")):
        return say("Memory", "unknown", "The memory could not be read", "This needs psutil, which the downloads have.")
    by: dict[str, list[int]] = defaultdict(list)
    for p in f.get("programs") or []:
        by[p["name"]].append(p["memory"])
    big = sorted(((sum(v), k, len(v)) for k, v in by.items()), reverse=True)[:6]
    promised, share = m.get("promised", 0) / (m.get("limit") or 1), m["free"] / m["total"]
    level = (
        "act"
        if promised > 0.95 or share < 0.04
        else "look"
        if promised > 0.88 or share < 0.1 or m.get("swap", 0) > m["total"] / 2 and share < 0.2
        else "good"
    )
    say(
        "Memory",
        level,
        "Programs may soon fail to start"
        if promised > 0.95
        else "The memory is nearly full"
        if level != "good"
        else "There is memory to spare",
        f"{size(m['free'])} of {size(m['total'])} is free."
        + (f" Windows has promised {promised:.0%} of all that it can give to programs." if promised > 0.88 else ""),
        f"Close what you do not need. {manager} shows it all." if level != "good" else "",
        [f"{name}: {size(n)}" + (f" in {k} processes" if k > 1 else "") for n, name, k in big if n > 200 << 20],
    )


def _forgotten(f: dict, say: Callable, manager: str) -> None:
    if (programs := f.get("programs")) is None:
        return say("Programs", "unknown", "What runs could not be read", "This needs psutil, which the downloads have.")
    left = sorted((p for p in programs if p.get("alone")), key=lambda p: -p["memory"])
    held = sum(p["memory"] for p in left)
    if not left:
        return say(
            "Programs", "good", "Nothing was left running", f"{many(len(programs), 'process', 'processes')} run now."
        )
    much = len(left) >= 5 or held > GB
    say(
        "Programs",
        "look" if much else "good",
        f"{many(len(left), 'developer program')} still {'runs' if len(left) == 1 else 'run'}, though what started {'it' if len(left) == 1 else 'them'} has ended",
        f"Together they hold {size(held)}. Some may do so on purpose, such as a server that you started in the background.",
        f"Find the number in {manager}, and end the ones that you know are not needed." if much else "",
        [
            f"{p['name']} ({p['pid']}), {_span(p['age'])}, {size(p['memory'])}"
            + (f", in {p['folder']}" if p.get("folder") else "")
            for p in left[:12]
        ]
        + ([f"and {len(left) - 12} more"] if len(left) > 12 else []),
    )


def _startup(f: dict, say: Callable, mac: bool, place: str) -> None:
    if (starts := f.get("starts")) is None:
        return say("Start", "unknown", "What starts with the computer could not be read")
    on = sorted({s["name"] for s in starts if s["on"] and not s["gone"]}, key=str.lower)
    if gone := sorted({s["name"] for s in starts if s["on"] and s["gone"]}, key=str.lower):
        say(
            "Start",
            "look",
            f"{many(len(gone), 'program')} should start with the computer, but {'is' if len(gone) == 1 else 'are'} gone",
            "",
            f"Turn {'it' if len(gone) == 1 else 'them'} off: {place}.",
            gone[:12],
        )
    say(
        "Start",
        "look" if len(on) > 12 else "good",
        f"{many(len(on), 'background helper' if mac else 'program')} {'starts' if len(on) == 1 else 'start'} with the computer",
        ("Each one makes the start slower and stays in memory." if len(on) > 12 else "")
        + (
            f"{' ' * (len(on) > 12)}The apps that open when you sign in are not counted, as a Mac does not tell. You find them in {place}."
            if mac
            else ""
        ),
        f"Turn off the ones that you do not need at once: {place}." if len(on) > 12 else "",
        on[:30],
    )
