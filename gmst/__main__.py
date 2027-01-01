import multiprocessing

from gmst.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()  # the download is a program that starts itself: see crew.py
    raise SystemExit(main())
