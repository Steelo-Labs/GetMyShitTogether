![Get My Shit Together](docs/banner.png)

# GetMyShitTogether

Find what your code does not need. Tidy the drive it lives on. Delete nothing.

```
pip install "getmyshittogether[app,pdf,photos,scans] @ git+https://github.com/Steelo-Labs/GetMyShitTogether"
cd your-project
gmst first . --product
```

`gmst first` reads your repository and says what to do first: how much there is of it, why it matters, and the command that shows each file and line, such as `gmst job unused`. It looks for:

- **Code that nobody uses**, and code that only its own tests still use
- **The same thing written twice**, in scripts and tests, and with `--product` in the rest of the code too
- **Errors that nobody hears of**, and a forgotten `.only` that keeps your other tests from running
- **Functions that are hard to follow**

`gmst debt .` gives the whole lists, and also names tests that are switched off and big files that change all the time.

![What to do first in a made-up shop: errors that go unheard, copies, code that nobody uses, each with a button that hands it to an agent](docs/start.png)

It changes nothing by itself. `gmst fix --try` and `gmst tidy --try` make a change on a new branch, run your own tests there, and leave the merge to you. `gmst job` hands one finding to a coding agent as one pull request's worth of work.

It runs on your computer. There is no account and no upload, and your code goes nowhere.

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
- **These are builds of late December 2026.** gmst holds back more now: on one TypeScript set that it knew, it went from 89% to 74% found.

So build and run your tests after you take something out.

## Start

