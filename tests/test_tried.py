"""Do two functions give the same for the same? Everything here is made up."""

import json
import sys
from pathlib import Path

import pytest
from made import run, write

from gmst import git, tried
from gmst.cli import main

pytestmark = pytest.mark.skipif(not git.there(), reason="git is not here")
NODE = pytest.mark.skipif(not tried.node(), reason="Node is not here, or too old")


@pytest.mark.parametrize(
    "code",
    [
        "import os\ndef f(a):\n    return os.getcwd()",
        "import re\ndef f(a):\n    return re.enum.sys.modules",
        "import re\ndef f(a):\n    x = re\n    return x.enum",
        "def f(a):\n    return a.__class__.__base__",
        "def f(a):\n    return open(a).read()",
        "def f(a):\n    return eval(a)",
        "def f(a):\n    return getattr(a, 'x')",
        "def f(a):\n    return __import__('os')",
        "def f(a):\n    import os\n    return os",
        "def f(a):\n    g = (x for x in a)\n    return g.gi_frame.f_back",
        "from operator import attrgetter\ndef f(a):\n    return attrgetter('__class__')(a)",
        "from string import Formatter\ndef f(a):\n    return Formatter().format(a)",
        "from .shop import sell\ndef f(a):\n    return sell(a)",
        "def g(a):\n    return open(a)\ndef f(a):\n    return g(a)",
        "def f(a):\n    global seen\n    seen = a",
        "def f(a):\n    a.price = 2",
        "@cached\ndef f(a):\n    return a",
        "class A:\n    pass\ndef f(a):\n    return A()",
        "async def f(a):\n    return a",
        "def f(a):\n    print(a)",
        "def f():\n    return 1",
        "import typing\ndef f(a):\n    return typing.sys.modules",
        "import typing\ndef f(a):\n    return typing.functools",
        "from typing import sys\ndef f(a):\n    return sys.modules",
        "from heapq import __doc__ as d\ndef f(a):\n    return d",
        "import os\ndef f(a):\n    def g(os):\n        return os\n    return os.getcwd()",
        "import os\ndef f(a):\n    b = [os for os in a]\n    return os.getcwd()",
        "def f(a):\n    def g(open):\n        return open\n    return open(a)",
        "def f(a):\n    match a:\n        case str(__class__=c):\n            return c",
        "def f(a):\n    with a as b:\n        return b",
    ],
)
def test_python_that_could_do_more_than_work_something_out_is_not_tried(code):
    assert not [k for k in tried.python(code) if k[0] == "f"]


@pytest.mark.parametrize(
    "code",
    [
        "const f = (a) => fetch(a);",
        "const f = (a) => process.env[a];",
        "const f = (a) => a.constructor.constructor('return 1')();",
        "const f = (a) => require('fs');",
        "const f = async (a) => a;",
        "const f = (a) => new Date(a);",
        "const g = (a) => eval(a);\nconst f = (a) => g(a);",
        "const f = () => 1;",
        "const f = 12;",
        "const f = (a) => a['constructor'];",
        "const f = (a) => /'/.test(a) || a.constructor || /'/.test(a);",
        "const f = (a) => a.\\u0063onstructor;",
        "const f = (a) => \\u{65}val(a);",
    ],
)
def test_javascript_that_could_do_more_is_not_tried_either(code):
    assert not [k for k in tried.script(code, False) if k[0] == "f"]


def test_what_a_function_needs_comes_along():
    code = "import re\nfrom collections import Counter as C\nWORD = re.compile(r'\\w+')\ndef words(t: str) -> list[Text]:\n    return WORD.findall(t)\ndef f(t: Text, most=2):\n    return C(words(t)).most_common(most)\n"
    got = tried.python(code)
    (gave,) = tried.answers([got["f", 6]])
    at = tried.inputs(1).index([["a", "b", "c"]])
    assert gave[at] is None  # a list is no text, and that is an answer too
    assert gave[tried.inputs(1).index(["aaabbbcc"])] == '[["aaabbbcc", 1]]'


def test_one_that_never_ends_does_not_stop_the_rest(monkeypatch):
    monkeypatch.setattr(tried, "ATONCE", 1)
    code = "def f(a):\n    while True:\n        pass\ndef g(a):\n    return [a, a, 1]\n"
    got = tried.python(code)
    one, two = tried.answers([got["f", 1], got["g", 4]])
    assert one is None and two[0] == '["", "", 1]'


def test_the_program_that_runs_them_cannot_take_what_it_may_not(monkeypatch):
    """The reading before it is the first lock, and this is the second."""
    code = "import os\ndef f(a):\n    return os.getcwd()\n"
    assert tried.answers([(code, "f", 1)]) == [None]
    assert tried.answers([("def f(a):\n    return open(__file__).read()\n", "f", 1)]) == [None]


@NODE
def test_neither_can_node():
    for code in ("const f = a => process.cwd()", "const f = a => require('fs').readdirSync('.').length"):
        assert tried.answers([(code, "f", 1, False)]) == [None]
    (gave,) = tried.answers([("const f = (a: number, b?: string): number => a * 2 + 1", "f", 1, True)])
    assert gave[tried.inputs(1).index([12])] == "25"


@NODE
def test_a_way_round_the_reading_ends_at_the_wall():
    code = "const f = a => { const c = ['constr', 'uctor'].join(''); return ''[c][c]('return 1')(); }"
    assert tried.script(code, False) and tried.answers([(code, "f", 1, False)]) == [None]


