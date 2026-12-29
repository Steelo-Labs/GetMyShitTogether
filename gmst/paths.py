"""Where things live, and which things must never be touched."""

from __future__ import annotations

import hashlib
import os
import platform
import re
import stat
import string
import sys
import uuid
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from .table import SYSTEM_DIRS

WINDOWS = os.name == "nt"

DUPES = "_Duplicates"
REVIEW = "_Review"
CLEAR = "_SetAside"  # only what a person said may go. They delete it, never this tool
CLEAR_BEFORE = "_ToDelete"  # its name up to 0.5. What an older version put there stays there, and is never sorted again
ASIDE = (DUPES, REVIEW, CLEAR, CLEAR_BEFORE)
LOG = "_Moved"  # the lists of what went where, for people and their agents

# Folders that belong to the system or to an app. Never entered.
if not WINDOWS:
    SYSTEM_DIRS = SYSTEM_DIRS | {"library", "applications", "system"}
# These are the system's too, but only where the system has them. “~/dev” is where a developer keeps their work.
UNIX_DIRS = {"proc", "sys", "dev", "usr", "etc", "var"}

# A folder holding one of these is a project: its files refer to each other by
# path, so moving any of them would break it. It stays whole, where it is.
PROJECT_FILES = {
    ".git",
    ".hg",
    ".svn",
    "package.json",
    "pyproject.toml",
    "pyvenv.cfg",
    "requirements.txt",
    "cargo.toml",
    "go.mod",
    "pubspec.yaml",
    "pom.xml",
    "build.gradle",
    "cmakelists.txt",
    "makefile",
    "dockerfile",
    "docker-compose.yml",
    "composer.json",
    "gemfile",
    "video_ts",
    "bdmv",
    "autorun.inf",
}
PROJECT_EXTS = {
    ".sln",
    ".csproj",
    ".xcodeproj",
    ".xcworkspace",
    ".uproject",
    ".prproj",
    ".aep",
    ".drp",
    ".fcpbundle",
    ".veg",
    ".kdenlive",
    ".blend",
    ".c4d",
    ".max",
    ".ma",
    ".mb",
    ".als",
    ".flp",
    ".logicx",
    ".ptx",
    ".cpr",
    ".rpp",
    ".tex",
    ".indd",
    ".lrcat",
    ".lrlibrary",
    ".photoslibrary",
    ".musiclibrary",
    ".tvlibrary",
    ".dll",
    ".so",
    ".dylib",
    ".app",
}
# On a Mac these look like one file and are a folder. Some documents are, too. Never opened, wherever they lie.
PACKAGES = {
    ".app",
    ".pages",
    ".numbers",
    ".key",
    ".rtfd",
    ".band",
    ".logicx",
    ".photoslibrary",
    ".aplibrary",
    ".migratedphotolibrary",
    ".imovielibrary",
    ".theater",
    ".fcpbundle",
    ".lrlibrary",
    ".lrdata",
    ".musiclibrary",
    ".tvlibrary",
    ".xcodeproj",
    ".xcworkspace",
    ".xcarchive",
    ".playground",
    ".framework",
    ".bundle",
    ".plugin",
    ".component",
    ".vst",
    ".vst3",
    ".aaxplugin",
    ".kext",
    ".prefpane",
    ".pkg",
    ".mpkg",
    ".download",
    ".sparsebundle",
    ".backupbundle",
    ".dvdmedia",
    ".scptd",
    ".workflow",
    ".graffle",
    ".pvm",
    ".utm",
    ".vmwarevm",
}
# Single files that an app or a shortcut finds by path. They stay put.
PINNED_EXTS = PROJECT_EXTS | {
    ".lnk",
    ".url",
    ".webloc",
    ".desktop",
    ".pst",
    ".ost",
    ".kdbx",
    ".vhd",
    ".vhdx",
    ".vmdk",
    ".vdi",
    ".qcow2",
    ".sys",
    ".ini",
    ".db",
    ".sqlite",
    ".itl",
    ".mdb",
    ".accdb",
    ".lock",
    ".tmp",
    ".crdownload",
    ".part",
    ".download",
    ".partial",
}

# Programs, and often settings of some program. Only moved out of a loose place, or by hand.
TECHNICAL = {".json", ".xml", ".yaml", ".yml", ".log", ".exe", ".msi", ".msix", ".jar", ".appimage"}

