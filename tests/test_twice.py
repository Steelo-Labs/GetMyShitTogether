"""The same job, done twice in other code. All code here is made up."""

import subprocess

import pytest

from gmst import before, cli, done, first, job, meaning, twice, work

np = pytest.importorskip("numpy")
model = pytest.mark.skipif(not meaning.ready(), reason="the language model is not here: python packaging/model.py")
GIT = ["git", "-c", "user.name=a", "-c", "user.email=a@b.c", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]


def thing(path, name, parts, means=(1, 0), kind="function", role="product", line=1, long=9):
    row = np.zeros(meaning.SIZE)
    row[:len(means)] = means
    return {"path": path, "name": name, "kind": kind, "role": role, "line": line, "end": line + long, "words": {"parts": parts}}, row / np.linalg.norm(row)


def pairs(*things, products=True):
    rows = np.array([r for _, r in things])
    more = [thing(f"src/{w}.ts", f"{w}Thing", f"{w}Pot {w}Tin {w}Box", (0, 0, 1))[0] for w in ("red", "blue", "green", "pink", "grey", "black")]  # a word is only rare among others
    look = {"items": [e for e, _ in things] + more, "rows": meaning.pack(meaning.small(np.vstack([rows, np.eye(len(more), meaning.SIZE, 9)])))}
    return [tuple(e["name"] for _, e in p["items"]) for p in twice.find([look], products)]


WATER = "plants litres pump valve pressure"


def test_the_same_job_under_another_name():
    assert pairs(thing("a.ts", "waterPlants", WATER), thing("b.py", "water_the_plants", WATER)) == [("waterPlants", "water_the_plants")]


@pytest.mark.parametrize("one, two", [
    (thing("a.ts", "waterPlants", WATER), thing("a.ts", "waterPlantsAgain", WATER, line=40)),                          # one file: its author knew
    (thing("a.ts", "startPlants", WATER), thing("b.ts", "stopPlants", WATER)),                                         # the other way round
    (thing("a.ts", "plants", WATER), thing("b.ts", "registerPlants", WATER)),                                          # puts it on a list
    (thing("a.ts", "waterPlants", WATER), thing("b.ts", "waterAllPlants", WATER + " waterPlants")),                    # hands it on
    (thing("a.sh", "water_plants", WATER), thing("b.ps1", "Water-Plants", WATER)),                                     # one for each system
    (thing("web/a.ts", "waterPlants", WATER + " fetch"), thing("server/b.py", "water_plants", WATER)),                 # one asks, the other answers
    (thing("a.ts", "waterPlants", WATER), thing("b.ts", "waterPlants", "tax invoice ledger customer")),                # only the name
    (thing("a.ts", "waterPlants", WATER), thing("b.ts", "waterPlants", WATER, (0, 1))),                                # means something else
    (thing("a.ts", "waterPlants", WATER), thing("b.ts", "waterPlants", WATER, long=2)),                                # too short to matter
    (thing("ui/bed.tsx", "waterPlants", WATER), thing("ui/bed.ios.tsx", "waterPlants", WATER)),
    (thing("a.ts", "rowsToBeds", WATER), thing("b.ts", "bedsToRows", WATER)),                                          # there and back
    (thing("rows-to-beds/a.ts", "waterPlants", WATER), thing("beds-to-rows/a.ts", "waterPlants", WATER)),
    (thing("a.ts", "getPlants", WATER), thing("b.ts", "closePlants", WATER)),
    (thing("a.py", "RoseBed.water_plants", WATER + " rose", kind="method"), thing("b.py", "FernBed.water_plants", WATER + " fern shade", kind="method")),  # each bed has to have it
    (thing("db/migrations/1.py", "add_plants", WATER), thing("db/migrations/2.py", "add_plants_again", WATER)),        # it is done, and stays as it was
    (thing("a.ts", "waterPlants", WATER), thing("b.test.ts", "waterPlants", WATER, role="test"))])
def test_what_is_no_second_one(one, two):
    assert not pairs(one, two)


