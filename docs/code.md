# Your code, in full

What each part of gmst does with code, what it goes by, and how well it does in our tests. [Back to the front page](../README.md)

## How well does it find unused code?

Each row was run once on projects that gmst had never seen. *Right*: of what a tool calls unused, how much is. *Found*: of the unused functions, classes and values that we know of, how many it finds.

| | gmst | others |
|---|---|---|
| **TypeScript**, 4 projects | **98% right, 92% found** | knip 99%, 73% · fallow 100%, 69% |
| **Python**, 3 projects | **99% right, 77% found** | Skylos 97%, 61% · Vulture 39%, 61% · deadcode 24%, 70% |
| **React Native**, 3 apps | **92% right, 86% found** | fallow 94%, 74% · knip 69%, 77% |
| **Flutter**, 3 apps | **91% right, 89% found** | dart_code_linter 87%, 61% |

We made both the tool and the test, and there is more to know:

- **Whole files are not in the table, and there gmst found fewer.** Of 51 unused TypeScript files, two builds of gmst found 31 and 41, fallow 48 and knip 49. Of the files that they called unused, 89% and 87%, 92% and 29% were. A later build found 46 of the 51, and was right each time, but by then it had been mended on these very projects.
- **Python was first scored at 91% right and 76% found,** and Skylos at 97% and 64%. Then 26 claims that the answer key had wrong or in doubt were read again, for both alike, and that gave the table. Earlier rounds on other Python projects scored lower, and gmst was mended after each.
- **For React Native and Flutter** we know only of what at least one of these tools named.
- **These are builds of late December 2026.** gmst holds back more now: on one TypeScript set that it knew, it went from 89% to 74% found, all of it still right.

So build and run your tests after you take something out.

## What do changes leave behind?

On 1 January 2027 we took 39 open-source projects in TypeScript, JavaScript, Python and Dart, and for each the last 150 changes of its main line, or as many as fitted into 20 minutes. gmst looked at the code before and after every change that touched code: 3,476 in all.

| New lines of code | Changes | Left something | of it: unused code | of it: a near copy |
|---|---|---|---|---|
| Under 200 | 2,445 | 1.3% | 0.5% | 0.9% |
| 200 to 1,000 | 687 | 10% | 1.9% | 8.4% |
| Over 1,000 | 344 | 51% | 27% | 40% |

*Unused* is new code that nothing used yet, and old code that lost its last use. *A near copy* is a new function that has most of its code in common with one that was there. Tests are not counted as copies, nor are steps of a database or built files.

- **Does it stay?** 197 old functions, classes and values lost their last use and had ten or more changes after that. 139 were still there and unused, 31 were in use again, 27 were gone or had moved. New code that nothing used fared better: 229 of 418 were still unused.
- **A big change has more chances** to leave something, so this does not say that its lines are worse. Nor does it say that agents do worse than people: 17% of the changes that name an agent were over 1,000 lines, and 9% of the others.
- **gmst itself did the counting.** We read 40 findings from big changes, one from each of 40. Of 9 unused things 8 were right, and one was in doubt. Of 31 copies all were alike, 11 were of the three kinds that we have left out since, and about 15 of the other 20 we would mend. That makes 23 of the 29 that are left.
- **gmst knew these projects.** It had been tried on them before, and two kinds of false alarm that a first count showed were mended before this one.

## Does an agent do better with it?

We could not show that it does a whole job better or cheaper.

