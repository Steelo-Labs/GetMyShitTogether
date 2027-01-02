"""What gmst understands on the command line: every command, its options, and gmst --help."""

from __future__ import annotations

import argparse
import difflib
import re

from . import __version__, context, fix, front, job, steps, untangle
from .say import clean

PARTS = {"copies": "dupe", "folders": "tidy", "unclear": "review", "discards": "clear"}
HELP = {
    "Where to begin": {"first": "what stands out on this computer and in your code, and the command to go on with"},
    "Files: tidy a drive or a folder": {
        "scan": "list the files and find what is there twice. Start here",
        "show": "what is in it, the biggest first",
        "plan": "propose a place for every file",
        "folders": "the folders of the plan. Give one another name",
        "place": "say yourself where a file goes",
        "dupes": "copies of the same file, and which one stays",
        "alike": "photos that look the same",
        "clear": "what you may not need: keep it or set it aside",
        "leave": "leave whole folders alone",
        "settings": "how to sort",
        "apply": "carry out the plan",
        "runs": "what was done before",
        "undo": "put it back",
    },
    "Find": {
        "where": "a file, also by the place it had before a move",
        "recent": "the folders that were worked in last",
    },
    "This computer": {
        "pc": "drives, memory, and what starts with it",
        "free": "room: what developer tools can make again",
        "mess": "what developer programs left behind",
    },
    "Code: before you write": {
        "context": "where a change goes: the files that it will touch, each with why",
        "before": "is it here already? Use it, merge first, or build it",
        "commands": "the commands for every day, and a search in the others",
        "tools": "every script, test, hook and command, and a search",
        "new": "what a branch adds that is here already",
        "check": "what your change leaves behind: unused, no longer used, or here already",
        "patch": "one patch that takes out all that nobody uses, and makes one of what is there twice; you put it in place",
        "compare": "before and after: what there is to read, and what is unused, repeated or hard to follow",
    },
    "Code: make it better": {
        "debt": "what to do first",
        "code": "what was written twice",
        "try": "small functions that give the same answers, however they are written. This runs them",
        "job": "give one of these to an agent, and check the branch when it is done",
        "fix": "make one of what was written again, on a branch",
        "tidy": "loose scripts into folders, on a branch",
        "untangle": "folders that need each other",
        "keep": "say why something stays",
    },
    "The app": {"ui": "open it. The same as gmst with nothing after it"},
}
STARTS = """Begin with your files:            Begin with your code, inside a repository:
  gmst scan  E:\\                    gmst first .
  gmst plan  E:\\                    gmst commands
  gmst apply E:\\                    gmst context "what you want to change"
"""
AGENTS = """For agents and scripts:
  --json gives the answer for a program, and only that goes to the standard output. gmst plan --json --full has every move in it.
  Only apply, undo, free --move, fix --try and tidy --try change something, and never without a yes. free --back asks nothing, as it
  only puts back what free --move set aside. What you choose before that only changes the plan. Without a terminal, the yes is
  the id of the plan that a person or you have read: gmst apply E:\\ --plan ID, gmst fix --try --yes ID, gmst undo E:\\ RUN,
  gmst free --move 1,2 --folders 2.
  It ends with 0 when all went well, 1 when something was left alone or found by a check, and 2 when it could not do it."""


class Main(argparse.ArgumentParser):
    """gmst --help: all commands by what they are for, each on one line."""

    def format_help(self) -> str:
        out = ["Tidy your files and your code. It never deletes a file.", "", STARTS]
        for title, some in HELP.items():
            out += [f"{title}", *(f"  {name:<10}{about}" for name, about in some.items()), ""]
        return "\n".join([*out, "More about one of them: gmst COMMAND --help", "", AGENTS, ""])

    def error(self, message: str):
        if m := re.search(r"invalid choice: '([^']*)'", message):
            near = difflib.get_close_matches(m[1], [name for some in HELP.values() for name in some], 1, 0.5)
            message = clean(f"There is no command {m[1]}." + (f" Do you mean {near[0]}?" if near else ""))
        self.exit(2, f"{message}\nAll commands: gmst --help\n")


# ---- what many of them take ----


def _program(s, but: str = "") -> None:
    s.add_argument("--json", action="store_true", help="for a program" + but)