def test_a_part_that_each_plugin_has():
    other = ["pump valve", "ladder saw", "spade rake", "bucket hose", "fence gate"]
    assert not pairs(*(thing(f"plugins/{i}.py", "setup_plants", f"plants litres pressure {x} {x}s") for i, x in enumerate(other)))


def test_the_way_a_project_writes_its_pages_is_no_second_job():
    page = "title input result options group toolbar"
    house = [thing(f"pages/{i}.ts", f"{w}Page", f"{page} {w}", (0, 0, 0, 1)) for i, w in enumerate("ant bee cat dog elk fox gnu hen ibis jay kea lynx mole newt owl".split())]
    two = [thing("pages/a/x.ts", "Rotate", page + " list"), thing("pages/b/x.ts", "Rotate", page + " text")]
    rest = [thing(f"other/{i}.ts", f"other{i}", f"some{i} thing{i} more{i}", (0, 0, 0, 0, 1)) for i in range(300)]  # there is more than pages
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
    if count < 1024:
        return f"{count} bytes"
    for units, step in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if count >= step:
            return "%.1f %s" % (count / step, units)


def as_table(cells, wide):
    """Text with a border, for the screen."""
    border = "+" + "-" * wide + "+"
    out = [border]
    for cell in cells:
        out.append("|" + str(cell).center(wide) + "|")
    return "\\n".join([*out, border])
'''


def run(path, *words):
    return subprocess.run([*GIT, *words], cwd=path, check=True, capture_output=True, text=True).stdout


def write(path, files, said):
    for name, text in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_bytes(text.encode())
    run(path, "add", "-A")
    run(path, "commit", "-qm", said)


@pytest.fixture
def garden(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    path = tmp_path / "garden"
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    rest = {f"garden/{w}.py": f"def {w}_beds({w}s):\n    out = []\n    for {w} in {w}s:\n        out.append({w}.{w}_name)\n    return out\n\n\n{w}_beds([])\n" for w in ("rose", "tulip", "fern", "moss", "oak", "pine", "beech")}
    write(path, {"garden/report.py": SIZE + "\n\nprint(format_size(3))\n", "garden/table.py": BYTES + "\n\nprint(format_file_size(3))\n", **rest}, "x")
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
    assert "garden/report.py:4-11" in said and "garden/table.py:4-10" in said and "Not the same job?" in said
    one = job.pick(["twice"])
    write(garden, {"notes.md": "x\n"}, "notes")
    assert done.check(one, str(garden))["points"][0] == [False, "`format_size`: done in 2 places before, and in 2 now"] or done.check(one, str(garden))["points"][0][0] is False
    write(garden, {"garden/table.py": '"""The table of files."""\nfrom garden.report import format_size\n\n\ndef format_file_size(count):\n    return format_size(count)\n\n\nprint(format_file_size(3))\n'}, "one is enough")
    assert done.check(one, str(garden))["points"][0][0] is True


@model
def test_what_has_to_stay_is_not_asked_again(garden):
    write(garden, {".gmst.toml": '[[keep]]\nwhat = "garden/table.py:format_file_size"\nbecause = "Another program reads this one."\n'}, "keep")
    work.find([{"path": str(garden), "version": "HEAD"}], True)
    assert work.load("found")["twice"] == []


@model
def test_the_same_code_is_told_only_once(garden):
    write(garden, {"garden/table.py": SIZE.replace("The table", "x") + "\n\nprint(format_size(3))\n"}, "a copy")
    work.find([{"path": str(garden), "version": "HEAD"}], True)
    found = work.load("found")
    assert len(found["helpers"]) + len(found["same"]) == 1 and found["twice"] == []


def test_without_the_model_it_says_so(garden, monkeypatch, capsys):
    monkeypatch.setattr(meaning, "ready", lambda: False)
    work.find([{"path": str(garden), "version": "HEAD"}], True)
    assert work.load("found")["twice"] == []
    assert cli.main(["code"]) == 0 and "needs the language model" in capsys.readouterr().out


def test_a_file_that_hands_nothing_on_is_read(garden):
    write(garden, {"web/empty.ts": "export {};\n", "web/one.ts": "export {}\nexport function water() {\n  return 1;\n}\n"}, "x")
    assert any(e["name"] == "water" for e in before.look(str(garden))["items"])