# Folders named after a kind of media. All names for one kind are one place.
_MEDIA = (
    r"(my )?(media|pictures?|photos?|photographs?|images?|pics|videos?|movies|films?|clips|music|songs|audio|"
    r"sounds?|singles|media[-_ ](music|video|audio|photos?|images?)|music and audio|musique|vidéos?|bilder|fotos?|musik)"
)
# Whole devices emptied into a folder: “Phone backup”, “Old laptop”.
_DEVICE = (
    r"(my |old )?(phone|iphone|android|ipad|tablet|camera|laptop|computer|pc|sd ?card|usb( stick)?)"
    r"( (backups?|dump|photos|pictures|camera))?"
)
# A list of songs, or a player's library: it finds them by path.
PLAYLISTS = {".m3u", ".m3u8", ".pls", ".xspf", ".wpl", ".itl", ".musiclibrary"}

# Folder names that say nothing about what is inside.
MESSY = re.compile(
    rf"^(downloads?|desktop|documents|my documents|{_MEDIA}|{_DEVICE}|temp|tmp|misc|miscellaneous|stuff|other|"
    r"unsorted|to ?sort|random|files?|data|new folder.*|untitled folder.*|folder ?\d*|dcim|camera roll|\d{3}[a-z_]{4,5}|"
    r"scans?|screenshots?|old|backups?|copy|archives?|\d+)$",
    re.I,
)
_SORTABLE = re.compile(rf"^({_MEDIA}|{_DEVICE}|dcim)$", re.I)


def _after_dump(folders: list[str]) -> int:
    """Where the part begins that tells something: after the last Downloads or Desktop."""
    return max((n + 1 for n, f in enumerate(folders) if _HEAP.match(f)), default=0)


def is_loose(path: str) -> bool:
    """In a place that says nothing: the root, Downloads, Desktop, Documents/Misc.

    “Clients/Acme/Scans” is not loose: a person named what the scans are for.
    “Old laptop/Desktop” is: a desktop is a dumping ground wherever it is.
    “Rome 2019/New folder” is not: it is a part of Rome.
    """
    return _loose(path.rpartition("/")[0])


@lru_cache(1 << 17)
def _loose(folder: str) -> bool:
    folders = folder.split("/") if folder else []
    return all(MESSY.match(f) for f in folders[_after_dump(folders) :])


def named_folder(path: str) -> tuple[str, bool]:
    """For a file that is not loose: the folder a person named that holds it, and
    whether that folder lies where things pile up: in Downloads, in a phone's backup,
    or in one of the many names for the place where pictures, films or music go."""
    return _named(path.rpartition("/")[0])


@lru_cache(1 << 17)
def _named(folder: str) -> tuple[str, bool]:
    folders = folder.split("/") if folder else []
    i = _after_dump(folders)
    while i < len(folders) - 1 and MESSY.match(folders[i]):  # “Downloads/Images/Rome”: Rome is the album
        i += 1
    return "/".join(folders[: i + 1]), i > 0 and (
        is_dump(folders[i - 1]) or any(_SORTABLE.match(f) for f in folders[:i])
    )


def is_media_place(folder: str) -> bool:
    return bool(_SORTABLE.match(folder))


def is_home_copy(path: str) -> bool:
    """In a copy of a whole computer, “Old Mac/Users/ann/…”: maybe someone else's, so it stays as it is."""
    p = path.lower()
    return "users/" in p and "users" in p.split("/")[:-2]


def is_heap(folder: str) -> bool:
    return bool(_HEAP.match(folder))


def is_dump(folder: str) -> bool:
    return bool(_DUMP.match(folder))


def with_parents(paths) -> set[str]:
    """The paths and every folder above them."""
    out: set[str] = set()
    for p in paths:
        while p and p not in out:
            out.add(p)
            p = p.rpartition("/")[0]
    return out


def holds(folders) -> Callable[[str], bool]:
    """A test: is a path one of these folders, or something in one? “.” is everything."""
    known = {f.lower() for f in folders}
    if not known or "." in known:
        return lambda path: bool(known)

    @lru_cache(1 << 16)  # a million files lie in far fewer folders
    def within(folder: str) -> bool:
        while folder:
            if folder in known:
                return True
            folder = folder.rpartition("/")[0]
        return False

    def test(path: str) -> bool:
        p = path.lower()
        return p in known or within(p.rpartition("/")[0])

    return test


