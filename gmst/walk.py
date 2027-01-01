"""One walk through the code of a repository: from where a program begins, past every name, to all that can be reached.

unused.py knows what the files hold and what a name in them can mean. This is only the way through them, and it leans one way: what may be used is.
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict, deque
from typing import TYPE_CHECKING

from . import shape

if TYPE_CHECKING:
    from .unused import File, Piece, Repo

Place = tuple[int, int]  # a file and a piece of it, or -1 for the file itself
_WORD = re.compile(r"[A-Za-z_$][\w$]*")
_BY_NAME = re.compile(
    r"(?i:\.|^)(config|conf|setup|stories|story|worker|routes?|page|layout|loader|command|plugin|module|entity|migration|seed|d)\.\w+$|^(loading|error|not-found|template|default|middleware|instrumentation|_app|_document|entry\.(?:client|server)|\+\w+(\.\w+)?)\.\w+$"
)  # Loader.tsx is a part of a page, and loader.ts can be one that a program looks for
_STANDS_IN = {"shims", "shim", "stubs", "polyfills", "__mocks__"}
_ASKED = {
    "urlpatterns",
    "websocket_urlpatterns",
    "app_name",
    "default_app_config",
    "handler400",
    "handler403",
    "handler404",
    "handler500",
    "application",
    "pytest_plugins",
    "down_revision",
    "branch_labels",
    "depends_on",
    "getServerSideProps",
    "getStaticProps",
    "getStaticPaths",
    "getInitialProps",
    "generateMetadata",
    "generateStaticParams",
    "generateViewport",
    "metadata",
    "viewport",
    "revalidate",
    "dynamic",
    "dynamicParams",
    "fetchCache",
    "runtime",
    "preferredRegion",
    "maxDuration",
    "loader",
    "clientLoader",
    "action",
    "clientAction",
    "meta",
    "links",
    "headers",
    "handle",
    "shouldRevalidate",
    "ErrorBoundary",
    "HydrateFallback",
    "Layout",
    "config",
    "load",
    "actions",
    "prerender",
    "ssr",
    "csr",
    "entries",
    "handler",
    "middleware",
    "matcher",
    "register",
    "GET",
    "POST",
    "PUT",
    "PATCH",
    "DELETE",
    "HEAD",
    "OPTIONS",
    "default",
}  # a web framework asks a page for these
_STARTS = {
    "main",
    "app",
    "application",
    "lambda_handler",
    "run",
    "setup",
    "cli",
    "create_app",
    "make_app",
    "bl_info",
    "unregister",
    "teardown",
    "VERSION",
    "server",
    "handler",
    "api",
    "wsgi",
    "asgi",
    "wsgi_app",
    "asgi_app",
}  # Python: what somebody asks of a file that is started too


class Walk:
    """live is the answer: (file, piece), and (file, -1) for a file that is loaded."""

    def __init__(self, repo: Repo, begin: list[int], known: set[Place]) -> None:
        self.repo, self.files = repo, repo.files
        self.live, self.todo = set(known), deque(known)
        self.asked: set[str] = set()  # methods that are named somewhere
        self.heard: set[tuple[int, str, bool]] = set()  # the file, a name in it, and was that behind a dot?
        self.waits: dict[Place, list[Place]] = defaultdict(list)  # and those of a class that nobody came past yet
        self.offered: dict[int, int] = {}  # the file: how, as offer() has it
        self.mixed = {n for f in self.files for n in f.mixed}  # what it is mixed with can call all that it has
        self.begun = set(begin)
        for i in begin:
            self.offer(i, int(repo._hands_out(self.files[i])))
        script = {i for i, f in enumerate(self.files) if f.ext not in (".dart", ".py")}
        for name in repo.said:  # pages load JavaScript, and nothing else
            self.by_name(name, script)
            self.method(name)
        for name in repo.commands:
            self.by_name(name, None)
        while self.todo:
            i, k = self.todo.popleft()
            if k < 0:
                self._loaded(i)
            else:
                self._used(i, k)
            self._names(i, k)

    # ---- the four ways to come to something ----

    def reach(self, x: Place) -> None:
        if x not in self.live:
            self.live.add(x)
            self.todo.append(x)

    def _reach_all(self, some) -> None:
        for x in some:
            self.reach(x)

    def method(self, name: str) -> None:
        if name in self.asked:
            return
        self.asked.add(name)
        for i, k in self.repo.method.get(name, ()):
            of = self.files[i].pieces[k].of
            owner = (i, of)
            if owner in self.live or self.files[i].pieces[of].kind == "extension":
                self.reach(owner)  # nobody has to name an extension to use what is in it
                self.reach((i, k))
            else:
                self.waits[owner].append((i, k))

    def by_name(self, name: str, sees: set[int] | None) -> None:
        if name not in self.repo.top_of and name not in self.repo.renamed:
            return
        some = [name]
        for n in some:  # and what it was called before it was handed on
            some += self.repo.renamed.get(n, set()) - set(some)
            self._reach_all(x for x in self.repo.top_of.get(n, ()) if sees is None or x[0] in sees)

    def _by_path(self, i: int, says: str, beside: set[str]) -> None:
        """Python: “garden.plugs.one” or “garden.web:api”. Programs are often told in a text what to load."""
        parts = re.split(r"[.:]", says)
        for n in range(len(parts), 0, -1) if len(parts) > 1 else ():
            if n == 1 and parts[0] + ".py" not in self.repo.by_name:
                continue
            if to := self.repo._module(self.files[i], ".".join(parts[:n])):
                for j in to:
                    self.reach((j, -1))
                    if n == len(parts):
                        self._as_a_whole(i, j, beside)
                    else:  # what it loads it can call by any name
                        own = self.files[j].pieces
                        self._reach_all(
                            (j, k) for k, q in enumerate(own) if (q.name if q.of < 0 else own[q.of].name) == parts[n]
                        )
                return

    def _as_a_whole(self, i: int, j: int, beside: set[str]) -> None:
        """LATER = {"mow": "garden.beds"}: a text beside it says what is asked of that file. Without one it can be all of it."""
        file = self.files[j]
        if some := [(j, k) for k, q in enumerate(file.pieces) if q.of < 0 and q.name in beside]:
            self._reach_all(some)
        elif self.files[i].role != "test":  # a test names it to put something else in its place
            self.offer(j, 2 if any("importlib" in x for x in self.files[i].takes) else 1)
            for name in (n for _, names in file.gives for n in names or ()):
                self.by_name(name, self.repo.sees[j])

    # ---- what a file offers ----

    def offer(self, first: int, how: int = 2) -> None:
        """Everything that this file offers may be used by somebody we cannot see. how: 0 when it is only started, 1 when what it hands on from other files counts too, 2 when another file asks for all of it."""
        some = [(first, how)]
        while some:
            i, how = some.pop()
            if self.offered.get(i, -1) >= how:
                continue
            self.offered[i] = how
            self.reach((i, -1))
            self._reach_all((i, k) for k in self._on_offer(i, how))
            for where, names in self._gives(self.files[i]):
                to = self.repo.place(i, where) if where else [i]
                if names is None:
                    some += [(j, 2) for j in to] if how else ()
                    continue
                if not how and where:
                    names = [was for was, now in names.items() if _ASKED & {was, now}]
                for name in names:
                    self.by_name(name, {x for j in to for x in self.repo.sees[j]} if name != "default" else set(to))

    def _on_offer(self, i: int, how: int) -> list[int]:
        repo, f = self.repo, self.files[i]
        if f.role == "test":  # whatever runs the tests finds their methods too
            return [*range(len(f.pieces))]
        started = (
            how < 2
            and f.ext == ".py"
            and (f.main or i in repo.outside and not repo.shared)
            and not repo._loaded(f)
            and posixpath.basename(f.path).rsplit(".", 1)[0] not in repo.packed
        )
        quiet = repo._is_plain(i) or how < 2 and repo._is_quiet(i, i in self.begun)
        return [
            k
            for k, p in enumerate(f.pieces)
            if (p.offered or f.alone)
            and (not started or p.name in _ASKED or p.name in _STARTS or repo._is_told(f, p))
            and (not quiet or repo._is_mentioned(i, k))
        ]

    def _gives(self, f: File) -> list:
        """What it hands on from other files. Of Python only settings.py: from .local import *"""
        if f.ext != ".py":
            return f.gives
        return [x for x in f.gives if x[1] is None and not f.path.endswith("__init__.py")]

    # ---- a file that is loaded ----

    def _loaded(self, i: int) -> None:
        repo, f = self.repo, self.files[i]
        if "@" in f.any:
            self._reach_all((i, j) for j, q in enumerate(f.pieces) if q.of < 0)
        for start in f.asks:
            for name in repo.beginning(start):
                self.method(name)
                self.by_name(name, repo.sees[i])
        near = {j for where in f.takes for j in repo.place(i, where)}
        self._reach_all((j, -1) for j in near | repo.parts.get(i, set()))
        for fits in (x for x in f.any if x not in ("*", "@")):
            for j in {i} | near if fits else {i}:
                for name in {
                    q.name for q in self.files[j].pieces if q.of >= 0 and (not fits or re.fullmatch(fits, q.name))
                }:
                    self.method(name)
        for j in (j for where in f.whole for j in repo.place(i, where)):
            self.offer(j)
        for j in repo._opens(i):
            self.offer(j)
        for where in f.later:
            to = repo.place(i, where)
            self.by_name("default", set(to))
            self._reach_all({x for j in to for x in repo.find(j, "default")})
        page = self._is_page(f)
        self._reach_all((i, j) for j, q in enumerate(f.pieces) if self._comes_along(i, q, page))

    def _is_page(self, f: File) -> bool:
        return f.ext in shape.JS and bool(
            {"pages", "routes", "app", "api"} & set(f.path.split("/")[:-1])
            or _BY_NAME.search(posixpath.basename(f.path))
        )

    def _comes_along(self, i: int, q: Piece, page: bool) -> bool:
        """Is this used as soon as its file is loaded?"""
        if q.marked or q.does > (0 if i in self.begun else 1):
            return True
        if self.repo.scans and q.kind == "class" and self.files[i].exact and q.found:
            return True
        return page and q.offered and (q.name in _ASKED or "default" in q.also)

    # ---- a piece that is used, and the names in it ----

    def _used(self, i: int, k: int) -> None:
        f, p = self.files[i], self.files[i].pieces[k]
        self.reach((i, -1))
        self._reach_all(self.waits.pop((i, k), ()))
        if p.kind not in ("class", "extension"):
            return
        every = f.exact and p.name in self.mixed or p.offered and _STANDS_IN & set(f.path.split("/")[:-1])
        for j in range(k + 1, len(f.pieces)):
            if f.pieces[j].of == k and (every or f.pieces[j].name in self.asked):
                self.reach((i, j))

    def _names(self, i: int, k: int) -> None:
        repo, f = self.repo, self.files[i]
        p = f.top if k < 0 else f.pieces[k]
        sees = repo.sees[i] | repo.loose if f.ext in shape.JS else repo.sees[i]
        # import("./beds").then((m) => m.mow()), const { mow: m } = await import("./beds")
        for j in {j for where in f.later for j in repo.place(i, where)}:
            self._reach_all(x for name in p.names | p.parts for x in repo.find(j, name))
        if f.exact:
            repo._exactly(i, p, self.reach, self.by_name)
            for name in p.parts:
                self.method(name)
        else:
            self._loosely(i, p, sees)
        if f.ext == ".py":  # a list, and no function: that one can be given another name
            beside = p.says if k < 0 or p.kind == "value" else set()
            for says in p.says:
                self._by_path(i, says, beside)
        for name in (n for says in p.says for n in _WORD.findall(says) if n != p.name):
            self.method(name)
            self.by_name(name, sees)
            if f.exact and name in p.says and len(name) > 9 and "_" in name:  # hardly by chance the same
                self.by_name(name, {j for j, _ in repo.top_of.get(name, ()) if self.files[j].exact})

    def _loosely(self, i: int, p: Piece, sees: set[int]) -> None:
        """A name can be anything of that name that this file can see."""
        repo, f = self.repo, self.files[i]
        for name in p.names:
            if (i, name, False) in self.heard:  # the same name in the same file means the same
                continue
            self.heard.add((i, name, False))
            self.method(name)
            if some := repo._picked(i, name):
                self._reach_all(some)
                continue
            self.by_name(name, sees)
            if name in f.firsts:
                self.by_name("default", {x for j in repo.place(i, f.firsts[name]) for x in repo.sees[j]})
            if name in f.swaps:
                self.by_name(f.swaps[name][0], sees)
        behind_a_dot = f.spaces or f.ext == ".py" or any(self.files[j].spaces for j in repo.parts.get(i, ()))
        for name in p.parts:
            if (i, name, True) in self.heard:
                continue
            self.heard.add((i, name, True))
            self.method(name)
            if behind_a_dot:
                self.by_name(name, sees)
