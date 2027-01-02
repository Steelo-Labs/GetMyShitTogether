# Change log

## Not released yet

- **`gmst patch`: one patch for the whole repository.** It takes out all that nobody uses, as far as that is sure, the Python imports that their file does not use, empty files and style blocks, and what a Django page loads and does not use. It makes one of what is there more than once too: the same function in several files, and lines that a file of Python, JavaScript or TypeScript repeats with a name or a value changed, such as how each test begins, lines that several files of JavaScript or TypeScript have word for word, and parts that the pages of Django repeat. gmst writes the patch and changes nothing: you put it in place, and run your tests. It says what it left out, and why.
- **A patch leaves fewer ends behind:** the types and styles that only the removed code used go with it, a file that has nothing left in it goes too, and so does a text for people that nothing shows any more, in every language.
- **Unused files that were missed:** one app with Expo Router kept every folder named `app` in the repository from being looked at, and a file loaded from `./words/` kept every other folder named `words`.
- **`gmst fix` leaves a Python function where it is when a test puts something else in place of a name that it uses**, as in `patch("garden.beds.fetch")`: after the merge the test would not reach it.
- **A false alarm less:** what stands in a file that people copy, such as `settings.example.py`, is not called unused.
- **The first look at a large repository is faster,** about twice in the two largest of 7 that we timed. It reads with several processes, and one comparison that was worked out again for each function is now worked out once. Small ones take as long as before. The findings are the same: 39 public projects gave what 0.9.0 gives.
- **Claude Code does not wait for the first look any more:** `gmst check --setup` now also prints a line for the beginning of a session. gmst then reads the repository on the side while the agent works. Did you add the lines of 0.9.0? Put them in again to get this.
- **`gmst check` asks about more in packages that others install:** code that nothing in the repository uses any more since this change, and new code that nothing uses, no test either. Somebody outside may use it, so these are questions, and do not count as something to mend.

## 0.9.1, 2 January 2027

- **Code in use that was called unused,** in TypeScript without semicolons: a name that stands only in a mark such as `@Component({ imports: [Logo] })`, right after a line without a `;`, was not seen. Projects with Angular or Nest had this most, also in 0.9.0 and before. Did you take something out because gmst called it unused, in such a project? Look at it again.
- **A part of a photo that was missed now and then,** most of all on a Mac, when the two have few details in common: it was laid a pixel or two off on the whole. gmst now moves it until it fits before it compares them.

## 0.9.0, 1 January 2027

- **`gmst check`**: what does the change in this folder leave behind? New code that nothing uses, old code that nothing uses any more since this change, and what was here already. It sees what is not committed yet, so an agent can ask before it says that it is done. It ends with 1 when there is something to mend.
- **By itself, for Claude Code, Codex and Cursor:** `gmst check --setup` prints the lines to add. When the agent is about to stop, it gets what it left behind, each thing once, and goes on to mend it. When gmst fails, the agent stops as usual.
- **Two false alarms less in unused code,** found by reading what 39 public projects left behind over time: a type that ends in `void` without a `;` hid the class below it, and code in folders such as `archives` now counts as a user of other code. It is still not offered for removal itself.
- **Copies that nobody should mend are left out:** the steps of a database (migrations) and files that a build pressed into a few long lines. `gmst check` leaves out tests that are set up alike too; `gmst new` still tells them.
- **A shorter page.** What it is for and how good it is, in one screen. The rest moved to [docs](docs/code.md).

## 0.8.0, 1 January 2027

In short, for code:

- **What to do first** in your repositories, with the reason: `gmst first`.
- **Code that nobody uses**, in TypeScript, JavaScript, Python and Dart, with a patch that takes it out.
- **What is there twice**, and with the language model of the downloads also when no line of it is the same.
- **Ask before you build or change:** `gmst before` says whether it is here already, and `gmst context` where a change goes.
- **Is it cleaner now?** `gmst compare`, before and after, or beside 39 public projects.
- **For your coding agent:** one job at a time, as big as one pull request, with a check that says whether it is done.