def identity(root: Path) -> str:
    """The same folder on the same disk, whatever its drive letter or name is today. Empty when nobody can tell."""
    try:
        st = os.stat(native(root))
        if WINDOWS:  # the number of a drive is its own there
            return f"{st.st_dev}:{st.st_ino}"
        # Elsewhere it is given out again: two sticks, one after the other, can have the same one.
        fs = os.statvfs(root)
        disk = _disk_id(os.path.realpath(root), st.st_dev, st.st_ino, st.st_ctime_ns, fs.f_blocks)
    except (OSError, ValueError, AttributeError):
        return ""
    return f"{disk}:{st.st_ino}" if disk else ""


def _mac_disk_id(root: str) -> str:
    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    # struct statfs: where the disk is mounted stands at 88. getattrlist answers only for that place.
    about = ctypes.create_string_buffer(4096)
    ask = libc.statfs if platform.machine() == "arm64" else libc["statfs$INODE64"]
    if ask(os.fsencode(root), about):
        return ""
    top = about.raw[88 : 88 + 1024].split(b"\0")[0]
    # struct attrlist: 5 groups, and of the volume only its UUID.
    want = (ctypes.c_uint32 * 6)(5, 0, 0x80000000 | 0x00040000, 0, 0, 0)
    told = ctypes.create_string_buffer(20)  # its length, then the UUID
    if libc.getattrlist(top, want, told, ctypes.c_size_t(20), ctypes.c_uint32(0)):
        return ""
    known = uuid.UUID(bytes=told.raw[4:20])
    return str(known).upper() if known.int else ""


@lru_cache(256)
def _disk_id(root: str, *_same_stick) -> str:
    """The number that a disk was given when it was formatted (Mac and Linux)."""
    if sys.platform == "darwin":
        return _mac_disk_id(root)
    source, most = "", -1
    with open("/proc/self/mountinfo", encoding="utf-8", errors="surrogateescape") as f:
        for line in f:
            left, _, right = line.partition(" - ")
            at = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), left.split(" ")[4])
            if len(at) >= most and (root + "/").startswith(
                at.rstrip("/") + "/"
            ):  # of two on one place, the last one shows
                source, most = right.split(" ")[1], len(at)
    if not source.startswith("/dev/"):
        return ""
    disk = os.stat(source).st_rdev
    known = "/dev/disk/by-uuid"
    return next((u for u in os.listdir(known) if os.stat(f"{known}/{u}").st_rdev == disk), "")


def is_sorted(path: str) -> bool:
    """Inside a _Duplicates, _Review or _SetAside folder, of this root or of an earlier, smaller one."""
    return any(p.lower() in _ASIDE for p in path.split("/")[:-1])


_ASIDE = {a.lower() for a in ASIDE}


# Dumping grounds, even inside a folder with a name.
_HEAP = re.compile(r"^(downloads?|desktop)$", re.I)
# And these too, unless they lie in a folder with a name.
_DUMP = re.compile(r"^(downloads?|desktop|te?mp|new folder.*|untitled folder.*)$", re.I)
# Found loose in many places, so on their own they do not make a dull folder an app.
STRAYS = {".dll", ".so", ".dylib"}

_CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000  # offline, recall on open, recall on data access
_REPARSE = 0x400
_HIDDEN_SYSTEM = 0x2 | 0x4


def home() -> Path:
    """The tool's own folder: indexes and journals. Never on the scanned drive."""
    override = os.environ.get("GMST_HOME")
    if override:
        base = Path(override)
    elif WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "GetMyShitTogether"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "gmst"
    base.mkdir(parents=True, exist_ok=True)
    return base


def another(one: str, two: str) -> bool:
    """Whether two answers of identity() are surely about two places. Not when one of them is unknown."""
    if not WINDOWS:  # a folder on a stick can get a new number there each time, but the disk keeps its own
        one, two = one.rpartition(":")[0], two.rpartition(":")[0]
        if one.isdigit() or two.isdigit():  # written down by 0.5, which only knew a number that is given out again
            return False
    return bool(one and two) and one != two


def workspace(root: Path, me: str = "", room: str = "") -> Path:
    """The folder for the index and the runs of this root. me: its identity. A second stick that comes under the
    letter of the first one gets a folder of its own: nothing that was said about the one is true of the other."""
    key = os.path.normcase(str(root))
    label = re.sub(r"[^A-Za-z0-9]+", "-", str(root)).strip("-")[:40] or "root"
    d = home() / f"{label}-{hashlib.sha256(key.encode('utf-8', 'surrogatepass')).hexdigest()[:8]}{room and '-' + room}"
    if another(_whose(d), me):
        d = d.with_name(
            f"{d.name}-{hashlib.sha256((me if WINDOWS else me.rpartition(':')[0]).encode()).hexdigest()[:8]}"
        )
    (d / "runs").mkdir(parents=True, exist_ok=True)
    if me and not _whose(d):
        try:
            with open(d / "whose", "x", encoding="ascii") as f:
                f.write(me)
        except OSError:
            pass  # another window just did
    return d


