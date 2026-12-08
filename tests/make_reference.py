"""Write tests/reference/submitted_unique/: the UNIQUE columns of a results/ tree.

Used once, on the results shipped with the submitted report, to freeze the published values:
    python -m tests.make_reference <path-to-submitted-project-root>
"""

import sys
from pathlib import Path

import pandas as pd

from tests import unique_columns as U


def main(src_root):
    U.REFERENCE.mkdir(parents=True, exist_ok=True)
    for rel in U.ALL_FILES:
        df = pd.read_csv(Path(src_root) / "results" / rel)
        num, txt = U.unique_columns(rel, df.columns)
        df[txt + num].to_csv(U.REFERENCE / rel.replace("/", "__"), index=False, lineterminator="\n")
        print(f"{rel}: {len(txt) + len(num)} unique columns")


if __name__ == "__main__":
    main(sys.argv[1])
