"""Practice tasks for where the agent can stall (23 Dec): scripted model, fake session."""
import asyncio, json, os, sys
os.environ.update(MODEL_NAME="gemma-4-26b", SKELETON_BY_CALLS="6", SKELETON_REFUSALS="3",
                  WRITE_NUDGE_AT="0.35", COMPACT_AT_TOKENS="1000000", OUTAGE_WAIT="300", RETRY_WAITS="1,1", PIN_TASK_FILE_CHARS="12000",
                  TOOL_RESULT_CHARS="5000", PROMPT_CEILING="10000")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import harness as serve, openai, httpx

INSTR = ("Design the roof deck. Write your report to /app/files/task_1/submission/report.md "
         "and the calc sheet to /app/files/task_1/submission/calcs.xlsx. Inputs are in /app/files/task_1/inputs/criteria.pdf.")
REPORT = "/app/files/task_1/submission/report.md"

class Sess:
    def __init__(s, left=9000.0):
        s.instruction, s.workdir, s.limits, s.mcp_servers = INSTR, "/app", {}, []
        s.deadline, s.final_message, s.logs, s.files, s.execs, s.left = None, "", [], {}, 0, left
        s.exit = 0
    def time_left(s): return s.left
    async def log(s, m): s.logs.append(m)
    async def usage(s, *a): pass
    async def exec(s, c, t): s.execs += 1; return {"exit_code": s.exit, "output": "ok", "timed_out": False}
    async def read_file(s, p):
        if p not in s.files: raise serve.taskbridge.TaskError(f"no such file {p}")
        return s.files[p].encode()
    async def write_file(s, p, c, append=False): s.files[p] = c; return len(c)

