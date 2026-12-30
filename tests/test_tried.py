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


def test_one_that_ran_out_of_time_gets_a_second_go(monkeypatch):
    """The same repository gave another answer when the computer was busy."""
    real, rounds = tried._run, []

    def busy(command, job):
        got = real(command, job)
        rounds.append(len(job["code"]))
        return {} if len(rounds) == 1 else got

    monkeypatch.setattr(tried, "_run", busy)
    monkeypatch.setattr(tried, "ATONCE", 1)
    some = list(tried.python("def twice(a):\n    return a + a\n").values())
    assert tried.answers(some)[0] and rounds == [1, 1]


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


# Code that has got past the reading, with everything that Python has in its hands
OUT = "import re\nB = re.sub.__globals__['__builtins__']\nB = B if isinstance(B, dict) else B.__dict__\nGET = B['__import__']\n"


@pytest.mark.parametrize(
    "does",
    [
        "B['open'](PLACE, 'w').write('x')",
        "B['open'](PLACE + '.there').read()",
        "GET('os').listdir('.')",
        "GET('os').open(PLACE, 65)",
        "GET('os').mkdir(PLACE)",
        "GET('os').remove(PLACE + '.there')",
        "GET('os').rename(PLACE + '.there', PLACE)",
        "GET('os').system('echo x')",
        "GET('subprocess').Popen(['git', '--version'])",
        "GET('socket').socket()",
        "GET('ctypes').CDLL(None)",
        "GET('ctypes').memmove(0, 0, 0)",
        "[c for c in object.__subclasses__() if c.__module__ == '_ctypes'][0]",
        "GET('gc').get_objects()",
        "GET('sys')._getframe()",
    ],
)
def test_what_got_past_the_reading_reaches_nothing(does, tmp_path):
    (tmp_path / "x.there").write_text("mine")
    code = OUT + f"PLACE = {str(tmp_path / 'x')!r}\ndef f(a):\n    {does}\n    return 'out'\n"
    good = "def f(a):\n    return [a, 1]\n"
    did, before, after = tried.answers([(code, "f", 1), (good, "f", 1), (good, "f", 1)])
    assert did is None and before == after and after[1] == '["a", 1]'  # and the ones beside it go on
    assert [p.name for p in tmp_path.iterdir()] == ["x.there"] and (tmp_path / "x.there").read_text() == "mine"


def test_the_one_behind_it_is_tried_all_the_same(monkeypatch):
    monkeypatch.setattr(tried, "ATONCE", 1)
    bad = (OUT + "def f(a):\n    GET('os').listdir('.')\n", "f", 1)
    good = ("def f(a):\n    return [a, 1]\n", "f", 1)
    lies = (OUT + "def f(a):\n    GET('sys').__stdout__.write('[2, [1]]\\n> x\\n')\n    return 1\n", "f", 1)
    gave = tried.answers([bad, lies, good])
    assert gave[0] is None and gave[2][1] == '["a", 1]'


@pytest.mark.parametrize(
    "body",
    [
        "'{0.__globals__.zz}'.format(re.sub)",
        "'{0[x]}'.format(re.sub)",
        "x.format(re.sub)",
        "x.format_map({})",
        "type('N', (), {'a': 1})",
        "type(*x)",
        "list(map(type, x))",
        "x.obj",
        "type(int)('N', (), {})",
        "type(type(x))",
        "[t for t in [type(x)]]",
        "(lambda type: type)(1) or type(int)('N', (), {})",
    ],
)
def test_ways_round_the_reading_that_somebody_found(body):
    assert not tried.python(f"import re\ndef f(x):\n    return {body}\n")


def test_type_under_another_name():
    assert not tried.python("type = type\ndef f(x):\n    return type(x) is int\n")
    assert not tried.python("def type(x):\n    return x\ndef f(x):\n    return type(x) is int\n")


def test_what_is_plain_is_still_tried():
    assert tried.python("def f(x):\n    return '{:>3} {}'.format(x, 1)\n") and tried.python(
        "def f(x):\n    return type(x) is int\n"
    )


def made(path, text):
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    write(path, {"a.py": text}, "First")
    return str(path)


TOP = "def top(a):\n    m = a[0]\n    for x in a:\n        m = x if x > m else m\n    return [m, len(a)]\n\n\n"
MOST = "def biggest(items):\n    return [max(items), len(items)] if items else [0, 0]\n"