- **Whole jobs.** We took 11 real past changes of open-source projects, gave the request to Claude Opus 5.6, once with gmst and once without, and judged the work by the tests that came with the real change. It solved 8 with gmst and 7 without, with 6% fewer tokens and 4% more time. With 11 jobs none of that is a sure difference. `gmst check`, which came later, found nothing left behind in any of the 22.
- **Only finding the place.** In 18 questions about 9 projects that gmst had never seen, a small agent (Claude Haiku 5.5) that asked `gmst context` first took 41% fewer tokens and 49% less time. It named 76% of the right files, against 83% without. That may be chance, and it points the wrong way. This was a build of late December.
- **Tidying up its own change.** On 1 January 2027 we took 7 real changes of 6 public projects that left something behind, gave each to Claude Opus 5.6 as its own work, and asked it to hand it over. Once it got the words of `gmst check`, and once, without gmst, one sentence: "find and mend anything that your change left unused, and anything in it that the repository had already". Before that we read the 32 things that gmst named, and wrote down which to mend.

  | | with `gmst check` | only told |
  |---|---|---|
  | Of 13 to mend, mended | 12 | 13 |
  | Of 12 to leave alone, taken out or joined | 2 | 0 |
  | Tokens, in the 6 changes where we have both counts | 335,327 | 559,497 |
  | Seconds of the agent, in the same 6 | 377 | 488 |
  | Seconds of gmst, when it has never seen the repository | 167 to 485 | 0 |
  | **Seconds in all, the first time** | **544 to 862** | **488** |

  The one that was not mended is a function that the change itself says is kept for later, so leaving it was fair. Of the two that were joined against our list, neither broke anything that we could see, and for one the list was wrong: the project has a place for code that both its programs share. The agent that was only told also found what gmst had not named: methods and options of a class that nobody uses, helpers written again, and a function that only tests still called. It took out styles that may have been meant for later too. So gmst did not make it tidy up better. It made it cheaper in tokens, in part because the agent did less, and slower the first time. When gmst has read the repository and nothing has changed since, it takes 23 seconds for all 6 together. An agent that works changes the code, so the truth of a later time lies between the two, and we have not measured it.

  What this cannot tell: these are 7 changes, and only ones where gmst had something to say. The list holds only what gmst named, and 12 of the 32 were better left. The time of gmst was measured afterwards, twice, without the small language model that the download has in it, on the same PC, and hangs a lot on what else runs there. We judged it ourselves, by reading, knew which was which, and ran no tests. An agent that is told nothing at all was not in it.

## Work mode

For developers with too many scripts, tools and tests. Choose **Work: code** at the top. **Start** shows the repositories that it finds on this computer. Tick them, press one button, and it looks at all of it. Then it says what to do first, each with a number, the reason and the way to it. **Copy it for my agent** copies the same as a task. On the command line this is `gmst first C:\code`.

![Three scripts that share their code: which one stays, what would go, and the steps](work.png)

Work mode answers four questions about what was written twice:

- **Same code.** Which files have a good part of their code in common, and how much? Like photos that look the same: side by side, with what they share in colour. Other names for variables, other texts, other comments and another layout do not hide a copy.
- **Could be one helper.** Which function was written again in another file, even under another name?
- **Same job, other code.** Which functions do one thing that was thought up twice, by two people or two agents who did not know of each other? No line has to be the same, nor the language: it goes by what the names, the comments and the code speak of, with the small language model on your computer. On ten public projects that it had never seen, 40 of the 55 pairs it showed were right, as two readers judged them, and a third where they did not agree, so read both before you change anything.
- **Same answers.** `gmst try`, inside a repository, goes one step further: it runs them. It takes the functions that only work something out, puts the same input into each, and says which give the same answers, however they are written: `invert` and `flip`, or a loop and a one-liner. It also says which two are nearly the same and for what input they differ, such as `slug("helloWorld")`, as that is often a mistake that nobody saw. It does this for Python, JavaScript and TypeScript, and the last two need Node 23.5 or later. It takes no function that names a file, the network, another program or your environment. The others run in a program of their own, with none of your environment, that ends at once when something in it tries to reach any of these. No such wall is perfect, so use it on code whose tests you would run too.
- **Might do the same job.** Which tests test the same file under the same names, though their code differs? Which tools speak of the same rare things? This is a guess, and it says what it goes by.

**Side by side** puts what is the same on the same line, in one scroll for both. Lines that are the same are green. Lines that differ only by a name or a value are a soft red, with that very word marked. Lines that the other file has in another place are blue. The rest is folded behind `{…}`, and one click shows what differs instead.

Each set also says what could become of it: which file stays, what would go, how many lines that saves, and the steps, and **Copy for my agent**. The number of lines is an estimate.