def reply(calls=None, text="", raw=None):
    r = serve.Reply(); r.text = text; r.finish = "tool_calls" if (calls or raw) else "stop"
    for i, (n, a) in enumerate(calls or []):
        r.calls[i] = {"id": f"c{i}", "name": n, "arguments": json.dumps(a)}
    for n, a in raw or []:
        r.calls[len(r.calls)] = {"id": f"r{len(r.calls)}", "name": n, "arguments": a}
    r.message = lambda: {"role": "assistant", "content": text or None,
                         "tool_calls": [{"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}} for c in r.calls.values()]}
    return r

def err503():
    req = httpx.Request("POST", "http://x/v1/chat/completions")
    return openai.InternalServerError("high demand", response=httpx.Response(503, request=req), body=None)
def err401():
    req = httpx.Request("POST", "http://x/v1/chat/completions")
    return openai.AuthenticationError("bad key", response=httpx.Response(401, request=req), body=None)

async def run(script, sess=None, via_stream=False):
    s = sess or Sess(); a = serve.Agent(s); it = iter(script)
    async def nxt(*args, **k):
        a.prompt_tokens = 0
        x = next(it)
        if isinstance(x, Exception): raise x
        return x
    if via_stream:
        a.stream = nxt
        async def record(r): pass
        a.record = record
    else:
        a.complete = nxt
    async def connect(): return ""
    a.connect_mcp = connect
    try: out = await a.run()
    except Exception as e: out = e
    tools = [m["content"] for m in a.messages if m["role"] == "tool"]
    users = [m["content"] for m in a.messages if m["role"] == "user"]
    return s, a, tools, users, out

async def main():
    ok = True
    def check(name, cond):
        nonlocal ok; ok &= bool(cond); print(("PASS" if cond else "FAIL"), name)
    slept = []
    async def fake_sleep(t): slept.append(t)
    serve.asyncio.sleep = fake_sleep
    bash = ("bash", {"command": "sed -n 1,50p x"})
    wr = ("write_file", {"path": REPORT, "content": "# Report\nTODO"})

    # 1 no deliverable: the model answers "done" having written nothing
    s, a, tools, users, out = await run([reply([bash]), reply(text="The design is complete."), reply([wr]), reply(text="Report written.")])
    check("1 stop without deliverable is pushed back, then it writes", a.pushed == 1 and REPORT in s.files and out == "Report written.")
    s, a, tools, users, out = await run([reply(text="done")] * 5)
    check("1 pushback is bounded (2), run still ends", a.pushed == 2 and out == "done")
    s, a, tools, users, out = await run([reply([wr]), reply(text="done")])
    check("1 no pushback when a deliverable exists", a.pushed == 0 and out == "done")

    # 2 a failed write must not count as a deliverable
    s, a, tools, users, out = await run([reply([("write_file", {"path": REPORT})]), reply([("edit_file", {"path": REPORT, "old_text": "a", "new_text": "b"})])]
                                        + [reply([bash])] * 4 + [reply([wr]), reply(text="done")])
    check("2 write without content / edit of missing file: error, not counted", tools[0].startswith("error:") and tools[1].startswith("error:")
          and "No deliverable exists" in tools[5] and a.wrote and REPORT in s.files)

    # 3 deliverable written from bash (heredoc/redirect/tee) counts; a failed one does not
    hd = ("bash", {"command": f"cat > {REPORT} <<'EOF'\n# Report\nEOF"})
    s, a, tools, users, out = await run([reply([bash])] * 5 + [reply([hd])] + [reply([bash])] * 8 + [reply(text="done")])
    check("3 bash heredoc to the deliverable lifts the rule", a.wrote and a.refused == 0 and not any("No deliverable" in t for t in tools[5:]))
    b = lambda c: serve.bash_wrote_deliverable({"command": c}, INSTR)
    check("3 detection", b("python3 make.py | tee /app/files/task_1/submission/report.md") and b("echo x >> report.md")
          and not b("python3 x.py > /tmp/out.log 2>&1") and not b("grep a b > /dev/null") and not b("ls") and not b("python3 x.py > extract.py"))
    sess = Sess(); sess.exit = 1
    s, a, tools, users, out = await run([reply([hd]), reply(text="done"), reply(text="done"), reply(text="done")], sess)
    check("3 failed bash write not counted", not a.wrote)
    # a refused-phase bash that writes the deliverable is let through
    s, a, tools, users, out = await run([reply([bash])] * 10 + [reply([hd]), reply([bash]), reply(text="done")])
    check("3 gate lets a deliverable-writing bash through", a.refused == 0 and a.wrote and not tools[11].startswith("refused"))

    # 4 malformed tool output / calls
    s, a, tools, users, out = await run([reply(raw=[("bash", '{"command": "ls"'), ("write_file", "[1,2]"), ("no_such_tool", "{}"), ("bash", '{"cmd": "ls"}')]),
                                         reply([wr]), reply(text="done")])
    check("4 bad JSON, non-object, unknown tool, wrong field: four error results, run continues",
          len(tools) == 5 and all(t.startswith("error") for t in tools[:4]) and out == "done" and not any(isinstance(m.get("content"), type(None)) for m in a.messages if m["role"] == "tool"))
    msgs = [m for m in a.messages if m["role"] == "assistant" and m.get("tool_calls")]
    check("4 malformed arguments are rewritten as valid JSON for the next request", all(json.loads(c["function"]["arguments"]) is not None for m in msgs for c in m["tool_calls"]))

    # 5 503 storm: every retry fails, twice over; then the model answers
    slept.clear()
    script = [err503()] * 6 + [reply([wr]), reply(text="done")]   # 3 per complete() with RETRY_WAITS=1,1
    s, a, tools, users, out = await run(script, via_stream=True)
    check("5 503 outage: waits 300s twice and carries on", out == "done" and slept.count(300.0) == 2 and REPORT in s.files)
    s, a, tools, users, out = await run([err401()], via_stream=True)
    check("5 a refused key is not waited on", isinstance(out, openai.AuthenticationError))
    serve.OUTAGE_WAIT = 0
    s, a, tools, users, out = await run([err503()] * 3, via_stream=True)
    check("5 OUTAGE_WAIT off: old behaviour (error ends the task)", isinstance(out, openai.InternalServerError))
    serve.OUTAGE_WAIT = 300.0
    # 6 budget exhausted: outage with little time left ends with a summary, not an error
    sess = Sess(left=350.0)
    s, a, tools, users, out = await run([err503()] * 3 + [reply(text="summary")], sess, via_stream=True)
    check("6 outage near the deadline: goes to the final summary", out == "summary" and any("Stop working now" in u for u in users))
    sess = Sess()
    seq = iter([9000.0, 9000.0])
    sess.time_left = lambda: next(seq, 60.0)   # the clock runs out after the first turn
    s, a, tools, users, out = await run([reply([bash]), reply(text="final summary")], sess)
    check("6 time runs out mid-task: summary asked, no further tools", out == "final summary" and s.execs == 1 and any("Stop working now" in u for u in users))

    # 7 the task's instruction file stays in view (it was clipped at 5,000 characters, then compacted away)
    serve.PROMPT_CEILING = 0
    task_md = "Intro. " + "x" * 3800 + " Pack every output file into output/submission.zip. " + "y" * 4100 + " End."
    sess = Sess(); sess.instruction = "You are working in /fs/t1. Read task.md there and do the task."
    sess.files["/fs/t1/task.md"] = task_md; sess.files["/fs/t1/notes.md"] = "n" * 9000
    rd = lambda p: ("read_file", {"path": p})
    s, a, tools, users, out = await run([reply([rd("/fs/t1/task.md")]), reply([rd("/fs/t1/notes.md")]), reply([rd("/fs/t1/task.md")]),
                                         reply([("write_file", {"path": "/fs/t1/output/submission.zip", "content": "x"})]), reply(text="done")], sess)
    check("7 task.md read once is pinned whole to the task statement", "output/submission.zip" in a.messages[1]["content"] and "stays in view" in tools[0] and len(tools[0]) < 300)
    check("7 a file the task does not name is not pinned; a second read is not pinned twice", "characters cut" in tools[1] and a.messages[1]["content"].count("Pack every output") == 1)
    check("7 a deliverable named only in task.md is recognised", a.wrote)
    serve.PIN_TASK_FILE_CHARS = 0
    s, a, tools, users, out = await run([reply([rd("/fs/t1/task.md")]), reply(text="done"), reply(text="done"), reply(text="done")], sess)
    check("7 off: unchanged (clipped tool result)", "characters cut" in tools[0] and "submission.zip" not in a.messages[1]["content"])
    serve.PIN_TASK_FILE_CHARS = 12000

    # 8 the 23 Dec crash: a prompt that stays over the ceiling after compaction (big reasoning on kept turns)
    serve.PROMPT_CEILING = 10000
    def big():
        a = serve.Agent(Sess()); a.finish_margin = 180
        a.messages = [{"role": "system", "content": "s" * 2000}, {"role": "user", "content": "task"},
                      {"role": "user", "content": "Your notes on the work so far: " + "n" * 3000}]
        for i in range(3):
            a.messages.append({"role": "assistant", "content": "<thought>" + "t" * 3000 + "</thought>ok", "reasoning_content": "r" * 14000,
                               "extra_content": {"google": {"thought_signature": "sig%d" % i}},
                               "tool_calls": [{"id": f"c{i}", "type": "function", "extra_content": {"google": {"thought_signature": "s%d" % i}},
                                               "function": {"name": "write_file", "arguments": json.dumps({"path": "p.md", "content": "w" * 4000})}}]})
            a.messages.append({"role": "tool", "tool_call_id": f"c{i}", "content": "p.md now holds 4000 bytes"})
        return a
    a = big(); a.shrink_turns = lambda: False
    async def no_guard(): pass
    a.squeeze = no_guard   # the 24 Dec hard guard (sim_guard.py) would also get it under; this reproduces the 23 Dec state
    await a.fit()
    check("8 reproduces: without the new step the prompt stays over the ceiling", a.estimate_prompt_tokens() > 10000)
    a = big(); a.shrink_turns = lambda: False
    await a.fit()
    check("8 with shrink_turns() off, the hard guard alone gets under the ceiling", a.estimate_prompt_tokens() <= 10000)
    a = big(); await a.fit()
    last = [m for m in a.messages if m["role"] == "assistant"][-1]
    check("8 fit() now gets under the ceiling", a.estimate_prompt_tokens() <= 10000)
    check("8 latest turn keeps its reasoning; signatures and tool-call ids untouched; arguments still valid JSON",
          last.get("reasoning_content") and all(m["extra_content"] and m["tool_calls"][0]["extra_content"] and json.loads(m["tool_calls"][0]["function"]["arguments"])["path"] == "p.md"
                                               for m in a.messages if m["role"] == "assistant"))
    serve.PROMPT_CEILING = 0
    print("ALL PASS" if ok else "SOME FAILED"); sys.exit(0 if ok else 1)
asyncio.run(main())
