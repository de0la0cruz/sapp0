#!/usr/bin/env python3
"""Reconcile a new private register with the versioned, editorially reviewed baseline."""
import argparse
import json
import sys
from pathlib import Path
from intake import HERE, default_data, record


def seed(directory):
    catalog=json.loads((HERE/"master_tasks.json").read_text(encoding="utf-8"))
    inserted=0
    for task in catalog["tasks"]:
        outcome=record(task["title"]+". "+task["acceptance"],kind="instruction",task_id=task["id"],
                       event_id=f'baseline.v{catalog["version"]}.{task["id"]}',state=task["state"],
                       actor="discernment",evidence="master_tasks.json#"+task["id"],
                       overrides=task["decisions"],data_dir=directory)
        inserted+=int(outcome["recorded"])
    return {"catalog_tasks":len(catalog["tasks"]),"inserted":inserted,"directory":str(directory)}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir",type=Path,default=default_data())
    args=parser.parse_args()
    try:
        print(json.dumps(seed(args.data_dir)))
    except (ValueError,OSError) as exc:
        sys.exit(str(exc))