And for your files: scans and photos of papers are read, and go where their words say.

All of it:

- **It opens with what stands out:** drives that are nearly full, folders that are out of hand and code that was written again, each with the way to do something about it.
- **Start** in work mode, and `gmst first`: it finds your repositories, looks at all of it in one go, and says what to do first, with the reason. The same goes to an agent as one task.
- **Copy for my agent**, beside everything that gmst does not do itself, and `gmst job`: one job as big as one pull request, with what and where, how it was found, what to do and what to leave alone. For code that nobody uses it has the change ready, as a patch. `gmst job NAME --check` says whether it is done, and how many lines, files and copies are gone. Of functions that were written more than once, those that are the same everywhere, but for names and values, come first, up to twelve in one job, and those that differ three at a time.
- **Side by side in one scroll:** the same code is on the same line on both sides, green when it is the same and a soft red when a name or a value differs, with that very word marked. The rest is folded behind `{…}`.
- **What to do with a set of copies:** which file stays, what goes, how many lines that saves and the steps, on the page and with `gmst code --set 1`.
- **`gmst before --or "other words"`** asks in more than one way, which finds much more, and shows up to 15 that come close.
- **Far fewer false alarms in unused code,** most of all in Python: names that are put together while a program runs, and packages that are made for others. It also says why something that looks unused is in use, and `gmst debt --only unused` gives one list.
- **Fewer false alarms again,** found by taking out what it called unused in public projects and compiling them: things that put themselves on a list when their file is loaded, what `export default { … }` names, classes with braces in their types, and methods that are asked for by a name that is put together.
- **The right folder more often** when the name says nothing. CVs, court rulings, medical reports, till receipts and papers are now known by how they are laid out, and not only by their words.
- **A second opinion on papers:** what no word or layout can place, or only one word in passing, is compared, by meaning, with nearly five hundred made-up papers. It runs on your computer, with the small language model that is already in the downloads.
- **`gmst context "what you want to change"`**: where does it go? One answer with the likeliest files, the very lines in them that speak of it, who uses them, what they use, their tests, and changes like this one that were made before. When the words of the question stand nowhere in the code, it says so. So an agent does not have to open one file after another to find the place. It learns that from your code and your history, on your computer.
- **`gmst try`**: which small functions give the same answers? It runs those that only work something out, all with the same input, so it finds two that do one job though not a line or a name is the same. It also says which two are nearly the same, and for what input not. What looks like a key in the code is not shown.
- **`gmst before "what you need"`**: ask before you or an agent writes something. It knows the functions, classes, scripts and commands of a repository, and gives one answer: use this one, merge these first, look at these, or build it. With the file and line, who uses it, and what is missing.
- **`gmst new`**: which functions a branch adds that the repository has already. With `--check` it can stop a pull request that adds a repeat.
- **`gmst commands`**: the few commands of a repository that people need every day, by the job they do, out of the hundreds that are there. It warns where one may change what is live or take something away, finds the others by what they do, and can print it all as a file.
- **`gmst untangle`**: folders that need each other, which imports go the wrong way, and which moves of one file help most, each with the count before and after.
- **`gmst tidy`** now says what to change first when scripts are stuck, and how many could move then.
- **`gmst keep`** and the file `.gmst.toml`: say once why something stays, and neither `gmst new` nor Code debt asks again.
- **`gmst fix`**: functions that were written again, word for word, in JavaScript, TypeScript and Python. It plans one place for each, and with `--try` makes it on a new branch, one commit for each, with your own tests before and after. What the tests do not pass with is left out, and what takes a choice is listed with the reason.
- **Everything on the command line:** what you could only do in the app until now, an agent can do for you too. New are `gmst show`, `gmst dupes`, `gmst place`, `gmst folders` and `gmst settings`, and `gmst alike --keep`. Every command that answers something has `--json`, and an agent says yes to a plan by its id. `gmst --help` shows all commands by what they are for.
- **The new code commands in the app too:** under Your tools “Before you write it”, “For every day” and “What my branch adds”, and under Tidy code “One of what is there twice” and “Tangled folders”.
- **Tidy code** in work mode, and `gmst tidy`: which loose scripts could go into folders by what they do, and every line that would change with them: imports, commands, workflows, documents, and what a script knows of its own place. A script that is named somewhere in a way it cannot follow stays, and it says where, the place that holds back the most first. It is a plan, until you press “Try it on a branch” (`--try`): then it makes a new branch in a new folder beside your project, and runs your own tests there before and with the change. The folder you work in is not touched, and nothing is merged or pushed.
- **Code debt** in work mode, and `gmst debt`: a short plan of what to do first in each repository. What can hide a mistake (errors that nobody hears of, a forgotten `.only`), what may be able to go (code that nobody uses or only tests use, scripts that did their one job), and what makes the work slow (functions that are hard to follow, big files that change all the time, types that are switched off). With the whole lists below it, to copy, or as one page to send.
- **`gmst compare`: is it cleaner now?** The same counts for two versions of a repository, side by side: how much there is to read, what nobody uses, what is there twice, errors that nobody hears of, and functions that are hard to follow. It also says what became worse, and weighs the counts for each 1,000 lines where the code grew by more than a tenth. What only tests use is a row of its own. `--public` puts one version beside 39 public projects, one count at a time and without a mark for all of it. `--md` prints it for a pull request.
- **The same job, done twice in other code:** a new list in Repeated code and in `gmst code`, and `gmst job twice` hands it to an agent. It finds functions that two people, or two agents, wrote without knowing of each other, also across languages. Some of them are not the same job after all, so it asks, and does not claim. `gmst job twice --check` says when one is enough. It passes by what Python itself asks each file for, and a copy whose comment says that it is one on purpose. Two that are in programs which are built apart, such as two images, are a list of their own: they only have to keep in step.
- **More of the unused code, and fewer false alarms,** after a comparison with other tools on sixteen public projects: hooks of React, packages in a folder `tools`, files that only hand things on, empty files, what is in a script and nobody calls, and what a program that is only started hands on. New is a list of its own for packages that others install: what nobody in there uses, and the package does not name as what it offers. A draft takes out what only another unused thing brings in too.
- **React Native and Flutter:** what an app carries along and nothing uses, with how much smaller it could be: pictures, fonts and sounds, styles that nothing wears, and packages that nothing brings in. It knows the app that Expo starts, files for one platform (`Button.ios.tsx`), and Dart libraries in several parts.
- **Python, read more exactly:** a name means what the file made or brought in under it, and no longer everything with the same name. It knows files that are loaded by a name that is put together, in each folder of plug-ins too, and what a package holds in its own `__init__.py` can be unused. A value, a class or a function in a file that your project starts or brings in counts as unused when no other code asks for it, and what only a framework reads stays. Python that a program in JavaScript starts counts as a use.
- **Your other checks in one place:** add a report of ESLint, TypeScript, Dart, Semgrep, Stryker, Knip, Ruff, mypy or any SARIF file to Code debt. For each check that is set up and has no report, it shows how to make one.
- **Used from another repository:** work mode now sees when a script is started from another repository that you chose, and when a file beside it takes it in as `./name`.
- **This computer**, and `gmst pc`: is a drive full, worn out or failing, is the memory running out, what was left running, what starts with the computer, and does an update wait for a restart. It only looks, and says what to do.
- **Your tools** in work mode, and `gmst tools`: one list of every script, test, hook and command in your repositories. Ask it in your own words whether you have something already. It also shows broken commands, copies that went their own way, tools that seem to do the same job, and what runs by itself. It finds a tool by what you mean, not only by its words, with a small language model on your computer.
- **Free space** in work mode, and `gmst free`: finds the packages, builds and caches that your tools can make again, in all your projects and their worktrees. You pick, it sets them aside in one piece, and you can put them back. It leaves alone what is in use or may be your only copy.
- **Scans and photos of papers** are read, on your computer, and go where their words say: the invoice that is called IMG_4031.jpg goes to your invoices. The first plan does not wait for it, and you can skip the rest at any time. On by default; turn it off under “How to sort” or with `--no-scans`. The downloads are bigger for this and for the language model: about 150 MB.
- **Similar photos** finds any part of a photo, whatever its shape. Before, it found about half of the free crops; now more than nine in ten. It also finds nearly all copies that were made much brighter or darker, and no longer takes two invoices from one shop for the same photo once they are read. It looks at your photos again for this, once.
- **Free space** knows the folders of about 40 more tools, among them Unity, Unreal, Godot, PHP, Elixir, Swift, Zig, Haskell and Terraform.
- **Dev mess** also finds the caches of Go, the JetBrains editors and Android Studio.
- **Worktrees** in work mode: the other folders of your repositories, and which of them end in a commit that is only on this computer.
- A script is no longer called unused when another file puts its name together, such as `check-$name.ps1`. It says “Perhaps used”.
- **Dev mess** finds caches that you moved through the settings of npm, pnpm, Yarn, pip or uv, and pnpm's stores on other drives.
- `gmst mess` works without a folder, and in folders that are never sorted, such as AppData.

