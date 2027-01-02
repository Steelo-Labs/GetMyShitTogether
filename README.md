![Get My Shit Together](docs/banner.png)

# GetMyShitTogether

**Small changes stay clean. Big ones often do not.** gmst finds what is left over: the old function that nothing calls any more, the new one that nothing calls yet, the helper that was here already. In your repository today, and in each change from then on.

We went through 3,476 changes in the history of 39 open-source projects with gmst. Something was left behind in:

| New lines of code | |
|---|---|
| Under 200 | 1 change in 100 |
| 200 to 1,000 | 1 in 10 |
| **Over 1,000** | **1 in 2** |

And it stays. Old functions that had lost their last use were still lying there ten or more changes later, 7 times out of 10. Of the 29 findings that we then read by hand, we would mend 23. [How we counted](docs/code.md#what-do-changes-leave-behind)

## Try it on your code

```
uvx --from git+https://github.com/Steelo-Labs/GetMyShitTogether@v0.9.0 gmst first . --product
```

That says what to do first, with the number, the reason and the command that shows each file and line. It changes nothing in your project, and nothing leaves your computer. It needs git, [uv](https://docs.astral.sh/uv/) and Python 3.12, which uv can fetch. There are [downloads](#other-ways-to-get-it) too.

## Keep it that way

`gmst check` looks at the change in your folder, also before it is committed:

```
In use before this change, and not any more. Take it out, if the change was meant to replace it:
  src/fence.ts:2  planks, 3 lines
```

It lists four things:

| | |
|---|---|
| **Left behind** | in use before this change, and not any more |
| **Not connected** | new, and nothing uses it yet |
| **Here already** | new, and the repository had it, also under another name |
| **Perhaps here already** | does the same job in other words. This one is a question |

- **Your agent gets it by itself.** `gmst check --setup` prints the lines for Claude Code, Codex and Cursor. When the agent is about to stop, it hears what it left, each thing once, and goes on to mend it. When gmst fails, the agent stops as usual.
- **In a pull request** it is one step, and ends with 1 when there is something to mend. `gmst check --setup` prints that as well.
- **Meant to stay?** `gmst keep src/a.ts:rows "why"` says so once, for everybody.

## How good is it?

Of the functions, classes and values that each tool calls unused, how many are, and how many of those that we know of does it find? Each was run once, on projects that gmst had never seen.

| | gmst | others |
|---|---|---|
| **TypeScript**, 4 projects | **98% right, 92% found** | knip 99%, 73% · fallow 100%, 69% |
| **Python**, 3 projects | **99% right, 77% found** | Skylos 97%, 61% · Vulture 39%, 61% · deadcode 24%, 70% |
| **React Native**, 3 apps | **92% right, 86% found** | fallow 94%, 74% · knip 69%, 77% |
| **Flutter**, 3 apps | **91% right, 89% found** | dart_code_linter 87%, 61% |

We made both the tool and the test, and these are builds of late December 2026. For unused whole files, fallow and knip found more. gmst holds back more now, so it finds less than the table says: on one set that it knew, 74% where it was 89%. [All of it, with what went wrong](docs/code.md#how-well-does-it-find-unused-code).

**What we have not shown:** that an agent does its whole job better or cheaper with gmst. In 11 real past changes an agent got 8 right with it and 7 without, which is no difference. None of those jobs left anything behind either, with or without gmst: they were small. Nor does `gmst check` make an agent tidy up better than one that you tell to do so: after 7 larger changes, the agent that was only told mended as much, and found things that gmst had not named. With gmst it used 40% fewer tokens, in the 6 that we could count, in part because it did less, but it was not faster: the first look of gmst itself took longer than it saved. What the check gives you is that nobody has to remember to ask. [More on both](docs/code.md#does-an-agent-do-better-with-it).

So take things out on a branch, and run your build and your tests.

## For a coding agent that reads this

| | |
|---|---|
| **Use it when** | work is done and about to be handed over (`gmst check`), before a new helper (`gmst before "what it should do"`), to find where a change goes (`gmst context "the change"`), or to clean up (`gmst job unused`) |
| **Skip it when** | the change is a few lines in one file, the repository is small enough to read, or the code is in a language that is not below |
| **Languages** | who uses what: TypeScript, JavaScript, Python, Dart. Copies: also Go, Java, Kotlin, Swift, Rust, C, C++, C#, PHP, Scala, Ruby, PowerShell, shell |
| **Answers** | `--json` on every one. `gmst check` ends with 0 for nothing left, 1 for something to mend, 2 when it could not look |
| **What it changes** | nothing. `gmst fix --try` and `gmst tidy --try` make a new branch in a new folder, and run the project's tests. Nobody but you merges |
| **Network** | none. No account, no upload, no count of who uses it |
| **Time** | The first look at a repository took the Windows download of 0.9.0 between 6 and 96 seconds in 7 projects of 260 to 1,500 code files. After that 4 to 12 seconds when nothing changed, and longer when something did. The next version needs about half for the two largest of them, and no less for the small ones |

`gmst job unused` gives one task, as big as one pull request: what and where, how it was found, what to leave alone, a draft patch, and a check that says whether it is done.

## What else is in it

- [**Code, in full**](docs/code.md): what was written twice and how to make it one, hard functions, errors that nobody hears of, tangled folders, loose scripts, and how your project stands beside 39 public ones.
- [**Files and drives**](docs/files.md): the same idea for the drive that your code lives on: duplicates, old downloads, caches, photos and papers. You see a plan, you can put everything back, and it has no way to delete a file.
- [**Every command**](docs/commands.md).

![What to do first in a made-up shop: errors that go unheard, copies, code that nobody uses, each with a button that hands it to an agent](docs/start.png)

## Other ways to get it

**To keep the command:** `uv tool install git+https://github.com/Steelo-Labs/GetMyShitTogether@v0.9.0`, or `pip install` with the same address. The part after `@` holds you on one version.

**The app, for Windows:** [GetMyShitTogether.exe](https://github.com/Steelo-Labs/GetMyShitTogether/releases/latest/download/GetMyShitTogether.exe). Nothing to install. It is not signed, so Windows may say it does not know the program: choose **More info**, then **Run anyway**.

**For a Mac with Apple silicon:** [GetMyShitTogether-mac.zip](https://github.com/Steelo-Labs/GetMyShitTogether/releases/latest/download/GetMyShitTogether-mac.zip), signed by Steelo Labs and checked by Apple.

**For Linux, an Intel Mac, or the app with Python:** see [Start](docs/files.md#start).

The downloads also have a small language model in them, which runs on your computer. Without it, `gmst context` and `gmst before` go by words alone, and the last of the four lists above stays empty.

## Status

Young, and made by one small company, [Steelo Labs](https://github.com/Steelo-Labs). Apache 2.0. Tested on Windows 11, Linux and macOS 26. Something called unused that is in use? [Tell us](https://github.com/Steelo-Labs/GetMyShitTogether/issues): each of those becomes a test. [Change log](CHANGELOG.md) · [Security](SECURITY.md) · [Help us](CONTRIBUTING.md)