def _shared(s) -> None:
    s.add_argument(
        "--shared",
        action="store_true",
        help="read the main version that others share (origin/main), not what is checked out here",
    )


def _here(s) -> None:
    s.add_argument("path", nargs="?", default=".", help="the repository. Without it: the one you are in")


def _scanned(s) -> None:
    s.add_argument("path", help="the drive or folder that was scanned")


def _attempt(s, such: str) -> None:
    """For a command that can carry out its plan on a new branch."""
    s.add_argument(
        "--yes", metavar="ID", default="", help="with --try, when there is no terminal: yes to the plan with this id"
    )
    s.add_argument(
        "--run",
        action="append",
        metavar="COMMAND",
        default=[],
        help=f'with --try: run this command of the project, such as "{such}", and not the ones it picks itself. May be given more than once',
    )
    s.add_argument("--no-run", action="store_true", help="with --try: only make the branch")
    s.add_argument(
        "--no-setup", action="store_true", help="with --try: do not install the packages of the project first"
    )


# ---- each command ----


def _files(sub) -> None:
    """Tidy a drive or a folder."""
    s = sub.add_parser("scan", help="list the files, find duplicates and show what is there")
    s.add_argument("path")
    s.add_argument(
        "--quick", action="store_true", help="read the drive's own list of files; Windows asks for your permission"
    )
    _program(s)
    s = sub.add_parser("plan", help="propose a place for every file; moves nothing")
    s.add_argument("path")
    s.add_argument("--recipe", help="a built-in recipe or a .toml file")
    s.add_argument("--loose-only", action="store_true", default=None, help="only Downloads, Desktop and the like")
    s.add_argument(
        "--scans",
        "--ocr",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="read what is on scans and photos of papers; it does unless you say --no-scans",
    )
    s.add_argument("--model-url", help="a model server on this computer")
    s.add_argument("--model")
    s.add_argument("--full", action="store_true", help="print every move")
    _program(s)
    s = sub.add_parser("apply", help="carry out the plan last made")
    s.add_argument("path")
    s.add_argument(
        "--plan",
        metavar="ID",
        help="the id that gmst plan printed: a yes to that very plan, for when nobody is there to ask",
    )
    s.add_argument(
        "--only", action="append", choices=list(PARTS), help="only this part of the plan; can be given more than once"
    )
    s.add_argument("--dry-run", action="store_true", help="do every check, move nothing")
    _program(s, ". Needs --plan ID, or --dry-run")
    s = sub.add_parser("runs", help="list what was done before")
    s.add_argument("path")
    _program(s)
    s = sub.add_parser(
        "show", help="what is in a drive or a folder, the biggest first; --after shows how it would be with the plan"
    )
    _scanned(s)
    s.add_argument("folder", nargs="?", default="", help="look in this folder of it")
    s.add_argument("--after", action="store_true", help="as it would be after the plan")
    s.add_argument("--most", type=int, default=20, help="how many to show")
    _program(s)
    s = sub.add_parser(
        "dupes",
        help="the files that are there more than once, and which copy stays. Choose another one, or a folder whose copies stay",
    )
    _scanned(s)
    s.add_argument("--find", metavar="WORDS", default="", help="only sets with this in a path")
    s.add_argument(
        "--keep",
        action="append",
        metavar="FILE",
        default=[],
        help="this copy stays, and the others of its set are set aside. Give it more than once to keep more than one",
    )
    s.add_argument("--keep-in", metavar="FOLDER", help="in every set with a copy in this folder, that copy stays")
    s.add_argument("--back", action="store_true", help="take the last --keep-in back")
    s.add_argument("--most", type=int, default=20, help="how many sets to show")
    _program(s)
    s = sub.add_parser(
        "place", help="say yourself where a file goes, and files like it follow. Without a file: what you chose so far"
    )
    _scanned(s)
    s.add_argument("file", nargs="*", help="a file, or a folder for all in it that would move")
    s.add_argument("--in", dest="to", metavar="FOLDER", help="a folder of the plan, as in gmst folders")
    s.add_argument("--stay", action="store_true", help="leave it where it is")
    s.add_argument("--back", action="store_true", help="forget what you chose, so that the plan decides again")
    s.add_argument("--unlearn", metavar="FILE", help="learn nothing more from this file of another drive")
    _program(s)
    s = sub.add_parser(
        "folders",
        help="the folders of the plan and what goes in each, also the ones that it made up itself. Give one of those a better name",
    )
    _scanned(s)
    s.add_argument(
        "--name", action="append", metavar="KEY=NAME", default=[], help="call a folder that it made up something else"
    )
    s.add_argument("--flat", action="append", metavar="KEY", default=[], help="no folder of its own for these")
    s.add_argument("--back", action="append", metavar="KEY", default=[], help="its own name again")
    _program(s)
    s = sub.add_parser("settings", help="how to sort: show it, or change it with NAME=VALUE")
    _scanned(s)
    s.add_argument("set", nargs="*", metavar="NAME=VALUE", help="such as scope=loose or scans=off")
    _program(s)
    s = sub.add_parser("leave", help="leave whole folders alone; with no folder, list them")
    s.add_argument("path")
    s.add_argument("folder", nargs="*")
    s.add_argument("--forget", action="store_true", help="sort these folders again after all")
    _program(s)
    s = sub.add_parser("clear", help="what could go; “discard” puts it in the plan, for the folder _SetAside")
    s.add_argument("path")
    s.add_argument("choice", nargs="?", choices=["keep", "discard", "forget"])
    s.add_argument("item", nargs="*", help="as listed")
    s.add_argument("--most", type=int, default=20, help="how many of each kind to show")
    _program(s)
    s = sub.add_parser(
        "alike", help="find photos that look the same, such as a smaller or a cropped copy; moves nothing"
    )
    s.add_argument("path")
    s.add_argument(
        "--keep",
        action="append",
        metavar="FILE",
        default=[],
        help="this one stays, and the others of its set go to _SetAside with the plan. Give it more than once to keep more than one",
    )
    s.add_argument(
        "--back", action="append", metavar="FILE", default=[], help="take back what you chose for the set with this one"
    )
    s.add_argument("--most", type=int, default=50, help="how many sets to show")
    s.add_argument(
        "--films",
        action="store_true",
        help="films too: Windows opens those that are as long as another one, to make a picture",
    )
    _program(s)
    s = sub.add_parser("undo", help="put the files of a run back")
    s.add_argument("path")
    s.add_argument("run", nargs="?", help="default: the last run, after a question")
    s.add_argument("--journal", help="a journal file, for a drive that was sorted on another computer")
    s.add_argument("--json", action="store_true", help="for a program. Needs the run")


