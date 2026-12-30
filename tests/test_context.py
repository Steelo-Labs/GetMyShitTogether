"""Where does a change go? All repositories here are made up."""

import json
import subprocess
import time

import pytest
from made import run, write

from gmst import before, context, git, meaning, work
from gmst.cli import main

pytestmark = pytest.mark.skipif(not git.there(), reason="git is not here")

BEDS = """/** Opens the valve of one bed for so many minutes. */
export function water(bed: string, minutes: number) {
  return open(bed, minutes);
}
"""


@pytest.fixture(params=[True, False], ids=["with the model", "without it"])
def garden(tmp_path, monkeypatch, request):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    if not request.param:
        monkeypatch.setattr(meaning, "ready", lambda: False)
    path = tmp_path / "garden"
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    others = {
        f"src/{w}.ts": f"export const {w}Price = {n};\n" for n, w in enumerate("rose tulip fern moss oak pine".split())
    }
    write(path, {"src/beds.ts": BEDS, "src/old/tap.ts": "export const a = 1;\n", **others}, "First version")
    write(path, {"src/tap.ts": "export const a = 1;\n"}, "Copy the tap")
    run(path, "rm", "-q", "src/old/tap.ts")
    run(path, "commit", "-qm", "Take the old tap out")
    for n in (2, 3, 4):  # nothing in this file says that it is about frost
        write(
            path,
            {"src/tap.ts": f"export const a = {n};\n", "src/tap.test.ts": f"it('works', () => {n});\n"},
            f"fix(night): keep the hose from freezing in frost, step {n} (#{n})",
        )
    return path


def names(path, question, **kw):
    return [f["path"] for f in context.ask(str(path), question, **kw)["files"]]


def test_by_what_stands_in_the_code(garden):
    got = context.ask(str(garden), "Let people water a bed for ten more minutes")
    first = got["files"][0]
    assert first["path"] == "src/beds.ts" and "minutes" in first["words"]
    assert [(e["name"], e["line"]) for e in first["makes"]] == [("water", 2)]
    assert got["of"] == 9 and not got["shallow"]


def test_by_what_was_changed_before_for_something_like_it(garden):
    got = context.ask(str(garden), "The hose breaks when there is frost")
    assert {f["path"] for f in got["files"][:2]} == {"src/tap.ts", "src/tap.test.ts"}
    one = next(f for f in got["files"] if f["path"] == "src/tap.ts")
    assert one["changes"][0]["said"].startswith("night keep the hose from freezing") and one["along"] == [
        "src/tap.test.ts"
    ]
    assert next(f for f in got["files"] if f["path"] == "src/tap.test.ts")["role"] == "test"


def test_after_a_commit_only_what_is_new_is_read(garden, monkeypatch):
    names(garden, "frost")
    kept, save = [], work.save  # what was read is kept, so nothing to keep means that nothing was read
    monkeypatch.setattr(context.work, "save", lambda *a: kept.append(a) or save(*a))
    assert names(garden, "frost") and not kept
    write(garden, {"src/shed.ts": "export const snowShovel = 1;\n"}, "A shed")
    assert names(garden, "Where is the snow shovel?")[0] == "src/shed.ts"


def test_a_file_that_got_another_name_keeps_its_history(garden):
    run(garden, "mv", "src/tap.ts", "src/pipe.ts")
    run(garden, "commit", "-qm", "Another name")
    assert "src/pipe.ts" in names(garden, "frost in the hose")[:2]
    assert next(p for id_, _, text, p in context.past(str(garden), "HEAD") if "step 2" in text) == [
        "src/tap.test.ts",
        "src/pipe.ts",
    ]


