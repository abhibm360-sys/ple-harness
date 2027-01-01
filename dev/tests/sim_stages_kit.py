"""The scripted model and the real-folder session shared by sim_keep.py (same as in sim_stages.py)."""
import json, os, subprocess, sys
os.environ.update(MODEL_NAME="gemma-4-26b", COMPACT_AT_TOKENS="1000000", OUTAGE_WAIT="300", RETRY_WAITS="1,1", PROMPT_CEILING="0")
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
    """Each script item is a Reply, or a function(agent, tool_choice) returning one (for the handover and summary calls)."""
    a = serve.Agent(sess); it = iter(script); seen = []
    async def nxt(*x, tool_choice="auto", **k):
        a.prompt_tokens = 0
        item = next(it)
        r = item(a, tool_choice) if callable(item) else item
        seen.append((tool_choice, [m["content"] for m in a.messages if m["role"] == "system"][0], len(a.messages), r.text))
        return r
    a.complete = nxt
    async def connect(): return ""
    a.connect_mcp = connect
    try: out = await a.run()
    except StopIteration: out = "SCRIPT ENDED"
    except RuntimeError as e: out = f"SCRIPT ENDED {e}" if "StopIteration" in str(e) else e
    return a, [m["content"] for m in a.messages if m["role"] == "user"], out, seen
