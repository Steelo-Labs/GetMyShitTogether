# Every command, for people and agents

[Back to the front page](../README.md)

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
gmst patch                 one patch that takes out all that nobody uses and makes one of what is there twice, as far as that is sure; you put it in place and run your tests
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