## 0.7.1, 25 December 2026

- A photo and its edits, or a film and its subtitles, go together or stay together. Before, if one of them changed after the scan or was open, the other could go without it.
- On a Mac, what macOS keeps beside a file on a stick (`._name`) moves after that file, and never makes way for another one.
- The quick scan of a damaged drive or stick stops, and the scan goes on the usual way. Before, it could use up the memory or never end.
- On an exFAT stick on a Mac nothing can move safely, so nothing does. It now says why.
- The downloads hold the licence of every library in them.

## 0.7.0, 25 December 2026

- **Work mode:** what was written twice in the scripts, tools and tests of your repositories. Files that share code, functions that could be one helper, and tests that seem to test the same thing.
- **Folders within folders:** by year, by event, by name, and into the folders you already have. Cases are named after their parties.
- **It learns:** a file you place yourself teaches the plan about others like it, on your other drives too.
- **Eleven languages** for sorting by words.
- **Similar photos:** finds black and white versions and copies with their edges cut off. Finds far more of the copies that were made much brighter or darker. Compares films too, if you ask.
- **Dev mess:** a check for what developer programs leave in hidden places, grouped by how each thing comes back.
- **An app** with a window of its own, and a scan that shows what it finds while it looks.
- **What you set aside** now goes to `_SetAside`. It was `_ToDelete`, an odd name in a tool that deletes nothing. A `_ToDelete` folder that you already have stays as it is.
- **Easier to follow:** one choice everywhere, Keep or Set aside, and it says what happens if you do not choose. A search and a sort order where lists are long, many files changed at once, Undo after a change, one name for each folder it makes, on the page and on the drive, a help page, and keys for every tab.
- **Safer with things from others:** a repository, a playlist or a photo catalogue that points to another computer is not followed there, as Windows would sign in by itself.
- Your answers under Similar photos and Clear out go into the plan by themselves when you open it.
- Your answers are about that one file. Another file that gets the same name and place later is asked about again.
- On a Mac and on Linux, a drive is known by the number it was formatted with, so two sticks are never taken for one.
- Two sticks that get the same drive letter each have their own index, plan and history. If you swap them while the page is open, nothing moves.
- Undo leaves a file alone that a later run put in the same place.
- A folder that you set aside keeps its name free, so undo can always put it back. It stays if there are more files in it than you were shown.
- Fixed: the map adds up to the drive, and copies have a preview.

## 0.5.0, 23 December 2026

- Similar photos on the page, side by side.

## 0.4.0, 23 December 2026

- Scan a whole Windows drive the quick way, from its own list of files. Works properly on a Mac.

## 0.3.0, 23 December 2026

- Clear out, find a file by its old place, and much less waiting.

## 0.2.0, 23 December 2026

- Before and after maps, a plan in plain words, and a look of its own.

## 0.1.0, 23 December 2026

- The first one: tidy a whole drive, delete nothing.
