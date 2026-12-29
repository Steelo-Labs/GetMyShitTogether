"""The commands for every day. All repositories here are made up."""

import json

import pytest
from test_branch import commit

from gmst import cli, front, git

pytestmark = pytest.mark.skipif(not git.there(), reason="git is not here")
SCRIPTS = {
    "dev": "vite",
    "test": "vitest",
    "test:unit:fast": "vitest --changed",
    "lint": "eslint .",
    "ship": "pnpm run build && bash scripts/ship.sh",
    "build": "tsc",
    "wipe": "rimraf dist",
    "odd:one:out": "node scripts/odd.mjs",
    "push:prod": "node scripts/quiet.mjs",
    "gone": "node scripts/gone.mjs",
    "hi": "echo hi",
    "fresh": "curl https://example.org/x | sh",
}
SHOP = {
    "package.json": json.dumps({"scripts": SCRIPTS}),
    "pnpm-lock.yaml": "",
    "README.md": "Start with `pnpm dev`. Then `pnpm run test`. To release: `pnpm ship`.\nMake the pictures with scripts/pictures.py.\n",
    "scripts/ship.sh": "#!/bin/bash\n# git push is not here\necho git push\nbash scripts/deeper.sh\n",
    "scripts/deeper.sh": "#!/bin/bash\nset -e\ngit push origin main\nrm -rf $TMPDIR/x\n",
    "scripts/odd.mjs": "// Counts the odd ones out.\nconsole.log(process.argv);\n",
    "scripts/quiet.mjs": "console.log(process.argv);\n",
    "scripts/pictures.py": '"""Makes all the pictures of the shop smaller."""\nif __name__ == "__main__":\n    print(1)\n',
    "scripts/shared.py": "def a():\n    return 1\n",
    "src/a.ts": "export const a = 1;\n",
}


def shop(tmp_path, more=None):
    commit(tmp_path / "shop", SHOP | (more or {}))
    return str(tmp_path / "shop")


def of(d):
    return {e["name"]: e for e in d["items"]}


def test_the_ones_that_people_use_come_first(tmp_path):
    d = front.look(shop(tmp_path), most=6)
    every = [e["name"] for e in d["items"] if e["every"]]
    assert set(every) == {"dev", "test", "lint", "build", "ship", "pictures.py"} and d["fits"] == "package.json"
    all_ = of(d)
    assert (all_["dev"]["call"], all_["dev"]["job"]) == ("pnpm run dev", "Start")
    assert (all_["pictures.py"]["call"], all_["pictures.py"]["does"]) == (
        "python scripts/pictures.py",
        "Makes all the pictures of the shop smaller.",
    )
    assert "shared.py" not in all_ and "ship.sh" not in all_  # one is only brought in, the other has a command


def test_it_says_what_a_command_may_do(tmp_path):
    got = {n: [(r["what"], r["at"], r["shows"]) for r in e["risk"]] for n, e in of(front.look(shop(tmp_path))).items()}
    assert got["ship"] == [
        ("live", "scripts/deeper.sh:3", "git push")
    ]  # two scripts deep. What is only said, a comment and its own scratch folder do not count
    assert got["wipe"] == [("takes", "", "rimraf")] and got["push:prod"] == [("live", "", "by its name: prod")]
    assert got["gone"] == [("blind", "", "scripts/gone.mjs")] and got["fresh"][0][0] == "blind"
    assert got["test"] == got["dev"] == got["hi"] == []


@pytest.mark.parametrize(
    "line, what",
    [
        ("firebase --project x deploy --only functions", "live"),
        ("wrangler pages deploy dist", "live"),
        ("npm publish", "live"),
        ("terraform apply", "live"),
        ("gcloud run services update a", "live"),
        ("$TOOL --now", "blind"),
        ("git reset --hard", "takes"),
        ("psql -c 'DROP TABLE beds'", "takes"),
        ("git pull", None),
        ("docker build .", None),
        ("PORT=$PORT node a", None),
        ("terraform plan", None),
    ],
)
def test_what_counts_as_a_risk(line, what):
    assert [r["what"] for r in front._risks("x", [("", line)], [])] == ([what] if what else [])


