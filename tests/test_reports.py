"""What other checks found, and the plan. All reports and repositories here are made up."""

import json
import time

import pytest
from test_debt import look, repo  # noqa: F401
from test_server import page  # noqa: F401
from test_work import Repo

from gmst import cli, reports, steps, tools, work

ESLINT = [
    {
        "filePath": "/home/runner/work/garden/garden/app/src/beds.ts",
        "source": "…",
        "messages": [
            {"ruleId": "no-mud", "severity": 2, "message": "No mud here.", "line": 3},
            {"ruleId": "no-mud", "severity": 2, "message": "No mud here.", "line": 9},
            {"ruleId": "tidy", "severity": 1, "message": "Rake it.", "line": 4},
        ],
    },
    {"filePath": "/home/runner/work/garden/garden/app/src/pots.ts", "messages": []},
]
SARIF = {
    "runs": [
        {
            "tool": {"driver": {"name": "Mole", "rules": [{"id": "hole", "defaultConfiguration": {"level": "error"}}]}},
            "versionControlProvenance": [{"revisionId": "abc"}],
            "results": [
                {
                    "ruleId": "hole",
                    "message": {"text": "A hole"},
                    "locations": [
                        {
                            "physicalLocation": {
                                "artifactLocation": {"uri": "src/my%20beds.ts"},
                                "region": {"startLine": 7},
                            }
                        }
                    ],
                },
                {"ruleId": "hole", "suppressions": [{"kind": "inSource"}], "message": {}},
            ],
        }
    ]
}


@pytest.mark.parametrize(
    "text, tool, found",
    [
        (
            json.dumps(ESLINT),
            "ESLint",
            [
                (ESLINT[0]["filePath"], 3, "no-mud", "error", "No mud here."),
                (ESLINT[0]["filePath"], 9, "no-mud", "error", "No mud here."),
                (ESLINT[0]["filePath"], 4, "tidy", "warning", "Rake it."),
            ],
        ),
        (json.dumps(SARIF), "Mole", [("src/my beds.ts", 7, "hole", "error", "A hole")]),
        (
            "src/beds.ts(3,5): error TS2322: Mud is no soil.\n  More about it.\n",
            "TypeScript",
            [("src/beds.ts", 3, "TS2322", "error", "Mud is no soil.")],
        ),
        ("src/beds.ts:3:5 - error TS2322: Mud.\n", "TypeScript", [("src/beds.ts", 3, "TS2322", "error", "Mud.")]),
        (
            "Analyzing garden...\n\n  error • Mud is no soil • lib/beds.dart:3:5 • wrong_soil\n   info - lib/pots.dart:4:1 - Rake it - tidy\n",
            "Dart",
            [("lib/beds.dart", 3, "wrong_soil", "error", "Mud is no soil")],
        ),
        ("   info - lib/pots.dart:4:1 - Rake it. - tidy\n", "Dart", [("lib/pots.dart", 4, "tidy", "note", "Rake it.")]),
        (
            "WARNING|STATIC_WARNING|MUD|C:\\garden\\lib\\beds.dart|3|5|2|Mud.\n",
            "Dart",
            [("C:\\garden\\lib\\beds.dart", 3, "MUD", "warning", "Mud.")],
        ),
        (
            json.dumps(
                {
                    "version": 1,
                    "diagnostics": [
                        {
                            "code": "mud",
                            "severity": "INFO",
                            "location": {"file": "lib/a.dart", "range": {"start": {"line": 2}}},
                            "problemMessage": "Mud.",
                        }
                    ],
                }
            ),
            "Dart",
            [("lib/a.dart", 2, "mud", "note", "Mud.")],
        ),
        ("Analyzing...\nNo issues found! (ran in 3s)\n", "Dart", []),
        (
            json.dumps(
                {
                    "errors": [],
                    "results": [
                        {
                            "check_id": "a.b.hole",
                            "path": "a.py",
                            "start": {"line": 1},
                            "extra": {"severity": "ERROR", "message": "Hole."},
                        }
                    ],
                }
            ),
            "Semgrep",
            [("a.py", 1, "hole", "error", "Hole.")],
        ),
        (
            json.dumps(
                {
                    "files": ["old.ts"],
                    "issues": [
                        {
                            "file": "a.ts",
                            "exports": [{"name": "mow", "line": 4}],
                            "duplicates": [[{"name": "b"}]],
                            "owners": [],
                        }
                    ],
                }
            ),
            "Knip",
            [
                ("old.ts", 0, "files", "warning", "Nothing brings this file in"),
                ("a.ts", 4, "exports", "warning", "mow"),
                ("a.ts", 0, "duplicates", "warning", "b"),
            ],
        ),
        (
            json.dumps([{"filename": "a.py", "code": "F401", "location": {"row": 2}, "message": "Not used."}]),
            "Ruff",
            [("a.py", 2, "F401", "warning", "Not used.")],
        ),
        ("a.py:3: error: Mud.  [soil]\nFound 1 error\n", "mypy", [("a.py", 3, "soil", "error", "Mud.")]),
    ],
)
def test_reads_a_report(text, tool, found):
    got = reports.parse(text)
    assert got[0] == tool and got[1] == found


