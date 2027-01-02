"""What is there more than once in a Python file. Each program here is run before and after, and has to say the same."""

import contextlib
import io

import pytest

from gmst import once


def said(text):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        exec(compile(text, "x", "exec"), {"__name__": "x"})  # noqa: S102 - a program from this file
    return out.getvalue()


def made(text):
    after, done = once.merge(text)
    assert said(after) == said(text)
    return after, done


ROWS = """
RATE = 2


def spring(beds):
    total = []
    for bed in beds:
        total.append(bed * RATE)
    total.sort()
    total.reverse()
    total.append(0)
    price = sum(
        total
    )
    return price


def autumn(beds, more):
    total = []
    for bed in more:
        total.append(bed * RATE)
    total.sort()
    total.reverse()
    total.append(0)
    cost = sum(
        total
    )
    return cost + len(beds)


print(spring([3, 1]), autumn([1], [5, 2]))
"""


def test_statements_become_one_function():
    after, done = made(ROWS)
    assert len(done) == 1 and done[0]["at"] == [6, 19] and after.count("total.sort()") == 1
    assert after.count("\n") == ROWS.count("\n") - done[0]["saves"]


def test_an_expression_becomes_one_function_with_names_for_what_differs():
    text = """
class Rows(list):
    def only(self, name):
        return Rows(x for x in self if name in x)

    def sizes(self, name):
        return [len(x[name]) for x in self]


def look(beds, pots):
    first = (
        beds.only("rose")
        .only("rose")
        .only("rose")
        .only("rose")
        .only("rose")
        .sizes("rose")
    )
    print(
        pots.only("tulip")
        .only("tulip")
        .only("tulip")
        .only("tulip")
        .only("tulip")
        .sizes("tulip")
    )
    last = (
        pots.only("rose")
        .only("rose")
        .only("rose")
        .only("rose")
        .only("rose")
        .sizes("rose")
    )
    return first, last


print(look(Rows([{"rose": "red"}]), Rows([{"tulip": "blue"}, {"rose": "ab"}])))
"""
    after, done = made(text)
    assert "(source, name):" in after and after.count(".sizes(") == 1 and len(done[0]["at"]) == 3


SAME = """
LOG = []


class Bed:
    size = 1

    def grow(self, by):
        self.size += by
        LOG.append(self.size)
        return self.size


def one(bed, n, seen=0):
    {a}


def two(bed, n, seen=0):
    {b}



def shown(x):
    return list(x) if hasattr(x, '__next__') else x


print(shown(one(Bed(), 3)), shown(two(Bed(), 4)), LOG)
"""
GROW = "\n    ".join(["bed.grow(n)"] * 9)


def test_these_are_found_when_nothing_stands_in_the_way():
    text = SAME.format(a=f"{GROW}\n    return n", b=f"{GROW}\n    return n")
    assert made(text)[1]


@pytest.mark.parametrize(
    "a, b",
    [
        (f"{GROW}\n    LOG.append(bed.size)",) * 2,  # size is another one by then
        (f'{GROW}\n    LOG.append("""\n      far\n    """)',) * 2,
        (f"{GROW}\n    seen = seen + n\n    return seen", f"{GROW}\n    seen = seen + n\n    return -seen"),
        (f"if n > 9:\n        {GROW.replace(chr(10), chr(10) + '    ')}\n        LOG.append(bed.nothing)",) * 2,
        (f"for x in [1]:\n        {GROW.replace(chr(10), chr(10) + '    ')}\n        yield x",) * 2,
        (f"if n:\n        {GROW.replace(chr(10), chr(10) + '    ')}\n        return",) * 2,
        (f"global LOG\n    {GROW}\n    LOG = [n]",) * 2,
        (f"f = lambda: n\n    {GROW}\n    n = 7\n    return f()",) * 2,
        (f"# why\n    {GROW}\n    # a first reason\n    bed.grow(n)", f"{GROW}\n    # another reason\n    bed.grow(n)"),
    ],
)
def test_what_could_change_what_it_does_is_not_moved_along(a, b):
    after, done = made(SAME.format(a=a, b=b))
    for name in ("LOG.append(bed.", "seen = seen", "yield x", "LOG = [n]", "lambda", "reason"):
        assert after.count(name) == SAME.format(a=a, b=b).count(name)


def test_what_is_read_again_further_on_stays():
    text = ROWS.replace("return price", "return price, total").replace("return cost", "return total[0] + cost")
    after, done = made(text)
    assert after.count("total.sort()") == 2


def test_another_function_is_not_something_that_differs():
    text = ROWS.replace("total.append(bed * RATE)", "total.append(abs(bed))", 1)
    assert not made(text)[1]