def _computer(sub) -> None:
    """The app, this computer, and where a file is."""
    s = sub.add_parser("ui", help="open the app (this is the default)")
    s.add_argument("path", nargs="?")
    s.add_argument("--browser", action="store_true", help="in your browser instead of a window of its own")
    s.add_argument("--port", type=int, default=0)
    s.add_argument("--no-browser", action="store_true")
    s = sub.add_parser(
        "pc", help="how this computer is doing: drives, memory, what starts and what was left running; changes nothing"
    )
    _program(s)
    s = sub.add_parser(
        "free",
        help="room on your drives: what developer tools can make again; --move sets it aside, and --back puts it back",
    )
    s.add_argument(
        "path", nargs="*", help="folders with your projects. Without one it looks for repositories on every drive"
    )
    s.add_argument("--move", dest="picked", nargs="+", metavar="N", help="the numbers from the last look, or: all")
    s.add_argument("--folders", type=int, help="how many folders that is, to go ahead without being asked")
    s.add_argument(
        "--back",
        nargs="?",
        const="last",
        choices=["last", "all"],
        help="put back what the last move set aside, or: all",
    )
    s.add_argument("--most", type=int, default=15, help="how many to show of each kind")
    _program(s)
    s = sub.add_parser(
        "mess", help="what developer programs left behind, and how each thing comes back; changes nothing"
    )
    s.add_argument(
        "path", nargs="?", help="only in this drive or folder. Without it: every known place on this computer"
    )
    _program(s)
    s = sub.add_parser("where", help="find a file or folder, also by the place it had before a move")
    s.add_argument("what", nargs="+", help="an old path, or part of a name")
    _program(s)
    s = sub.add_parser("recent", help="the folders that were worked in last")
    s.add_argument("path", nargs="?")
    _program(s)