**Windows:** download [GetMyShitTogether.exe](https://github.com/Steelo-Labs/GetMyShitTogether/releases/latest/download/GetMyShitTogether.exe) and double-click it. There is nothing to install. It is not signed, so Windows may say it does not know the program: choose **More info**, then **Run anyway**.

**A Mac with Apple silicon:** download [GetMyShitTogether-mac.zip](https://github.com/Steelo-Labs/GetMyShitTogether/releases/latest/download/GetMyShitTogether-mac.zip), open it, and drag the app to your Applications folder. It is signed by Steelo Labs and checked by Apple. macOS asks before the app may see your Downloads, Desktop or Documents.

**Linux, an Intel Mac, or with Python 3.12 or newer:**

```
pip install "getmyshittogether[app,pdf,photos,scans] @ git+https://github.com/Steelo-Labs/GetMyShitTogether"
gmst
```

It opens with what stands out: a drive that is nearly full, a Downloads folder that is out of hand, code that was written again. Pick one of those, or open a drawer yourself. The app has a window of its own: no browser, and no web address on your computer. Where the window cannot open, such as on a Linux without GTK or Qt, the same thing opens in your browser. `gmst ui --browser` asks for that.

`app` is the window. `pdf` lets it read PDF files and `photos` lets it compare pictures. `scans` lets it read scans and photos of papers. It needs about 300 MB, and nothing is fetched later. The downloads can do all of it.

One part comes only with the downloads: the language model. Without it there is no list of the same job in other code, and `gmst context`, `gmst before` and the search in Your tools work, but go by words and not by what they mean. To add it, clone this repository and run `python packaging/model.py ~/.local/share/gmst/model` (on Windows: `python packaging/model.py %LOCALAPPDATA%\GetMyShitTogether\model`).

To try it on something harmless first, make a messy drive out of nothing:

```
git clone https://github.com/Steelo-Labs/GetMyShitTogether && cd GetMyShitTogether
python tests/make_demo.py demo
python -m gmst ui demo
```

## Work mode

For developers with too many scripts, tools and tests. Choose **Work: code** at the top. **Start** shows the repositories that it finds on this computer. Tick them, press one button, and it looks at all of it. Then it says what to do first, each with a number, the reason and the way to it. **Copy it for my agent** copies the same as a task. On the command line this is `gmst first C:\code`.

![Three scripts that share their code: which one stays, what would go, and the steps](docs/work.png)

Work mode answers four questions about what was written twice:

- **Same code.** Which files have a good part of their code in common, and how much? Like photos that look the same: side by side, with what they share in colour. Other names for variables, other texts, other comments and another layout do not hide a copy.
- **Could be one helper.** Which function was written again in another file, even under another name?
- **Same job, other code.** Which functions do one thing that was thought up twice, by two people or two agents who did not know of each other? No line has to be the same, nor the language: it goes by what the names, the comments and the code speak of, with the small language model on your computer. On ten public projects that it had never seen, 40 of the 55 pairs it showed were right, as two readers judged them, and a third where they did not agree, so read both before you change anything.
- **Same answers.** `gmst try`, inside a repository, goes one step further: it runs them. It takes the functions that only work something out, puts the same input into each, and says which give the same answers, however they are written: `invert` and `flip`, or a loop and a one-liner. It also says which two are nearly the same and for what input they differ, such as `slug("helloWorld")`, as that is often a mistake that nobody saw. It does this for Python, JavaScript and TypeScript, and the last two need Node 23.5 or later. It takes no function that names a file, the network, another program or your environment. The others run in a program of their own, with none of your environment, that ends at once when something in it tries to reach any of these. No such wall is perfect, so use it on code whose tests you would run too.
- **Might do the same job.** Which tests test the same file under the same names, though their code differs? Which tools speak of the same rare things? This is a guess, and it says what it goes by.

**Side by side** puts what is the same on the same line, in one scroll for both. Lines that are the same are green. Lines that differ only by a name or a value are a soft red, with that very word marked. Lines that the other file has in another place are blue. The rest is folded behind `{…}`, and one click shows what differs instead.

Each set also says what could become of it: which file stays, what would go, how many lines that saves, and the steps, and **Copy for my agent**. The number of lines is an estimate.

**Copy for my agent** stands beside everything that gmst does not do itself. See [Give a job to an agent](#give-a-job-to-an-agent).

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

**What does a change leave behind?** `gmst check`, inside a repository, compares the folder as it is now, with what is not committed yet, with the place where your work left the main line. It lists new code that nothing uses, old code that was in use before this change and is not any more, and functions that were here already. After that come those that may do the job of one that is there, in other words: that is a question, and no finding. It ends with 1 when there is something to mend, so a check on pull requests can use it too. `gmst check --setup` prints what to add so that Claude Code gets this by itself whenever it is about to stop, each thing once. It knows who uses what in TypeScript, JavaScript, Python and Dart, and it can be wrong.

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

## Free space

Under **Work: code**, press **Free space**. It finds what your tools can make again and nobody used for a while: `node_modules`, `.venv`, build folders, test caches, and the caches under [Dev mess](#dev-mess). Not only in your projects, but also in every worktree of them.

- **Find my projects** looks for repositories on every drive, so you do not have to know where they are. You can also add a folder.
- It goes by the file beside a folder, not by its name alone: `build` counts beside a `pubspec.yaml` or a Gradle file, and not beside your notes.
- It leaves alone what changed in the last week, what a running program works in, what git keeps, a `build`, `bin`, `obj` or `target` that git does not ignore, a folder with a repository in it, and a build with something that may be your only copy, such as a release app, a key, a database or a `.env`. The page says why for each, and it checks all of it again just before it moves anything.
- You pick, and each folder goes to `_SetAside` on its own drive in one piece. **That frees no space yet.** The space comes back when you empty `_SetAside`. Until then, **Put back** returns it.
- The sizes count what really comes free. Files that pnpm or uv share between projects do not count until the last one goes.

## This computer

Is something wrong with this computer? Press **This computer** at the top, or run `gmst pc`. It says what needs you now, what is worth a look and what is fine, each with what to do about it.

- **Room:** drives that are nearly full. It notes the free room once a day when you look. With three notes over five days it can say when a drive will be full.
- **Drives:** what each drive says of its own health: failing, lost data, worn out, too hot. On Windows this needs no administrator. On a Mac or Linux it does, so there the page only says where to look.
- **Memory:** what is free, and which programs use the most. On Windows also how much it has promised to programs, as new ones fail to start when that runs out. It counts what the page file can still grow.
- **Programs:** developer programs, such as `node` or `python`, that have run for over six hours though what started them has ended. It leaves out services that the system itself starts.
- **Start, updates, protection:** what starts with the computer (on a Mac only the background helpers, not your login items), updates that wait for a restart, and on Windows whether the virus protection and the firewall are on.
- **Terminal:** folders in PATH that are gone, and commands that you have several of.

It only looks. It ends no program and changes no setting.

## Your drive is a mess too?

Point it at a drive or a folder. It shows you what is in there, finds the exact duplicates, and proposes a place for every loose file. You read the plan, change what you like, and only then does anything move. You can put everything back.

![A move: folders on the left empty into folders on the right, then the map goes from a mess to tidy](docs/move.gif)

## What it looks like

**The scan.** The map builds while the drive is read, and a first plan is there before the search for copies begins. Extra copies get stripes as they are confirmed. So you can judge early if you trust it. Stop when you like: once all files are listed, it keeps what it found.

![A scan at work: the map, the first plan and the extra copies so far](docs/scan.png)

**The map.** Every block is a folder. Point at a block to see where it goes, click it for the details. What the tool never touches, such as Windows, programs and hidden folders, is on it too, so that the map adds up to the drive. **After** shows the same files where the plan puts them.

![The map of a messy drive](docs/now.png)

**Similar photos.** A smaller copy, one that a chat app saved again, or a few shots of one moment. You see them side by side and say for each: **Keep** or **Set aside**. The tool chooses nothing, and one of each set always stays.

![Photos that look the same, side by side, with a choice for each](docs/similar.png)

**The plan.** What moves, where to, and why. Rename a folder, switch it off, place one file yourself, or change all files of a folder at once. It learns from that: the next file like it goes to the same folder, and says why.

![The plan, folder by folder](docs/plan.png)

**Duplicates.** One copy of each file stays. Choose another one to keep, keep more than one, or say once that the ones in a folder of your choice always stay.

**Clear out.** Leftovers, old installers, zip files you already unpacked, parts of old projects that can be made again, and big things nobody touched for years. Each one comes with its reason and waits for your answer: keep it or set it aside. Without an answer it stays.

**Dev mess**, also under Clear out: caches, old downloads and test folders that developer programs leave in hidden places. See [below](#dev-mess).

![Things you may not need, each with its reason and a choice: keep or set aside](docs/clear.png)

**Done.** What changed, before and after, and one button to put it all back.

![Before and after](docs/done.png)

## What it promises

- **It never deletes a file.** The code has no call that can, and a test reads the source to keep it so.
- **It never overwrites a file.** The operating system refuses the move if the name is taken.
- **It moves nothing by accident.** You hold the button for a second, or type the number of files. That yes counts for the plan you read, not for a later one. Putting files back asks as well.
- **It moves files only within one drive**, by renaming them. It never copies and deletes.
- **It keeps one of everything.** Just before a duplicate moves, it is compared byte for byte with the one that is kept.
- **You can put everything back**, even after a crash or when the drive has a new letter. Each move is written to a journal before it happens.

## Where things go

| Group | Inside |
|---|---|
| `Documents` | Finance, Legal, Personal, Work, Learning, Books |
| `Media` | Photos, Videos, Audio, Design, by year and by album |
| `Software` | Installers |
| `Archives` | Zip files whose name does not say what is inside |

`Pictures`, `Photos`, `My Pictures` and a phone's `DCIM` are one place under different names, so they end up together in `Media/Photos`. The same goes for music and films. An album or a trip keeps its name and stays in one piece, under its year unless it grew over many years. Three or more papers with the same case number get a folder of their own.

Extra copies go to `_Duplicates`. Loose files that nothing can place go to `_Review`, for you to sort by hand. What you set aside goes to `_SetAside`, which was called `_ToDelete` up to version 0.5. All three keep the path the file had. What you delete from there is up to you.

### Folders within folders

A folder that would get too many files is split:

- **Photos** by the days they were taken, such as `2024-07-12 to 14`, or else by month. The date comes from the camera or the name of the file. The day of a download is never shown as the day of a photo.
- **Papers** by who they are from, when several share a name or a sender.
- **Cases** by their number, also when it only stands in the text, and with the parties when the files agree on them: `AB123456 Hollis v Pryce`.

A paper goes to **a folder you already have** when the name of the file has the name of that folder, or when its case number is on other files in there. If two folders fit, it goes to neither. Click a folder in the plan to rename the folders in it, or to keep its files together.

## What it leaves alone

- System folders, installed programs and game libraries
- Code repositories, video edits, music sessions and other projects whose files refer to each other
- Folders that OneDrive, Dropbox, Google Drive, iCloud or Nextcloud sync, and files that are only in the cloud. That includes a Mac's Desktop and Documents when iCloud keeps them
- Mac apps, photo libraries, and Pages, Keynote or Logic files that are really a folder. They stay where they are, even in Downloads
- Hidden folders. The check for dev mess weighs a few known ones, and moves nothing
- Links, hidden files, shortcuts, mailboxes, databases and disk images
- Folders you named yourself, with two exceptions: one that lies in Downloads or on the Desktop, and an album of pictures, films or music. Those are planned as a whole or not at all. If one of its files is open in another program at that moment, that file stays behind and is listed
- A copy of a whole computer (`Old Mac/Users/ann`), as it may be someone else's
- Any folder you tell it to: open it on the map and choose **Leave this folder alone**. Nothing in it moves, and its files do not count as copies of yours. It also holds when you open another folder on that drive, or the drive gets a new letter
- Music that a playlist or a player's library points to, and photos in a Lightroom catalogue. It can only see playlists and catalogues on the drive you opened, and no catalogue deep inside a project folder
- On Windows, files whose new path would be too long for many programs
- The drive that runs the computer: you can look at it, but open your own user folder to sort

Some programs remember a file by its place, such as a list of recent files. They will not find a file that moved.

After an undo, the folders it made are still there, but empty. It does not remove folders either.

## Scan a whole drive the quick way

Windows keeps one list of every file on an NTFS drive. Reading that list is much faster than opening every folder, above all on a hard disk. Only an administrator may read it, so Windows asks for your permission.

A small helper gets that permission, not the tool. It opens the drive for reading only, sends names, sizes and dates to the tool over a connection inside your computer, and ends. If you say no, the tool opens the folders one by one instead. Folders that you may not open yourself stay closed either way: the map shows how big they are, and nothing of what is in them.

## How similar photos are found

Every photo is opened once and turned into a tiny picture and a number. Photos whose numbers are close are compared by their tiny pictures. In a test with 259 real photos, over 99% of the smaller and recompressed copies were found. Two different papers on the same desk were not a match. Among 3,425 screenshots it made 31 sets; of the 24 looked at, one was wrong: two pages with the same layout.

Each photo also gives its sharpest corners, up to 300 of them. Photos that share enough corners in the same arrangement are opened again and laid over each other, and only what fits everywhere counts. So any part of a photo is found, whatever its shape. In a test with 900 real photos at a time, three times over, with 300 changed copies among them each time, it found 94% of the free crops, 96% of those that were also black and white, 98% of those cut to a square, 99% of the copies that were made much darker (to 45%) and 97% of those made much brighter (to 160%).

Shots of one moment share most of their corners too. They are told apart by the one thing that moved, if it is big enough: in a test, a piece of a fifth of the height that lay elsewhere was seen in 98 of 100 photos, one of a tenth in 61 of 100. Two invoices from one shop look the same as well. Once both were read, their numbers tell them apart.

Films are compared when you tick **Look at the films too**, on Windows. It only looks at films that are as long as another one, and it goes by the small picture that Windows makes. For a film that was saved again, Windows often picks another moment. So it finds only about half of those copies, and no more than that should be expected.

A match is a question, not a proof: look before you choose.

On a hard disk this can take an hour or more for a hundred thousand photos, so it only runs when you ask. It goes on where it stopped.

## How scans and photos of papers are read

A picture that is called `IMG_4031.jpg` may be a photo of your dog or of an invoice. So each picture gets a quick look: are there several lines of text on it? If so, it is read, and it goes where its words say. A PDF without text in it, as a scanner makes, is read as well. All of it happens on your computer, with [RapidOCR](https://github.com/RapidAI/RapidOCR), and nothing is sent anywhere. The library that runs its models (onnxruntime) reports to Microsoft how it is used, unless you tell it not to. This tool tells it not to before it starts.

In a test with 40 real receipts from shops among 128 photos, 38 receipts went to the invoices, and no photo was taken for a paper. Of 72 made-up letters, bills and forms in ten languages, some of them blurred or on their side, all went to the right place. On 50 old office forms it read 91% of the words. It reads print, and hardly any handwriting. Blurred print in Polish or Czech is hard for it.

The first plan is there before the reading starts. The quick look takes about 20 thousandths of a second for a picture on a fast computer, and the reading about half a second for a page, so a hundred thousand photos take half an hour or more, once. **Skip the rest of the reading** makes the plan with what it has. To leave it out, turn it off under **How to sort**, or use `gmst plan --no-scans`.

## Use a local model

Rules place most files by name, folder and content. A model on your computer can place the rest. Start one, then choose it under **Plan → How to sort**.

| Server | Models |
|---|---|
| llama.cpp | Decision models such as [Clef-2](https://huggingface.co/ggml-org/Clef-2-GGUF), which answer with a probability for each folder. Any chat model too |
| Ollama, LM Studio | Any chat model |

With llama.cpp, give it room for a whole page of text at once: `llama-server -m model.gguf -c 8192 -b 4096 -ub 4096`.

A chat model can also suggest folders that fit your files, and give a name to the photos of one day or to a case. A decision model that can see picks a subject for the photos of a day, such as “Birthday” or “Food”, or none if it is not sure. A decision model that can see gets pictures directly, so a photo of a receipt lands with the receipts.

The tool only talks to a model on `127.0.0.1`. A model picks from your list of folders and suggests names for groups of files. A name is made safe before it is used, and you see it before anything moves.

## Dev mess

Programs such as npm, Gradle, VS Code, pip and pytest fill hidden folders with downloads and leftovers. This is the one thing the tool can also check on the drive that runs the computer. Press **Look for dev mess** under **Clear out**.

- It goes by [a list of known programs](gmst/mess.py) and finds where each keeps its things: the usual place, and the one your settings name. For npm, pnpm, Yarn, pip and uv it looks in their settings files, and keeps nothing but that path. It looks at nothing else in the hidden folders, and of the caches it reads names, sizes and dates.
- Things are grouped by how they come back: finished with, comes back by itself, or comes back when you ask for it.
- It never clears them, and Clear out does not offer to move them either; **Free space** in work mode does, if you pick them. You get the path and, where the program has one, its own command to clean up. A command is only shown if it cleans the very folder on that line. That matters when you moved a cache to another drive and the old one stayed behind.
- What changed in the last week is left out (for the installers VS Code keeps: the last day), and so are Docker, emulators, virtual machines and models. The page says why.
- A date in the future counts as no date.

## Command line

`pip` gives you the `gmst` command. Without Python, download [gmst.exe](https://github.com/Steelo-Labs/GetMyShitTogether/releases/latest/download/gmst.exe) or, for a Mac, [gmst-mac](https://github.com/Steelo-Labs/GetMyShitTogether/releases/latest/download/gmst-mac).

All that the app does with your files and your code, you can do here too. `gmst --help` shows every command by what it is for, and `gmst plan --help` one of them.

```
gmst first C:\code        what stands out on this computer and in your code, and the command to go on with
gmst job                   one job for your agent, as big as one pull request. --patch writes the change, --check says whether it is done
gmst scan  E:\            what is there, and how much of it twice
gmst scan  E:\ --quick    the same, much faster for a whole Windows drive
gmst leave E:\ "Dad"      leave a whole folder alone
gmst show  E:\            what is in it, the biggest first. gmst show E:\ Photos looks in one folder
gmst plan  E:\ --full     where everything would go
gmst place E:\ E:\a.pdf --in "Tax and pay"   say yourself where a file goes. --stay, --back and --unlearn too
gmst folders E:\          the folders of the plan. --name KEY=NAME gives one another name
gmst settings E:\         how to sort. gmst settings E:\ NAME=VALUE changes it
gmst dupes E:\            copies of the same file. --keep FILE says which one stays, --keep-in FOLDER says it once for all
gmst alike E:\            photos that look the same but are not the same file. --keep FILE sets the others aside
gmst clear E:\            what you may not need: keep it or set it aside
gmst mess                 what developer programs left behind, and how it comes back
gmst code  C:\code        what was written twice in the scripts, tools and tests of your repositories, and their worktrees. --set 1 gives all that is needed to do the first one
gmst pc                    how this computer is doing: drives, memory, what starts and what was left running
gmst free  C:\code        what your tools can make again, and how much room it takes. --move sets it aside, --back returns it
gmst debt  C:\code        what to do first about your code: hidden errors, code that nobody uses, hard functions and more. --report adds what other checks found, --only unused gives one list
gmst tidy  C:\code\shop   which scripts could go into folders, and what would change with them
gmst fix   C:\code\shop   functions that were written again, word for word, and one place for each. --try makes it on a new branch and runs your tests
gmst tools "remove old test accounts"   do we have that already? Without a question: what is worth a look
gmst tools --look C:\code  make that list, or make it again
gmst context "what to change"  inside a repository: where this change goes, with the code, who uses it and its tests
gmst try                   runs small functions with the same input: which give the same answers, however they are written
gmst before "retry a call"  inside a repository: is it here already? Use it, merge first, look first, or build it
gmst compare               is it cleaner now? The same counts before and after your branch, or for any two versions
gmst compare --public      how does it stand beside public projects? One line for each count, and what to begin with
gmst new                   what your branch adds that is here already. --check makes a check fail
gmst commands              the commands of a repository that people need every day. --find finds another one
gmst untangle              folders that need each other, and the moves that help most
gmst keep src/a.ts:rows "why"   the lines for .gmst.toml that say why something stays
gmst apply E:\ --dry-run  do every check, move nothing
gmst apply E:\            move it, after you type the number of files
gmst runs  E:\            what was done before
gmst undo  E:\            put the last run back
```

### For an AI agent

An agent can do the whole job for you, with your files as well as your code. Put this in its instructions: “`gmst --help` shows what gmst can do. Add `--json` to read an answer. Show me the plan before you carry it out.”

```
gmst scan E:\ --json
gmst plan E:\ --json --full     every move, and the id of the plan
gmst apply E:\ --plan 1f0c62d9   carries out that plan and no other
gmst undo E:\ RUN               the run is in the answer of apply, and in gmst runs E:\
```

It has no terminal to type a yes in, so its yes is the id of the plan that it was shown. When the plan is another one by then, nothing happens. The same goes for `gmst fix --try --yes ID` and `gmst tidy --try --yes ID`. With `--json`, only the answer goes to the standard output.

### Give a job to an agent

What gmst can do from beginning to end, you review and accept in the app. For the rest of your code there is **Copy for my agent**, beside each number, each list and each thing in it. The same on the command line:

```
gmst job                         which jobs there are
gmst job unused                  the first ten things that nobody uses. --part 2 gives the next ten
gmst job unused-3f2a1c0b --patch out.patch    one job by its name, and the change as a patch
gmst job unused-3f2a1c0b --check              in the folder of the branch: is it done, and what was won?
```

- **All that the agent needs is in it:** what and where, how it was found, what to do, what to leave alone, and which commands test it. The agent does not have to search for it again.
- **For code that nobody uses there is a draft,** as a patch: with the imports that go with it, and every other place that has the same name. What it cannot take out safely stays out of the patch, with the reason. gmst writes the patch and does not carry it out.
- **It ends with a check.** `--check` reads the branch, and says what is still open and what was won: lines of code and of tests, files, functions that were there twice. Put that in your pull request. It does not run your tests: the agent does.
- One job fits in one pull request. Look again after a merge.

## Find it again

Every run leaves a list on the drive, in `_Moved`: a summary, and one line for each file with its old and its new path. You can search it under **History**, or ask:

```
gmst where "tax 2023"                 part of a name
gmst where "E:\old\path\file.pdf"    where that file is now
gmst recent E:\                       the folders you worked in last
```

It follows a file through later moves and undos, and checks that it is there. Add `--json` for an AI agent. **History → How to find a file later** has a note to paste into its instructions, so that it finds what you were working on.

## What it learns

Place a file yourself, or tell it that a file is wrong where it is, and the next file like it goes to the same folder. The plan says why. It uses what you taught it on one drive on your other drives too, as long as the plan has a folder of that name. **History** lists every lesson, and you can take each one back. All of it stays on your computer.

It knows the words for things such as an invoice, a payslip or a boarding pass in eleven languages.

## Make it yours

A **recipe** is a short text file that says which folders exist and what belongs in each:

```toml
[[folder]]
id = "invoices"
path = "Documents/Finance/Invoices/{year}"
about = "Invoices, receipts and bills"
kinds = ["document", "photo"]
words = ["invoice", "receipt", "amount due"]
```

`{year}` is filled in for each file. `{ref}` is a case number that several files share.

Use yours with `gmst plan E:\ --recipe mine.toml`. If it would help others, add it to `gmst/recipes` and open a pull request.

New file formats and new kinds of model are each one small class or function. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Status

Young. What changed is in the [change log](CHANGELOG.md), and [here](SECURITY.md) is how to report a security problem. Tested on Windows 11, Linux and macOS 26 on Apple silicon. On a Mac it cannot move files on an exFAT stick: macOS has no move there that is sure never to overwrite, so it leaves them. Apache 2.0.
