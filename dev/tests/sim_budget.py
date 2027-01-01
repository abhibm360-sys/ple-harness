"""Turn budget (28 Dec): with a few model calls a day, the model is told how many turns are left, and the last one is the summary."""
import asyncio, os, sys, tempfile, types, subprocess
os.environ.update(MODEL_NAME="gemini-3.8-flash", TURN_BUDGET="6", STAGES="0", PACK_ZIP="0")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import harness as serve
class Sess:
    def __init__(s, root): s.instruction, s.workdir, s.limits, s.mcp_servers, s.logs, s.final_message, s.deadline = f"You are working in {root}. Write memo.md.", root, {}, [], [], "", None
    def time_left(s): return 9000.0
    async def log(s, m): s.logs.append(m)
    async def read_file(s, p): return open(p, "rb").read()
    async def write_file(s, p, d, append=False): open(p, "ab" if append else "wb").write(d if isinstance(d, bytes) else d.encode()); return {}
    async def exec(s, c, t=120): r = subprocess.run(["bash", "-c", c], capture_output=True, text=True); return dict(output=r.stdout + r.stderr, exit_code=r.returncode)
    async def usage(s, *a, **k): pass
n = bad = 0
def check(what, ok):
    global n, bad; n += 1; bad += not ok; print("ok  " if ok else "FAIL", what)
async def main():
    a = serve.Agent(Sess(tempfile.mkdtemp(prefix="bud-"))); asked = []
    async def complete(head="", **k):
        asked.append(len(a.messages)); r = serve.Reply(); r.finish = "tool_calls"; r.calls = {0: dict(id=f"c{len(asked)}", name="bash", arguments='{"command": "echo hi"}', extra={}, function_extra={})}; return r
    async def finish(why): a.why = why; return "summary"
    a.complete, a.finish = complete, finish
    out = await a.run(); tools = [m["content"] for m in a.messages if m["role"] == "tool"]
    check("five working turns, the sixth is the summary", len(asked) == 5 and out == "summary" and "turns are used up" in a.why)
    check("told how many are left", "[4 turn(s) left, each may" in tools[0] and "[3 turn(s) left" in tools[1])
    check("with two left: write what is missing", "2 turn(s) left: write every deliverable" in tools[2]); check("time is still shown", "minutes left]" in tools[0])
    serve.TURN_BUDGET = 0; b = serve.Agent(Sess(tempfile.mkdtemp(prefix="bud-"))); k = []
    async def few(head="", **kw):
        k.append(1); r = serve.Reply()
        if len(k) < 9: r.finish = "tool_calls"; r.calls = {0: dict(id=f"c{len(k)}", name="bash", arguments='{"command": "echo hi"}', extra={}, function_extra={})}
        else: r.finish, r.text = "stop", "done"
        return r
    b.complete, b.finish = few, finish; out = await b.run()
    check("no budget: no limit and no note", len(k) >= 9 and not any("turn(s) left" in m["content"] for m in b.messages if m["role"] == "tool"))
    print(f"{n - bad} of {n} checks pass"); sys.exit(bool(bad))
asyncio.run(main())
