"""GetMyShitTogether: find what your code does not need, tidy the drive it lives on, delete nothing."""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # numpy sets aside 700 MB for sums that this tool never does

__version__ = "0.9.1"
