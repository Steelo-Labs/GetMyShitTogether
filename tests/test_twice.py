"""The same job, done twice in other code. All code here is made up."""

import time
from collections import defaultdict

import pytest
from made import run, write

from gmst import before, cli, done, first, job, meaning, twice, work

np = pytest.importorskip("numpy")
model = pytest.mark.skipif(not meaning.ready(), reason="the language model is not here: python packaging/model.py")


def thing(path, name, parts, means=(1, 0), kind="function", role="product", line=1, long=9):
    row = np.zeros(meaning.SIZE)
    row[: len(means)] = means
    return {
        "path": path,
        "name": name,
        "kind": kind,
        "role": role,
        "line": line,
        "end": line + long,
        "words": {"parts": parts},
    }, row / np.linalg.norm(row)


def body(e):
    """Its code: it works with each of its words."""
    does = [f"  {w}({w}Now);" for w in e["words"]["parts"].split()]
    lines = [f"function {e['name'].rpartition('.')[2]}(now) {{", *does]
    if "inside" in e:
        lines.insert(1, e["inside"])
    return [*lines, *[""] * (e["end"] - e["line"] - len(lines)), "}"]


def pairs(*things, products=True, only=None):
    rows = np.array([r for _, r in things])
    more = [
        thing(f"src/{w}.ts", f"{w}Thing", f"{w}Pot {w}Tin {w}Box", (0, 0, 1))[0]
        for w in ("red", "blue", "green", "pink", "grey", "black")
    ]  # a word is only rare among others
    look = {
        "items": [e for e, _ in things] + more,
        "rows": meaning.pack(meaning.small(np.vstack([rows, np.eye(len(more), meaning.SIZE, 9)]))),
    }
    files = defaultdict(dict)
    for e in look["items"]:
        files[e["path"]] |= dict(enumerate(body(e), e["line"])) | {e["line"] - 1: e.get("above", "")}

    def read(_, paths):
        return ("\n".join(files[p].get(n, "") for n in range(1, max(files[p]) + 1)) for p in paths)

    return [tuple(e["name"] for _, e in p["items"]) for p in twice.find([look], read, products, only=only)]


WATER = "plants litres pump valve pressure"


def test_the_same_job_under_another_name():
    assert pairs(thing("a.ts", "waterPlants", WATER), thing("b.py", "water_the_plants", WATER)) == [
        ("waterPlants", "water_the_plants")
    ]


def test_only_pairs_with_one_of_these_in_it():
    fence = "brush colour coat planks varnish"
    some = [
        thing("a.ts", "waterPlants", WATER),
        thing("b.py", "water_the_plants", WATER),
        thing("c.ts", "paintFence", fence, (0, 1)),
        thing("d.py", "paint_the_fence", fence, (0, 1)),
    ]
    wet, painted = ("waterPlants", "water_the_plants"), ("paintFence", "paint_the_fence")
    assert sorted(pairs(*some)) == sorted([wet, painted])
    assert pairs(*some, only={("d.py", "paint_the_fence")}) == [painted[::-1]]


