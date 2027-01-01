"""Simulates the agent loop with a scripted model to test the skeleton rule."""
import asyncio, os, sys, types
os.environ.update(MODEL_NAME="gemma-4-26b", SKELETON_BY_CALLS="6", SKELETON_REFUSALS="3",
                  WRITE_NUDGE_AT="0.35", COMPACT_AT_TOKENS="1000000")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import harness as serve

INSTR = ("Design the roof deck. Write your report to /app/files/task_1/submission/report.md "
         "and the calc sheet to /app/files/task_1/submission/calcs.xlsx. Inputs are in /app/files/task_1/inputs/criteria.pdf.")

class Sess:
    def __init__(s):
        s.instruction, s.workdir, s.limits, s.mcp_servers = INSTR, "/app", {}, []
        s.deadline, s.final_message, s.logs, s.files, s.execs = None, "", [], {}, 0
    def time_left(s): return 9000.0
    async def log(s, m): s.logs.append(m)
    async def usage(s, *a): pass
    async def exec(s, c, t): s.execs += 1; return {"exit_code": 0, "output": "ok", "timed_out": False}
    async def read_file(s, p): return b"text"
    async def write_file(s, p, c, append=False): s.files[p] = c; return len(c)

def reply(calls=None, text=""):
    r = serve.Reply(); r.text = text; r.finish = "tool_calls" if calls else "stop"
    for i, (n, a) in enumerate(calls or []):
        r.calls[i] = {"id": f"c{i}", "name": n, "arguments": __import__("json").dumps(a)}
    r.message = lambda: {"role": "assistant", "content": text or None,
                         "tool_calls": [{"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}} for c in r.calls.values()]}
    return r

async def run(script):
    s = Sess(); a = serve.Agent(s); it = iter(list(script) + [reply(text='done')] * 3)  # a stop with no deliverable is pushed back twice
    async def complete(**k):
        a.prompt_tokens = 0
        return next(it)
    a.complete = complete
    async def connect(): return ""
    a.connect_mcp = connect
    out = await a.run()
    tools = [m["content"] for m in a.messages if m["role"] == "tool"]
    return s, a, tools, out

async def main():
    ok = True
    def check(name, cond):
        nonlocal ok; ok &= bool(cond); print(("PASS" if cond else "FAIL"), name)
    bash = ("bash", {"command": "sed -n 1,50p x"})
    # A: a reader that never writes: reminders from call 6, refusals on calls 11-13, then runs again
    s, a, tools, _ = await run([reply([bash]) for _ in range(16)] + [reply(text="done")])
    check("A no reminder in first 5 results", not any("No deliverable exists" in t for t in tools[:5]))
    check("A reminder on results 6-10", all("No deliverable exists" in t for t in tools[5:10]))
    check("A calls 11-13 refused", all(t.startswith("refused:") for t in tools[10:13]))
    check("A exactly 3 refusals, then tools run again", a.refused == 3 and not tools[13].startswith("refused:") and s.execs == 13)
    # B: helper script does not lift the rule; a deliverable write does
    script = [reply([bash]) for _ in range(5)] + [reply([("write_file", {"path": "extract_text.py", "content": "x"})])] \
        + [reply([bash]) for _ in range(4)] + [reply([bash])] \
        + [reply([("write_file", {"path": "/app/files/task_1/submission/report.md", "content": "# Report\nTODO"})])] \
        + [reply([bash]) for _ in range(3)] + [reply(text="done")]
    s, a, tools, _ = await run(script)
    check("B helper script written but rule still on", "extract_text.py" in "".join(s.files) and "No deliverable exists" in tools[6])
    check("B 11th call refused", tools[10].startswith("refused:"))
    check("B deliverable write accepted and lifts rule", a.wrote and "/app/files/task_1/submission/report.md" in s.files
          and not any("No deliverable" in t or t.startswith("refused") for t in tools[11:]))
    # C: early skeleton: nothing ever added
    script = [reply([bash]), reply([bash]), reply([("write_file", {"path": "files/task_1/submission/report.md", "content": "TODO"})])] \
        + [reply([bash]) for _ in range(12)] + [reply(text="done")]
    s, a, tools, _ = await run(script)
    check("C early skeleton: no reminders or refusals", not any("No deliverable" in t or t.startswith("refused") for t in tools))
    # D: task with its own tools: reminders but no refusals
    s2 = Sess(); a2 = serve.Agent(s2); a2.mcp = {"srv__t": (None, {})}; a2.calls_made, a2.refused, a2.wrote = 20, 0, False
    check("D no refusal on a task with its own tools", not a2.gated("bash"))
    # detection cases
    w = lambda p: serve.wrote_deliverable({"path": p}, INSTR)
    check("detect named file anywhere", w("report.md") and w("/app/files/task_1/submission/calcs.xlsx"))
    check("detect draft beside deliverable (folder named)", w("/app/files/task_1/submission/calcs.draft.md"))
    check("script in work folder not counted", not w("extract_text.py") and not w("/app/files/task_1/extract.py"))
    check("notes file elsewhere not counted", not w("/tmp/notes.md") and not w("notes.txt"))
    check("bad args", not serve.wrote_deliverable("oops", INSTR) and not serve.wrote_deliverable({}, INSTR))
    # off: default config leaves behaviour unchanged
    serve.SKELETON_BY_CALLS = 0
    s, a, tools, _ = await run([reply([bash]) for _ in range(16)] + [reply(text="done")])
    check("off by default: no reminders or refusals", not any("No deliverable" in t or t.startswith("refused") for t in tools))
    print("ALL PASS" if ok else "SOME FAILED"); sys.exit(0 if ok else 1)
asyncio.run(main())
