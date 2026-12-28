"""Folders that go round in a circle. All repositories here are made up."""

import itertools
import json
import random

import pytest
from test_branch import commit

from gmst import cli, git, keep, tidy, untangle

pytestmark = pytest.mark.skipif(not git.there(), reason="git is not here")
# stock needs the cart for one small thing. The cart, the page and the mail need stock.
SHOP = {"src/cart/cart.ts": "import { left } from '../stock/left';\nimport { price } from '../stock/price';\nexport const cart = left + price;\n", "src/cart/money.ts": "export const money = 1;\n",
        "src/cart/total.ts": "import { money } from './money';\nimport { left } from '../stock/left';\nexport const total = money + left;\n",
        "src/stock/left.ts": "export const left = 1;\n", "src/stock/price.ts": "import { money } from '../cart/money';\nimport { left } from './left';\nexport const price = money + left;\n",
        "src/stock/offer.ts": "import { money } from '../cart/money';\nexport const offer = money;\n", "src/page/page.ts": "import { cart } from '../cart/cart';\nexport const page = cart;\n",
        "tests/stock.test.ts": "import { cart } from '../src/cart/cart';\n"}


def look(tmp_path, files, **how):
    commit(tmp_path / "shop", files)
    return untangle.look(str(tmp_path / "shop"), **how)


def test_the_move_that_ends_it(tmp_path):
    d = look(tmp_path, SHOP)
    [c] = d["circles"]
    assert (c["in"], c["folders"], c["imports"], c["wrong"], d["wrong"]) == ("src", ["cart", "stock"], 5, 2, 2)  # the page is in no circle, and a test does not count
    [e] = c["ends"]
    assert (e["from"], e["to"], e["n"], e["imports"][0]["names"]) == ("stock", "cart", 2, ["money"])
    [x] = d["moves"]
    assert (x["path"], x["to"], x["ends"], x["left"], x["used_by"], x["needs"]) == ("src/cart/money.ts", "src/stock", 2, 0, 3, 0) and d["left"] == 0


def test_what_several_folders_need_goes_to_what_is_shared(tmp_path):
    more = {"src/shared/date.ts": "export const date = 1;\n", "src/page/foot.ts": "import { money } from '../cart/money';\nexport const foot = money;\n", "src/cart/more.ts": "import { money } from './money';\nexport const more = money;\n",
            "src/cart/even.ts": "import { money } from './money';\nexport const even = money;\n"}
    [x] = look(tmp_path, SHOP | more)["moves"]
    assert (x["path"], x["to"]) == ("src/cart/money.ts", "src/shared")


def test_no_circle(tmp_path):
    # A folder and its own parts belong together, and may name each other
    d = look(tmp_path, {"src/a/index.ts": "export * from './parts/x';\n", "src/a/types.ts": "export type T = 1;\n", "src/a/parts/x.ts": "import { T } from '../types';\nexport const x: T = 1;\n", "src/b/b.ts": "import { x } from '../a';\nx;\n"})
    assert (d["circles"], d["wrong"], d["moves"]) == ([], 0, []) and d["imports"] == 3


def test_python_and_dart(tmp_path):
    d = look(tmp_path, {"shop/cart/a.py": "from shop.stock.b import x\n", "shop/stock/b.py": "from shop.cart.c import y\nx = y\n", "shop/cart/c.py": "y = 1\n",
                        "pubspec.yaml": "name: shop\n", "lib/one/a.dart": "import 'package:shop/two/b.dart';\n", "lib/two/b.dart": "import '../one/c.dart';\n", "lib/one/c.dart": "const c = 1;\n"})
    assert sorted(c["in"] for c in d["circles"]) == ["lib", "shop"] and d["left"] == 0


@pytest.mark.parametrize("more", [{"src/stock/money.ts": "export const other = 1;\n"}, {keep.FILE: keep.line("src/cart/money.ts", "", "it belongs to the cart")}])
def test_a_file_that_cannot_go_there(tmp_path, more):
    assert "src/cart/money.ts" not in [x["path"] for x in look(tmp_path, SHOP | more)["moves"]]


def test_the_circles_are_right():
    """Against the slow and plain way: can each one be reached from the other?"""
    chance = random.Random(4)
    for _ in range(60):
        some = "abcdefg"
        ties = {(a, b): chance.randint(1, 4) for a in some for b in some if a != b and chance.random() < .22}
        near = {(a, b) for a, b in ties}
        for k, a, b in itertools.product(some, repeat=3):
            if (a, k) in near and (k, b) in near:
                near.add((a, b))
        want = {frozenset(b for b in some if (a, b) in near and (b, a) in near) for a in some} - {frozenset()}
        got = untangle.circles(ties)
        assert {frozenset(c) for c in got} == want
        for c in got:
            back = untangle.against(ties, c)
            assert back and not [x for x in untangle.circles({k: n for k, n in ties.items() if k not in back}) if x & c]  # without those there is none left


def test_what_to_change_first():
    a, b, c = ("x", "one.py", 3), ("x", "two.py", 9), ("y", "ci.yml", 1)
    got = tidy.frees({"1": {a}, "2": {a}, "3": {a, b}, "4": {b, c}, "5": {b, c}})
    assert [([x["by"] for x in s["changes"]], s["paths"]) for s in got] == [(["one.py"], ["1", "2"]), (["two.py", "ci.yml"], ["3", "4", "5"])]


def test_the_command(tmp_path, capsys):
    commit(tmp_path / "shop", SHOP)
    assert cli.main(["untangle", str(tmp_path / "shop")]) == 0
    out = capsys.readouterr().out
    assert "stock should not need cart: 2 imports" in out and "1. src/cart/money.ts  ->  src/stock/" in out and "--move src/cart/money.ts=src/stock/money.ts --try" in out
    assert cli.main(["untangle", str(tmp_path / "shop"), "--json"]) == 0 and json.loads(capsys.readouterr().out)["wrong"] == 2
    assert cli.main(["tidy", str(tmp_path / "shop"), "--move", "src/cart/money.ts=src/stock/money.ts"]) == 0
    out = capsys.readouterr().out
    assert "COULD MOVE: 1" in out and "+ import { money } from './money';" in out and "+ import { money } from '../stock/money';" in out