def _whose(d: Path) -> str:
    try:
        return (d / "whose").read_text("ascii").strip()
    except (OSError, ValueError):
        return ""


def native(path: str | Path) -> str:
    """The form to hand to the OS. On Windows that lifts the 260-character limit."""
    p = os.path.abspath(str(path))
    if not WINDOWS or p.startswith("\\\\?\\"):
        return p
    return "\\\\?\\UNC\\" + p[2:] if p.startswith("\\\\") else "\\\\?\\" + p


def attrs(st: os.stat_result) -> int:
    return getattr(st, "st_file_attributes", 0)


def spins(root: Path) -> bool:
    """Is it a hard disk, which reads slowly when it has to jump about? False when there is no telling."""
    try:
        if not WINDOWS:
            dev = os.stat(root).st_dev
            here = Path(f"/sys/dev/block/{os.major(dev)}:{os.minor(dev)}").resolve()
            return any(
                (d / "queue/rotational").is_file() and (d / "queue/rotational").read_text().strip() == "1"
                for d in (here, here.parent)
            )
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = wintypes.HANDLE
        k.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        k.DeviceIoControl.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPVOID,
        ]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        disk = k.CreateFileW(
            "\\\\.\\" + root.drive, 0, 3, None, 3, 0, None
        )  # no access asked for: only a question about it
        ask, out, got = (
            (wintypes.DWORD * 3)(7, 0, 0),
            (wintypes.DWORD * 3)(),
            wintypes.DWORD(),
        )  # 7: does it have a seek penalty?
        try:
            return bool(k.DeviceIoControl(disk, 0x2D1400, ask, 12, out, 12, ctypes.byref(got), None)) and bool(
                out[2] & 0xFF
            )
        finally:
            k.CloseHandle(disk)
    except (OSError, ValueError, AttributeError):
        return False


def is_link(path: str) -> bool:
    """A symlink, junction or any other reparse point: a door to somewhere else."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(attrs(st) & _REPARSE)


def is_away(path: str) -> bool:
    """A path on another computer. Windows signs in there by itself as soon as a program touches it."""
    p = path.replace("\\", "/")
    if p.startswith(
        ("//?/", "//./", "/??/")
    ):  # past the usual names there are many ways to the network: only a drive is known to be here
        return not re.match(r"([a-z]:|volume\{[0-9a-f-]+\})(/|$)", p[4:], re.I)
    return p.startswith("//")


def leads_away(path: str, known: str = "") -> bool:
    """Whether opening this path would take us to another computer, by itself or through a link on the way. Finds out
    without going there: it asks one step at a time, and only what each step is. known: a folder that is open already."""
    known = os.path.abspath(known) if known else ""
    path = os.path.abspath(path)
    for _ in range(50):
        inside = known and os.path.normcase(path + os.sep).startswith(os.path.normcase(known.rstrip(os.sep) + os.sep))
        if is_away(path) and not inside:
            return True
        here = known if inside else os.path.splitdrive(path)[0] + os.sep
        steps = [s for s in path[len(here) :].split(os.sep) if s]
        for i, step in enumerate(steps):
            here = os.path.join(here, step)
            try:
                if not is_link(here):
                    continue
                to = os.readlink(here)
            except (OSError, ValueError):
                continue  # another kind of door, such as a file in the cloud
            if is_away(to):
                return True
            path = os.path.abspath(
                os.path.join(os.path.dirname(here), to.removeprefix("\\\\?\\") if ":" in to else to, *steps[i + 1 :])
            )
            break
        else:
            return False
    return True


def is_door(entry: os.DirEntry) -> bool:
    """The same, for an entry of a folder listing. Only Windows has junctions."""
    return entry.is_symlink() or (WINDOWS and entry.is_junction())


def is_cloud_only(st: os.stat_result) -> bool:
    return bool(attrs(st) & _CLOUD_ONLY) or bool(getattr(st, "st_flags", 0) & 0x40000000)  # macOS: dataless


def is_system(name: str, beside: Callable[[], set[str]], path: str) -> bool:
    """Is this folder the system's? beside: the names of all folders next to it. The disk of an old computer has “usr” and “etc” side by side."""
    low = name.lower()
    return (
        low in SYSTEM_DIRS
        or not WINDOWS
        and low in UNIX_DIRS
        and (is_posix_system(Path(path)) or {"usr", "etc"} <= beside())
    )