def test_little_is_left_alone_and_so_is_what_somebody_keeps():
    assert not made(
        "def a(x):\n    x = str(\n        x)\n    return x\n\n\ndef b(x):\n    x = str(\n        x)\n    return x\n"
    )[1]
    assert not once.merge(ROWS, lambda name: name == "autumn")[1]
    assert once.merge("def broken(:\n")[1] == []


def test_lines_under_a_bracket_stay_under_it():
    text = """
def make(a, b):
    return a, b


class A:
    def up(self):
        size = len("one")
        size_2 = size + 1
        print(size_2)
        self.it = make(size_2,
                       b=3)


class B:
    def up(self):
        size = len("one")
        size_2 = size + 1
        print(size_2)
        self.it = make(size_2,
                       b=3)


class C:
    def up(self):
        size = len("one")
        size_2 = size + 1
        print(size_2)
        self.it = make(size_2,
                       b=3)


for x in (A(), B(), C()):
    x.up()
    print(x.it)
"""
    after, done = made(text)
    assert "    return make(size_2,\n                b=3)\n" in after and "self.it = _make_it()" in after


def test_what_went_wrong_is_handed_over_or_stays_where_it_is():
    """e belongs to the function around it, and no other one can see it."""
    rows = "\n".join(["        print(len(name))"] * 8)
    one = (
        "def {0}(name):\n    try:\n        int(name)\n    except ValueError as e:\n"
        + rows
        + "\n        print({1}e)\n\n\n"
    )
    text = one.format("one", "") + one.format("two", "") + "one('x')\ntwo('y')\n"
    after, done = made(text)
    assert done and after.splitlines()[0].endswith("e):")
    inside = (
        "def {0}(name):\n"
        + rows.replace("        ", "    ")
        + "\n    try:\n        int(name)\n    except ValueError as e:\n        print(e)\n\n\n"
    )
    after, done = made(inside.format("one") + inside.format("two") + "one('x')\ntwo('y')\n")
    assert done and after.count("except") == 1


# Ten lines of which no two look the same, so only the whole run can become one
REST = "\n".join(f"    LOG.append({'[' * n}{']' * n})" for n in range(1, 11))


def twice(text, *what):
    """The same function two times, with another name and something changed."""
    first, second = what or ("", "")
    rest = text.replace("REST", REST.lstrip())
    return "\n\n".join(rest.replace("NAME", n).replace("WHAT", w) for n, w in (("one", first), ("two", second)))


def deep(text):
    return text.replace("REST", REST.replace("    LOG", "        LOG").lstrip())


