"""Dev-only: adds one task's entry of a fresh artifacts/manifest.json to the manifest of the branch that collects them.

Usage: python3 dev/merge_manifest.py <fresh manifest> <collected manifest> <task id>
Jobs that run side by side each export a manifest that knows only their own task and those exported before they began.
"""
import json
import os
import sys


def main():
    fresh_path, all_path, task = sys.argv[1:4]
    fresh = json.load(open(fresh_path))
    if os.path.exists(all_path):
        merged = json.load(open(all_path))
        if merged.get("harness", {}).get("tree") != fresh["harness"]["tree"]:
            print("note: the collected artifacts came from another version of the harness", file=sys.stderr)
        merged.update({k: v for k, v in fresh.items() if k != "tasks"})
        merged["tasks"][task] = fresh["tasks"][task]
    else:
        merged = fresh
    with open(all_path, "w") as f:
        json.dump(merged, f, indent=2)
        f.write("\n")
    print(f"{len(merged['tasks'])} tasks in the manifest")


if __name__ == "__main__":
    main()
