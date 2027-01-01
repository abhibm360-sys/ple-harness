"""Dev-only: prints a finished CI run's outcome as GitHub annotations, which the REST API serves.

Job logs and artifacts live on a storage host that some machines cannot reach; annotations come from
api.github.com itself. Usage: python3 dev/annotate.py <run dir> [proxy.log]
Grading output is shown with every number masked, as in the workflow's log step.
"""
import collections
import glob
import json
import os
import re
import sys

LIMIT = 3900  # characters GitHub keeps of one annotation


def say(title, text):
    text = text[:LIMIT].replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::notice title={title}::{text or '(nothing)'}")


def walk(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node[:20]):
            yield from walk(v, f"{path}[{i}]")
    else:
        yield path, node


def main():
    run = sys.argv[1]
    rows = []
    try:
        for p, v in walk(json.load(open(os.path.join(run, "results.json")))):
            if re.search(r"reward|score|mean|error|status|unmeasured|exception|attempt|minutes|sec|token|cost|usage", p, re.I):
                rows.append(f"{p} = {str(v)[:160]}")
    except (OSError, ValueError) as exc:
        rows.append(f"results.json: {exc}")
    say("result", "\n".join(rows))
    for d in sorted(glob.glob(f"{run}/attempt*/jobs/dev/*/"))[:2]:
        log = ""
        for f in [d + "agent/serve.log", *sorted(glob.glob(d + "agent/*.txt"))]:
            if os.path.isfile(f):
                log += open(f, errors="replace").read() + "\n"
        lines = log.splitlines()
        tools = collections.Counter(m.group(1) for l in lines if l.startswith("harness:") and (m := re.search(r"\b(bash|read_file|write_file|edit_file|note_fact|mcp_find|mcp_call|\w+__\w+) \{", l)))
        say("tools", ", ".join(f"{k} {n}" for k, n in tools.most_common(25)) + f"\nlog lines: {len(lines)}")
        keep = [l[:230] for l in lines if not l.startswith(("read_file", "http", "exec", "write_file")) and re.search(r"preload|turns are|stage |retry|failed|refused|context:|pack|zip|late call|error|summary|pushed back|429|503", l, re.I)]
        check = [i for i, l in enumerate(lines) if re.search(r"^harness: (review|ledger|keep best|preload)", l)]
        shown = "\n".join("\n".join([lines[i][:3000], *[l for l in lines[i + 1 : i + 40] if not l.startswith(("harness:", "read_file", "http", "exec", "write_file"))]]) for i in check)
        say("checks", shown[:LIMIT])
        if len(shown) > LIMIT:
            say("checks, rest", shown[LIMIT:])
        looks = [l[:200] for l in lines if l.startswith("harness: look ")]
        say("looks", f"{len(looks)}\n" + "\n".join(looks[:15]))
        say("log 1", "\n".join(keep)[:LIMIT])
        say("log 2", "\n".join(keep)[-LIMIT:])
        calls = [l[:200] for l in lines if l.startswith("harness:") and re.search(r"\b(bash|read_file|write_file|mcp_call|\w+__\w+) \{", l)]
        say("calls 1", "\n".join(calls)[:LIMIT])
        say("calls 2", "\n".join(calls)[-LIMIT:])
        out = ""
        for n in ("test-stdout.txt", "grade.log", "grade.json", "GRADER_FAILED.txt"):
            f = d + "verifier/" + n
            if os.path.isfile(f):
                out += f"--- {n}\n" + open(f, errors="replace").read(9000) + "\n"
        say("grading, numbers masked", re.sub(r"[0-9]+([.,][0-9]+)*", "#", out))
        names = []
        for base in ("artifacts", "deliverables"):
            for f in sorted(glob.glob(d + base + "/**", recursive=True)):
                if os.path.isfile(f):
                    names.append(f"{os.path.getsize(f)} {os.path.relpath(f, d)}")
        say("files", "\n".join(names))
    if len(sys.argv) > 2 and os.path.isfile(sys.argv[2]):
        text = open(sys.argv[2], errors="replace").read()
        say("proxy", f"answered calls {text.count(' -> 200')}, high demand {len(re.findall(r'-> 503', text))}, over the limit {len(re.findall(r'-> 429', text))}")


if __name__ == "__main__":
    main()