def test_tests_that_notice_nothing():
    at = lambda n: {"start": {"line": n}}  # noqa: E731
    tool, found, more = reports.parse(
        json.dumps(
            {
                "schemaVersion": "1",
                "files": {
                    "a.ts": {
                        "mutants": [
                            {"status": "Killed"},
                            {"status": "Timeout"},
                            {"status": "Survived", "mutatorName": "Math", "location": at(3)},
                            {"status": "NoCoverage", "mutatorName": "Text", "location": at(5)},
                            {"status": "Ignored"},
                        ]
                    }
                },
            }
        )
    )
    assert (tool, more["score"]) == ("Stryker", 50) and [(x[1], x[2], x[3]) for x in found] == [
        (3, "Math", "warning"),
        (5, "Text", "note"),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "hello",
        "[]",
        "{}",
        "[1]",
        '{"runs": 1}',
        '{"diagnostics": [1]}',
        '{"files": 1, "schemaVersion": 1}',
        '{"issues": [1]}',
        '[{"filePath": 1, "messages": 2}]',
        "[" * 100_000,
        '{"results": [{}], "errors": []}',
    ],
)
def test_what_is_no_report_is_said(text, repo):
    repo.write({"a.ts": "a();\n"})
    with pytest.raises(ValueError):
        reports.add("x.json", text.encode(), 1, [{"path": str(repo.root), "version": "HEAD"}], str)


def test_finds_the_repository_by_its_files(repo, tmp_path):
    shop = Repo(tmp_path / "shop")
    shop.write({"src/index.ts": "a();\n"})
    repo.write({"app/src/beds.ts": "a();\n", "app/src/pots.ts": "b();\n", "src/index.ts": "a();\n"})
    both = [{"path": str(r.root), "version": "HEAD"} for r in (shop, repo)]
    got = reports.add("C:\\x\\eslint.json", json.dumps(ESLINT).encode("utf-16"), 5, both, str)
    assert got["repo"] == str(repo.root) and got["count"] == {"error": 2, "warning": 1} and got["file"] == "eslint.json"
    assert (
        got["rules"][0]["where"] == [["app/src/beds.ts", 3], ["app/src/beds.ts", 9]] and got["rules"][0]["files"] == 1
    )
    old = json.loads(json.dumps(ESLINT).replace("pots.ts", "gone.ts"))
    old[1]["messages"] = [{"ruleId": "x", "severity": 1, "message": "", "line": 1}]
    assert reports.add("eslint.json", json.dumps(old).encode(), 6, both, str)["gone"] == 1
    assert len(work.load("reports")) == 1  # the newer one of the same name takes its place
    with pytest.raises(ValueError, match="none of your repositories"):
        reports.add("a.txt", b"zoo/lion.ts(1,1): error TS1: Roar.", 5, both, str)


def test_a_report_that_found_nothing(repo, tmp_path):
    shop = Repo(tmp_path / "shop")
    for r in (repo, shop):
        r.write({"a.ts": "a();\n"})
    both, clean = (
        [{"path": str(r.root), "version": "HEAD"} for r in (shop, repo)],
        b"Files:            12\nTotal time:     0.50s\n",
    )
    with pytest.raises(ValueError, match="which repository"):
        reports.add("tsc.txt", clean, 5, both, str)
    assert reports.add("tsc.txt", clean, 5, both, str, [{"repo": 1, "tool": "TypeScript"}])["repo"] == str(repo.root)
    got = reports.add("tsc.txt", clean, 5, both, str, [], str(shop.root))
    assert got["repo"] == str(shop.root) and got["count"] == {}
    for how in (
        {"executionSuccessful": False},
        {"executionSuccessful": True, "toolExecutionNotifications": [{"level": "error"}]},
    ):
        with pytest.raises(ValueError, match="could not look at everything"):  # that is not the same as nothing found
            reports.add(
                "a.sarif",
                json.dumps(
                    {"runs": [{"tool": {"driver": {"name": "Mole"}}, "invocations": [how], "results": []}]}
                ).encode(),
                5,
                both,
                str,
            )