NOT_THE_SAME = {  # what goes before it, the function, what changes in it, and the calls
    "a while asks each time": (
        "class Bed:\n    n = 0\n    def grow(self):\n        self.n += 1\n        assert self.n < 9\n",
        "def NAME(bed):\n    while bed.n < 3:\n        bed.grow()\n    REST",
        (),
        "one(Bed())\ntwo(Bed())",
    ),
    "it ends before the name is read": (
        "class Lost(Exception): pass\ndef tried(f):\n    try: f(None)\n    except Exception as e: print(type(e).__name__)",
        "def NAME(bed):\n    if bed is None:\n        raise Lost\n    LOG.append(bed.size)\n    REST",
        (),
        "tried(one)\ntried(two)",
    ),
    "an assert ends it too": (
        "def tried(f):\n    try: f(None)\n    except Exception as e: print(type(e).__name__)",
        "def NAME(bed):\n    assert bed is not None\n    LOG.append(bed.size)\n    REST",
        (),
        "tried(one)\ntried(two)",
    ),
    "a name of a lambda": (
        "",
        "def NAME(rows):\n    rows.sort(\n        key=lambda row: (\n            row.get(\n                'name',\n                'none',\n            )\n            .lower()\n            .strip()\n            .replace('a', 'b')\n            .replace('c', 'd')\n            .replace('e', 'f')\n            .replace('g', 'h')\n            .replace('i', 'j')\n            .replace('k', 'l')\n            .replace('m', 'n')\n            .replace('o', 'p')\n        )\n    )\n    return rows[WHAT]",
        ("0", "-1"),
        "print(one([{'name': 'B'}, {}]), two([{'name': 'B'}, {}]))",
    ),
    "fields of a class": (
        "",
        "def NAME():\n    class Item:\n" + "\n".join(f"        f{n} = {n}" for n in range(9)) + "\n    return Item()",
        (),
        "print(one().f3, two().f3)",
    ),
    "a case": (
        "",
        "def NAME(event):\n    match event:\n        case {'type': WHAT}:\n            LOG.append('hit')\n    REST",
        ("'paid'", "'sent'"),
        "one({'type': 'x'})\ntwo({'type': 'x'})",
    ),
    "a private name": (
        "",
        "class NAME:\n  def __grow(self):\n    LOG.append('grown')\n  def go(self, other):\n    other.__grow()\n    REST",
        (),
        "one().go(one())\ntwo().go(two())",
    ),
    "a call named _": (
        "_ = str",
        "class NAME:\n  def go(self, n):\n    return _(\n"
        + "        'Bed {name}'\n    ).format(\n        name=n,\n"
        + "".join(f"        more_{n}={n},\n" for n in range(9))
        + "    )",
        (),
        "print(one().go(1), two().go(2))",
    ),
    "a break in an else": (
        "",
        deep(
            "def NAME(n):\n    for a in WHAT:\n        for b in [3]:\n            LOG.append(b)\n        else:\n            break\n        REST"
        ),
        ("[1, 2]", "(3,)"),
        "one(1)\ntwo(2)",
    ),
    "a loop that waits": (
        "import asyncio\nasync def rows():\n    yield 1",
        "async def NAME(n):\n    got = [x async for x in rows()]\n    LOG.append(got[0])\n    REST",
        (),
        "asyncio.run(one(1))\nasyncio.run(two(2))",
    ),
    "a name that a call changes": (
        "DB = CACHE = None\ndef init():\n    global DB, CACHE\n    DB, CACHE = 'db', 'cache'",
        "def NAME(n):\n    init()\n    LOG.append(str(WHAT))\n    REST",
        ("DB", "CACHE"),
        "one(1)\ntwo(2)",
    ),
    "the name of another one": (
        "SIZE = 7\nclass Bed:\n    SIZE = 3",
        "def NAME(bed):\n    LOG.append(WHAT)\n    LOG.append(SIZE)\n    REST",
        ("SIZE", "bed.SIZE"),
        "one(Bed())\ntwo(Bed())",
    ),
    "a type": (
        "",
        "def NAME(beds):\n    rows: list[WHAT] = []\n    LOG.append(len(rows))\n    REST",
        ("Bed", "Pot"),
        "one(1)\ntwo(2)",
    ),
    "a folder for a while": (
        "import os\nfrom tempfile import TemporaryDirectory",
        "def NAME(n):\n    tmp = TemporaryDirectory()\n    REST\n    path = os.path.join(tmp.name, '.')\n    return WHAT",
        ("[os.path.exists(path)]", "(os.path.exists(path),)"),
        "print(one(1), two(2))",
    ),
    "what is made later": (
        "",
        "def NAME(n):\n    REST\n    got = (x + n for x in [1, 2])\n    n = 5\n    LOG.append(sum(got))\n    return WHAT",
        ("1", "2"),
        "one(1)\ntwo(2)",
    ),
    "a type of its own": (
        "from typing import cast",
        "def NAME[T](x: T) -> T:\n    y = cast(T, x)\n    LOG.append(y)\n    REST\n    return y",
        (),
        "one(1)\ntwo(2)",
    ),
}


@pytest.mark.parametrize("about", NOT_THE_SAME)
def test_it_says_the_same_as_before(about):
    head, text, what, calls = NOT_THE_SAME[about]
    made(f"{head}\nLOG = []\n\n\n{twice(text, *what)}\n\n\n{calls}\nprint([x for x in LOG if x])\n")


def test_a_comment_with_a_quote_in_it_counts():
    text = "LOG = []\n\n\n" + twice("def NAME(n):\n    LOG.append(n)  # WHAT\n    REST", "don't sort", "can't be first")
    after, _ = once.merge(text)
    assert "don't sort" in after and "can't be first" in after


def test_the_lines_named_are_those_of_the_text_as_it_was():
    more = (
        twice("def NAME(n):\n    LOG.append(-n)\n    REST")
        .replace("one", "three")
        .replace("two", "four")
        .replace("LOG.append([", "LOG.extend([")
    )
    text = "LOG = []\n\n\n" + twice("def NAME(n):\n    LOG.append([n])\n    REST\n    print(n)") + "\n\n" + more
    _, done = once.merge(text)
    lines = text.split("\n")
    assert len(done) == 2 and {n for x in done for n in x["at"]} == {
        n + 2 for n, x in enumerate(lines) if x.startswith("def ")
    }


def test_a_long_table_of_calls_is_not_looked_at_for_minutes(monkeypatch):
    monkeypatch.setattr(once, "MANY", 300)
    looked = []
    see = once.Part._form
    monkeypatch.setattr(once.Part, "_form", lambda self: looked.append(1) or see(self))
    once.merge("def a(x):\n" + "".join(f"    x.put({n},\n          [{n}])\n" for n in range(400)))
    assert len(looked) <= 300


def test_an_endless_sum_is_left_alone():
    assert once.merge(f"def a(n):\n    return {' + '.join(['n'] * 5000)}\n")[1] == []