@pytest.mark.parametrize(
    "one, two",
    [
        (
            thing("a.ts", "waterPlants", WATER),
            thing("a.ts", "waterPlantsAgain", WATER, line=40),
        ),  # one file: its author knew
        (thing("a.ts", "startPlants", WATER), thing("b.ts", "stopPlants", WATER)),  # the other way round
        (thing("a.ts", "plants", WATER), thing("b.ts", "registerPlants", WATER)),  # puts it on a list
        (thing("a.ts", "waterPlants", WATER), thing("b.ts", "waterAllPlants", WATER + " waterPlants")),  # hands it on
        (thing("a.sh", "water_plants", WATER), thing("b.ps1", "Water-Plants", WATER)),  # one for each system
        (
            thing("web/a.ts", "waterPlants", WATER + " fetch"),
            thing("server/b.py", "water_plants", WATER),
        ),  # one asks, the other answers
        (
            thing("a.ts", "waterPlants", WATER),
            thing("b.ts", "waterPlants", "tax invoice ledger customer"),
        ),  # only the name
        (thing("a.ts", "waterPlants", WATER), thing("b.ts", "waterPlants", WATER, (0, 1))),  # means something else
        (thing("a.ts", "waterPlants", WATER), thing("b.ts", "waterPlants", WATER, long=2)),  # too short to matter
        (thing("ui/bed.tsx", "waterPlants", WATER), thing("ui/bed.ios.tsx", "waterPlants", WATER)),
        (thing("a.ts", "rowsToBeds", WATER), thing("b.ts", "bedsToRows", WATER)),  # there and back
        (thing("rows-to-beds/a.ts", "waterPlants", WATER), thing("beds-to-rows/a.ts", "waterPlants", WATER)),
        (thing("a.ts", "getPlants", WATER), thing("b.ts", "closePlants", WATER)),
        (
            thing("a.py", "RoseBed.water_plants", WATER + " rose", kind="method"),
            thing("b.py", "FernBed.water_plants", WATER + " fern shade", kind="method"),
        ),  # each bed has to have it
        (
            thing("db/migrations/1.py", "add_plants", WATER),
            thing("db/migrations/2.py", "add_plants_again", WATER),
        ),  # it is done, and stays as it was
        (thing("a.ts", "waterPlants", WATER), thing("b.test.ts", "waterPlants", WATER, role="test")),
    ],
)
def test_what_is_no_second_one(one, two):
    assert not pairs(one, two)


def test_what_python_asks_for_by_name_is_no_second_one():
    a, b = (thing(p, "__getattr__", WATER) for p in ("a/beds.py", "b/shed.py"))
    assert not pairs(a, b)


@pytest.mark.parametrize(
    "says, found",
    [
        ("Deliberately duplicated from beds.water_plants: this file works alone.", 0),
        ("A copy of the one in beds.py, on purpose.", 0),
        ("Deliberately copies the list, as the caller changes it.", 1),
        ("Copied from beds.water_plants on purpose.", 0),
        ("Copied from beds.water_plants.", 1),
        ("Copies the beds on purpose, as the caller changes them.", 1),
    ],
)
@pytest.mark.parametrize("above", [True, False])
def test_a_copy_that_is_meant_to_be_one(says, found, above):
    one, two = thing("beds.py", "water_plants", WATER), thing("shed.py", "water_plants", WATER, line=2)
    two[0]["above" if above else "inside"] = f"# {says}"
    assert len(pairs(one, two)) == found


def test_its_own_first_line_does_not_name_the_other_one():
    e = {"path": "shed.py", "name": "water_plants", "line": 1, "end": 4}
    text = "@timed\ndef water_plants(now):\n    # Deliberately copies the list, as the caller changes it.\n    pump(list(now))\n"
    _, says = twice._code([(0, e)], [0], lambda _, paths: [text], lambda: False)
    assert "Deliberately" in says[0] and not twice._meant(says[0], {"path": "beds.py", "name": "water_plants"})


def test_a_part_that_each_plugin_has():
    other = ["pump valve", "ladder saw", "spade rake", "bucket hose", "fence gate"]
    assert not pairs(
        *(thing(f"plugins/{i}.py", "setup_plants", f"plants litres pressure {x} {x}s") for i, x in enumerate(other))
    )


def test_the_way_a_project_writes_its_pages_is_no_second_job():
    page = "title input result options group toolbar"
    house = [
        thing(f"pages/{i}.ts", f"{w}Page", f"{page} {w}", (0, 0, 0, 1))
        for i, w in enumerate("ant bee cat dog elk fox gnu hen ibis jay kea lynx mole newt owl".split())
    ]
    two = [thing("pages/a/x.ts", "rotateAll", page + " list"), thing("pages/b/y.ts", "rotateAll", page + " text")]
    rest = [
        thing(f"other/{i}.ts", f"other{i}", f"some{i} thing{i} more{i}", (0, 0, 0, 0, 1)) for i in range(300)
    ]  # there is more than pages
    assert not pairs(*two, *house, *rest) and pairs(*two, *house[:9], *rest)


def test_only_scripts_when_the_product_is_left_out():
    two = [thing(p, "waterPlants", WATER, role=r) for p, r in (("a.ts", "product"), ("b.ts", "tool"), ("c.ts", "tool"))]
    assert len(pairs(*two)) == 3 and len(pairs(*two, products=False)) == 1