def _write(sub) -> None:
    """Code: before you write."""
    s = sub.add_parser(
        "context",
        help="before you change it: where does it go? The files that the change will most likely touch, the best first, with the functions to look at, and what was changed there before; changes nothing",
    )
    s.add_argument(
        "question",
        nargs="+",
        help='what you want to change, in your own words or those of the issue, such as: "let people sort bookmarks by date"',
    )
    s.add_argument(
        "--in", dest="repo", metavar="REPOSITORY", default=".", help="which repository. Without it: the one you are in"
    )
    _shared(s)
    s.add_argument("--most", type=int, default=context.MOST, help=f"how many files to show. Without it: {context.MOST}")
    _program(s)
    s = sub.add_parser(
        "try",
        help="runs small functions that only work something out, all with the same input: which give the same answers, however they are written, and which nearly do, and for what input not. Changes nothing",
    )
    s.add_argument(
        "--in", dest="repo", metavar="REPOSITORY", default=".", help="which repository. Without it: the one you are in"
    )
    _shared(s)
    s.add_argument("--most", type=int, default=20, help="how many to show")
    _program(s)
    s = sub.add_parser(
        "before",
        help="before you write it: is it here already? One answer: use this one, start from this one, merge these first, or build it; changes nothing",
    )
    s.add_argument(
        "question",
        nargs="+",
        help='what you are about to write, in your own words, such as: "retry a call with longer waits"',
    )
    s.add_argument(
        "--or",
        dest="ways",
        action="append",
        metavar="WORDS",
        default=[],
        help="the same in other words, or the name that you would give it. Two or three of these find much more",
    )
    s.add_argument(
        "--in", dest="repo", metavar="REPOSITORY", default=".", help="which repository. Without it: the one you are in"
    )
    _shared(s)
    s.add_argument("--most", type=int, default=0, help="how many others to show that come close. Without it: 15")
    _program(s)
    s = sub.add_parser(
        "commands",
        help="the few commands of a repository for every day, by the job they do, with a warning where one may change what is live or take something away; changes nothing",
    )
    _here(s)
    s.add_argument(
        "--find",
        metavar="WORDS",
        default="",
        help="look in all commands and scripts for what you need, in your own words",
    )
    s.add_argument("--all", action="store_true", help="every command and script, and not only the ones for every day")
    s.add_argument(
        "--write",
        choices=list(front.AS),
        help="print it as a file: md is a page with all of it, the others are what to add so that the scripts without a command get one. For example: --write md > COMMANDS.md",
    )
    s.add_argument("--most", type=int, default=front.MOST, help="how many to show")
    _shared(s)
    _program(s)
    s = sub.add_parser(
        "tools",
        help="do we have this already? One list of the scripts, tests, hooks and commands in your repositories, and a search in plain words; changes nothing",
    )
    s.add_argument("question", nargs="*", help="what it should do, in your own words. Without it: what is worth a look")
    s.add_argument(
        "--look",
        action="append",
        metavar="FOLDER",
        default=[],
        help="make the list again, from the repositories in this folder. May be given more than once",
    )
    s.add_argument(
        "--shared",
        action="store_true",
        help="with --look: read the main version that others share (origin/main), not what is checked out here",
    )
    s.add_argument(
        "--kind",
        choices=["tool", "test", "hook", "command"],
        default="",
        help="only these. Without it, a question leaves out the tests",
    )
    s.add_argument("--most", type=int, default=10, help="how many to show")
    _program(s)
    s = sub.add_parser(
        "new", help="what a branch adds that the repository has already, for a check on pull requests; changes nothing"
    )
    s.add_argument("repo", nargs="?", default=".", help="which repository. Without it: the one you are in")
    s.add_argument(
        "--against",
        metavar="VERSION",
        default="",
        help="compare with this version. Without it: the main line, such as origin/main",
    )
    s.add_argument(
        "--version",
        metavar="VERSION",
        default="HEAD",
        help="the version to look at. Without it: what is checked out here",
    )
    s.add_argument("--check", action="store_true", help="end with 1 when it finds something, so that a check fails")
    s.add_argument("--md", action="store_true", help="print it in Markdown, for a comment on the pull request")
    _program(s)
    s = sub.add_parser(
        "check",
        help="what the work in this folder leaves behind, with what is not committed yet: new code that nothing uses, old code that nothing uses any more, and what was here already; changes nothing",
    )
    s.add_argument("repo", nargs="?", default=".", help="which repository. Without it: the one you are in")
    s.add_argument(
        "--against",
        metavar="VERSION",
        default="",
        help="compare with this version. Without it: where the work left the main line, such as origin/main",
    )
    s.add_argument("--all", action="store_true", help="show everything, and not the first ten of a kind")
    s.add_argument(
        "--hook",
        choices=["claude", "codex", "cursor"],
        help="answer an agent that is about to stop: it gets each finding once, and goes on. Any trouble here never holds it up",
    )
    s.add_argument(
        "--ahead", action="store_true", help="only read what was there before the work, so that the next check is quick"
    )
    s.add_argument("--setup", action="store_true", help="print what to add so that your agent gets this by itself")
    _program(s)
    s = sub.add_parser(
        "compare",
        help="before and after a clean-up: what there is to read, what nobody uses, what is there twice and what is hard to follow, for two versions; changes nothing",
    )
    s.add_argument("repo", nargs="?", default=".", help="which repository. Without it: the one you are in")
    s.add_argument(
        "--from",
        dest="before",
        metavar="VERSION",
        default="",
        help="the version before. Without it: where this branch left the main line",
    )
    s.add_argument(
        "--to",
        dest="after",
        metavar="VERSION",
        default="HEAD",
        help="the version after. Without it: what is committed here",
    )
    s.add_argument(
        "--public",
        action="store_true",
        help="only this version, beside public projects: for each count, how many of them it is better than",
    )
    s.add_argument("--md", action="store_true", help="print it in Markdown, for a pull request")
    _program(s)