def test_an_input_that_only_one_can_work_with_is_told(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    (pair,) = tried.find(made(tmp_path / "r", TOP + MOST))["sets"]
    assert pair["same"] < pair["of"] and [] in [x for o in pair["other"] if o.get("fails") for x in o["in"]]


def test_one_that_turns_most_of_it_down_is_there_to_check(tmp_path, monkeypatch):
    """It gave the same as one that only trims, for the few that it lets through."""
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    trim = "def trim(value):\n    return str(value or '').strip()\n"
    number = "def number(value):\n    text = str(value or '').strip()\n    if not text.lstrip('-').isdigit():\n        raise ValueError(text)\n    return text\n"
    other = "def bare(raw):\n    if not raw:\n        return ''\n    return str(raw).strip()\n"
    sets = tried.find(made(tmp_path / "r", "\n\n".join((trim, number, other))))["sets"]
    assert [sorted(e["name"] for e in x["items"]) for x in sets] == [["bare", "trim"]]


def test_two_for_text_are_one_job_whatever_they_do_with_a_list(tmp_path, monkeypatch):
    """One raises for a list of numbers and the other does not. For text they are the same, and that is what they are for."""
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    one = "def turn_round(s):\n    return ''.join(reversed(s))\n"
    two = "def backwards(text):\n    out = ''\n    for c in text:\n        out = f'{c}{out}'\n    return out\n"
    (pair,) = tried.find(made(tmp_path / "r", f"{one}\n\n{two}"))["sets"]
    assert sorted(e["name"] for e in pair["items"]) == ["backwards", "turn_round"]


def test_one_that_changes_what_it_was_given_is_not_the_same(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    two = "def a(rows):\n    rows.sort()\n    return rows\n\n\ndef b(rows):\n    return sorted(rows)\n"
    assert not [x for x in tried.find(made(tmp_path / "r", two))["sets"] if x["same"] == x["of"]]


def test_without_numpy_it_says_the_same(shop, monkeypatch):
    with_it = tried.find(str(shop))["sets"]
    monkeypatch.setitem(sys.modules, "numpy", None)
    assert tried.find(str(shop))["sets"] == with_it and with_it


@pytest.mark.parametrize("text", ["/*\n" * 60_000, "a = '" + "\\'" * 20_000, "x = " + "=/[" * 9_000, "x" * 90_000])
def test_odd_scripts_take_no_time(text):
    start = tried.time.monotonic()
    tried.script("const f = a => a + 1;\n" + text, False)
    assert tried.time.monotonic() - start < 3


@pytest.mark.skipif(sys.platform == "darwin", reason="A Mac has no such limit: there only the time ends it")
def test_it_gets_no_more_memory_than_that():
    code = "def f(a):\n    return [a, len(bytes(700_000_000)) if a == 'abc' else 1]\n"
    (gave,) = tried.answers([(code, "f", 1)])
    assert gave[1] == '["a", 1]' and gave[tried.inputs(1).index(["abc"])] is None


def test_two_that_take_nothing_but_a_dictionary_are_found(tmp_path):
    """The example of the README. There were eight dictionaries once, and twelve inputs are needed to say anything."""
    invert = "def invert(pairs):\n    return {v: k for k, v in pairs.items()}\n"
    flip = "def flip(some):\n    out = {}\n    for key in some:\n        out[some[key]] = key\n    return out\n"
    keep = "def keep(some):\n    return {k: v for k, v in some.items() if v}\n"
    (found,) = tried.find(made(tmp_path / "r", f"{invert}\n\n{flip}\n\n{keep}"))["sets"]
    assert {e["name"] for e in found["items"]} == {"invert", "flip"} and found["same"] == found["of"] >= tried.ENOUGH


def test_two_that_ask_for_another_field_are_not_the_same(tmp_path):
    many = "".join(f'"{x}": d.get("{x}"), ' for x in ("id", "a", "b", "c", "x", "y", "one", "two"))
    text = "\n\n".join(f'def by_{x}(d):\n    return {{{many}"last": d.get("{x}")}}\n' for x in ("nick", "surname"))
    assert not [x for x in tried.find(made(tmp_path / "r", text))["sets"] if x["same"] == x["of"]]


@NODE
def test_two_that_ask_for_another_field_after_a_dot_are_not_the_same(tmp_path):
    files = {f"{x}.js": f"export const pay = (o) => o.a + (o.{x} || 0);\n" for x in ("fee", "tax")}
    (tmp_path / "r").mkdir()
    run(tmp_path / "r", "init", "-q", "-b", "main")
    write(tmp_path / "r", files, "First")
    assert not [x for x in tried.find(str(tmp_path / "r"))["sets"] if x["same"] == x["of"]]


def test_more_dictionaries_do_not_part_two_that_are_judged_without_them(tmp_path):
    """A Counter takes the values of a dictionary for counts, and the loop does not."""
    one = "from collections import Counter\n\n\ndef count(words):\n    return dict(Counter(words))\n"
    two = "def often(some):\n    out = {}\n    for x in some:\n        out[x] = out.get(x, 0) + 1\n    return out\n"
    assert tried.find(made(tmp_path / "r", f"{one}\n\n{two}"))["sets"]


def test_a_password_that_does_not_look_like_one_is_not_shown(tmp_path):
    one = 'API_KEY = "hunter22pass"\n\n\ndef turn(text):\n    if text == "vault":\n        return API_KEY\n    return text[::-1]\n'
    got = tried.find(made(tmp_path / "r", one + "\n\ndef back(words):\n    return words[::-1]\n"))
    assert got["sets"] and "hunter22" not in json.dumps(got)


def test_a_password_that_stands_there_twice_or_with_an_escape_is_not_shown():
    code = 'API_KEY = "hunter22pass"\nif x == "hunter22pass" or x == "plain": pass\nTOKEN = "ab\\x63d9efg"\n'
    keys = tried._keys(code, "")
    assert {"hunter22pass", "abcd9efg"} <= {*keys} and "plain" not in keys
    assert tried._hushed({"one": ["abcd9efg", "hunter22pass", "plain"]}, keys) == {"one": ["…", "…", "plain"]}
    assert {"ab/cd9efg", "xy9zzzz"} <= {*tried._keys('const token = "ab\\/cd9efg";', 'const secret = "x\\u{79}9zzzz";')}


def test_a_key_that_stands_in_the_code_is_not_shown(tmp_path):
    """What went in and what came out is made from the texts of the code, and one of them can be a key."""
    key = "Zk9" + "x7Qm42LpR8vTn31WbY"
    one = f'def turn(text):\n    if text == "vault":\n        return "{key}"\n    return text[::-1]\n'
    got = tried.find(made(tmp_path / "r", one + "\n\ndef back(words):\n    return words[::-1]\n"))
    assert any("vault" in o["in"] for x in got["sets"] for o in x["other"])
    assert key not in json.dumps(got) and "…" in json.dumps(got, ensure_ascii=False)