def is_hidden(name: str, st: os.stat_result) -> bool:
    return name.startswith(".") or bool(attrs(st) & _HIDDEN_SYSTEM)


@lru_cache
def synced_dirs() -> tuple[str, ...]:
    """Folders a cloud client watches. A move in there is a move in the cloud too."""
    found = [os.environ[k] for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial") if os.environ.get(k)]
    found += [str(Path.home() / n) for n in ("Dropbox", "Google Drive", "iCloudDrive")]
    if sys.platform == "darwin":  # “Desktop & Documents Folders” in iCloud: the folders look like any other
        found += [str(p) for n in ("Desktop", "Documents") if _in_icloud(p := Path.home() / n)]
    return tuple(os.path.normcase(os.path.abspath(p)) for p in found)


def _in_icloud(folder: Path) -> bool:
    if (Path.home() / "Library/Mobile Documents/com~apple~CloudDocs" / folder.name).exists():
        return True
    import ctypes

    ask = ctypes.CDLL(None).getxattr
    ask.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int]
    ask.restype = ctypes.c_ssize_t
    return any(
        ask(os.fsencode(folder), mark, None, 0, 0, 0) >= 0
        for mark in (b"com.apple.icloud.desktop", b"com.apple.file-provider-domain-id")
    )


def drives() -> list[str]:
    """Where a person would look for their drives."""
    if WINDOWS:
        return [f"{c}:\\" for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")]
    found = ["/"]
    for shelf in (
        "/Volumes",
        "/media",
        "/run/media",
        "/mnt",
    ):  # plugged in: right there, or one deeper under the person's name
        for p in sorted([*Path(shelf).glob("*"), *Path(shelf).glob("*/*")]) if os.path.isdir(shelf) else ():
            try:
                if not p.is_symlink() and os.path.ismount(p) and os.access(p, os.W_OK):
                    found.append(str(p))
            except OSError:
                continue
    return found


_SYNC_NAME = re.compile(
    rf"{re.escape(os.sep)}(onedrive|dropbox|nextcloud|owncloud|google ?drive|my drive|icloud ?drive|pclouddrive|mega(sync)?|proton ?drive)(\b|temp|cache)",
    re.I,
)
SYNC_MARKS = {".dropbox", ".dropbox.cache", ".nextcloudsync.log", ".owncloudsync.log", ".stfolder", ".sync"}


def is_synced(path: str) -> bool:
    p = os.path.normcase(path)
    return any(p == s or p.startswith(s + os.sep) for s in synced_dirs()) or bool(_SYNC_NAME.search(path))


def is_posix_system(root: Path) -> bool:
    if WINDOWS:
        return False
    tops = "/etc /usr /var /bin /sbin /lib /lib64 /opt /boot /proc /sys /dev /run /System /Library /Applications /private".split()
    if any(Path(t) in root.parents for t in ("/run/media", "/var/home", "/var/mnt")):  # USB drives, some home folders
        return root == Path.home() / "Library" or Path.home() / "Library" in root.parents
    return any(root == t or t in root.parents for t in [*map(Path, tops), Path.home() / "Library"])


def is_system_drive_root(root: Path) -> bool:
    return root.parent == root and ((root / "Windows").exists() or root == Path("/"))


_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$", re.I)


def clean_folder(path: str) -> str:
    """Turn a typed or model-written folder path into a safe one relative to the root."""
    parts = []
    for part in re.split(r"[\\/]+", path):
        part = re.sub(r'[<>:"|?*\x00-\x1f]', "", part).strip().rstrip(". ")
        if not part:
            continue
        if _RESERVED.match(part):
            part = "_" + part
        parts.append(part[:80].rstrip(". "))
    if not parts:
        raise ValueError("That folder name is empty.")
    if parts[0].lower() in _ASIDE | {LOG.lower()}:
        raise ValueError(f"“{parts[0]}” is a folder of this tool. Choose another.")
    if parts[0].lower() in SYSTEM_DIRS:
        raise ValueError(f"“{parts[0]}” is a system folder name. Choose another.")
    return "/".join(parts[:6])


def three(path: str) -> tuple[str, ...]:
    """The first three folders a file is in: its place on the map."""
    parts = path.split("/", 3)
    return tuple(parts[:3]) if len(parts) > 3 else (*parts[:-1], "", "", "")[:3]
