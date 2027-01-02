"""The loose ends of a removal: the lines in other files that bring a thing in or hand it on, and what is no longer loaded without them.

It follows each import to the file and the thing that it means, the way unused.py does, and not by how a name looks. What it cannot take out it leaves,
and still() then says that something is left. So drop.py can keep that one out of its draft.
"""

from __future__ import annotations

import ast
import re

from . import shape, unused

_FROM = re.compile(
    r"^(?:import|export)\b[ \t]*([^'\";()=]*?)[ \t]*\bfrom[ \t]*(['\"])([^'\"\n]+)\2[ \t]*;?[ \t]*\n?", re.M
)
_DART = re.compile(r"^(?:import|export|part)[ \t]+(['\"])([^'\"\n]+)\1[^;\n]*;[ \t]*\n?", re.M)
_REMARKS = re.compile(r"/\*[\s\S]*?\*/|//[^\n]*")
_FOR_A_TOOL = re.compile(r"(?:eslint|biome|prettier|@ts-|istanbul|c8|webpack)[\w-]*")
ROOTS = 40  # with more beginnings than this, only the file itself counts


class Gone:
    """What goes, in one repository: whole files, and things in files that stay."""

    def __init__(self, uses: unused.Repo):
        self.uses = uses
        uses.know()
        self.files: set[int] = set()
        self.things: set[tuple[int, int]] = set()
        self._loads: dict[int, set[int]] = {}

    def copy(self) -> Gone:
        out = Gone(self.uses)
        out.files, out.things, out._loads = set(self.files), set(self.things), dict(self._loads)
        return out

    def add(self, path: str, name: str) -> None:
        i = self.uses.at[path]
        if not name:
            self.files.add(i)
            self.things |= {(i, k) for k in range(len(self.uses.files[i].pieces))}
            return
        of, _, own = name.rpartition(".")
        pieces = self.uses.files[i].pieces
        self.things |= {
            (i, k) for k, p in enumerate(pieces) if p.name == own and (pieces[p.of].name if p.of >= 0 else "") == of
        }

    # ---- what an import means ----

    def _all(self, f: unused.File, where: str) -> bool:
        """Is this a file that goes as a whole?"""
        to = set(self.uses.means(f, where)) if where else set()
        return bool(to) and to <= self.files

    def _one(self, f: unused.File, where: str, there: str) -> bool:
        some = self._found(f, where, there)
        return (
            bool(some)
            and some <= self.things
            or f.ext == ".py"
            and self._all(f, where + ("" if where.endswith(".") else ".") + there)
        )

    def _found(self, f: unused.File, where: str, there: str) -> set[tuple[int, int]]:
        to = self.uses.means(f, where) if where else [i] if (i := self.uses.at.get(f.path)) is not None else []
        return {x for j in to for x in self.uses.find(j, there)}

    def still(self, f: unused.File) -> list[tuple[str, str]]:
        """What this file still brings in or hands on of it: (from where, the name there). No name: the whole file."""
        asks = [
            *((where, there) for some in f.picks.values() for there, where in some),
            *((where, "default") for where in f.firsts.values()),
            *((where, there) for where, names in f.gives if f.ext != ".py" for there in names or ()),
        ]
        return [
            (where, "") for where in {*f.takes, *f.later, *f.whole} if set(self.uses.means(f, where)) & self.files
        ] + [x for x in dict.fromkeys(asks) if self._found(f, *x) & self.things]

    def holders(self, path: str, name: str) -> set[int]:
        """The files that bring it in or hand it on. Tests are left to whoever does the work."""
        i = self.uses.at[path]
        if not name:
            return self.uses.holders().get((i, -1), set())
        pieces = self.uses.files[i].pieces
        return set().union(
            *(self.uses.holders().get((i, k), set()) for k, p in enumerate(pieces) if p.of < 0 and p.name == name)
        )

    # ---- without them ----

    def without(self, f: unused.File, text: str) -> tuple[str, set[str]]:
        """The text without the imports of what goes, and the names that it had for them."""
        return (_dart if f.ext == ".dart" else _python if f.ext == ".py" else _script)(self, f, text)

    # ---- what is loaded ----

    def _next(self, i: int) -> set[int]:
        return set() if i in self.files else self._loads[i] if i in self._loads else self.uses.loads(i)

    def quiet(self, f: unused.File) -> str:
        """This file has another text now. The path of a file that does something when it is loaded, and that a program may now begin without. Empty: there is none."""
        i = self.uses.at[f.path]
        lost, self._loads[i] = self.uses.loads(i), {j for where in f.takes for j in self.uses.means(f, where)}
        lost = lost - self._loads[i]
        acts = {j for j in _reach(lost, self.uses.loads) if self.uses.leaves(j)} - self.files
        if not acts or f.ext == ".dart":
            return ""
        above = self.uses.above(i)
        for root in above if len(above) <= ROOTS else [i]:
            if left := acts - _reach({root}, self._next):
                return self.uses.files[min(left)].path
        return ""


def _reach(some: set[int], following) -> set[int]:
    seen, todo = set(some), list(some)
    while todo:
        for j in following(todo.pop()) - seen:
            seen.add(j)
            todo.append(j)
    return seen


# ---- JavaScript and TypeScript ----


