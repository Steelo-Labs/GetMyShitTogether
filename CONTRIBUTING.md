# Build on it

```
pip install -e ".[dev]"
python -m pytest
ruff format                        # and for the page: npx prettier@3.10.3 --write "gmst/ui/*.js" "gmst/ui/*.css"
ruff check
python tests/make_demo.py demo      # a made-up messy drive; the folder must not exist yet
python -m gmst ui demo
```

The page has no build step. Change a file in `gmst/ui` and reload.

## The one rule

People run this on drives with no backup. A change must never make it possible to lose a file.

- Only `mover.py` touches the user's drive. It creates folders, renames files and whole folders, and adds new lists to `_Duplicates` and `_Moved`.
- The one exception is `branch.py`: on request it adds a new branch to a repository, in a new folder beside it, and runs the project's own tests there. A line of code may go on that branch, as git keeps the old version. A file never does. It never touches the folder that someone works in, and `test_no_delete.py` lists every word that it may say to git.
- `tests/test_no_delete.py` fails on any call that deletes, overwrites or copies. If it stops your change, the change is wrong, not the test.
- A bug fix in `mover.py`, `scan.py`, `dupes.py` or `plan.py` comes with a test that failed before it.
- Tests use made-up files only. Never commit a list of someone's real files.

## Where things are

| File | Job |
|---|---|
| `cli.py` | Begins a command: opens the index, or steps into the repository |
| `options.py` | What gmst understands on the command line: each command, its options and the help |
| `files_cli.py`, `code_cli.py` | What each command does: those about files and this computer, and those about code |
| `say.py` | How a command says things: sizes, a line of progress, “are you sure”, `--json` |
| `paths.py` | What must be left alone, and which places count as loose |
| `scan.py` | Lists the files |
| `table.py` | The quick way to list a Windows drive |
| `dupes.py` | Finds duplicates: size, then the beginning, then the content. The mover compares byte for byte |
| `clear.py` | Asks about things that could go. Moves none without a “discard” |
| `alike.py`, `films.py` | Finds photos and films that look the same |
| `points.py` | Finds any part of a photo in another photo, by its corners |
| `mess.py` | The known places where developer programs leave things |
| `free.py` | Free space: folders in projects that tools can make again. It picks them, and `mover.py` moves them |
| `health.py` | This computer: `look` gathers the facts, `judge` says what they mean. Only looks |
| `running.py` | Which programs are running, and in which folder |
| `meaning.py` | The language model that finds a tool by what it means. Without it the search goes by words |
| `first.py` | Where to begin: a first glance at the computer, and what to do first about your code |
| `sets.py` | What a set of copies could become: the kind of set, the steps and the lines that go |
| `job.py` | One job for an agent: what, where, how it was found, what to do and when it is done |
| `twice.py` | The same job, done twice in other code |
| `compare.py` | Is it cleaner now? The same counts for two versions of a repository |
| `drop.py` | The draft of a removal: takes a thing out of its file with the imports that go with it, as a patch. Says why when it cannot |
| `ends.py` | The loose ends of a removal: which lines in other files bring it in, and what is no longer loaded without them |
| `done.py` | Is a job done? Reads the branch, and counts what was won |
| `debt.py` | Code debt: what each file has of it, and which of it is worth a look. `tools.py` reads the files |
| `shape.py` | One file of code taken apart: its functions, the errors that nobody hears of, the types that are switched off |
| `unused.py` | Code that nobody uses: follows every import and name from where a program begins |
| `before.py` | Is it here already? One answer about one repository: use, look first, merge or build |
| `added.py` | What a branch adds that is here already |
| `keep.py` | Reads `.gmst.toml`, where people say why something stays |
| `reports.py` | What other checks found: reads their reports, and says which checks have none |
| `steps.py` | The plan of what to do first, as a list, in Markdown and as a page |
| `tools.py` | Your tools: the list of scripts, tests, hooks and commands, the search in it, and what is worth a look |
| `mentions.py` | Who names a file, and whether that place is understood. For Tidy code: what is not understood is a stop |
| `tidy.py` | Tidy code: which scripts could go into folders, and what would have to change with them. A plan: it only reads |
| `front.py` | The commands for every day, by the job they do, what each may do to things that are live, and the same as a file |
| `untangle.py` | Folders that go round in a circle, and which moves of one file end the most of it |
| `fix.py` | One of what was written again: which functions are the same for certain, and what each file would be without its copy. A plan: it only reads |
| `names.py` | Which names a piece of JavaScript or TypeScript makes itself, and which come from outside. When it is not sure, they come from outside |
| `branch.py` | Tries a plan of `tidy.py` or `fix.py`: a new branch in a new folder, with the project's own tests before and after |
| `work.py`, `git.py` | Work mode. `git.py` may only ask git questions, and a test holds it to that |
| `words.py`, `words.toml` | The words for things in eleven languages |
| `where.py` | The lists in `_Moved`, and the search for a file by its old place |
| `extract.py` | Gets the first words out of a file |
| `scans.py` | Reads scans and photos of papers |
| `store.py` | The index: one file for each folder that was scanned, with the files, the choices and the plan |
| `judge.py` | Picks a folder: rules first, then a local model |
| `learn.py` | What a file placed by hand says about others like it |
| `hold.py` | Folders left alone by request, songs in playlists, photos in a Lightroom catalogue |
| `plan.py` | Turns those choices into a list of moves. Writes to the index only |
| `recipe.py` | Reads the recipes |
| `group.py` | Folders within folders |
| `flow.py` | What goes where, for the drawing on the page |
| `byhand.py` | What a person or an agent says by hand on the command line: which copy stays, where a file goes, the names of folders, the settings |
| `mover.py` | Carries out the moves, keeps the journal, undoes |
| `server.py`, `ui/` | The local page |
| `ui/say.js` | What every page says the same way: numbers and how long ago |
| `preview.py`, `window.py` | A picture of a file for the page, and the app in a window of its own |
| `tests/made.py` | Made-up repositories for the tests |
| `recipes/` | Folder plans to share |
| `packaging/` | Makes the downloads: `pyinstaller packaging/gmst.spec` |

The index and the journals are in `%LOCALAPPDATA%\GetMyShitTogether` on Windows and `~/.local/share/gmst` elsewhere. The list of folders to leave alone is there too. Set `GMST_HOME` to use another folder.

## Easy things to add

- **A recipe:** a `.toml` file in `gmst/recipes`. A test checks that it is valid.
- **A file format:** a function in `extract.py` that takes a path and returns text, added to `READERS`. If it raises, the file simply has no text.
- **A kind of model:** a subclass of `LocalModel` in `judge.py` with a `judge` method. It returns a folder id and how sure it is, from 0 to 1. Below 0.6 a person decides.

## Make the Windows download

```
pip install -r packaging/requirements.txt
pip install --no-deps -e .
python packaging/model.py
pyinstaller -y packaging/gmst.spec
```

## Make a release

1. All tests pass on Windows, Linux and a Mac.
2. The version in `pyproject.toml` and `gmst/__init__.py`, and what changed in `CHANGELOG.md`.
3. Build the downloads, open each one, and close it again.
4. Put a list of checksums next to them: `sha256sum GetMyShitTogether.exe gmst.exe GetMyShitTogether-mac.zip gmst-mac > SHA256SUMS`.
