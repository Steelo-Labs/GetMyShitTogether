"""What the tests of code share: a small repository, made up, with git that asks nothing of the computer it runs on."""

import subprocess

GIT = [
    "git",
    "-c",
    "user.name=a",
    "-c",
    "user.email=a@b.c",
    "-c",
    "commit.gpgsign=false",
    "-c",
    "core.autocrlf=false",
    "-c",
    "maintenance.auto=false",
]


def run(path, *words):
    return subprocess.run([*GIT, *words], cwd=path, check=True, capture_output=True, text=True).stdout.strip()


def write(path, files, said):
    """Put these files in, and commit them."""
    for name, text in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_bytes(text.encode())
    run(path, "add", "-A")
    run(path, "commit", "-qm", said)
