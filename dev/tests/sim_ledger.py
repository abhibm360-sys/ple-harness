"""The deliverables ledger (25 Dec): the harness reads the deliverables itself, shows their state after notes and
does not accept "done" while required files are missing or still hold gap marks. Scripted model; the checking script
runs for real in a temporary folder."""
import asyncio, json, os, subprocess, sys, tempfile, zipfile
os.environ.update(MODEL_NAME="gemma-4-26b", SKELETON_BY_CALLS="6", SKELETON_REFUSALS="3", WRITE_NUDGE_AT="0.35",
                  COMPACT_AT_TOKENS="1000000", OUTAGE_WAIT="300", RETRY_WAITS="1,1", PIN_TASK_FILE_CHARS="12000",
                  TOOL_RESULT_CHARS="5000", PROMPT_CEILING="0", LEDGER_PUSHES="6")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import harness as serve

def reply(calls=None, text=""):
    r = serve.Reply(); r.text, r.finish = text, "tool_calls" if calls else "stop"
    for i, (n, a) in enumerate(calls or []): r.calls[i] = {"id": f"c{i}", "name": n, "arguments": json.dumps(a)}
    r.message = lambda: {"role": "assistant", "content": text or None, "tool_calls": [
        {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}} for c in r.calls.values()]}
    return r

class Real:
    """A session whose container is a temporary folder: exec really runs, paths are real."""
    def __init__(s, root, instruction, left=9000.0):
        s.instruction, s.workdir, s.limits, s.mcp_servers = instruction, root, {}, []
        s.deadline, s.final_message, s.logs, s.left, s.execs = None, "", [], left, []
    def time_left(s): return s.left
    async def log(s, m): s.logs.append(m)
    async def usage(s, *a): pass
    async def exec(s, c, t):
        s.execs.append(c); r = subprocess.run(["bash", "-c", c], capture_output=True, text=True, cwd=s.workdir)
        return {"exit_code": r.returncode, "output": r.stdout + r.stderr, "timed_out": False}
    async def read_file(s, p): return open(p, "rb").read()
    async def write_file(s, p, c, append=False):
        os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "a" if append else "w").write(c); return len(c)

async def run(sess, script):
    a = serve.Agent(sess); it = iter(script)
    async def nxt(*x, **k): a.prompt_tokens = 0; return next(it)
    a.complete = nxt
    async def connect(): return ""
    a.connect_mcp = connect
    try: out = await a.run()
    except StopIteration: out = "SCRIPT ENDED"
    except RuntimeError as e: out = f"SCRIPT ENDED {e}" if "StopIteration" in str(e) else e
    return a, [m["content"] for m in a.messages if m["role"] == "user"], out

def folder():
    root = tempfile.mkdtemp(prefix="ledger-"); t = os.path.join(root, "task_a")
    for d in ("specs", "output"): os.makedirs(os.path.join(t, d))
    open(os.path.join(t, "specs", "pump_schedule.csv"), "w").write("tag,flow\nP1,10\n"); open(os.path.join(t, "output", ".keep"), "w").close()
    text = (f"Work in {t}. Inputs: specs/pump_schedule.csv. Deliver output/plan.csv, output/report.md and output/totals.json, "
            "packed as output/submission.zip.")
    return root, t, text

