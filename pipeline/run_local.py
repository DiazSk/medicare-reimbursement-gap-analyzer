#!/usr/bin/env python
"""Run the medallion notebooks locally, without Azure.

Usage:
    python pipeline/run_local.py --year 2024            # 00 -> 01 -> 02 -> 03 -> 04 -> 99
    python pipeline/run_local.py --year 2024 01 99      # just these, by numeric prefix
    python pipeline/run_local.py --year 2024 --drop-landing   # delete the CSV once in Bronze

Run pipeline/ingest.py for the year first. Load 2024 before any other year: it defines the
basket hero 1 uses. After that, any order works.

Executes each notebook's code cells in a fresh namespace rather than going through
a Jupyter kernel. That avoids four new dependencies (nbclient, nbformat, ipykernel,
jupyter_client) plus a kernelspec registration step -- notebooks 02/03/04/99 carry
no `metadata.kernelspec` at all -- and it keeps every notebook in ONE JVM, so the
Delta jars resolve once and notebook 04's cached fact table is still warm for 99.

The trade-off is that cell outputs are not written back into the .ipynb files, so
stdout is teed to pipeline/RUN_LOG.md as the run record instead.

100_register_tables.ipynb is intentionally excluded: it registers Delta paths into
the Databricks Hive metastore, which has no local equivalent.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
NOTEBOOKS = REPO / "notebooks"
CHAIN = ["00", "01", "02", "03", "04", "99"]
LOG = Path(os.getenv("LAKEHOUSE_RUN_LOG", REPO / "pipeline" / "RUN_LOG.md"))


class Tee:
    """Mirror stdout to the log file so the run is reproducible evidence."""

    def __init__(self, *streams):
        self.streams = streams

    def write(self, data):
        data = data.replace(str(REPO), "<repo>")  # the log is committed; paths are not
        for s in self.streams:
            s.write(data)
            s.flush()
        return len(data)

    def flush(self):
        for s in self.streams:
            s.flush()


def code_cells(path: Path):
    nb = json.loads(path.read_text())
    for i, cell in enumerate(nb["cells"]):
        if cell["cell_type"] != "code":
            continue
        src = "".join(cell["source"])
        if src.strip():
            yield i, src


def run_notebook(path: Path) -> None:
    print(f"\n{'=' * 72}\n>>> {path.name}\n{'=' * 72}")
    # Fresh namespace per notebook, but the SparkSession is process-global, so
    # getOrCreate() hands each notebook the same warm session.
    ns = {"__name__": "__main__", "__file__": str(path)}
    for idx, src in code_cells(path):
        try:
            exec(compile(src, f"{path.name}[cell {idx}]", "exec"), ns)
        except Exception:
            print(f"\n!!! FAILED in {path.name} cell {idx}", file=sys.stderr)
            raise


def drop_landing(year: int) -> None:
    """Delete the year's CSVs. Only called after notebook 00 matched Bronze to them."""
    for csv in Path(os.environ["LAKEHOUSE_LOCAL_ROOT"]).glob(f"landing/*/{year}/*.csv"):
        csv.unlink()
        print(f"deleted {csv.name} (Bronze holds it; ingest.py can fetch it again)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--drop-landing", action="store_true")
    parser.add_argument("notebooks", nargs="*", default=CHAIN)
    args = parser.parse_args()

    os.environ.setdefault("LAKEHOUSE_LOCAL_ROOT", str(REPO / "data" / "v2"))
    os.environ["SOURCE_YEAR"] = str(args.year)

    sys.path.insert(0, str(NOTEBOOKS))
    os.chdir(NOTEBOOKS)

    targets = []
    for prefix in args.notebooks:
        matches = sorted(NOTEBOOKS.glob(f"{prefix}_*.ipynb"))
        if not matches:
            print(f"no notebook matching {prefix}_*.ipynb", file=sys.stderr)
            return 2
        targets.extend(matches)

    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a") as fh:
        real_stdout = sys.stdout
        sys.stdout = Tee(real_stdout, fh)
        started = time.time()
        try:
            print(f"\n\n# Local run — {time.strftime('%Y-%m-%d %H:%M:%S')}"
                  f" (source_year={args.year})\n\n```")
            print(f"LAKEHOUSE_LOCAL_ROOT={os.environ['LAKEHOUSE_LOCAL_ROOT']}")
            for nb in targets:
                t0 = time.time()
                run_notebook(nb)
                print(f"<<< {nb.name} completed in {time.time() - t0:.1f}s")
                if args.drop_landing and nb.name.startswith("00_"):
                    drop_landing(args.year)
            print(f"\nTOTAL: {time.time() - started:.1f}s")
            return 0
        except Exception as exc:
            print(f"\nRUN FAILED after {time.time() - started:.1f}s: "
                  f"{type(exc).__name__}: {exc}")
            raise
        finally:
            print("```")
            sys.stdout = real_stdout


if __name__ == "__main__":
    sys.exit(main())