@pytest.mark.parametrize(
    "text",
    [
        '{"runs": []}',
        '{"results": [], "errors": [{"level": "warn", "message": "Timeout"}]}',
        "error TS18003: No inputs were found in config file.\nFiles:   0\nTotal time:  0.1s\n",
    ],
)
def test_nothing_found_is_only_said_when_it_is_known(repo, text):
    repo.write({"a.ts": "a();\n"})
    with pytest.raises(ValueError, match="could not look at everything"):
        reports.add("x.json", text.encode(), 5, [{"path": str(repo.root), "version": "HEAD"}], str)


def test_a_report_with_something_and_an_error_says_both():
    got = reports.parse(
        json.dumps(
            {
                "errors": [{"level": "error"}],
                "results": [
                    {
                        "check_id": "hole",
                        "path": "a.py",
                        "start": {"line": 1},
                        "extra": {"severity": "ERROR", "message": "Hole."},
                    }
                ],
            }
        )
    )
    assert got[2] == {"partial": True} and "could not look at everything" in steps.said(
        {"count": {"error": 1}, "at": 5, "old": False, "partial": True}
    )


def test_the_repository_that_a_person_chose_counts(repo, tmp_path):
    shop = Repo(tmp_path / "shop")
    for r in (repo, shop):
        r.write({"src/index.ts": "a();\n"})
    shop.write({"src/till.ts": "a();\n"})
    both = [{"path": str(r.root), "version": "HEAD"} for r in (repo, shop)]
    text = b"src/index.ts(1,1): error TS1: Mud.\n"
    assert [reports.add("tsc.txt", text, 5, both, str, [], str(r.root))["repo"] for r in (repo, shop)] == [
        str(repo.root),
        str(shop.root),
    ]
    with pytest.raises(ValueError, match="not in garden"):
        reports.add("tsc.txt", b"src/till.ts(1,1): error TS1: Mud.\n", 5, both, str, [], str(repo.root))


def test_ruff_that_found_nothing(repo):
    repo.write({"a.py": "a()\n"})
    one = [{"path": str(repo.root), "version": "HEAD"}]
    assert reports.add("ruff.json", b"[]", 5, one, str, [{"repo": 0, "tool": "Ruff"}])["count"] == {}
    with pytest.raises(ValueError, match="not a report"):
        reports.add("some.json", b"[]", 5, one, str)


@pytest.mark.parametrize(
    "text",
    [
        '[{"filePath": 1, "messages": [{"message": "a"}]}]',
        '[{"filename": "a.py", "code": 1, "message": 2, "location": {"row": 1e999}}]',
    ],
)
def test_odd_values_are_no_report(text, repo):
    repo.write({"a.py": "a()\n"})
    with pytest.raises(ValueError, match="not a report"):
        reports.add("some.json", text.encode(), 5, [{"path": str(repo.root), "version": "HEAD"}], str)


def test_odd_reports_take_no_time():
    began = time.time()
    for text in ("\n" * 40_000, " " * 40_000, "error - " * 9_000, "a.ts(" * 9_000):
        reports.parse(text)
    assert time.time() - began < 5


def test_a_key_in_a_report_is_not_kept(repo):
    repo.write({"a.ts": "a();\n"})
    reports.add(
        "tsc.txt",
        b"a.ts(1,1): error TS1: password=hunter2secret9 is no number.",
        5,
        [{"path": str(repo.root), "version": "HEAD"}],
        tools.hush,
    )
    assert "hunter2" not in json.dumps(work.load("reports"))


def test_what_the_code_allows_is_said(repo):
    repo.write({"src/my beds.ts": "a();\n"})
    got = reports.add("mole.sarif", json.dumps(SARIF).encode(), 5, [{"path": str(repo.root), "version": "HEAD"}], str)
    quiet = {
        "runs": [
            {
                "tool": {"driver": {"name": "Mole"}},
                "results": [SARIF["runs"][0]["results"][0] | {"suppressions": [{"kind": "inSource"}]}],
            }
        ]
    }
    shop = Repo(repo.root.parent / "shop")
    shop.write({"b.ts": "b();\n"})
    only = reports.add(
        "quiet.sarif",
        json.dumps(quiet).encode(),
        5,
        [{"path": str(r.root), "version": "HEAD"} for r in (shop, repo)],
        str,
    )
    assert only["repo"] == str(repo.root) and only["allowed"] == 1  # what is allowed still says where it looked
    assert got["count"] == {"error": 1} and "1 error, 1 allowed in the code" in steps.said(got | {"old": False})


def test_which_checks_are_set_up():
    got = reports.setups(
        [
            "app/eslint.config.mjs",
            "app/web/.eslintrc.json",
            "app/tsconfig.json",
            "node_modules/x/tsconfig.json",
            "tsconfig.base.json",
        ],
        {"py/pyproject.toml": "[tool.ruff]\n", "app/.semgrep/a.yml": "rules:\n", ".semgrep/other.yml": "name: x\n"},
    )
    assert [(x["tool"], x["folder"]) for x in got] == [
        ("ESLint", "app"),
        ("Ruff", "py"),
        ("Semgrep", ""),
        ("TypeScript", "app"),
    ] and "--config app/.semgrep/a.yml " in got[2]["run"]