def test_no_node_from_the_folder_that_it_looks_at(tmp_path, monkeypatch):
    real = tried.node()
    name = "node.exe" if tried.os.name == "nt" else "node"
    for folder in ("repo/bin", "here", "."):
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
        (tmp_path / folder / name).write_text("#!/bin/sh\necho v99.0.0\n")
        (tmp_path / folder / name).chmod(0o755)
    monkeypatch.chdir(tmp_path / "here")
    ran = []
    monkeypatch.setattr(tried.subprocess, "run", lambda c, **_: ran.append(c[0]))
    monkeypatch.setenv("PATH", tried.os.pathsep.join([str(tmp_path / "repo/bin"), str(tmp_path / "here"), ".", ""]))
    assert tried.node(str(tmp_path / "repo")) is None and not ran
    assert real is None or tried.os.path.isabs(real)


def test_how_many_things_it_has_to_be_given():
    for code, n in (
        ("const f = (a: string, b = 2) => a;", 1),
        ("export function f<T, K extends string>(a: T[], b: (x: T) => K, c?: number) {}", 2),
        ("const f = a => a;", 1),
        ("const f = ({ a, b }: { a: number; b: number }, c) => a;", 2),
        ("function f(...all) {}", 2),
        ("const f = () => 1;", None),
    ):
        assert tried._count(code) == n, code


def test_what_everything_gives_is_no_sign():
    """Handing on what went in, or saying yes to nearly all, is what very many functions do."""
    n = len(tried.inputs(1))
    given = [json.dumps(x[0]) if not isinstance(x[0], dict) else "null" for x in tried.inputs(1)]
    assert tried.same(given, given, 1) is None
    assert tried.same(["true"] * (n - 2) + ["false"] * 2, ["true"] * (n - 2) + ["false"] * 2, 1) is None
    some = [str(k) for k in range(n)]
    assert tried.same(some, some, 1) == (n, n)
    assert tried.same(some, ["x", *some[1:]], 1) == (n - 1, n)
    assert tried.same(some, [str(k // 2) for k in range(n)], 1) is None
    half = [str(k % 2 == 0).lower() for k in range(n)]
    assert tried.same(half, half, 1) == (n, n) and tried.same(half, ["false", *half[1:]], 1) is None


@pytest.fixture
def shop(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    path = tmp_path / "shop"
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    write(
        path,
        {
            "till/slugs.py": "def slug(title):\n    return '-'.join(title.lower().split())\n",
            "post/link.py": "def address_part(t):\n    out = ''\n    for word in t.split():\n        out += ('-' if out else '') + word.lower()\n    return out\n",
            "till/safe.py": "def shown(s):\n    return ''.join(c.upper() for c in s if c != '~')\n",
            "post/loud.py": "def loud(text):\n    return text.upper() if isinstance(text, str) else 1 / 0\n",
            "post/again.py": "from till.slugs import slug\ndef slug_of(t):\n    return slug(t)\n",
            "tests/test_slug.py": "def test_by_hand(t):\n    return '-'.join(t.lower().split())\n",
            "post/send.py": "import os\ndef send(t):\n    os.remove(t)\n",
        },
        "First",
    )
    return path


def test_the_same_answers_and_nearly(shop, capsys):
    got = tried.find(str(shop))
    names = [([e["name"] for e in x["items"]], x["same"] == x["of"]) for x in got["sets"]]
    assert (["address_part", "slug"], True) in names or (["slug", "address_part"], True) in names
    near = next(x for x in got["sets"] if x["same"] < x["of"])
    assert {e["name"] for e in near["items"]} == {"shown", "loud"}  # and only their own “~” tells them apart
    assert any("~" in o["in"][0] for o in near["other"]) and len(names) == 2
    assert main(["try", "--in", str(shop)]) == 0
    said = capsys.readouterr().out
    assert "GROWN APART" in said and "THE SAME ANSWERS" in said and "not for" in said and "\ufffd" not in said
    assert main(["try", "--in", str(shop), "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)["sets"]) == 2


def test_the_download_starts_itself_for_it(monkeypatch):
    """There is no Python beside it, so gmst.exe does what python -c does here."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert tried._python() == [sys.executable, tried.COMMAND]
    start = [sys.executable, "-c", "import sys; from gmst.cli import main; main(sys.argv[1:])", tried.COMMAND]
    monkeypatch.setattr(tried, "_python", lambda: start)
    monkeypatch.setattr(tried, "_env", lambda: {**tried.os.environ, "PYTHONPATH": str(Path(tried.__file__).parents[1])})
    (gave,) = tried.answers([("def f(a):\n    return [a, a, 1]\n", "f", 1)])
    assert gave[0] == '["", "", 1]'


@NODE
@pytest.mark.parametrize("name", ["Error", "TypeError"])
def test_a_list_of_who_called_hands_out_nothing_of_the_program_itself(name):
    """The reading stops this one. Were it to miss it, the program has to: each step here gives a letter for how far it came."""
    code = (
        "function f(x) { let got = 'nothing'; try { const e = " + name + ", k = 'prepareStack' + 'Trace';"
        " e[k] = (_, s) => s; const s = new e('x').stack; got = typeof s === 'string' ? 'text' : 'frames';"
        " for (const c of s) { const g = c.getFunction && c.getFunction(); if (g) { const F = g['construct' + 'or'];"
        " try { F('return process')(); return 'out'; } catch { got = 'near'; } } } } catch {} return got + x; }"
    )
    (gave,) = tried.answers([(code, "f", 1, False)])
    assert gave[tried.inputs(1).index(["abc"])] in ('"textabc"', '"nothingabc"')


@NODE
def test_two_that_only_copy_what_they_get_are_not_one_job():
    one, two = tried.answers(
        [
            ("const f = x => { const y = {...x}; delete y.secret; return y; }", "f", 1, False),
            ("const g = x => ({...x})", "g", 1, False),
        ]
    )
    assert tried.same(one, two, 1) is None
