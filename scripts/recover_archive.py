"""Merge missing public IDs from a validated backup. Never replace current revisions."""
import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from build_public import export_daily_archive


def audit(folder):
    index = json.loads((folder/"index.json").read_text())["dates"]
    expected = {d["date"]:d["count"] for d in index}
    if len(index) != len(expected):
        raise ValueError("Duplicate archive dates")
    for entry in index:
        if entry.get("version"):
            raw = (folder / (entry["date"]+".json")).read_bytes()
            if hashlib.sha256(raw).hexdigest()[:16] != entry["version"]:
                raise ValueError("Archive digest mismatch")
    records = {}
    for path in folder.glob("????-??-??.json"):
        day = path.stem
        data = json.loads(path.read_text())
        if data["date"] != day or data["count"] != len(data["stories"]) or expected.pop(day) != data["count"]:
            raise ValueError("Archive count/date mismatch: "+day)
        for row in data["stories"]:
            key = day,row["id"]
            if (not key[1] or key in records or datetime.fromisoformat(row["time"]).date().isoformat()!=day
                    or not row["url"].startswith(("https://","http://"))):
                raise ValueError("Invalid archive row: "+day)
            records[key] = row
    if expected:
        raise ValueError("Missing files in archive")
    return records


def recover(folder,backup):
    incoming = audit(backup)
    current = audit(folder)
    missing = [v for k,v in incoming.items() if k not in current and v.get("translated")]
    export_daily_archive(missing, folder)
    if not current.keys() <= audit(folder).keys():
        raise ValueError("Existing IDs missing after merge")
    print("Restored records", len(missing))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--backup",type=Path)
    args = p.parse_args()
    if args.backup:
        recover(args.folder,args.backup)
    print("Validated archive rows",len(audit(args.folder)))