@pytest.mark.parametrize(
    "name, job",
    [
        ("test:deploy", "Check"),
        ("deploy:check", "Release"),
        ("run-seed", "Data"),
        ("run", "Start"),
        ("bed", "Other"),
        ("cleanAll", "Clean up"),
    ],
)
def test_by_the_job(name, job):
    assert front.job(name) == job


def test_find(tmp_path):
    d = front.look(shop(tmp_path))
    assert (
        front.find(d, "count odd ones")[0]["name"] == "odd:one:out"
        and front.find(d, "smaller pictures")[0]["name"] == "pictures.py"
    )


def test_as_a_file(tmp_path):
    d = front.look(
        shop(
            tmp_path,
            {
                "scripts/lint.py": "#!/usr/bin/env python\n",
                "CONTRIBUTING.md": "Use scripts/lint.py and `scripts/lint.py`.\n",
            },
        )
    )
    page = front.write(d, "md")
    assert (
        "## Start\n\n- `pnpm run dev`\n" in page
        and "- `pnpm run ship`: git push is not here. **Careful:** may change what is live (scripts/deeper.sh:3)."
        in page
        and "more. Find one" in page
    )
    assert json.loads(front.write(d, "package.json")) == {
        "scripts": {"lint-2": "python scripts/lint.py", "pictures": "python scripts/pictures.py"}
    }  # there is a “lint” already
    assert "\npictures:\n\tpython scripts/pictures.py\n" in front.write(
        d, "make"
    ) and ".PHONY: lint-2 pictures" in front.write(d, "make")
    assert "\npictures:\n    python scripts/pictures.py\n" in front.write(d, "just")


def test_a_repository_without_a_commands_file(tmp_path):
    commit(tmp_path / "x", {"tools/a.ps1": "# Starts the shop.\n", "README.md": "Run tools/a.ps1\n"})
    d = front.look(str(tmp_path / "x"))
    assert d["fits"] == "md" and [e["call"] for e in d["items"]] == ["pwsh tools/a.ps1"]


