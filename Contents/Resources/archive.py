"""Keep a verified, portable copy of the original series indexes and media."""
import csv
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = Path(os.environ.get("SAPP0_PROJECT", str(Path.home() / "Desktop/openai-codex-execution-prompt-ag-ng-2")))
SOURCE = PROJECT / "REGEX GENERATIONS/ATHEOLOGY_VIDEO_ESSAYS/GEN_333.v1"
LIB = HERE / "library"
ARCHIVE = LIB / "GEN_333.v1"

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def version(path):
    match = re.search(r"(?:\.| )v(\d+)\.", path.name)
    return int(match.group(1)) if match else 0

def latest(directory, pattern):
    return max(directory.glob(pattern), key=version)

def copy(src, dst):
    if dst.exists():
        if dst.stat().st_size != src.stat().st_size or digest(dst) != digest(src):
            raise ValueError(f"Archive conflict: {dst}")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
        pending = Path(tmp) / "copy"
        if sys.platform != "darwin" or subprocess.run(["/bin/cp","-c",str(src),str(pending)],capture_output=True).returncode:
            shutil.copy2(src, pending)
        if digest(src) != digest(pending):
            raise ValueError(f"Copy mismatch: {src}")
        os.replace(pending,dst)

def sync():
    for directory in ("ESSAYS","VIDEOS","AUDIO","POSTING","RHIZOMES"):
        for path in sorted((SOURCE/directory).iterdir(),key=lambda p:p.name.startswith("INDEX.")):
            if path.is_file() and not path.name.startswith("."):
                copy(path, ARCHIVE/directory/path.name)
    for src in SOURCE.glob("GENERATION_MANIFEST*"):
        copy(src, ARCHIVE/src.name)
    essay_index=latest(SOURCE/"ESSAYS","INDEX.v*.tsv")
    with essay_index.open() as f:
        for row in csv.DictReader(f,delimiter="\t"):
            img=Path(row["image_file"])
            if img.is_file(): copy(img,LIB/"images"/img.name)
    for area in ("ESSAYS","AUDIO","VIDEOS"):
        with latest(ARCHIVE/area,"INDEX.v*.tsv").open() as f:
            for row in csv.DictReader(f,delimiter="\t"):
                if digest(ARCHIVE/area/row["file"])!=row["sha256"]:raise ValueError(row["file"])
    report=max(PROJECT.glob("AGNG 333 - Videos Yet to Post -*.md"),key=version)
    copy(report,LIB/report.name)
    print("Verified series archive",ARCHIVE,flush=True)
if __name__=="__main__":sync()