def test_on_the_command_line(garden, capsys, tmp_path):
    assert main(["context", "water", "a", "bed", "--in", str(garden), "--most", "2"]) == 0
    said = capsys.readouterr().out
    assert "1. src/beds.ts" in said and "2-4: export function water" in said and "\n  3. " not in said
    assert "   3:   return open(bed, minutes);" in said  # the code, so that nobody has to open the file to judge
    assert "\ufffd" not in said and "searched all the code" in said.split("1. src")[0]
    assert main(["context", "water a bed", "--in", str(garden), "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["files"][0]["path"] == "src/beds.ts"
    assert got["next"].startswith(context.GOES_ON) and got["next"].endswith(
        context.LAST[-1]
    )  # an agent that reads the data is told the same
    assert main(["context", "...", "--in", str(garden)]) == 2
    subprocess.run(["git", "clone", "-q", "--depth", "1", garden.as_uri(), str(tmp_path / "part")], check=True)
    assert main(["context", "water a bed", "--in", str(tmp_path / "part")]) == 0
    assert "git fetch --unshallow" in capsys.readouterr().out


def test_what_a_change_says_about_itself():
    text = (
        "feat(beds)!: water at night (#12)\n\nSee https://a.example/1 for #11\nCloses: #3\nCo-authored-by: A <a@b.c>\n"
    )
    assert context.said(text).split() == "beds water at night See for".split()
    for text in ("Fixes the login timeout on slow networks", "Ref counting for textures", "Closes the menu"):
        assert context.said(text) == text


def test_what_nobody_ever_spoke_of_has_no_answer(garden, capsys, monkeypatch):
    monkeypatch.setattr(meaning, "ready", lambda: False)
    assert not names(garden, "xylophone quux")
    assert main(["context", "xylophone quux", "--in", str(garden)]) == 1
    assert "Nothing in the code here speaks of this" in capsys.readouterr().out
    main(["context", "xylophone quux", "--in", str(garden), "--json"])
    assert json.loads(capsys.readouterr().out)["next"] == context.NOTHING
    for f in context.ask(str(garden), "frost")["files"]:  # and each file in an answer has its reason
        assert f["words"] or f["makes"] or f["changes"] or f["along"], f["path"]


def test_words_that_stand_nowhere_get_no_sure_answer(garden, capsys):
    """With the language model something always means nearly the same as anything."""
    assert main(["context", "xylophone quux", "--in", str(garden)]) == 1
    assert "Nothing in the code here speaks of this" in capsys.readouterr().out
    assert main(["context", "frost xylophone quux zebra", "--in", str(garden)]) == 0
    said = capsys.readouterr().out
    assert "THIS IS A GUESS" in said and "xylophone, quux, zebra" in said.split("GUESS")[1].split("\n")[0]
    main(["context", "water a bed", "--in", str(garden)])
    assert "GUESS" not in capsys.readouterr().out


def test_a_file_stands_with_its_tests_and_with_what_it_uses(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    repo = tmp_path / "shop"
    repo.mkdir()
    run(repo, "init", "-q", "-b", "main")
    write(
        repo,
        {
            "src/llm/prompts.py": "from src.llm.limits import MOST\n\n\ndef greeting(name):\n    return f'Hello {name}'[:MOST]\n",
            "src/llm/limits.py": "MOST = 80\n",
            "src/mail/prompts.py": "def subject(name):\n    return name\n",
            "tests/test_llm_prompts.py": "from src.llm.prompts import greeting\n\n\ndef test_it():\n    assert greeting('a')\n",
            "tests/test_all.py": "from src.llm import prompts\n\n\ndef test_it():\n    assert prompts\n",
            "web/index.html": '<script src="./shared.js"></script><p>greeting</p>\n',
            "web/shared.js": "export const link = 1;\n",
        },
        "First version",
    )
    place = context.Place(str(repo))
    at = place.at
    assert [place.files[j] for j in place.tests(at["src/llm/prompts.py"])] == [
        "tests/test_llm_prompts.py",
        "tests/test_all.py",
    ]
    assert not place.tests(at["src/mail/prompts.py"])
    assert place.loads[at["web/index.html"]] == [at["web/shared.js"]]
    got = context.answer(place, "make the greeting shorter")
    first = next(f for f in got["files"] if f["path"] == "src/llm/prompts.py")
    assert first["uses"] == ["src/llm/limits.py"] and first["tests"][0] == "tests/test_llm_prompts.py"


@pytest.fixture
def loads(tmp_path, monkeypatch):
    """Which file loads which, in a project of these files."""
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(meaning, "ready", lambda: False)

    def go(files):
        repo = tmp_path / "shop"
        repo.mkdir()
        run(repo, "init", "-q", "-b", "main")
        write(repo, files, "First version")
        return before.look(str(repo))["loads"]

    return go


def test_a_package_from_elsewhere_is_no_file_of_the_same_name(loads):
    got = loads(
        {
            "app/__init__.py": "",
            "app/core/__init__.py": "",
            "app/core/logging.py": "A = 1\n",
            "app/core/till.py": "from . import logging\n",
            "app/services/stripe.py": "B = 1\n",
            "app/pay.py": "from app.services import stripe\n",
            "tests/test_cart.py": "import logging\nimport stripe\n\n\ndef test_it():\n    pass\n",
            "src/shop/__init__.py": "",
            "src/shop/tax.py": "C = 1\n",
            "tests/test_tax.py": "from shop.tax import C\n\n\ndef test_it():\n    assert C\n",
        }
    )
    assert "tests/test_cart.py" not in got
    assert "app/core/logging.py" in got["app/core/till.py"] and "app/services/stripe.py" in got["app/pay.py"]
    assert "src/shop/tax.py" in got["tests/test_tax.py"]


def test_what_a_page_loads(loads):
    got = loads(
        {
            "index.html": '<script src="./boot.js"></script><script type="module" src="/src/main.ts"></script>',
            "boot.js": "export const a = 1;\n",
            "src/main.ts": 'import App from "./App.vue";\nexport const app = App;\n',
            "src/App.vue": '<script setup lang="ts">\nimport { a } from "../boot.js";\nimport { use } from "./composables";\n</script>\n<template>{{ a }}{{ use }}</template>\n',
            "src/composables/index.ts": "export const use = 1;\n",
            "src/lib/Bed.svelte": "<p>bed</p>\n",
            "src/Page.svelte": '<script>\nimport Bed from "$lib/Bed.svelte";\n</script>\n<Bed />\n',
        }
    )
    assert got["index.html"] == ["boot.js", "src/main.ts"]
    assert got["src/main.ts"] == ["src/App.vue"]
    assert got["src/App.vue"] == ["boot.js", "src/composables/index.ts"]
    assert got["src/Page.svelte"] == ["src/lib/Bed.svelte"]


def test_a_page_of_spaces_takes_no_time():
    began = time.time()
    assert not before._BRINGS.findall("from" + " " * 300_000 + "import" + " " * 300_000)
    assert time.time() - began < 5


def test_a_name_in_other_letters_is_compared_as_a_whole():
    bank, garden, both = (context._parts(p) for p in ("tests/test_банк.py", "src/сад.py", "src/банк.py"))
    assert not context._after(bank, garden, "src/сад.py") and context._after(bank, both, "src/банк.py") == 3
    assert context._parts("src/+.py") != context._parts("src/$.py")


def test_a_word_that_is_a_part_of_a_name_is_no_stranger(garden, capsys):
    write(garden, {"src/pay.ts": "export class PayPalClient {}\n"}, "Money")
    assert names(garden, "paypal timeout")[0] == "src/pay.ts"
    assert main(["context", "paypal timeout", "--in", str(garden)]) == 0
    assert "paypal" not in capsys.readouterr().out.split("GUESS")[-1].split("\n")[0]


def test_another_folder_of_the_same_repository_reads_nothing_again(garden, tmp_path, monkeypatch):
    names(garden, "frost")
    run(garden, "worktree", "add", "-q", str(tmp_path / "other"))
    kept, save = [], work.save  # what was read is kept, so nothing to keep means that nothing was read
    monkeypatch.setattr(context.work, "save", lambda *a: kept.append(a) or save(*a))
    assert names(tmp_path / "other", "frost") and not kept


def test_it_shows_the_code_who_uses_it_and_its_tests(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(meaning, "ready", lambda: False)
    path = tmp_path / "shop"
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    filler = "".join(f"  steps.push({n});\n" for n in range(40))
    write(
        path,
        {
            "src/voucher.ts": "import { gift } from './gift';\n"
            f"export function redeem(code: string) {{\n{filler}  if (code.length > 12) throw new Error('voucher expired');\n{filler}}}\n",
            "src/voucher.test.ts": "import { redeem } from './voucher';\nit('works', () => redeem('a'));\n",
            "src/till.ts": "import { redeem } from './voucher';\nexport const pay = () => redeem('b');\n",
            "src/gift.ts": "export const gift = 1;\n",
        },
        "First",
    )
    first = context.ask(str(path), "say when the voucher expired")["files"][0]
    assert first["path"] == "src/voucher.ts" and first["tests"] == ["src/voucher.test.ts"]
    assert "src/till.ts" in first["users"]
    (one,) = first["code"]
    assert (one["in"], one["line"], one["end"]) == ("redeem", 2, 84)
    shown = [n for n, _ in one["lines"]]  # of a long function: how it starts, and a part with the line that says it
    assert shown[0] == 2 and 43 in shown and len(shown) < 45
    assert first["best"][0] == 43


def test_of_the_files_further_down_it_shows_one_line(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(meaning, "ready", lambda: False)
    path = tmp_path / "many"
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    write(path, {f"src/part{n}.ts": f"export const lamp{n} = 'lamp';\n" for n in range(13)}, "First")
    got = context.ask(str(path), "a lamp that can be dimmed")["files"]
    assert len(got) == 13 and [("code" in f) for f in got] == [True] * len(context.SHOWN) + [False] * 3
    assert all(f["best"] == [1, f"export const {f['path'][4:-3].replace('part', 'lamp')} = 'lamp';"] for f in got)


def test_what_comes_after_the_list_is_named_by_folder(tmp_path, monkeypatch, capsys):
    """An agent that got a list which ends too soon named fewer files, and did not look further."""
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(meaning, "ready", lambda: False)
    path = tmp_path / "many"
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    lamps = {f"{d}/part{n:02}.ts": f"export const lamp{n} = 'lamp';\n" for d in ("src/a", "src/b") for n in range(15)}
    write(path, lamps | {"lamp.ts": "export const other = 1;\n"}, "Lamps")
    got = context.ask(str(path), "a lamp that can be dimmed", most=4)
    said = [f["path"] for f in got["files"]] + got["also"]
    assert len(got["files"]) == 4 and len(got["also"]) == context.ALSO and len(set(said)) == 4 + context.ALSO
    assert main(["context", "a lamp that can be dimmed", "--in", str(path), "--most", "4"]) == 0
    tail = capsys.readouterr().out.split("LESS LIKELY, by folder\n")[1].split("\n\n")[0].strip().split("\n")
    named = [f"{line.strip().split(': ')[0]}/{x}" for line in tail for x in line.split(": ")[1].split(", ")]
    assert sorted(named) == sorted(got["also"]) and len(tail) == 2
    assert context.ask(str(path), "a lamp that can be dimmed", most=40)["also"] == []


def test_it_does_not_claim_that_an_earlier_change_is_still_there(garden, capsys):
    write(garden, {"src/theme.ts": "export const dark = true;\n"}, "Add a dark mode to the theme")
    write(garden, {"src/theme.ts": "export const light = true;\n"}, "Take the dark mode out of the theme")
    assert main(["context", "Add a dark mode to the theme", "--in", str(garden)]) == 0
    head = next(x for x in capsys.readouterr().out.split("\n") if x.startswith("CHANGES LIKE THIS ONE"))
    assert "Look whether" in head and "is there already" not in head


def test_more_files_that_nothing_speaks_for_than_it_shows(garden):
    """Files that only once changed along are passed over, however many there are, and the ones behind them are still told."""
    write(garden, {f"src/odd{n}.ts": f"export const q{n} = {n};\n" for n in range(60)}, "Many")
    place = context.Place(str(garden))
    odd = [(place.at[f"src/odd{n}.ts"], 99.0) for n in range(60)]
    last = [(place.at[p], 1.0) for p in ("src/beds.ts",)]
    place.rank("water a bed")
    place.rank, place.like = lambda question: odd + last, {}
    assert [f["path"] for f in context.answer(place, "water a bed", 2)["files"]] == ["src/beds.ts"]


def test_code_with_tabs_can_be_read():
    assert context._line("\tif (a) {\t// so") == "  if (a) {  // so"


def test_one_long_line_takes_no_time():
    start = time.monotonic()
    context._outer(["a(" + "){" * 40_000 + "x", "    hit"], 2)
    assert time.monotonic() - start < 2