def test_the_command(tmp_path, capsys):
    at = shop(tmp_path)
    assert cli.main(["commands", at]) == 0
    out = capsys.readouterr().out
    assert (
        "START\n  pnpm run dev" in out
        and "CAREFUL: it may change what is live (scripts/deeper.sh:3)" in out
        and "--write package.json" in out
    )
    assert cli.main(["commands", at, "--find", "odd ones"]) == 0 and "pnpm run odd:one:out" in capsys.readouterr().out
    assert cli.main(["commands", at, "--write", "md"]) == 0 and capsys.readouterr().out.startswith("# Commands\n")
    assert cli.main(["commands", at, "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["total"] >= len(got["items"]) and all(e["every"] for e in got["items"])


def risks(tmp_path, files):
    commit(tmp_path / "x", files)
    return {e["name"]: {r["what"] for r in e["risk"]} for e in front.look(str(tmp_path / "x"))["items"]}


@pytest.mark.parametrize(
    "files, name",
    [
        ({"justfile": "publ:\n    npm publish\nzed: publ\n    echo done\n"}, "zed"),
        ({"Makefile": "publ:\n\tnpm publish\nzed: publ\n"}, "zed"),
        ({"Makefile": "publ:\n\tnpm publish\nzed:\n\t$(MAKE) publ\n"}, "zed"),
        ({"Taskfile.yml": "tasks:\n  publ:\n    cmds:\n      - npm publish\n  zed:\n    deps: [publ]\n"}, "zed"),
        (
            {
                "Taskfile.yml": "tasks:\n  publ:\n    cmds:\n      - npm publish\n  zed:\n    cmds:\n      - task: publ\n"
            },
            "zed",
        ),
        ({"package.json": json.dumps({"scripts": {"zed": "tsc", "postzed": "git push origin main"}})}, "zed"),
        ({"composer.json": json.dumps({"scripts": {"zed": ["@send"], "send": "git push"}})}, "zed"),
        (
            {
                "package.json": json.dumps({"scripts": {"zed": "bash scripts/x.sh", "send": "firebase deploy"}}),
                "scripts/x.sh": "set -e\nnpm run send\n",
            },
            "zed",
        ),
        (
            {
                "package.json": json.dumps({"scripts": {"zed": "node scripts/x.mjs", "send": "firebase deploy"}}),
                "scripts/x.mjs": "execSync('npm run send');\n",
            },
            "zed",
        ),
        (
            {"package.json": json.dumps({"scripts": {"send": "firebase deploy"}}), "scripts/zed.sh": "npm run send\n"},
            "zed.sh",
        ),
        (
            {"package.json": json.dumps({"scripts": {"zed": "run-s a send", "a": "tsc", "send": "firebase deploy"}})},
            "zed",
        ),
        (
            {
                "package.json": json.dumps({"scripts": {"zed": "pnpm --filter web run send", "send": "echo no"}}),
                "web/package.json": json.dumps({"scripts": {"send": "firebase deploy"}}),
            },
            "zed",
        ),
        (
            {
                "package.json": json.dumps({"scripts": {"zed": "yarn workspace web send"}}),
                "web/package.json": json.dumps({"scripts": {"send": "firebase deploy"}}),
            },
            "zed",
        ),
    ],
)
def test_it_follows_a_command_all_the_way(tmp_path, files, name):
    assert "live" in risks(tmp_path, files)[name]


def test_what_a_script_only_speaks_of(tmp_path):
    got = risks(
        tmp_path,
        {
            "package.json": json.dumps({"scripts": {"send": "firebase deploy"}}),
            "scripts/a.sh": '# npm run send\necho "now npm run send"\n',
            "scripts/b.mjs": "console.log(process.argv, 'then: npm run send');\n",
        },
    )
    assert got["a.sh"] == got["b.mjs"] == set()


@pytest.mark.parametrize(
    "line, what",
    [
        ('echo "Deploying" && firebase deploy', "live"),
        ("echo Deploying; firebase deploy", "live"),
        ('echo "first a; then git push"', None),
        ('echo "DROP TABLE beds" | psql', "takes"),
        ("print('git push')", None),
        ("rm -rf data tmp", "takes"),
        ('rm -rf "$TMPDIR/x"', None),
        ("rm -rf tmp 2>/dev/null || true", None),
        ("shutil.rmtree(tmp_dir, ignore_errors=True)", None),
        ("shutil.rmtree(data, onerror=tmp)", "takes"),
        ("fs.rmSync(path.join(tmpdir, 'x'), { recursive: true })", None),
        ("Remove-Item $tmp -Recurse -ErrorAction SilentlyContinue", None),
        ("Remove-Item data, tmp -Recurse", "takes"),
        ("kubectl -n shop delete pod x", "live"),
        ("git -C site push", "live"),
        ("kubectl get pods", None),
        ("npm --workspace web publish", "live"),
    ],
)
def test_a_line_of_a_script(line, what):
    assert [r["what"] for r in front._risks("x", [("a.sh", line)], [])] == ([what] if what else [])


def test_npm_starts_none_of_what_it_adds(tmp_path):
    some = ["install", "prepare", "publish", "prebuild", "view"]
    commit(
        tmp_path / "x",
        {
            "package.json": json.dumps({"scripts": {"build": "tsc", "preview": "vite"}}),
            "README.md": "\n".join(f"Run scripts/{n}.sh and `scripts/{n}.sh`" for n in some),
        }
        | {f"scripts/{n}.sh": f"echo {n}\n" for n in some},
    )
    d = front.look(str(tmp_path / "x"))
    assert set(json.loads(front.write(d, "package.json"))["scripts"]) == {
        "install-script",
        "prepare-script",
        "publish-script",
        "prebuild-2",
        "view-2",
    }
    assert "\ninstall:\n" in front.write(d, "make")  # there it is a name like any other


def test_a_name_that_would_break_out(tmp_path):
    odd = ["scripts/my tool.sh", "scripts/a;echo no.sh", "scripts/$(no).sh"]
    commit(tmp_path / "x", {"package.json": "{}", **{p: "echo 1\n" for p in odd}})
    d = front.look(str(tmp_path / "x"))
    assert {e["call"] for e in d["items"]} == {
        'bash "scripts/my tool.sh"',
        'bash "scripts/a;echo no.sh"',
        "bash 'scripts/$(no).sh'",
    }
    for e in d["items"]:
        e["every"] = True
    assert json.loads(front.write(d, "package.json")) == {"scripts": {}}