**Copy for my agent** stands beside everything that gmst does not do itself. See [Give a job to an agent](commands.md#give-a-job-to-an-agent).

With every file you see who uses it (CI, the commands of the project, other files, or nobody), and when it last changed. Put what you want to look into on a list, and copy that list for yourself, a colleague or an agent.

**Worktrees** lists the other folders your repositories are checked out in, by where the last commit of each is: only on this computer, on the server, or in the main version. It does not look for changes that were not committed or for ignored files such as a `.env`, so look in a folder before you remove it.

“Perhaps used” means that another file puts a name together that fits, such as `check-$name.ps1`.

It reads what was committed, through git, and does not touch the folder you work in. Only when you try a plan, of Tidy code or of `gmst fix`, does it add something to a repository: one new branch, in a new folder. “No other file mentions it” is about the files in the repositories that you chose: a script that another one of them starts counts as used. Someone may still start it by hand, or from elsewhere. Needs git. Generated code and code from others is left out.

It reads Python, JavaScript, TypeScript, Dart, Go, Java, Kotlin, Swift, Rust, C, C++, C#, PHP, Scala, Ruby, PowerShell and shell scripts. In a test with 300 files from three repositories, each edited in six ways (other names, another order, cut in half, added to, another layout, other texts), it found more than nine out of ten of each kind.

## Code debt

What should you do first about your code? Under **Work: code**, press **Code debt**, or run `gmst debt C:\code`. You get a short plan for each repository, in three parts, with the files to begin with:

1. **What can hide a mistake.** Errors that are caught and that nobody hears of, a forgotten `.only`, and the errors that your other checks found.
2. **What may be able to go.** Files, functions and types that nobody uses, code that only tests use, in a package for others what nobody in it uses and it does not name as its offer, scripts that may have done their one job, and tests that are switched off.
3. **What makes the work slow.** Functions that are hard to follow, big files that change all the time, types that are switched off, and old notes.

Below the plan are the whole lists. What each goes by:

- **Errors that nobody hears of:** an empty `catch`, one that only writes a line in a log, or one that gives back something plain after a call to a server. One with a comment is left out, as somebody thought about it.
- **Code that nobody uses:** it begins where the program or a script begins, and follows every import and name from there, in TypeScript, JavaScript, Dart and Python. With each one you see what only that uses, so it can go in one change. It also lists what a search would call unused but is in use, and why: such as a name that is put together while the program runs. In a package that is made for others, what they may use is not on the list. It can still be wrong, so build and run the tests after you remove something.
- **What the app carries and nothing uses,** for React Native and Flutter: pictures, fonts and sounds that no code names, styles that nothing wears, and packages that nothing brings in. Where a name is put together while the app runs, the whole folder is left out. For packages it needs a lock file that says what each package wants beside it: npm 7 and later, pnpm, Bun, or Yarn 2 and later.
- **Functions that are hard to follow:** each `if`, loop and the like is a point, and more points the deeper it lies. 25 points, or 15 in more than 150 lines.
- **Types that are switched off:** `any`, `as unknown as`, `dynamic` and `Any`. Not `Map<String, dynamic>` and its like, which are the way to read JSON.
- **Scripts that may have done their one job:** backfills, one-off fixes and the like that nothing in your repositories starts and that have not changed for two months.
- **Tests that are switched off,** for JavaScript, TypeScript, Python, Dart, Go, Java, Kotlin, C# and Ruby. A test that hangs on a condition is not counted.
- **Big files that change all the time,** by git. **Notes for later:** TODO, FIXME, HACK and XXX. **Checks that were told to be quiet,** such as `eslint-disable` and `noqa`.

**Your other checks, in one place.** Add a report of ESLint, TypeScript, Dart, Semgrep, Stryker, Knip, Ruff or mypy, or any SARIF file, and its findings are on the same page and in the plan (`gmst debt --report eslint-report.json`). It does not start them. For each check that is set up in a repository it shows the command that makes the report. As long as there is none, it says so, and never that nothing was found.

The plan and each list can be copied as a to-do list, for yourself or an agent. `gmst debt --plan` prints the plan, and `gmst debt --page > debt.html` makes one web page of all of it, to send or to keep. When you look again it says whether there is more or less than a month ago. It changes nothing.

## Before you change it

`gmst context "let people sort bookmarks by date"`, inside a repository, says where that change goes, in one answer that is short enough to read whole:

- **The likeliest ten files,** each with the lines that will most likely change, the function that they are in, who uses it, what it uses and which tests it has. A number such as [3] is the third file of the list.
- **Up to fifteen more,** each with the one line that says the most.
- **Up to twenty after those,** by their names alone, folder by folder.
- **Changes like this one** that were made before, and which files they touched.

It goes by what stands in the code, by which file loads which, by what your history says about each file, and by a small language model that runs on your computer. When the words of your question stand nowhere in the code and its history, it says so, and gives no list that only looks sure. It reads code and pages, and not settings, documents or translations. Use the words of the issue. The more the messages of your commits say, the better it gets. `--json` is for programs. It can be wrong.

For an agent, put this in its instructions: “Before you look for the place to change, run `gmst context "what has to change"`. It has searched the code and the history, so go on from what it shows, and search on only for what is missing there.”

**What it saves, and what it does not.** Asked which files have to change, in 18 real changes of nine projects that gmst had never seen, a small agent (Haiku 5.5) used 41% fewer tokens and half the time with it. It named fewer of the files: 76%, against 83% without. That one gap could be chance, but our other tests pointed the same way. This was the build of 30 December, a little older than this one. For a whole job we saw no clear gain: of 11 real past changes, a larger agent (Opus 5.6) got 8 right with gmst and 7 without, judged by each project's own tests, with 6% fewer tokens and 4% more time, not counting the first read of the repository. With so few jobs, none of these is a sure difference. So use it to find your way, and not to make every job cheaper.

## Before you write it

`gmst before "escape text for an email"`, inside a repository, or **Your tools → Before you write it** in the app, answers one question: is it here already? It knows the functions, classes, scripts and commands that were committed. The answer is one of four:

- **Use this one.** It is there: the file and line, what it says it does, and who uses it.
- **Merge first.** It is there more than once: which one to keep, what the others can do that it cannot, and which files have to move.
- **Look first.** These come close. Perhaps one of them does a part of it.
- **Build it, it seems.** Nothing clearly does this. It shows what comes closest, and where things like it live.

In Python, JavaScript, TypeScript and Dart it knows who uses what. In Go, Java, Kotlin, Swift, Rust, C, C++, C#, PHP, Scala, Ruby, PowerShell, shell scripts, Vue and Svelte it knows the functions, but not who uses them, and it leaves out very short ones. It says so when there is code that it could not read.

The first time it reads the whole repository, which takes about half a minute for ten thousand files. After a new commit it takes about ten seconds, and else a few. It can be wrong. In a test with 32 questions about things that were there, in two real repositories, it said “build it” for 6. So look at what it shows as well. `--shared` asks about the main version that everybody shares, and `--json` is for programs.

Ask in more than one way: `gmst before "escape text for an email" --or "html entities" --or escapeHtml`. That finds much more, as it goes by words and names.

For an agent, put this in its instructions: “Before you write a function or a script, run `gmst before "what it should do" --or "the same in other words" --or theNameYouWouldGiveIt`, and read what comes close before you build.”

**Stop new repeats.** `gmst new`, or **What my branch adds** in the app, compares your branch with the main line, and lists the functions it adds that the repository has already, also under another name. What moved or was only edited does not count, and neither does what was there twice before. A file that it cannot read is named, and does not make the check fail. In a check on pull requests:

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0
- run: pip install git+https://github.com/Steelo-Labs/GetMyShitTogether
- run: gmst new --against origin/main --check
```

Is one of them meant to be there twice? `gmst keep src/a.ts:rows "it runs without the shared code"` prints the lines for `.gmst.toml`. Commit them, and nobody has to ask again, in Code debt neither.

**What does a change leave behind?** `gmst check`, inside a repository, compares the folder as it is now, with what is not committed yet, with the place where your work left the main line. It lists new code that nothing uses, old code that was in use before this change and is not any more, and functions that were here already. After that come those that may do the job of one that is there, in other words: that is a question, and no finding. It ends with 1 when there is something to mend, so a check on pull requests can use it too. `gmst check --setup` prints what to add so that Claude Code, Codex or Cursor gets this by itself whenever it is about to stop, each thing once. In Claude Code it begins to read when the session begins, on the side. The first look reads everything. In 7 projects of 260 to 1,500 code files that took the Windows download of 0.9.0 between 6 and 96 seconds, each four times on a PC with 24 threads, and the next version between 7 and 47. The two largest went from 65 to 96 seconds down to 35 to 47, and the small ones did not get faster. On the small computers of GitHub, 36 projects together took 18% less. After the first look it took 4 to 12 seconds when nothing had changed, and longer when something had. It knows who uses what in TypeScript, JavaScript, Python and Dart, and it can be wrong.

**All of it at once.** `gmst patch` writes one patch for the whole repository: every unused thing that can go without a question, with what only it used, and the Python imports that their file does not use. It also makes one of what is there more than once: the same function in several files, and lines that a file of Python, JavaScript or TypeScript repeats with a name or a value changed, such as how each test begins, and parts that the pages of Django repeat, which become a page that they include. Lines that several files of JavaScript or TypeScript have, the same but for the remarks in them, become one function that these files bring in. What a test expects stays in the test when it differs, and goes along when it is the same everywhere. `--no-merge` leaves that out. gmst does not put it in place, and runs nothing. `git apply` does that, and your own tests say whether it is right. What it left out is named with the reason. When it is not sure, it leaves a thing alone: a value that a call makes, as somebody may listen from then on, an import that may do something when it is loaded, and all that your `.gmst.toml` keeps. It is as sure as the search is: a use outside of your repository, or a name that is put together while the program runs, it cannot see.

**Is it cleaner now?** `gmst compare` counts the same things before and after your branch: what there is to read, in lines and in tokens, what nobody uses, what is there twice, and what is hard to follow. It says what became worse too. Any two versions will do: `gmst compare --from v1.2 --to main`. Where the code grew by more than a tenth, it weighs them for each 1,000 lines, as more code is not worse code. There is no mark out of ten, as that would hide which of them moved. `gmst compare --public` puts your project beside 39 public ones, for each count by itself: where it is better than most, and what to begin with. A count goes by the code that gmst can read for it, and what it cannot read is named.

**Help**, at the top or with F1, explains each page and lists the keys.

## One of what was written again

The same helper in nine test files? `gmst fix C:\code\shop`, or **Tidy code → One of what is there twice** in the app, shows which functions are there more than once, word for word, and where one of them could live so that the others bring it in. It works for JavaScript, TypeScript and Python, in tests and scripts, and with `--product` in the rest of the code too.

- **It takes only what is certain:** the same text, with the same numbers and words in it, where every name from outside means the same thing in each file. A name that it does not know is a reason to leave it.
- **All else is for you or your agent,** with the reason: it uses something that its own file makes, it is used while a mock is set up, it goes by its own place, or it is in two packages.
- **One that is there already is used** when others can bring it in. Else it makes a small file near all of them, such as `tests/helpers/make-bed.ts`. Imports that only the old copy used go too.

This is a plan, and it changes nothing. `--try` makes it on a new branch, in a new folder beside your project, with **one commit for each function**. It runs your own tests there before and after. When they do not pass, it looks for the one that breaks them, leaves that one out and says so. The folder you work in is not touched, and git keeps the old version of every line. You or your agent look through it, take on what is left, and merge.

An agent has no terminal to type a yes in. The plan shows the fixes and every command that would run. The agent says yes to exactly that, by its id: `gmst fix C:\code\shop --try --yes 0b7b8561`. When something newer was committed, or with other commands, the id is another one and nothing happens.

## Tidy code

Forty loose scripts in one folder? Under **Work: code**, press **Tidy code**, or run `gmst tidy C:\code\shop`. It proposes folders by what the scripts do, such as `scripts/check` and `scripts/release`, and uses the ones you have. Then it shows every line that would change with them.

- **What it follows:** imports of JavaScript, TypeScript, Python and Dart, commands in `package.json`, workflows and shell scripts, paths in other files and documents, and what a script knows of its own place, such as `__dirname`, `Path(__file__).parent` and `$(dirname "$0")`. Only the path in a line changes.
- **What stays:** a script that is named anywhere in a way it cannot follow for certain. That can be a name that is put together while the code runs, a program that goes through the folder, a pattern such as `scripts/*.sh`, or another of your repositories. It says which file and line. Two scripts that seem to do the same job stay as well, for you to choose from.
- **Your own moves:** change a folder on the page, or run `gmst tidy C:\code\shop --move scripts/a.py=tools/a.py`.

This is a plan for what was committed, and it changes nothing. Copy it for yourself or an agent, or press **Try it on a branch** (`gmst tidy C:\code\shop --try`):

1. It makes a new branch with the change, in a new folder beside your project, such as `C:\code\shop-tidy-1`. The folder you work in is not touched, and neither is what you did not commit.
2. There it runs your own tests, before and with the change. It finds the commands in the project, such as `npm run test` or `pytest`, and you pick which. They run as if you typed them, so pick none that changes something live.
3. It says what it saw: the tests pass with the change, do not use this branch, or it cannot tell, for example because a test failed before already.

It never merges, pushes or removes anything. You look through the change and merge it the way you always do. A test says nothing about a script that it does not run, and nobody can see a script that somebody starts by hand or from another computer.

## Folders that are tangled

When `cart` needs `stock` and `stock` needs `cart`, nobody can read, test or move one of them alone. `gmst untangle C:\code\shop`, or **Tidy code → Tangled folders** in the app, finds these circles between the folders of your code, for JavaScript, TypeScript, Python and Dart.

- **Which imports go the wrong way:** it looks for the order of the folders that the fewest imports go against, and shows those.
- **Which moves help most:** it tries to move one file at a time, counts again after each, and shows the ones that end the most, one after the other, with the count before and after. A file goes where most of its ties are, or to a shared folder when several folders use it.
- **Then you or your agent decide.** `gmst tidy C:\code\shop --move FROM=TO --try` makes one of the moves on a branch, with every import that changes with it, and runs your tests. It cannot follow every way to name a file, such as `@/cart/money`: `gmst untangle` says for each move whether you have to do it by hand, and why.

`gmst tidy` does the same for scripts that are stuck: it says which few lines hold back the most of them.

## The commands for every day

A repository with three hundred commands has no commands that anybody can find. `gmst commands C:\code\shop`, or **Your tools → For every day** in the app, shows about twenty, by the job they do: set up, start, check, build, release, data, clean up. It picks them by use: what the README and the other documents name, what the checks run, and what other commands start. A script that people use and that has no command counts too.

- **A warning where it matters.** It follows each command into the scripts and the other commands that it starts, and says when one may change what is live or take something away, with the file and the line. No warning is no promise: it reads, and runs nothing.
- **All the others:** `gmst commands --find "seed the database"`, or `--all`.
- **As a file:** `gmst commands --write md > COMMANDS.md` makes a page for people and agents. `--write package.json`, `make` or `just` prints what to add, so that the scripts without a command get one.

## Your tools

Is there a script for this already? Under **Work: code**, press **Your tools**. It makes one list of every script, test, hook and command in your repositories: what each one says it does, what starts it, and when it last changed.

- **Find a tool:** say what it should do, in your own words, before you or an agent writes it again. It finds a tool that says it in other words too: a small language model ([bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5)) on your computer compares what the two mean. When nothing is about it, it says “Probably not” and shows the closest three. Tests stay out unless you ask for them. It goes by what a tool says about itself, in its first lines, its name, its messages and your documents, so one that says nothing is hard to find. In a test with 58 questions about four real repositories with 1,900 tools, a right answer was in the first three for 36 of them and in the first ten for 41. By words alone it was 26 and 36. The model reads English best.
- **All of them**, grouped by the work they do.
- **Worth a look:** commands that start something that is not there, two commands with one name, copies that went their own way, tools that seem to do the same job, and tools that nothing starts.
- **Hooks:** what runs by itself, at which moment and in which order, and which two say nearly the same. It reads those of Claude Code, Codex, Cursor, pre-commit, Lefthook, Husky and git.

It reads commands from `package.json`, Makefiles, justfiles, Taskfiles, Melos, `pyproject.toml` and GitHub workflows. It starts none of them. Files that say a program made them are left out, and it tells you how many. What looks like a key or a password in a command is left out of the list, but do not count on that: a key does not belong in a repository.
