#!/usr/bin/env python3
"""Remove the PDF/LLM extraction pipeline (claims layer) entirely.

That pipeline was: PDF -> LLM -> per-publication JSONL -> claims layer
(extraction_runs / taxon_claims / key_claims) -> promote_keys.py ->
identification_keys. Its only production run, `heinrich-poc` (run_id 2, Heinrich
1977 "Ichneumoninae of Florida"), produced structurally invalid dichotomous keys
that were promoted live and rendered as garbage on IoNA. The promoted output was
already deleted in an earlier pass; this removes the pipeline itself so nothing
can be re-promoted from it.

What this does NOT touch — the Pensoft key path is a different ingest and stays:
  - identification_keys / key_couplets and all 72 keys currently in them
  - scripts/scrape_pensoft_keys.py (parses structured Pensoft XML, not PDFs)
  - export_nomenclature.export_keys() and the published IoNA site JSONs
  - admin_app.py key routes
  - the Townes monograph path (monograph_treatments / monograph_figures)
  - scripts/import_plazi_species.py, scripts/import_zoobank_species.py

Every file removed here is untracked in git, so it cannot be recovered with
`git checkout`. Everything is copied into an archive directory before deletion.

Idempotent: safe to re-run once tables and files are gone.

Usage:
    python3 scripts/purge_extraction_pipeline.py            # dry run (default)
    python3 scripts/purge_extraction_pipeline.py --commit
"""
import argparse
import datetime
import shutil
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DB_PATH = REPO / "data" / "ichneumonidae.db"
DEFAULT_ARCHIVE = Path.home() / "Projects" / "_archive"

# Claims-layer tables. Ordered so children go before parents (key_claims and
# taxon_claims both FK to extraction_runs).
CLAIMS_TABLES = ["key_claims", "taxon_claims", "extraction_runs"]

# Files whose entire reason for existing is the claims/extraction pipeline.
# Verified: nothing outside this set imports them, and none of them is
# referenced by the Pensoft key path.
PIPELINE_PATHS = [
    "scripts/promote_keys.py",           # claims -> identification_keys promoter
    "scripts/import_claims_heinrich.py",  # JSONL -> claims layer
    "scripts/claims_resolver.py",        # verbatim name -> canonical taxon
    "scripts/eval_extraction.py",        # scores an extraction_run
    "scripts/run_extraction_arm.py",     # runs one A/B extraction arm
    "scripts/migrate_add_claims_layer.py",  # creates the 3 tables above
    "docs/ingestion",                    # claims-layer + contract docs
    "cluster_extraction_bundle",         # CHPC extraction A/B harness
    "keys.jsonl",                        # run-2 output: 11 keys
    "genera.jsonl",                      # run-2 output: 43 genera
    "species.jsonl",                     # run-2 output: 96 species/subspecies
]


def log(msg=""):
    print(msg)


def backup_db(archive_dir, commit):
    dest = archive_dir / "ichneumonidae.db.bak-pre-pipeline-purge"
    if not commit:
        log(f"  would back up DB -> {dest}")
        return
    archive_dir.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(DB_PATH)
    dst = sqlite3.connect(dest)
    with dst:
        src.backup(dst)
    dst.close()
    src.close()
    log(f"  backed up DB -> {dest}")


def table_exists(cur, name):
    return cur.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def purge_db(conn, commit):
    """Delete claims rows, then drop the claims tables."""
    cur = conn.cursor()
    log("DATABASE")

    # Guard: the promoted keys were removed in an earlier pass. If any survive,
    # stop rather than orphan them by dropping the claims they came from.
    if table_exists(cur, "key_claims"):
        stranded = cur.execute(
            "SELECT COUNT(*) FROM key_claims WHERE promoted_key_id IS NOT NULL"
        ).fetchone()[0]
        if stranded:
            log(f"  ABORT: {stranded} key_claims still reference a promoted key.")
            log("  Un-promote them first; refusing to drop the claims layer.")
            return False

    any_work = False
    for table in CLAIMS_TABLES:
        if not table_exists(cur, table):
            log(f"  {table:16s} already absent — skipping")
            continue
        any_work = True
        n = cur.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        if commit:
            cur.execute(f"DELETE FROM {table}")
            cur.execute(f"DROP TABLE {table}")
            log(f"  {table:16s} deleted {n} row(s), dropped table")
        else:
            log(f"  {table:16s} would delete {n} row(s), then DROP TABLE")

    if commit and any_work:
        conn.commit()
    return True


def purge_files(archive_dir, commit):
    log("\nFILES")
    for rel in PIPELINE_PATHS:
        path = REPO / rel
        if not path.exists():
            log(f"  {rel:40s} already absent — skipping")
            continue
        dest = archive_dir / rel
        if commit:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if path.is_dir():
                shutil.copytree(path, dest, dirs_exist_ok=True)
                shutil.rmtree(path)
            else:
                shutil.copy2(path, dest)
                path.unlink()
            log(f"  {rel:40s} archived + removed")
        else:
            kind = "dir " if path.is_dir() else "file"
            log(f"  {rel:40s} would archive ({kind}) + remove")


def check_leftover_references():
    """Report any surviving code that still mentions the removed pieces, so a
    stale import doesn't surface later as an ImportError."""
    log("\nLEFTOVER REFERENCES")
    needles = ["extraction_runs", "key_claims", "taxon_claims",
               "claims_resolver", "promote_keys", "import_claims_heinrich"]
    removed = {(REPO / p).resolve() for p in PIPELINE_PATHS}
    self_path = Path(__file__).resolve()      # names them all in its constants
    hits = []
    for py in sorted(REPO.rglob("*.py")):
        if any(part in {".git", "__pycache__"} for part in py.parts):
            continue
        if py.resolve() == self_path:
            continue
        if py.resolve() in removed or any(
                str(py.resolve()).startswith(str(r)) for r in removed):
            continue
        try:
            text = py.read_text(errors="ignore")
        except OSError:
            continue
        for n in needles:
            if n in text:
                hits.append((py.relative_to(REPO), n))
    if not hits:
        log("  none — no surviving file references the removed pipeline")
    for path, n in hits:
        log(f"  {str(path):40s} still mentions {n!r}")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--commit", action="store_true",
                    help="actually perform the purge (default is a dry run)")
    ap.add_argument("--archive-dir", type=Path, default=None,
                    help="where to copy removed files (default: ~/Projects/_archive/...)")
    args = ap.parse_args()

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    archive_dir = args.archive_dir or (
        DEFAULT_ARCHIVE / f"ichneumonidae-extraction-pipeline-{stamp}")

    log("COMMIT" if args.commit else "DRY-RUN (no changes; pass --commit to execute)")
    log(f"repo:    {REPO}")
    log(f"archive: {archive_dir}\n")

    backup_db(archive_dir, args.commit)
    log()

    conn = sqlite3.connect(DB_PATH)
    try:
        if not purge_db(conn, args.commit):
            return 1
    finally:
        conn.close()

    purge_files(archive_dir, args.commit)
    check_leftover_references()

    log("\nPRESERVED: identification_keys, key_couplets (72 keys),")
    log("           scrape_pensoft_keys.py, export_keys(), admin key routes,")
    log("           Townes monograph path, Plazi/ZooBank importers.")
    if not args.commit:
        log("\nNothing was changed. Re-run with --commit to execute.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