def test_three_are_one_finding_when_each_goes_with_each():
    a, b, c, d = ([n, "x", 1, 9, 2] for n in range(4))
    got = twice.together([(2.2, a, b), (2.1, b, c), (2.0, a, c), (1.9, c, d)])
    assert [[p[0] for p in places] for places, _ in got] == [[0, 1, 2]]


# ---- from the look to the check ----

SIZE = '''"""How big something is."""


def format_size(count):
    """Says a number of bytes in words, such as 3.1 MB."""
    units = ["bytes", "KB", "MB", "GB"]
    step = 0
    while count >= 1024 and step < 3:
        count = count / 1024
        step += 1
    return f"{count:.1f} {units[step]}"


def rows_of(report):
    """The lines of a report, without what is empty."""
    lines = []
    for line in report.splitlines():
        if line.strip() and not line.startswith("#"):
            lines.append(line.split(";"))
    return lines
'''
BYTES = '''"""The table of files."""


def format_file_size(count):
    """A number of bytes in words, such as 3.1 MB."""
    units = ["bytes", "KB", "MB", "GB"]
    step = 0
    while step < 3 and count >= 1024:
        step, count = step + 1, count / 1024
    return f"{count:.1f} {units[step]}"


def as_table(cells, wide):
    """Text with a border, for the screen."""
    border = "+" + "-" * wide + "+"
    out = [border]
    for cell in cells:
        out.append("|" + str(cell).center(wide) + "|")
    return "\\n".join([*out, border])
'''


