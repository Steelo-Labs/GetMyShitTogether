"""Where things live, and which things must never be touched."""

from __future__ import annotations

import hashlib
import os
import re
import stat
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

WINDOWS = os.name == "nt"

DUPES = "_Duplicates"
REVIEW = "_Review"

# Folders that belong to the system or to an app. Never entered.
SYSTEM_DIRS = {
    "windows", "windows.old", "program files", "program files (x86)", "programdata",
    "$recycle.bin", "system volume information", "recovery", "perflogs", "appdata",
    "application data", "local settings", "msocache", "windowsapps", "wpsystem", "xboxgames",
    "steamlibrary", "steamapps", "epic games", "gog games", "my games", "saved games",
    "windowspowershell", "powershell", "outlook files", "lost+found", "node_modules",
    "__pycache__", "site-packages",
}
if not WINDOWS:
    SYSTEM_DIRS |= {"library", "applications", "system", "proc", "sys", "dev", "usr", "etc", "var"}

# A folder holding one of these is a project: its files refer to each other by
# path, so moving any of them would break it. It stays whole, where it is.
PROJECT_FILES = {
    ".git", ".hg", ".svn", "package.json", "pyproject.toml", "pyvenv.cfg", "requirements.txt",
    "cargo.toml", "go.mod", "pubspec.yaml", "pom.xml", "build.gradle", "cmakelists.txt",
    "makefile", "dockerfile", "docker-compose.yml", "composer.json", "gemfile",
    "video_ts", "bdmv", "autorun.inf",
}
PROJECT_EXTS = {
    ".sln", ".csproj", ".xcodeproj", ".xcworkspace", ".uproject", ".prproj", ".aep", ".drp",
    ".fcpbundle", ".veg", ".kdenlive", ".blend", ".c4d", ".max", ".ma", ".mb", ".als", ".flp",
    ".logicx", ".ptx", ".cpr", ".rpp", ".tex", ".indd", ".lrcat", ".lrlibrary",
    ".photoslibrary", ".musiclibrary", ".tvlibrary", ".dll", ".so", ".dylib", ".app",
}
# Single files that an app or a shortcut finds by path. They stay put.
PINNED_EXTS = PROJECT_EXTS | {
    ".lnk", ".url", ".webloc", ".desktop", ".pst", ".ost", ".kdbx", ".vhd", ".vhdx", ".vmdk",
    ".vdi", ".qcow2", ".sys", ".ini", ".db", ".sqlite", ".itl", ".mdb", ".accdb", ".lock", ".tmp",
    ".crdownload", ".part", ".download", ".partial",
}

# Programs, and often settings of some program. Only moved out of a loose place, or by hand.
TECHNICAL = {".json", ".xml", ".yaml", ".yml", ".log", ".exe", ".msi", ".msix", ".jar", ".appimage"}

# Folders named after a kind of media. All names for one kind are one place.
_MEDIA = (r"(my )?(media|pictures?|photos?|photographs?|images?|pics|videos?|movies|films?|clips|music|songs|audio|"
          r"sounds?|singles|media[-_ ](music|video|audio|photos?|images?)|music and audio|musique|vidéos?|bilder|fotos?|musik)")
# Whole devices emptied into a folder: “Phone backup”, “Old laptop”.
_DEVICE = (r"(my |old )?(phone|iphone|android|ipad|tablet|camera|laptop|computer|pc|sd ?card|usb( stick)?)"
           r"( (backups?|dump|photos|pictures|camera))?")
# A list of songs, or a player's library: it finds them by path.
PLAYLISTS = {".m3u", ".m3u8", ".pls", ".xspf", ".wpl", ".itl", ".musiclibrary"}

# Folder names that say nothing about what is inside.
MESSY = re.compile(
    rf"^(downloads?|desktop|documents|my documents|{_MEDIA}|{_DEVICE}|temp|tmp|misc|miscellaneous|stuff|other|"
    r"unsorted|to ?sort|random|files?|data|new folder.*|untitled folder.*|folder ?\d*|dcim|camera roll|\d{3}[a-z_]{4,5}|"
    r"scans?|screenshots?|old|backups?|copy|archives?|\d+)$", re.I)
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
    folders = path.split("/")[:-1]
    return all(MESSY.match(f) for f in folders[_after_dump(folders):])