async def main():
    ok = True
    def check(name, cond):
        nonlocal ok; ok &= bool(cond); print(("PASS" if cond else "FAIL"), name)
    w = lambda p, c: ("write_file", {"path": p, "content": c})

    # 1 gaps and a missing file: "done" is refused, the message names them; finished files end the run
    root, t, text = folder(); s = Real(root, text)
    full = [reply([w(f"{t}/output/plan.csv", "id,flow\nA,3\n")]), reply([w(f"{t}/output/report.md", "# Report\nAll loops fit.\n")]), reply([w(f"{t}/output/totals.json", '{"flow": 3}')])]
    a, users, out = await run(s, [reply([w(f"{t}/output/plan.csv", "id,flow\nA,TODO\nB,TODO\n")]), reply([w(f"{t}/output/report.md", "# Report\nTBD\n")]), reply(text="All delivered.")] + full + [reply(text="Finished.")])
    push = [u for u in users if u.startswith("Not finished")]
    check("1 one push, then the finished files end the run", out == "Finished." and len(push) == 1 and a.ledger_pushed == 1)
    check("1 the push names the missing file and the gaps", push and "totals.json" in push[0] and "plan.csv" in push[0] and "report.md" in push[0] and "2 gap" in push[0])
    check("1 input files named in the task are not asked for", push and "pump_schedule" not in push[0])
    check("1 the zip itself is not reported missing", push and "submission.zip" not in push[0])

    # 2 a model that cannot finish is not held for ever; an unchanged state twice running lets it go
    root, t, text = folder(); s = Real(root, text)
    a, users, out = await run(s, [reply([w(f"{t}/output/plan.csv", "id,flow\nA,TODO\n")])] + [reply(text="done")] * 20)
    check("2 unchanged work: released after 3 pushes", out == "done" and a.ledger_pushed == 3)
    root, t, text = folder(); s = Real(root, text); script = [reply([w(f"{t}/output/plan.csv", "id,flow\nA,TODO\n")])]
    for i in range(20): script += [reply(text="done"), reply([w(f"{t}/output/plan.csv", "id,flow\n" + "A,TODO\n" * (i + 2))])]
    a, users, out = await run(s, script)
    check("2 changing work: at most LEDGER_PUSHES pushes", out == "done" and a.ledger_pushed == 6)

    # 3 little time left: no push
    root, t, text = folder(); s = Real(root, text, left=9000.0)
    clock = iter([9000.0] * 4); s.time_left = lambda: next(clock, 700.0)
    a, users, out = await run(s, [reply([w(f"{t}/output/plan.csv", "id,flow\nA,TODO\n")]), reply(text="done")])
    check("3 near the end of the time the answer is accepted", out == "done" and a.ledger_pushed == 0)

    # 4 the script itself: ragged CSV, broken JSON, office files, header-only CSV, words that only look like marks
    root, t, text = folder()
    text = text.replace("output/totals.json,", "output/totals.json, output/memo.docx, output/calc.xlsx,")
    o = f"{t}/output"
    open(f"{o}/plan.csv", "w").write("a,b,c\n1,2\n3,4,5\n"); open(f"{o}/totals.json", "w").write("{bad"); open(f"{o}/report.md", "w").write("The todorov index and TBDs are defined.\n")
    with zipfile.ZipFile(f"{o}/memo.docx", "w") as z: z.writestr("word/document.xml", "<w:t>Load TODO kN</w:t>")
    with zipfile.ZipFile(f"{o}/calc.xlsx", "w") as z: z.writestr("xl/sharedStrings.xml", "<t>ok</t>"); z.writestr("xl/worksheets/sheet1.xml", "<v>3</v>")
    s = Real(root, text); a = serve.Agent(s); a.messages = [{"role": "system", "content": ""}, {"role": "user", "content": text}]
    st = await a.ledger()
    by = {f["name"]: f for f in st["files"]}
    check("4 ragged CSV rows are found", by["plan.csv"]["note"] == "1 row(s) with a different number of columns than the header")
    check("4 invalid JSON is found", "not valid JSON" in by["totals.json"]["note"])
    check("4 gap marks inside a docx are counted", by["memo.docx"]["gaps"] == 1 and by["calc.xlsx"]["gaps"] == 0)
    check("4 ordinary words are not gap marks", by["report.md"]["gaps"] == 0 and not by["report.md"]["note"])
    open(f"{o}/plan.csv", "w").write("a,b,c\n"); st = await a.ledger(); by = {f["name"]: f for f in st["files"]}
    check("4 a CSV with a header and no rows is reported", by["plan.csv"]["note"] == "a header and no rows")

    # 5 nothing named, or no output folder: silent
    s = Real(tempfile.mkdtemp(), "Explain the pump curve."); a = serve.Agent(s); a.messages = [{"role": "system", "content": ""}, {"role": "user", "content": s.instruction}]
    st = await a.ledger()
    check("5 a task that names no file: nothing to report", st is None)
    a, users, out = await run(Real(tempfile.mkdtemp(), "Explain the pump curve."), [reply(text="It falls."), reply(text="It falls."), reply(text="It falls.")])
    check("5 ...and the run ends as before", out == "It falls." and a.ledger_pushed == 0)

    # 6 a broken check never breaks the run
    root, t, text = folder(); s = Real(root, text)
    async def bad(c, tt): return {"exit_code": 127, "output": "python3: not found", "timed_out": False}
    async def wf(p, c, append=False): return len(c)
    s.exec, s.write_file = bad, wf
    a, users, out = await run(s, [reply([w(f"{t}/output/plan.csv", "id\nTODO\n")]), reply(text="done")])
    check("6 no python3 in the container: the answer is accepted", out == "done" and a.ledger_pushed == 0)

    # 7 the state is shown after notes
    root, t, text = folder(); s = Real(root, text); a = serve.Agent(s)
    open(f"{t}/output/plan.csv", "w").write("id,flow\nA,TODO\n")
    a.messages = [{"role": "system", "content": ""}, {"role": "user", "content": text}] + [m for i in range(14) for m in (
        {"role": "assistant", "content": f"step {i}", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": "bash", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": f"c{i}", "content": "x" * 300})]
    a.finish_margin = 60
    async def notes(*x, **k):
        r = serve.Reply(); r.text, r.finish = "Notes: plan started.", "stop"; return r
    async def rep(r): pass
    a.stream, a.report = notes, rep
    done = await a.compact(force=True)
    head = next(m["content"] for m in a.messages if str(m["content"]).startswith("Your notes"))
    check("7 the notes end with the state of the deliverables", done and "plan.csv" in head and "report.md" in head and "missing" in head.lower())

    # 9 the skeleton rule covers every named file: reminder, refusal after two more calls, release when written
    root, t, text = folder(); s = Real(root, text); ls = ("bash", {"command": "ls"})
    a, users, out = await run(s, [reply([w(f"{t}/output/plan.csv", "id\n1\n")]), reply([ls]), reply([ls]), reply([ls]), reply([w(f"{t}/output/report.md", "# R\nx\n")]), reply([ls]),
                                  reply([w(f"{t}/output/totals.json", "{}")]), reply([ls]), reply(text="done")])
    tools = [m["content"] for m in a.messages if m["role"] == "tool"]
    check("9 after the first file the others are named", "Still missing: report.md, totals.json" in tools[0] and "pump_schedule" not in tools[0])
    check("9 two more calls run, the third is refused", tools[1].startswith("exit code 0") and tools[2].startswith("exit code 0") and tools[3].startswith("refused:") and "report.md" in tools[3])
    check("9 writing one lifts the refusal and names the rest", "Still missing: totals.json" in tools[4] and tools[5].startswith("exit code 0"))
    check("9 with all written nothing is said or refused", "Still missing" not in tools[6] and "Still missing" not in tools[7] and out == "done")
    root, t, text = folder(); s = Real(root, text)
    a, users, out = await run(s, [reply([w(f"{t}/output/plan.csv", "id\n1\n")])] + [reply([ls])] * 9 + [reply(text="done")] * 5)
    tools = [m["content"] for m in a.messages if m["role"] == "tool"]
    check("9 a model that will not write is refused three times, not for ever", sum(x.startswith("refused:") for x in tools) == 3 and tools[-1].startswith("exit code 0"))

    # 10 the late call: once per share, with the list; silent when all is finished
    serve.LATE_AT = [0.3, 0.12]
    def clocked(vals):
        it = iter(vals); return lambda: next(it, vals[-1])
    root, t, text = folder(); s = Real(root, text); s.left = 9000.0; seen = {"n": 0}
    real_left = lambda: 9000.0 if seen["n"] < 3 else 2500.0 if seen["n"] < 6 else 1000.0
    s.time_left = real_left; orig = s.exec
    async def ex(c, tt):
        if c == "ls" or c.endswith("; ls"): seen["n"] += 1   # bash now runs in the task folder (cd ...; ls)
        return await orig(c, tt)
    s.exec = ex
    a, users, out = await run(s, [reply([w(f"{t}/output/plan.csv", "id\nTODO\n")])] + [reply([ls])] * 12 + [reply(text="done")] * 6)
    late = [u for u in users if u.startswith("Only ")]
    check("10 told once at each share, naming the unfinished files", len(late) == 2 and "report.md: missing" in late[0] and "plan.csv" in late[0] and late[0].startswith("Only 41 minutes") and late[1].startswith("Only 16 minutes"))
    root, t, text = folder(); s = Real(root, text); s.time_left = clocked([9000.0] * 8 + [900.0])
    a, users, out = await run(s, [reply([w(f"{t}/output/plan.csv", "id\n1\n")]), reply([w(f"{t}/output/report.md", "# R\nx\n")]), reply([w(f"{t}/output/totals.json", "{}")]), reply([ls]), reply(text="done")])
    check("10 nothing to say when every file is finished", not [u for u in users if u.startswith("Only ")])
    serve.LATE_AT = []

    # 8 stray closing tags are not an answer
    check("8 stray </thought> tags are removed", serve.visible("</thought></thought> </thought>") == "" and serve.visible("a</thought> b") == "a b" and serve.visible("<thought>x</thought>ok") == "ok" and serve.visible("ok <thought>x") == "ok")
    serve.LEDGER_PUSHES = 0
    root, t, text = folder(); s = Real(root, text)
    a, users, out = await run(s, [reply([w(f"{t}/output/plan.csv", "id\nTODO\n")]), reply(text="done")])
    check("8 LEDGER_PUSHES=0: old behaviour", out == "done" and a.ledger_pushed == 0)
    print("ALL PASS" if ok else "SOME FAILED"); return ok

if __name__ == "__main__":
    sys.exit(0 if asyncio.run(main()) else 1)