# ---- the plan ----

GARDEN = {
    "package.json": '{"main": "src/index.ts"}',
    "tsconfig.json": "{}",
    "src/index.ts": "import { water } from './beds';\nwater();\n",
    "src/beds.ts": "export function water() {\n  try { hose(); } catch (e) {}\n}\nexport function mow() {}\nfunction hose() {}\n",
    "src/old.ts": "export const old: any = 1;\n",
    "tests/beds.test.ts": "it.only('waters', f);\nit.skip('mows', f);\n",
}


def test_the_plan(repo, capsys, tmp_path):
    repo.write(GARDEN)
    d = look(repo)
    assert (d["count"]["silent"], d["count"]["unused"], d["count"]["loose"]) == (1, 2, 1)
    given = reports.shown(d)
    assert given["here"] == [] and [x["tool"] for x in given["missing"]] == ["TypeScript"]
    [plan] = steps.make(d, given)
    assert [(s["stage"], s["kind"]) for s in plan["steps"]] == [
        (0, "off"),
        (0, "silent"),
        (1, "unused"),
        (1, "unused"),
        (1, "off"),
        (2, "loose"),
    ]
    assert plan["steps"][1]["where"] == [["src/beds.ts", 2, "1 place: nothing is done about it"]]
    (tmp_path / "tsc-report.txt").write_text("src/beds.ts(2,3): error TS1: Mud <b>.\n")
    assert cli.main(["debt", "--report", str(tmp_path), "--plan"]) == 0
    text = capsys.readouterr().out
    assert (
        "- [ ] **Look at the 1 error that TypeScript found.**" in text
        and "  - `src/beds.ts:4`: `mow, 1 line`" in text
        and "older than" not in text
    )
    assert cli.main(["debt", "--page"]) == 0
    html = capsys.readouterr().out
    assert "Mud &lt;b&gt;" in html and "<b>." not in html and "http" not in html and "src/old.ts" in html
    assert cli.main(["debt"]) == 0
    assert "START HERE" in (out := capsys.readouterr().out) and "TYPESCRIPT" in out


def test_nothing_to_do(repo, capsys):
    repo.write({"readme.md": "Hello.\n"})
    d = look(repo)
    assert steps.make(d, reports.shown(d))[0]["steps"] == [] and "Nothing to do" in steps.text(
        d, steps.make(d, reports.shown(d))
    )
    assert cli.main(["debt"]) == 0 and "Nothing to point out" in capsys.readouterr().out


def test_a_report_counts_when_there_is_nothing_else(repo, capsys, tmp_path):
    repo.write({"a.go": "package a\n"})
    look(repo)
    (tmp_path / "a.sarif").write_text(json.dumps(SARIF).replace("src/my%20beds.ts", "a.go"))
    assert cli.main(["debt", "--report", str(tmp_path / "a.sarif")]) == 0
    assert (
        "Look at the 1 error that Mole found" in (out := capsys.readouterr().out) and "Nothing to point out" not in out
    )


def test_what_an_older_version_saved(page, repo):
    repo.write(GARDEN)
    d = look(repo)
    for k in ("silent", "unused", "tested", "offered", "tangle", "loose", "checks"):
        d.pop(k)
        d["count"].pop(k, None)
    work.save("debt", d)
    status, got = page("/api/debt")
    assert status == 200 and got["plans"][0]["steps"] and cli.main(["debt"]) == 0


def test_on_the_page(page, repo):
    assert page("/api/debt")[1]["found"] is None
    repo.write(GARDEN)
    look(repo)
    assert page("/api/report", {"name": "a.txt", "text": "hello", "at": 5})[0] == 400
    status, got = page(
        "/api/report", {"name": "tsc.txt", "text": "src/beds.ts(2,3): error TS1: Mud.\n" * 300_000, "at": 5}
    )  # more than other questions may send
    assert status == 200 and got == {
        "tool": "TypeScript",
        "count": {"error": 300_000},
        "files": 1,
        "gone": 0,
        "of": "garden",
    }
    [r] = page("/api/debt")[1]["given"]["here"]
    assert (
        r["old"] and r["rules"][0]["n"] == 300_000 and page("/api/debt")[1]["plans"][0]["steps"][1]["kind"] == "reports"
    )
    assert page("/api/report", {"off": {"tool": r["tool"], "file": r["file"], "repo": str(repo.root)}})[0] == 200
    assert not page("/api/debt")[1]["given"]["here"]
