"""GetMyShitTogether: tidy a whole drive, delete nothing."""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # numpy sets aside 700 MB for sums that this tool never does

__version__ = "0.7.1"