def named_folder(path: str) -> tuple[str, bool]:
    """For a file that is not loose: the folder a person named that holds it, and
    whether that folder lies where things pile up: in Downloads, in a phone's backup,
    or in one of the many names for the place where pictures, films or music go."""
    folders = path.split("/")[:-1]
    i = _after_dump(folders)
    while i < len(folders) - 1 and MESSY.match(folders[i]):  # “Downloads/Images/Rome”: Rome is the album
        i += 1
    return "/".join(folders[:i + 1]), i > 0 and (is_dump(folders[i - 1]) or any(_SORTABLE.match(f) for f in folders[:i]))


def is_media_place(folder: str) -> bool:
    return bool(_SORTABLE.match(folder))


def is_home_copy(path: str) -> bool:
    """In a copy of a whole computer, “Old Mac/Users/ann/…”: maybe someone else's, so it stays as it is."""
    return "users" in path.lower().split("/")[:-2]


def is_heap(folder: str) -> bool:
    return bool(_HEAP.match(folder))


def is_dump(folder: str) -> bool:
    return bool(_DUMP.match(folder))


def holds(folders) -> Callable[[str], bool]:
    """A test: is a path one of these folders, or something in one? “.” is everything."""
    known = {f.lower() for f in folders}

    def test(path: str) -> bool:
        p = path.lower()
        while p:
            if p in known:
                return True
            p = p.rpartition("/")[0]
        return "." in known
    return test


def identity(root: Path) -> str:
    """The same folder on the same disk, whatever its drive letter or name is today."""
    try:
        st = os.stat(native(root))
    except OSError:
        return ""
    return f"{st.st_dev}:{st.st_ino}"


def is_sorted(path: str) -> bool:
    """Inside a _Duplicates or _Review folder, of this root or of an earlier, smaller one."""
    return any(p.lower() in (DUPES.lower(), REVIEW.lower()) for p in path.split("/")[:-1])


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


def workspace(root: Path) -> Path:
    key = os.path.normcase(str(root))
    label = re.sub(r"[^A-Za-z0-9]+", "-", str(root)).strip("-")[:40] or "root"
    d = home() / f"{label}-{hashlib.sha256(key.encode('utf-8', 'surrogatepass')).hexdigest()[:8]}"
    (d / "runs").mkdir(parents=True, exist_ok=True)
    return d


def native(path: str | Path) -> str:
    """The form to hand to the OS. On Windows that lifts the 260-character limit."""
    p = os.path.abspath(str(path))
    if not WINDOWS or p.startswith("\\\\?\\"):
        return p
    return "\\\\?\\UNC\\" + p[2:] if p.startswith("\\\\") else "\\\\?\\" + p


def attrs(st: os.stat_result) -> int:
    return getattr(st, "st_file_attributes", 0)


def is_link(path: str) -> bool:
    """A symlink, junction or any other reparse point: a door to somewhere else."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(attrs(st) & _REPARSE)


def is_door(entry: os.DirEntry) -> bool:
    """The same, for an entry of a folder listing. Only Windows has junctions."""
    return entry.is_symlink() or (WINDOWS and entry.is_junction())


def is_cloud_only(st: os.stat_result) -> bool:
    return bool(attrs(st) & _CLOUD_ONLY) or bool(getattr(st, "st_flags", 0) & 0x40000000)  # macOS: dataless


def is_hidden(name: str, st: os.stat_result) -> bool:
    return name.startswith(".") or bool(attrs(st) & _HIDDEN_SYSTEM)


@lru_cache
def synced_dirs() -> tuple[str, ...]:
    """Folders a cloud client watches. A move in there is a move in the cloud too."""
    found = [os.environ[k] for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")
             if os.environ.get(k)]
    found += [str(Path.home() / n) for n in ("Dropbox", "Google Drive", "iCloudDrive")]
    return tuple(os.path.normcase(os.path.abspath(p)) for p in found)


_SYNC_NAME = re.compile(r"^(onedrive|dropbox|nextcloud|owncloud|google ?drive|my drive|icloud ?drive|pclouddrive|mega(sync)?|proton ?drive)\b", re.I)
SYNC_MARKS = {".dropbox", ".dropbox.cache", ".nextcloudsync.log", ".owncloudsync.log", ".stfolder", ".sync"}


def is_synced(path: str) -> bool:
    p = os.path.normcase(path)
    return any(p == s or p.startswith(s + os.sep) for s in synced_dirs()) or \
        any(_SYNC_NAME.match(part) for part in Path(path).parts[1:])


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
    if parts[0].lower() in SYSTEM_DIRS:
        raise ValueError(f"“{parts[0]}” is a system folder name. Choose another.")
    return "/".join(parts[:6])
