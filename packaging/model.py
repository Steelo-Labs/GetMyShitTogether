"""python packaging/model.py [folder]: gets the language model for the search in Your tools, 34 MB, into gmst/model.

The downloads have it in them. The tool itself never fetches anything, so whoever runs it from the source does it here.
"""

import hashlib
import sys
import urllib.request
from pathlib import Path

FROM = "https://huggingface.co/Xenova/bge-small-en-v1.5/resolve/ea104dacec62c0de699686887e3f920caeb4f3e3/"
FILES = {
    "onnx/model_quantized.onnx": "6c9c6101a956d62dfb5e7190c538226c0c5bb9cb27b651234b6df063ee7dbfe4",  # sha256
    "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
}

to = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent.parent / "gmst/model"
to.mkdir(parents=True, exist_ok=True)
for at, wanted in FILES.items():
    file = to / at.rsplit("/", 1)[-1]
    if not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest() != wanted:
        with urllib.request.urlopen(FROM + at, timeout=60) as r:
            got = r.read()
        if hashlib.sha256(got).hexdigest() != wanted:
            raise SystemExit(f"{at} is not the file it should be, so it was not kept.")
        file.write_bytes(got)
    print(file)
