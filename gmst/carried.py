"""What a phone app carries along and nobody uses: pictures, fonts and sounds that no code names, styles that nothing wears, and packages that nothing brings in.

For React Native and Flutter. Much of it goes to everybody who installs the app: Flutter packs whole folders, and a package brings its own code for phones. A name can be put together while the app runs, so a folder that is
named like this (`assets/flags/${code}.png`) is left alone, and so is all of an app that asks for the list of its files.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
from collections.abc import Iterable

from .telling import words

_KINDS = {
    "picture": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".avif"},
    "font": {".ttf", ".otf", ".woff", ".woff2"},
    "sound or film": {".mp3", ".wav", ".ogg", ".m4a", ".aac", ".mp4", ".mov", ".webm"},
    "animation": {".lottie", ".riv", ".flr"},
}
ENDS = {e: kind for kind, ends in _KINDS.items() for e in ends}
_HOMES = set(
    "asset assets img imgs image images icon icons font fonts lottie animation animations resource resources media medias sound sounds audio video videos "
    "picture pictures illustrations res".split()
)
# What the system or a shop asks for by its place, and what is no part of the app
_AWAY = set(
    "android ios macos windows linux web ohos public doc docs fastlane metadata screenshots screenshot test tests __tests__ e2e example examples node_modules "
    "website .github store marketing storybook .storybook build dist".split()
)
_SIZE = re.compile(r"@\d(?:\.\d+)?x$|\.(?:android|ios|native|web)$")
_NAME = re.compile(r"[\w@$.-]+")
_PUT = re.compile(
    r"""(?<![\w./@-])([\w./@-]++)(?:\$\{|\$\w|['"`]\s*\+)"""
)  # `assets/flags/${code}.png`, 'assets/flags/' + code
_QUOTED = re.compile(r"""['"]([@\w.][\w./@:-]{1,120})['"]""")
_MADE = re.compile(r"\bAssets?(?:\.\w+)+")  # Assets.images.redRose: a program made this name from the file
_LISTS = re.compile(r"\bAssetManifest\b|AssetManifest\.(?:json|bin)|require\.context\(|import\.meta\.glob")
_SHEET = re.compile(r"(?m)^(export\s+)?(?:const|let|var)\s+(\w+)(?:\s*:[^=\n]+)?\s*=\s*StyleSheet\.create\(\s*\{")
_KEY = re.compile(r"""\s*(?:(\w+)|['"]([\w-]+)['"])\s*:""")
_CODE = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".dart"}
_NOTES = {".md", ".mdx", ".txt", ".lock"}
# These work without a line of code that brings them in
_SILENT = re.compile(
    r"^(?:react|react-native|react-dom|react-native-web|expo|flutter|cupertino_icons|flutter_localizations|flutter_web_plugins|typescript|metro.*|babel.*|@babel/.*|@types/.*"
    r"|.*-loader|.*-plugin|.*preset.*|eslint.*|prettier.*|expo-(?:dev-client|updates|splash-screen|system-ui|build-properties)|react-native-(?:screens|worklets|nitro-modules)"
    r"|flutter_launcher_icons|flutter_native_splash|build_runner|.*_(?:lints?|flutter|generator|builder|android|ios|web|macos|windows|win|linux|darwin|foundation|platform_interface|flutter_libs|libs))$"
)


_PACKAGE = re.compile(r"(?:@[\w.~-]+/)?[\w.~-]+")  # what can be the name of one
LONGEST_LOCK = 30 << 20
LOCKS = {"package-lock.json", "pnpm-lock.yaml"}  # yarn.lock does not say what a package wants beside it


def is_app(paths: Iterable[str]) -> bool:
    """Can there be an app for phones in it?"""
    names = {p.rsplit("/", 1)[-1] for p in paths}
    return (
        "pubspec.yaml" in names
        or "package.json" in names
        and bool(names & {"metro.config.js", "metro.config.ts", "react-native.config.js", "app.json", "Podfile"})
    )


class App:
    """All of one repository, as it is read."""

    def __init__(self) -> None:
        self.names: set[str] = set()  # each word and file name in it
        self.built: set[str] = set()  # the folders before a name that is put together
        self.lists = False
        self.sheets: list[tuple[str, str, int, int]] = []  # (path, name of a style, line, lines)
        self.roots: dict[str, dict[str, int]] = {}  # of each app: the packages it asks for, with the line
        self.kind: dict[str, str] = {}  # and the file that says so
        self.from_: set[str] = set()  # what the code brings in
        self.peers: set[str] = set()  # what a package wants to have beside it
        self.locked = False  # was there a list of all packages with that?
        self.said: set[str] = set()  # what other settings name

    def put(self, path: str, ext: str, text: str) -> None:
        name = posixpath.basename(path)
        if name in ("package.json", "pubspec.yaml"):
            self._needs(path, text)
            text = _without_needs(name, text)
        if ext in _NOTES or name in LOCKS:
            self._others(name, text)
            self.names.update(_NAME.findall(text) if name not in LOCKS and ext != ".lock" else ())
            return
        self.names.update(_NAME.findall(text))
        if ext not in _CODE:
            self.said.update(re.findall(r"[@\w][\w./@-]+", text))
            return
        for m in _MADE.finditer(text):
            self.names.update(m[0].split("."))
        self.lists = self.lists or bool(_LISTS.search(text))
        self.built.update(f"{at.lstrip('./')}/" for m in _PUT.finditer(text) if len(at := m[1].rpartition("/")[0]) > 2)
        self.from_.update(_QUOTED.findall(text))
        if ext != ".dart" and "StyleSheet.create" in text:
            self._styles(path, text)

    def _needs(self, path: str, text: str) -> None:
        folder = posixpath.dirname(path)
        self.kind[folder] = posixpath.basename(path)
        if path.endswith(".yaml"):
            if re.search(r"^[ \t]++sdk:[ \t]*+flutter\b", text, re.M):
                self.roots[folder] = {n: line for n, line in _block(text, "dependencies")}
            return
        try:
            needs = json.loads(text).get("dependencies") or {}
        except (ValueError, AttributeError):
            return
        if isinstance(needs, dict) and ("react-native" in needs or "expo" in needs):
            lines = text.split("\n")
            self.roots[folder] = {
                n: next((i for i, line in enumerate(lines, 1) if f'"{n}"' in line), 1)
                for n in needs
                if _PACKAGE.fullmatch(n)
            }

    def _others(self, name: str, text: str) -> None:
        """What other packages want to have beside them. No code has to bring these in."""
        if name in LOCKS:
            self.locked = True
        for m in re.finditer(r'"?peerDependencies"?:\s*(?:\{([^{}]*)\}|((?:\n {4,}\S.*)+))', text):
            self.peers.update(re.findall(r"""^[ \t]*+['"]?(@?[\w./-]++)['"]?:""", m[1] or m[2], re.M))

    def _styles(self, path: str, text: str) -> None:
        for m in _SHEET.finditer(text):
            if m[1] or re.search(rf"\bexport\s*(?:default\s+{m[2]}\b|\{{[^}}]*\b{m[2]}\b)", text):
                continue
            keys, end = _keys(text, m.end())
            rest = text[: m.start()] + text[end:]
            # The whole sheet is handed on, or a name of it is worked out: then nobody can say
            if re.search(rf"(?<![\w$])(?<![\w$)\]]\.){m[2]}\b(?!\s*(?:\??\.\s*\w|\[\s*['\"]))", rest):
                continue
            used = set(re.findall(rf"(?<![\w$])(?<![\w$)\]]\.){m[2]}\s*\??\.\s*(\w+)", rest)) | set(
                re.findall(rf"(?<![\w$])(?<![\w$)\]]\.){m[2]}\s*\[\s*['\"]([^'\"]+)", rest)
            )
            for name, start, stop in keys:
                if name not in used:
                    self.sheets.append(
                        (path, f"{m[2]}.{name}", text.count("\n", 0, start) + 1, text.count("\n", start, stop) + 1)
                    )

    def look(self, every: Iterable[tuple[str, int]]) -> list[dict]:
        """every: (path, size). What each app carries for nothing, the biggest first."""
        if not self.roots:
            return []
        out = [
            {"path": p, "name": name, "what": "style", "line": line, "lines": lines, "size": 0}
            for p, name, line, lines in self.sheets
            if self._app(p) is not None
        ]
        for root, needs in self.roots.items():
            for name, line in needs.items():
                if not _SILENT.match(name) and not self._brought(name):
                    path = posixpath.join(root, self.kind[root])
                    out.append({"path": path, "name": name, "what": "package", "line": line, "lines": 1, "size": 0})
        if not self.lists:
            for path, size in every:
                if (kind := ENDS.get(os.path.splitext(path)[1].lower())) and self._lost(path):
                    out.append({"path": path, "name": "", "what": kind, "line": 0, "lines": 0, "size": size})
        return sorted(out, key=lambda x: (-x["size"], x["what"], x["path"], x["line"]))

    def _app(self, path: str) -> str | None:
        return max((r for r in self.roots if not r or path.startswith(r + "/")), key=len, default=None)

    def _brought(self, name: str) -> bool:
        """Does anything bring it in? A package with a part for phones can be there for another package."""
        if name in self.peers or not self.locked and re.search(r"react-native|^@?expo", name):
            return True
        start = (f"package:{name}/", name, f"{name}/")
        inside = f"node_modules/{name}"  # by its place, in the settings of a build
        if any(x.endswith(inside) or f"{inside}/" in x for x in self.from_):
            return True
        return any(x == name or x.startswith((start[0], start[2])) for x in self.from_) or any(
            x == name or x.startswith(f"{name}/") or f"/{name}/" in x or x.endswith(f"/{name}") for x in self.said
        )

    def _lost(self, path: str) -> bool:
        """Does nothing name this file?"""
        root = self._app(path)
        if root is None:
            return False
        folders = posixpath.dirname(path[len(root) :].lstrip("/")).lower().split("/")
        if not _HOMES & set(folders) or _AWAY & set(folders):
            return False
        stem = _SIZE.sub("", posixpath.splitext(posixpath.basename(path))[0])
        ext = posixpath.splitext(path)[1]
        made = words(stem)
        camel = "".join(made[:1] + [w.capitalize() for w in made[1:]])  # Assets.images.redRose, made by a program
        if self.names & {stem, stem + ext, camel, "_".join(made), "-".join(made)}:
            return False
        home = posixpath.dirname(path) + "/"
        return not any(home.endswith("/" + b) or f"/{b}" in f"/{home}" for b in self.built)


def _block(text: str, name: str) -> Iterable[tuple[str, int]]:
    inside = False
    for n, line in enumerate(text.split("\n"), 1):
        if re.match(r"\S", line):
            inside = line.startswith(f"{name}:")
        elif inside and (m := re.match(r"  (\w+):", line)):
            yield m[1], n


def _without_needs(name: str, text: str) -> str:
    """The settings of an app without the packages it asks for: to be asked for is no use."""
    if name == "pubspec.yaml":
        return re.sub(r"(?m)^(?:dev_|)dependenc\w+:.*\n(?:[ \t#].*\n|\n)*", "", text)
    return re.sub(r'"(?:dev|peer|optional)?[dD]ependencies"\s*:\s*\{[^{}]*\}', "", text)


def _keys(text: str, at: int) -> tuple[list[tuple[str, int, int]], int]:
    """The names in the braces that open just before at, each from where to where, and where the braces end."""
    out, i, start, deep = [], at, -1, 0  # start: where the entry begins that we are in
    while i < len(text):
        c = text[i]
        if text.startswith("//", i):
            i = _find(text, "\n", i)
            continue
        if text.startswith("/*", i):
            i = _find(text, "*/", i + 2)
            continue
        if start < 0 and not c.isspace() and c not in ",}":
            start = i
        ends = not deep and c in ",)]}"
        if ends and start >= 0:
            if m := _KEY.match(text, start):
                out.append((m[1] or m[2], start, i))
            start = -1
        if ends and c != ",":
            return out, i + 1
        if c in "'\"`":
            i = _past(text, i)
            continue
        deep += (c in "([{") - (c in ")]}")
        i += 1
    return out, i


def _find(text: str, what: str, at: int) -> int:
    """Just past the next one of these, or the end."""
    i = text.find(what, at)
    return len(text) if i < 0 else i + len(what)


def _past(text: str, i: int) -> int:
    """Where the text ends that begins here."""
    m = re.compile(r"(['\"`])(?:\\.|(?!\1)[^\\])*\1").match(text, i)
    return m.end() if m else i + 1
