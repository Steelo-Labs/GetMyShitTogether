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


print(one(Bed(), 3), two(Bed(), 4), LOG)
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
    assert done and "e)" in after.split("):\n")[0] + ")"
    inside = (
        "def {0}(name):\n"
        + rows.replace("        ", "    ")
        + "\n    try:\n        int(name)\n    except ValueError as e:\n        print(e)\n\n\n"
    )
    after, done = made(inside.format("one") + inside.format("two") + "one('x')\ntwo('y')\n")
    assert done and after.count("except") == 1
