# Build on it

```
pip install -e ".[dev]"
python -m pytest
python tests/make_demo.py demo      # a made-up messy drive; the folder must not exist yet
python -m gmst ui demo
```

The page has no build step. Change a file in `gmst/ui` and reload.

## The one rule

People run this on drives with no backup. A change must never make it possible to lose a file.

- Only `mover.py` touches the user's drive. It creates folders, renames files and whole folders, and adds new lists to `_Duplicates` and `_Moved`.
- `tests/test_no_delete.py` fails on any call that deletes, overwrites or copies. If it stops your change, the change is wrong, not the test.
- A bug fix in `mover.py`, `scan.py`, `dupes.py` or `plan.py` comes with a test that failed before it.
- Tests use made-up files only. Never commit a list of someone's real files.

## Where things are

| File | Job |
|---|---|
| `paths.py` | What must be left alone, and which places count as loose |
| `scan.py` | Lists the files |
| `dupes.py` | Finds duplicates: size, then the beginning, then the content. The mover compares byte for byte |
| `clear.py` | Asks about things that could go. Moves none without a “discard” |
| `where.py` | The lists in `_Moved`, and the search for a file by its old place |
| `extract.py` | Gets the first words out of a file |
| `judge.py` | Picks a folder: rules first, then a local model |
| `learn.py` | What a file placed by hand says about others like it |
| `hold.py` | Folders left alone by request, songs in playlists, photos in a Lightroom catalogue |
| `plan.py` | Turns those choices into a list of moves. Writes to the index only |
| `mover.py` | Carries out the moves, keeps the journal, undoes |
| `server.py`, `ui/` | The local page |
| `recipes/` | Folder plans to share |

The index and the journals are in `%LOCALAPPDATA%\GetMyShitTogether` on Windows and `~/.local/share/gmst` elsewhere. The list of folders to leave alone is there too. Set `GMST_HOME` to use another folder.

## Easy things to add

- **A recipe:** a `.toml` file in `gmst/recipes`. A test checks that it is valid.
- **A file format:** a function in `extract.py` that takes a path and returns text, added to `READERS`. If it raises, the file simply has no text.
- **A kind of model:** a subclass of `LocalModel` in `judge.py` with a `judge` method. It returns a folder id and how sure it is, from 0 to 1. Below 0.6 a person decides.

## Make the Windows download

```
pip install pyinstaller ".[pdf]"
pyinstaller --onefile --name gmst --icon docs/gmst.ico --collect-data gmst gmst/__main__.py
```

Not there yet: similar but not identical photos, a test run on macOS, and a download for macOS.
