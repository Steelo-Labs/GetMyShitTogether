# Security

## Report a problem

Please do not open a public issue for it. Write to support@steez.space, the address of the company that maintains this tool, with **GetMyShitTogether security** as the subject.

Say what somebody could do with it, and how to see it happen. You get an answer within a week.

The newest version gets the fix. Older ones do not.

## What counts

Above all, anything that makes the tool lose, overwrite or send away a file. Also:

- a web page or another program that can use the local page without its secret
- a file name, a file or a repository that makes the tool run something
- a way to get a file moved out of the chosen drive, or without the yes of the person

## How it is built

- The page is served on `127.0.0.1` only, with a new secret for each start. The app window has no address at all.
- It connects to nothing but a local model that you choose yourself, on `127.0.0.1`.
- `tests/test_no_delete.py` reads the source and fails on the calls that delete, overwrite, copy or start a program, apart from the few places it names. It is a net for mistakes, not a proof.
- Git is only asked questions, and the settings of a repository cannot make it start or fetch something. The one exception is a plan that you say yes to with “Try it on a branch” (`--try`): that makes a new branch in a new folder beside the project, sets the project up there the way it says itself, such as with `npm ci`, which goes to the internet, and runs the tests that you picked. You see each command first. It merges, pushes and removes nothing.
- `gmst try` runs small functions of the repository, and only when you ask for it. It takes those that name no file, network, program or environment, and runs them in a program of their own that is stopped when it reaches for one. That is no wall that nobody can climb, so use it on code whose tests you would run too.
- The Mac downloads are signed by Steelo Labs Ltd. and checked by Apple. The Windows ones are not signed yet. Each download has its SHA-256 beside it.