def _script(gone: Gone, f: unused.File, text: str) -> tuple[str, set[str]]:
    w = shape.Words(text, f.ext)
    begins = {w.at[i] for i, x in enumerate(w.words) if x in ("import", "export")}
    names: set[str] = set()
    for m in reversed([m for m in _FROM.finditer(text) if m.start() in begins]):
        said, where, brings = m[1], m[3], m[0].startswith("import")
        above = text[: m.start()].rstrip("\n").rpartition("\n")[2]
        if above.lstrip().startswith(("//", "/*")) and _FOR_A_TOOL.search(above):
            continue
        braces = re.search(r"\{([^{}]*)\}", said)
        rest = _REMARKS.sub("", said[: braces.start()] if braces else said).strip().rstrip(",").strip()
        rest = re.sub(r"^type(?=\s+[\w$*]|$)", "", rest).strip()
        inside = _entries(braces[1]) if braces else []
        if gone._all(f, where):
            names |= {here for _, here in inside} | set(re.findall(r"[\w$]+", rest)[-1:]) if brings else set()
            text = text[: m.start()] + text[m.end() :]
            continue
        dead = [(there, here) for there, here in inside if gone._one(f, where, there)]
        first = brings and re.fullmatch(r"[\w$]+", rest) and gone._one(f, where, "default")
        if not dead and not first:
            continue
        if len(dead) == len(inside) and (first or not rest):
            new = ""
        else:
            new = m[0]
            if dead:
                left = _left(braces[1], dead) if len(dead) < len(inside) else ""
                if left is None:
                    continue
                new = new.replace(braces[0], left and "{" + left + "}", 1)
                new = new if left else re.sub(r",(\s*)from\b", r"\1from", re.sub(r",\s*from\b", " from", new))
            if first:
                new = re.sub(rf"^(import\s+(?:type\s+)?){re.escape(rest)}\s*,\s*", r"\1", new)
        if brings:
            names |= {here for _, here in dead} | ({rest} if first else set())
        text = text[: m.start()] + new + text[m.end() :]
    return text, names


def _entries(inside: str) -> list[tuple[str, str]]:
    """{ a, type b as c }: [(its name there, its name here)]"""
    out = []
    for x in _REMARKS.sub("", inside).split(","):
        if some := re.findall(r"[\w$]+", re.sub(r"^\s*type\s+(?!as\b)(?=[\w$])", "", x)):
            out.append((some[0], some[-1]))
    return out


def _left(inside: str, dead: list[tuple[str, str]]) -> str | None:
    """What stands between the braces without these. None when that is not certain."""
    if not _REMARKS.search(inside):
        some = [x for x in inside.split(",") if x.strip()]
        left = [x for x in some if _entries(x)[0] not in dead]
        return ",".join(left).rstrip() + (",\n" if "\n" in inside else " ")
    lines = inside.split("\n")  # with comments in it: only when each has a line of its own
    own = [
        n
        for n, x in enumerate(lines)
        if re.fullmatch(r"\s*(?:type\s+)?[\w$]+(?:\s+as\s+[\w$]+)?\s*,?\s*(?://.*)?", x)
        and _entries(x)
        and _entries(x)[0] in dead
    ]
    return "\n".join(x for n, x in enumerate(lines) if n not in own) if len(own) == len(dead) else None


# ---- Dart ----


def _dart(gone: Gone, f: unused.File, text: str) -> tuple[str, set[str]]:
    return _DART.sub(lambda m: "" if gone._all(f, m[2]) else m[0], text), set()


# ---- Python ----


def _python(gone: Gone, f: unused.File, text: str) -> tuple[str, set[str]]:
    def dead(x: ast.Import | ast.ImportFrom, a: ast.alias) -> bool:
        return (
            gone._all(f, a.name)
            if isinstance(x, ast.Import)
            else a.name != "*"
            and gone._one(f, "." * x.level + (x.module or ""), a.name)
            or gone._all(f, "." * x.level + (x.module or ""))
        )

    return python(text, dead)


def python(text: str, dead) -> tuple[str, set[str]]:
    """A Python file without the imports that dead(statement, name) is true for, and the names that they had here."""
    tree, names = shape.tree(text), set()
    some = [x for x in ast.walk(tree) if isinstance(x, (ast.Import, ast.ImportFrom)) and x.end_lineno] if tree else []
    for x in sorted(some, key=lambda x: -x.lineno):
        gone = [a for a in x.names if dead(x, a)]
        lines = text.split("\n")
        here, behind = lines[x.lineno - 1 : x.end_lineno], ""
        if not gone:
            continue
        left = [a.name + (f" as {a.asname}" if a.asname else "") for a in x.names if a not in gone]
        inset = here[0][: x.col_offset]
        if inset.strip() or not re.fullmatch(r"\s*(#.*)?", _after(here[-1], x.end_col_offset)):
            continue  # another statement stands on the same line
        behind = _after(here[-1], x.end_col_offset).strip()
        head = "import " if isinstance(x, ast.Import) else f"from {'.' * x.level}{x.module or ''} import "
        if not left:
            new = []
        elif len(here) == 1:
            new = [
                inset
                + head
                + ("(" if "(" in here[0] else "")
                + ", ".join(left)
                + (")" if "(" in here[0] else "")
                + (f"  {behind}" if behind else "")
            ]
        else:
            own = {
                a.lineno
                for a in gone
                if re.fullmatch(rf"\s*{re.escape(a.name)}(?:\s+as\s+\w+)?\s*,?\s*(?:#.*)?", lines[a.lineno - 1])
            }
            if len(own) == len(gone):
                new = [y for n, y in enumerate(here, x.lineno) if n not in own]
            elif any("#" in y for y in here):
                continue
            else:
                new = [f"{inset}{head}(", *(f"{inset}    {y}," for y in left), f"{inset})"]
        names |= {a.asname or a.name.split(".")[0] for a in gone}
        text = "\n".join([*lines[: x.lineno - 1], *new, *lines[x.end_lineno :]])
    return text, names


def _after(line: str, column: int) -> str:
    """What stands behind this place. Python counts it in bytes."""
    return line.encode()[column:].decode("utf-8", "replace")