def _better(sub) -> None:
    """Code: make it better."""
    s = sub.add_parser(
        "first",
        help="where to begin: what stands out on this computer and in your code, with the command to go on with; changes nothing",
    )
    s.add_argument(
        "path",
        nargs="*",
        help="look through these repositories, or a folder with some in it. Without it: a first glance, and what the last look found",
    )
    _shared(s)
    s.add_argument(
        "--product", action="store_true", help="compare the code of the product too, and not only tests and scripts"
    )
    _program(s)
    s = sub.add_parser(
        "code",
        help="work mode: what was written twice in the scripts, tools and tests of your repositories; changes nothing",
    )
    s.add_argument(
        "path", nargs="*", help="a repository, or a folder with some in it. Without it: what the last look found"
    )
    s.add_argument(
        "--set",
        type=int,
        metavar="NUMBER",
        help="all that is needed to do one of the sets: the files, the lines, the steps, and when it is done",
    )
    _shared(s)
    s.add_argument("--product", action="store_true", help="the code of the product too")
    _program(s)
    s = sub.add_parser(
        "job",
        help="what was found as a job for an agent: where it is, how it was found, every other place that names it, a draft and when it is done; --check looks at the branch afterwards",
    )
    s.add_argument(
        "what",
        nargs="*",
        metavar="JOB",
        help=f"a kind, for the first ones that fit in one pull request: {', '.join(job.FIT)}. Or the name of a finding, such as unused-3f2a1c0b. Without it: what there is",
    )
    s.add_argument("--part", type=int, default=1, metavar="N", help="of a kind: the next ones")
    s.add_argument("--in", dest="of", default="", metavar="REPOSITORY", help="of a kind: only in this repository")
    s.add_argument("--patch", metavar="FILE", help="write the draft to this new file, for git apply")
    s.add_argument(
        "--check",
        nargs="?",
        const=".",
        metavar="FOLDER",
        help="is it done, and what was won? Reads what is committed in the folder of the branch, or here",
    )
    s.add_argument("--short", action="store_true", help="what the app copies: without what has to be looked up first")
    _program(s)
    s = sub.add_parser(
        "debt",
        help="what to do first about your code: errors that nobody hears of, code that nobody uses, functions that are hard to follow, tests that are switched off and more; changes nothing",
    )
    s.add_argument(
        "path", nargs="*", help="a repository, or a folder with some in it. Without it: what the last look found"
    )
    _shared(s)
    s.add_argument(
        "--only",
        action="append",
        choices=list(steps.LISTS),
        metavar="LIST",
        default=[],
        help=f"only this list, in full detail: {', '.join(steps.LISTS)}",
    )
    s.add_argument("--most", type=int, default=5, help="how many of each to show")
    s.add_argument(
        "--report",
        action="append",
        metavar="FILE",
        default=[],
        help="take in what another check found: a report of ESLint, TypeScript, Dart, Semgrep, Stryker, Knip, Ruff or mypy, any SARIF file, or a folder with some",
    )
    s.add_argument(
        "--of",
        metavar="REPOSITORY",
        help="with --report: the repository it is about, when the report itself does not say",
    )
    s.add_argument("--plan", action="store_true", help="print only what to do first, as a to-do list in Markdown")
    s.add_argument("--page", action="store_true", help="print all of it as one web page: gmst debt --page > debt.html")
    _program(s)
    s = sub.add_parser(
        "tidy",
        help="which scripts of a repository could go into folders, and every line that would change with them; a plan, and with --try a new branch that has it",
    )
    s.add_argument("path", help="the repository")
    s.add_argument(
        "--move",
        dest="wish",
        action="append",
        metavar="FROM=TO",
        default=[],
        help="plan this move instead, such as scripts/a.py=scripts/check/a.py. May be given more than once",
    )
    _shared(s)
    s.add_argument("--all", action="store_true", help="show every line that would change, and every script that stays")
    s.add_argument(
        "--try",
        dest="attempt",
        action="store_true",
        help="make a new branch with the plan, in a new folder beside the project, and run the project's tests there before and after. The folder you work in is not touched",
    )
    _attempt(s, "npm run lint")
    _program(s)
    s = sub.add_parser(
        "fix",
        help="functions that were written again, word for word: makes one of them, and all the others bring it in. A plan, and with --try a new branch that has it, one commit for each",
    )
    _here(s)
    s.add_argument(
        "--product", action="store_true", help="in the code of the product too, and not only in tests and scripts"
    )
    s.add_argument("--most", type=int, default=fix.MOST, help="how many in one go")
    _shared(s)
    s.add_argument("--all", action="store_true", help="show every file and every one that takes a choice")
    s.add_argument(
        "--try",
        dest="attempt",
        action="store_true",
        help="make a new branch with them, in a new folder beside the project, and run the project's tests there. What does not pass is left out. The folder you work in is not touched",
    )
    _attempt(s, "npm run test")
    _program(s)
    s = sub.add_parser(
        "patch",
        help="one patch that takes out all that nobody uses and makes one of what is there twice, as far as that is sure: you put it in place, and run your tests; changes nothing",
    )
    s.add_argument("repo", nargs="?", default=".", help="which repository. Without it: the one you are in")
    s.add_argument(
        "--to", dest="file", metavar="FILE", default="", help="write it to this new file. Without it: gmst.patch here"
    )
    s.add_argument(
        "--no-merge", action="store_true", help="only take out what nobody uses, and leave copies as they are"
    )
    _program(s)
    s = sub.add_parser(
        "untangle",
        help="folders that need each other: which imports go the wrong way, and which moves of one file end the most of them; changes nothing",
    )
    _here(s)
    s.add_argument("--most", type=int, default=untangle.MOVES, help="how many moves to propose")
    s.add_argument("--all", action="store_true", help="show every circle and every import")
    _shared(s)
    _program(s)
    s = sub.add_parser(
        "keep",
        help="the lines for .gmst.toml that say why something stays, so that nobody asks again; only prints them",
    )
    s.add_argument("what", help="a file, a file and a name (src/a.ts:rows), or a folder with a / at the end")
    s.add_argument("because", nargs="+", help="why it stays")


def parser() -> Main:
    ap = Main(prog="gmst")
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("--home", metavar="FOLDER", help="where gmst keeps what it knows, if that is not its usual place")
    sub = ap.add_subparsers(dest="cmd", parser_class=argparse.ArgumentParser)
    for some in (_files, _computer, _write, _better):
        some(sub)
    for name, one in sub.choices.items():
        about = next(x.help for x in sub._choices_actions if x.dest == name)
        one.description = about[:1].upper() + about[1:].rstrip(".") + "."
    return ap