@pytest.fixture
def garden(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    path = tmp_path / "garden"
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    rest = {
        f"garden/{w}.py": f"def {w}_beds({w}s):\n    out = []\n    for {w} in {w}s:\n        out.append({w}.{w}_name)\n    return out\n\n\n{w}_beds([])\n"
        for w in ("rose", "tulip", "fern", "moss", "oak", "pine", "beech")
    }
    write(
        path,
        {
            "garden/report.py": SIZE + "\n\nprint(format_size(3))\n",
            "shed/table.py": BYTES + "\n\nprint(format_file_size(3))\n",
            **rest,
        },
        "x",
    )
    return path


@model
def test_from_the_look_to_the_check(garden, tmp_path, capsys):
    first.everything([{"path": str(garden), "version": "HEAD"}], True)
    [x] = work.load("found")["twice"]
    assert sorted(x["names"]) == ["format_file_size", "format_size"] and x["files"] == 2
    assert "twice" in [c["kind"] for c in first.code()["cards"]]
    assert cli.main(["code"]) == 0 and "IN OTHER CODE: 1" in capsys.readouterr().out
    assert cli.main(["job", "twice"]) == 0
    said = capsys.readouterr().out
    assert "garden/report.py:4-11" in said and "shed/table.py:4-10" in said and "Not the same job?" in said
    assert "def format_file_size(count):" in said and "def format_size(" in said  # both can be read right there
    one = job.pick(["twice"])
    write(garden, {"notes.md": "x\n"}, "notes")
    assert done.check(one, str(garden))["points"][0][0] is False
    write(
        garden,
        {
            "shed/table.py": '"""The table of files."""\nfrom garden.report import format_size\n\n\ndef format_file_size(count):\n    return format_size(count)\n\n\nprint(format_file_size(3))\n'
        },
        "one is enough",
    )
    assert done.check(one, str(garden))["points"][0][0] is True


@model
def test_what_has_to_stay_is_not_asked_again(garden):
    write(
        garden,
        {
            ".gmst.toml": '[[keep]]\nwhat = "shed/table.py:format_file_size"\nbecause = "Another program reads this one."\n'
        },
        "keep",
    )
    work.find([{"path": str(garden), "version": "HEAD"}], True)
    assert work.load("found")["twice"] == []


@model
def test_the_same_code_is_told_only_once(garden):
    write(garden, {"shed/table.py": SIZE.replace("The table", "x") + "\n\nprint(format_size(3))\n"}, "a copy")
    work.find([{"path": str(garden), "version": "HEAD"}], True)
    found = work.load("found")
    assert len(found["helpers"]) + len(found["same"]) == 1 and found["twice"] == []


def test_without_the_model_it_says_so(garden, monkeypatch, capsys):
    monkeypatch.setattr(meaning, "ready", lambda: False)
    work.find([{"path": str(garden), "version": "HEAD"}], True)
    assert work.load("found")["twice"] == [] and not work.asked(work.load("found"))
    assert cli.main(["code"]) == 0
    said = capsys.readouterr().out
    assert "were not looked for" in said and "IN OTHER CODE: 0" not in said
    with pytest.raises(ValueError, match="were not looked for"):
        job.pick(["twice"])


def test_a_look_of_an_older_version_did_not_ask(garden, capsys):
    work.find([{"path": str(garden), "version": "HEAD"}], True)
    old = work.load("found")
    del old["twice"], old["all"]["twice"]
    work.save("found", old)
    assert cli.main(["code"]) == 0 and "were not looked for" in capsys.readouterr().out


def places(*some, repos=("garden",)):
    """A finding, as the look keeps it: (repository, path, name) of each place, all of eight lines."""
    x = {"name": some[0][2].rpartition(".")[2], "places": [[i, name, 1, 8, 1.0] for i, (_, _, name) in enumerate(some)]}
    return {
        "kind": "twice",
        "repos": [{"path": r, "name": r} for r in repos],
        "files": {str(i): {"repo": r, "path": p, "ext": ".py", "role": "product"} for i, (r, p, _) in enumerate(some)},
    }, x


def state(job_, x, was, now, moved=None):
    """What the check says of it, for two versions of the same files."""

    class V:
        def __init__(self, files):
            self.files = files

        def text(self, path):
            return self.files[path]

    changed = sorted(p for p in {*was, *now} if was.get(p) != now.get(p))
    return done._one_is_enough(job_, x, job_["repos"][0], changed, V(was), V(now), moved or {})


ONE, TWO = SIZE.split("\n\n\n")[1].rstrip() + "\n", BYTES.split("\n\n\n")[1].rstrip() + "\n"


def in_class(name, text, called="format_size"):
    return f"class {name}:\n" + "".join(
        f"    {line}\n" for line in text.replace("format_file_size", called).rstrip().split("\n")
    )


def test_a_new_name_or_file_is_no_fix():
    was = {"a.py": ONE, "b.py": TWO}
    what = places((0, "a.py", "format_size"), (0, "b.py", "format_file_size"))
    assert state(*what, was, was)[0] is False
    ok, said = state(*what, was, {"a.py": ONE, "b.py": TWO.replace("format_file_size", "words_of")})
    assert ok is False and "b.py:words_of" in said
    assert state(*what, was, {"a.py": ONE, "c.py": TWO}, {"b.py": "c.py"})[0] is False
    assert (
        state(*what, was, {"a.py": ONE, "c.py": "import os\n\n\n" + TWO.replace("format_file_size", "words_of")})[0]
        is False
    )


def test_one_that_is_enough_is_a_fix_wherever_it_lives():
    was = {"a.py": ONE, "b.py": TWO}
    what = places((0, "a.py", "format_size"), (0, "b.py", "format_file_size"))
    assert state(*what, was, {"a.py": ONE})[0] is True
    assert state(*what, was, {"both.py": ONE.replace("format_size", "size")})[0] is True
    assert (
        state(*what, was, {"a.py": ONE, "b.py": "def format_file_size(count):\n    return format_size(count)\n"})[0]
        is True
    )


def test_two_classes_with_the_same_method_are_two():
    was = {
        "a.py": in_class("Report", ONE) + "\n\n" + in_class("Meter", ONE.replace("1024", "1000")),
        "b.py": in_class("Panel", TWO),
    }
    what = places((0, "a.py", "Meter.format_size"), (0, "b.py", "Panel.format_size"))
    assert state(*what, was, was)[0] is False
    assert state(*what, was, {"a.py": in_class("Report", ONE), "b.py": was["b.py"]})[0] is True


def test_what_is_in_another_repository_is_for_a_person_to_look_at():
    what = places((0, "a.py", "format_size"), (1, "b.py", "format_file_size"), repos=("garden", "shed"))
    ok, said = state(*what, {"a.py": ONE}, {"a.py": ONE, "notes.md": "x"})
    assert ok is None and "still here" in said and "shed" in said
    assert state(*what, {"a.py": ONE}, {})[0] is True


def test_each_finding_has_a_name_of_its_own_that_stays():
    d = {"repos": [{"path": "garden", "name": "garden"}], "files": [{"repo": 0, "path": p} for p in ("a.py", "b.py")]}
    one, two, turned = (
        {"name": "format_size", "places": [[0, a, 1, 9, 1], [1, b, 1, 9, 1]]}
        for a, b in (
            ("Report.format_size", "Table.format_size"),
            ("Meter.format_size", "Panel.format_size"),
            ("x", "y"),
        )
    )
    turned["places"] = one["places"][::-1]
    for kind in ("twice", "helpers"):
        assert job._of(kind, d, one)[0] == job._of(kind, d, turned)[0] != job._of(kind, d, two)[0]


@model
def test_a_file_of_decisions_that_is_broken_is_named(garden, capsys):
    write(garden, {".gmst.toml": "[[keep]\nwhat ="}, "broken")
    work.find([{"path": str(garden), "version": "HEAD"}], True)
    assert ".gmst.toml cannot be read" in work.load("found")["unread"][0]
    assert cli.main(["code"]) == 0 and ".gmst.toml cannot be read" in capsys.readouterr().out


def test_a_crowd_that_is_much_alike_takes_no_time():
    many = [thing(f"pages/{i}.ts", f"rosePage{i:04}x", WATER) for i in range(1500)]
    start = time.monotonic()
    assert pairs(*many) == []
    assert time.monotonic() - start < 20


def test_a_file_that_hands_nothing_on_is_read(garden):
    write(
        garden,
        {"web/empty.ts": "export {};\n", "web/one.ts": "export {}\nexport function water() {\n  return 1;\n}\n"},
        "x",
    )
    assert any(e["name"] == "water" for e in before.look(str(garden))["items"])


def test_which_folders_are_a_program_by_themselves():
    texts = {
        "shop/Dockerfile": "FROM x\nCOPY --chown=a:b till.py ./\nCOPY --from=y /a /b\n",  # its own
        "barn/Dockerfile": "COPY barn/hay.py .\nCOPY shared shared\n",  # built from the top
        "yard/Dockerfile": "COPY . .\n",  # it does not say
        "pond/Dockerfile.dev": 'COPY ["fish.py", "."]\nADD fish.py shared /app/\n',  # both
        "Dockerfile": "COPY shop/till.py .\n",
        "api/Dockerfile": "COPY package.json ./\nCOPY . .\n",  # both have one, so it does not say
        "till/Dockerfile": "COPY a.py \\\n  shared ./\n",  # from the top, on the second line
    }
    files = [*texts, "shop/till.py", "shop/web/a.py", "barn/hay.py", "shared/a.py", "yard/a.py", "pond/fish.py"]
    files += ["package.json", "api/package.json", "till/a.py"]
    alone = twice.built(files, texts.__getitem__)
    assert alone == {"shop"}
    assert [twice.program(p, alone) for p in ("shop/web/a.py", "shared/a.py", "shopping/a.py")] == ["shop", "", ""]


@model
def test_two_programs_that_are_built_apart_only_keep_in_step(garden, capsys):
    write(garden, {"shed/Dockerfile": "FROM python\nCOPY table.py .\n"}, "its own image")
    first.everything([{"path": str(garden), "version": "HEAD"}], True)
    found = work.load("found")
    assert not found["twice"] and found["all"]["twice"] == 0
    assert [sorted(x["names"]) for x in found["apart"]] == [["format_file_size", "format_size"]]
    assert cli.main(["code"]) == 0
    said = capsys.readouterr().out
    assert "IN OTHER CODE: 0" in said and "BUILT APART: 1" in said and "shed/table.py:4-10" in said


def test_of_three_places_the_two_in_one_program_can_still_share():
    paths = ["shop/a.py", "shop/b.py", "barn/c.py"]
    files = [{"path": p, "repo": 0, "used": {}} for p in paths]
    places = [[i, "size", 1, 9, 0.9] for i in range(3)]
    got = work._split(places, 0.9, files, [{"barn"}])
    assert [(sorted(p[0] for p in x["places"]), x["apart"]) for x in got] == [([0, 2], True), ([0, 1], False)]
