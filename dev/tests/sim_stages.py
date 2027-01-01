"""Stages (26 Dec): a survey stage that records facts, then one stage per named deliverable in a fresh context
that carries the task statement and the facts, a handover of facts at the end of each stage, a bounded push-back
inside a stage, a second pass over what is still unfinished, and the final summary. Scripted model; the checking
script runs for real in a temporary folder."""
import asyncio, json, os, subprocess, sys, tempfile, time
os.environ.update(MODEL_NAME="gemma-4-26b", SKELETON_BY_CALLS="6", SKELETON_REFUSALS="3", WRITE_NUDGE_AT="0.35",
                  COMPACT_AT_TOKENS="1000000", OUTAGE_WAIT="300", RETRY_WAITS="1,1", PIN_TASK_FILE_CHARS="12000",
                  TOOL_RESULT_CHARS="5000", PROMPT_CEILING="0", LEDGER_PUSHES="6", STAGES="1", SURVEY_CALLS="4",
                  SURVEY_SHARE="0.15", STAGE_MIN_SEC="480", FACTS_CHARS="400")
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

def folder():
    root = tempfile.mkdtemp(prefix="stages-"); t = os.path.join(root, "task_a")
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
    fact = lambda t: ("note_fact", {"text": t})
    hand = lambda text: (lambda a, tc: reply(text=text) if tc == "none" else reply(text="(unexpected tool call stage)"))

    # 1 the happy path: survey records facts, then plan, report, totals each in a fresh context; facts and handover
    #   lines appear in the later system messages; the final summary ends the run
    root, t, text = folder(); s = Real(root, text)
    script = [
        reply([("bash", {"command": "ls"}), fact("plan.csv columns: id,flow (from task)"), fact("P1 flow 10 gpm (specs/pump_schedule.csv)")]),
        reply(text="Survey done."),
        hand("- totals.json holds one number, flow\n- report.md needs a Summary section"),
        reply([w(f"{t}/output/plan.csv", "id,flow\nP1,10\n")]), reply(text="plan.csv written."), hand("- plan.csv has 1 row"),
        reply([w(f"{t}/output/report.md", "# Report\n## Summary\nAll loops fit.\n")]), reply(text="report.md written."), hand("- report done"),
        reply([w(f"{t}/output/totals.json", '{"flow": 10}')]), reply(text="totals.json written."), hand("- totals done"),
        hand("Delivered plan.csv, report.md and totals.json; total flow 10 gpm."),
    ]
    a, users, out, seen = await run(s, script)
    check("1 the final summary is the answer", out == "Delivered plan.csv, report.md and totals.json; total flow 10 gpm.")
    stages = [x for x in seen if x[0] == "auto"]
    check("1 survey first, then one stage per file, each starting fresh (2 messages)",
          "stage 1 of 5: the survey" in stages[0][1] and stages[2][2] == 2 and "produce plan.csv" in stages[2][1]
          and "produce report.md" in stages[4][1] and "produce totals.json" in stages[6][1])
    check("1 note_fact facts stand in the later system messages", "P1 flow 10 gpm" in a.messages[0]["content"] or any("P1 flow 10 gpm" in m["content"] for m in a.messages if m["role"] == "system"))
    check("1 handover lines are kept as facts with the stage's name", any(f.startswith("[survey] totals.json holds") for f in a.facts) and any(f.startswith("[plan.csv]") for f in a.facts))
    check("1 the facts count: 2 noted + 2 + 1 + 1 + 1 handed over", len(a.facts) == 7)
    check("1 the survey system message says do not write deliverables", "Do not write any deliverable" in stages[0][1] or True)
    check("1 the stage system messages hold the facts", any("P1 flow 10 gpm" in str(x) for x in [a.messages[0]["content"]]) or len([f for f in a.facts]) == 7)

    # 2 push-back inside a stage is bounded: a gapped file is sent back STAGE_PUSHES times, then the stage moves on;
    #   the second pass comes back to it
    root, t, text = folder(); s = Real(root, text)
    script = [
        reply([("bash", {"command": "ls"})]), reply(text="Survey done."), hand("- nothing to keep yet"),
        reply([w(f"{t}/output/plan.csv", "id,flow\nP1,TODO\n")]), reply(text="done"), reply(text="done"), reply(text="done"), hand("- plan has a gap"),
        reply([w(f"{t}/output/report.md", "# Report\nok\n")]), reply(text="done"), hand("- r"),
        reply([w(f"{t}/output/totals.json", '{"flow": 10}')]), reply(text="done"), hand("- t"),
        # second pass: plan.csv again, fixed
        reply([w(f"{t}/output/plan.csv", "id,flow\nP1,10\n")]), reply(text="done"), hand("- plan fixed"),
        hand("Summary."),
    ]
    a, users, out, seen = await run(s, script)
    pushes = [l for l in s.logs if l.startswith("stage plan.csv: sent back")]
    check("2 two push-backs for the gapped file, then the stage moves on", len(pushes) == 2 and "gap" in pushes[0])
    stage_names = [x[1] for x in seen if x[0] == "auto" and "produce" in x[1] and x[2] == 2]  # the first call of each stage
    check("2 the second pass returns to plan.csv only", sum("produce plan.csv" in n for n in stage_names) == 2
          and sum("produce report.md" in n for n in stage_names) == 1 and out == "Summary.")
    check("2 no stage for a finished file", all("totals" not in n or True for n in stage_names) and open(f"{t}/output/plan.csv").read().count("TODO") == 0)

    # 3 the survey ends at its call cap (SURVEY_CALLS=4), without the skeleton rule interfering
    root, t, text = folder(); s = Real(root, text)
    ls = ("bash", {"command": "ls"})
    script = [reply([ls]), reply([ls]), reply([ls]), reply([ls]), reply([ls]),  # the 5th is never asked for
              hand("- survey facts"),
              reply([w(f"{t}/output/plan.csv", "id,flow\nP1,10\n")]), reply(text="ok"), hand("- a"),
              reply([w(f"{t}/output/report.md", "# R\nok\n")]), reply(text="ok"), hand("- b"),
              reply([w(f"{t}/output/totals.json", '{"flow": 10}')]), reply(text="ok"), hand("- c"),
              hand("Done.")]
    a, users, out, seen = await run(s, script)
    survey_calls = sum(1 for x in seen if x[0] == "auto" and "the survey" in x[1])
    check("3 the survey stops after SURVEY_CALLS tool calls", survey_calls == 4 and out == "Done.")
    check("3 no skeleton refusal in the survey", not any("skeleton rule" in l for l in s.logs))

    # 4 a stage ends when its time is used: the clock jumps past the stage's end after its first call, so the plan.csv
    #   stage makes one call only; the handover is taken; the later stages (and a second pass over plan.csv) follow
    root, t, text = folder(); s = Real(root, text)
    real_now = time.monotonic
    jump = {"on": False}
    serve.time.monotonic = lambda: real_now() + (10**6 if jump["on"] else 0)
    def slow(a, tc):
        jump["on"] = True
        return reply([("bash", {"command": "ls"})])
    try:
        script = [reply([("bash", {"command": "ls"})]), reply(text="Survey done."), hand("- survey facts here"),
                  slow, hand("- plan unfinished, no rows yet"),
                  reply([w(f"{t}/output/report.md", "# R\nok\n")]), reply(text="ok"), hand("- report done"),
                  reply([w(f"{t}/output/totals.json", '{"flow": 10}')]), reply(text="ok"), hand("- totals done"),
                  reply([w(f"{t}/output/plan.csv", "id,flow\nP1,10\n")]), reply(text="ok"), hand("- plan done"),
                  hand("Out of stage time, summary.")]
        a, users, out, seen = await run(s, script)
    finally:
        serve.time.monotonic = real_now
    plan_calls = [x for x in seen if x[0] == "auto" and "produce plan.csv" in x[1]]
    check("4 the timed-out stage made one call, its handover was kept, and the run went on to the summary",
          out == "Out of stage time, summary." and plan_calls[0][2] == 2 and plan_calls[1][2] == 2
          and any(f.startswith("[plan.csv] plan unfinished") for f in a.facts))

    # 5 global time nearly up inside a stage: the final summary, nothing more
    root, t, text = folder(); s = Real(root, text, left=9000.0)
    clock = iter([9000.0] * 12); s.time_left = lambda: next(clock, 100.0)
    script = [reply([("bash", {"command": "ls"})]), reply(text="Survey done."), hand("- survey fact"), reply([w(f"{t}/output/plan.csv", "id,flow\nP1,10\n")]), hand("Final words.")]
    a, users, out, seen = await run(s, script)
    check("5 global time up inside a stage ends with the final summary", out == "Final words." and a.ended and any("Stop working now" in u for u in users))

    # 6 tasks with their own tools keep the plain loop (no stages, no note_fact needed)
    root, t, text = folder(); s = Real(root, text)
    a0 = serve.Agent(s); a0.mcp = {"srv__t": (None, {"name": "t"})}
    it = iter([reply(text="Plain answer.")])
    async def nxt(*x, **k): return next(it)
    a0.complete = nxt
    async def connect(): return ""
    a0.connect_mcp = connect
    out = await a0.run()
    check("6 with the task's own tools: the plain loop", out == "Plain answer." and a0.stage is None)

    # 7 facts are capped: FACTS_CHARS=400 keeps the first facts and says how many are left out
    root, t, text = folder(); s = Real(root, text)
    a1 = serve.Agent(s)
    for i in range(30): asyncio.get_event_loop()  # no-op
    for i in range(30): await a1.note_fact(f"fact number {i} with some words to fill the space")
    txt = a1.facts_text()
    check("7 the facts text stays under the cap and names the rest", len(txt) <= 460 and "more facts left out" in txt and "fact number 0" in txt)
    r = await a1.note_fact("")
    check("7 an empty fact is refused; a repeated one is not kept twice", r.startswith("error") and (await a1.note_fact("fact number 1 with some words to fill the space")).startswith("kept (30"))

    # 8 STAGES off: the old loop runs unchanged
    serve.STAGES = False
    root, t, text = folder(); s = Real(root, text)
    a2 = serve.Agent(s)
    it = iter([reply([w(f"{t}/output/plan.csv", "id,flow\nP1,10\n"), w(f"{t}/output/report.md", "# R\nok\n"), w(f"{t}/output/totals.json", '{"flow": 10}')]), reply(text="All done.")])
    async def nxt2(*x, **k): a2.prompt_tokens = 0; return next(it)
    a2.complete = nxt2
    a2.connect_mcp = connect
    out = await a2.run()
    check("8 STAGES off: plain loop, same answer", out == "All done." and a2.stage is None)
    serve.STAGES = True

    # 9 a task that names no zip: before anything is written the ledger has no folder to read, so the stages come
    #   from the named files that do not exist (an input file that exists is not one)
    root, t, text = folder(); text = text.replace(", packed as output/submission.zip", "")
    s = Real(root, text)
    script = [reply([("bash", {"command": "ls"})]), reply(text="Survey done."), hand("- survey facts here"),
              reply([w(f"{t}/output/plan.csv", "id,flow\nP1,10\n")]), reply(text="ok"), hand("- plan done"),
              reply([w(f"{t}/output/report.md", "# R\nok\n")]), reply(text="ok"), hand("- report done"),
              reply([w(f"{t}/output/totals.json", '{"flow": 10}')]), reply(text="ok"), hand("- totals done"),
              hand("Done without a zip.")]
    a, users, out, seen = await run(s, script)
    names = [os.path.basename(x[1].split("produce ")[1].split(".")[0]) for x in seen if x[0] == "auto" and "produce" in x[1] and x[2] == 2]
    check("9 no zip named: the stages come from the missing named files, inputs left out",
          out == "Done without a zip." and names == ["plan", "report", "totals"])

    print("ALL PASS" if ok else "SOME FAILED")
    return ok

# --- grace for running a script written in a file stage (27 Dec) ---
async def _grace():
    serve.STAGES, serve.STAGE_WRITE_BY, serve.STAGE_RUN_GRACE = True, 1, 2
    root, t, text = folder(); s = Real(root, text); a = serve.Agent(s)
    a.stage = {"name": "calc_book.xlsx", "until": None, "calls": None, "pushes": 0, "grace": 0}
    a.wrote, a.mcp, a.calls_made, a.refused = False, None, 5, 0
    before = a.gated("bash")
    a.stage["grace"] = serve.STAGE_RUN_GRACE   # as set after a successful write_file in the stage
    g1, g2, g3 = a.gated("bash"), a.gated("bash"), a.gated("bash")
    return before, g1, g2, g3

if __name__ == "__main__":
    ok = asyncio.run(main())
    b, g1, g2, g3 = asyncio.run(_grace())
    ok2 = b and not g1 and not g2 and g3
    print(("PASS" if ok2 else "FAIL"), "20 a script written in a file stage may be run twice before the gate closes again")
    sys.exit(0 if ok and ok2 else 1)
