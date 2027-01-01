"""Practice tasks for the 24 Dec nightly: a prompt that cannot be cut under the ceiling, and the submission zip.

Scripted model, fake session. The zip checks run the harness's packing script for real, in a temporary folder.
"""
import asyncio, base64, json, os, re, subprocess, sys, tempfile, zipfile
os.environ.update(MODEL_NAME="gemma-4-26b", SKELETON_BY_CALLS="6", SKELETON_REFUSALS="3",
                  WRITE_NUDGE_AT="0.35", COMPACT_AT_TOKENS="1000000", OUTAGE_WAIT="300", RETRY_WAITS="1,1", PIN_TASK_FILE_CHARS="12000",
                  TOOL_RESULT_CHARS="5000", PROMPT_CEILING="10000", NOTES_MIN_TURNS="6", KEEP_RECENT_RESULTS="3")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import harness as serve

TASK = "You are working in `/fs/t1`. Read `task.md` there first. " + "Requirement text. " * 150


class Sess:
    """A session whose exec really runs bash, with / mapped onto a temporary folder."""

    def __init__(s, root=None, left=9000.0):
        s.instruction, s.workdir, s.limits, s.mcp_servers = TASK, "/fs", {}, []
        s.deadline, s.final_message, s.logs, s.left, s.root = None, "", [], left, root
        s.commands = []
    def time_left(s): return s.left
    async def log(s, m): s.logs.append(m)
    async def usage(s, *a): pass
    def real(s, p): return os.path.join(s.root, p.lstrip("/"))
    async def exec(s, c, t=120):
        s.commands.append(c)
        if s.root is None: return {"exit_code": 0, "output": "ok", "timed_out": False}
        # the packing script carries its paths in a base64 block: map those onto the temporary folder too
        def remap(m): return 'b64decode("' + base64.b64encode(base64.b64decode(m.group(1)).decode().replace("/fs/", s.root + "/fs/").encode()).decode() + '")'
        c = re.sub(r'b64decode\("([A-Za-z0-9+/=]+)"\)', remap, c)
        p = subprocess.run(["bash", "-c", c.replace("/fs/", s.root + "/fs/")], capture_output=True, text=True, cwd=s.real(s.workdir))
        return {"exit_code": p.returncode, "output": p.stdout + p.stderr, "timed_out": False}
    async def read_file(s, p):
        try: return open(s.real(p), "rb").read()
        except OSError: raise serve.taskbridge.TaskError(f"no such file {p}")
    async def write_file(s, p, c, append=False):
        os.makedirs(os.path.dirname(s.real(p)), exist_ok=True)
        with open(s.real(p), "ab" if append else "wb") as f: f.write(c if isinstance(c, bytes) else c.encode())
        return len(c)


def reply(calls=None, text=""):
    r = serve.Reply(); r.text = text; r.finish = "tool_calls" if calls else "stop"
    for i, (n, a) in enumerate(calls or []):
        r.calls[i] = {"id": f"c{i}", "name": n, "arguments": json.dumps(a)}
    r.message = lambda: {"role": "assistant", "content": text or None,
                         "tool_calls": [{"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}} for c in r.calls.values()]}
    return r


def agent(turns):
    """An agent mid-task: system, task (with a pinned task file), notes, then `turns` (assistant dict, tool result)."""
    a = serve.Agent(Sess()); a.finish_margin = 180
    a.pinned = {}
    async def no_notes(*args, **k): raise asyncio.TimeoutError()   # the notes call fails: the worst case
    a.stream = no_notes
    a.messages = [{"role": "system", "content": "s" * 1600},
                  {"role": "user", "content": TASK + "\n\n[Contents of /fs/t1/task.md, part of the task statement and kept in view for the whole task:]\n" + "Deliver X. " * 900},
                  {"role": "user", "content": "Your notes on the work so far (earlier turns were removed to save context):\n" + "n" * 2400}]
    for i, (assistant, result) in enumerate(turns):
        assistant = {"role": "assistant", "content": None, **assistant}
        for j, c in enumerate(assistant.get("tool_calls") or []): c.setdefault("id", f"c{i}_{j}"); c.setdefault("type", "function")
        a.messages.append(assistant)
        for c in assistant.get("tool_calls") or []:
            a.messages.append({"role": "tool", "tool_call_id": c["id"], "content": result})
    return a


def call(name, arguments):
    return {"function": {"name": name, "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments)}}


def valid(arguments):
    try: return isinstance(json.loads(arguments), dict)
    except ValueError: return False


def paired(a):
    """Every tool result follows an assistant turn that made its call, and every call has its result."""
    open_ids = set()
    for m in a.messages:
        if m["role"] == "assistant":
            if open_ids: return False
            open_ids = {c["id"] for c in m.get("tool_calls") or []}
        elif m["role"] == "tool":
            if m["tool_call_id"] not in open_ids: return False
            open_ids.discard(m["tool_call_id"])
        elif open_ids: return False
    return not open_ids


async def main():
    ok = True
    def check(name, cond):
        nonlocal ok; ok &= bool(cond); print(("PASS" if cond else "FAIL"), name)
    task_before = None

    # 9 the 24 Dec crash, three ways the agent's own turns can hold the tokens. Before the fix each ends in
    #   "nothing left to cut" with the prompt over the ceiling.
    small = (dict(tool_calls=[call("bash", {"command": "ls"})]), "exit code 0\nfile")
    cases = {
        "the latest turn's hidden reasoning": [small, small, (dict(reasoning_content="r" * 36000, tool_calls=[call("bash", {"command": "ls"})]), "exit code 0")],
        "a write cut off at the output limit (arguments that are not JSON)": [small, (dict(tool_calls=[call("write_file", '{"path": "/fs/t1/output/a.md", "content": "' + "w" * 30000)]), "error: arguments are not JSON"), small],
        "large provider fields on every kept turn": [(dict(extra_content={"google": {"thought_signature": "g" * 7000}}, tool_calls=[call("bash", {"command": f"step {i}"})]), "exit code 0") for i in range(6)],
        "many medium tool calls": [(dict(content="x" * 500, tool_calls=[call("bash", {"command": "c" * 1000})] * 1), "exit code 0\n" + "o" * 300) for i in range(30)],
    }
    for name, turns in cases.items():
        a = agent(turns); task_before = a.messages[1]["content"]
        newest = json.dumps(a.messages[-2].get("tool_calls"))
        await a.fit()
        size = a.estimate_prompt_tokens()
        check(f"9 {name}: fit() gets under the ceiling ({size})", size <= serve.PROMPT_CEILING)
        check(f"9 {name}: the task statement and pinned task file are untouched", a.messages[1]["content"] == task_before)
        check(f"9 {name}: calls and results still pair up; the newest call is kept", paired(a) and a.messages[-1]["role"] == "tool"
              and [c["function"]["name"] for c in a.messages[-2]["tool_calls"]] == [c["function"]["name"] for c in json.loads(newest)])
        check(f"9 {name}: every kept tool call's arguments are valid JSON", all(valid(c["function"]["arguments"])
              for m in a.messages if m["role"] == "assistant" for c in m.get("tool_calls") or []))
    a = agent(cases["large provider fields on every kept turn"]); await a.fit()
    kept = [m for m in a.messages if m["role"] == "assistant"]
    check("9 provider fields on the turns that stay are not altered (a signature is kept whole or its turn goes)",
          kept and all(m["extra_content"]["google"]["thought_signature"] == "g" * 7000 for m in kept))
    check("9 removed turns leave a one-line note of what was done", any("removed to save context" in m["content"] and "step 0" in m["content"] for m in a.messages if m["role"] == "user"))

    # 10 the guard of last resort: even a task statement that alone is over the ceiling is not sent whole
    a = agent([small]); a.messages[1]["content"] = "T" * 60000
    await a.fit()
    check("10 an oversized task statement is clipped as the very last step, and logged", a.estimate_prompt_tokens() <= serve.PROMPT_CEILING
          and a.messages[1]["content"].startswith("T" * 2000) and any("task statement" in l for l in a.session.logs))

    # 11 in a whole run, no request is ever made over the ceiling
    sizes = []
    s = Sess(); a = serve.Agent(s)
    script = iter([reply([("bash", {"command": "ls"})]) for _ in range(8)] + [reply(text="done")] * 4)
    async def nxt(*args, **k):
        sizes.append(a.estimate_prompt_tokens())
        r = next(script)
        # each turn comes back with a large hidden field, as the real model's did
        base = r.message; r.message = lambda: {**base(), "reasoning_content": "r" * 44000}
        return r
    async def connect(): return ""
    async def no_notes(*args, **k): raise asyncio.TimeoutError()
    a.complete, a.connect_mcp, a.stream = nxt, connect, no_notes
    out = await a.run()
    check(f"11 eight turns with 11,000-token hidden fields: largest request {max(sizes)} tokens, run ends normally", max(sizes) <= serve.PROMPT_CEILING and out == "done")

    # 12 the submission zip is built by the harness
    def tree(root, files):
        for p, c in files.items():
            os.makedirs(os.path.dirname(os.path.join(root, p)), exist_ok=True)
            with open(os.path.join(root, p), "w") as f: f.write(c)
    def names(root, p="fs/t1/output/submission.zip"):
        with zipfile.ZipFile(os.path.join(root, p)) as z: return sorted(z.namelist())
    def read(root, n, p="fs/t1/output/submission.zip"):
        with zipfile.ZipFile(os.path.join(root, p)) as z: return z.read(n).decode()
    task_md = "Write the files below into `output/` and pack every one into `output/submission.zip`: flush_plan.csv, design_basis.md."
    def packer(root, text=task_md, wrote=()):
        s = Sess(root); a = serve.Agent(s)
        a.messages = [{"role": "system", "content": "s"}, {"role": "user", "content": TASK + "\n\n[Contents of /fs/t1/task.md, part of the task statement and kept in view for the whole task:]\n" + text}]
        a.pinned = {"/fs/t1/task.md": len(text)}
        a.written = list(wrote)
        return s, a

    with tempfile.TemporaryDirectory() as root:
        tree(root, {"fs/t1/task.md": task_md, "fs/t1/output/.keep": "", "fs/t1/output/flush_plan.csv": "a,b\n1,2\n", "fs/t1/output/design_basis.md": "# Basis\n",
                    "fs/t1/output/__pycache__/m.pyc": "c", "fs/t1/output/old.zip": "z", "fs/t1/output/sub/detail.csv": "d\n", "fs/t1/read_docx.py": "x", "fs/t1/specs/spec.pdf": "pdf"})
        s, a = packer(root); note = await a.pack()
        check("12 no zip made by the model: the harness builds it from the output folder", names(root) == ["design_basis.md", "flush_plan.csv", "sub/detail.csv"])
        check("12 placeholders, caches, other zips and files outside the output folder stay out; the result is logged", note and any("submission.zip" in l and "3 file" in l for l in s.logs))
        before = os.path.getmtime(os.path.join(root, "fs/t1/output/submission.zip")); s2, a2 = packer(root); await a2.pack()
        check("12 a second pass over an up-to-date zip leaves it alone", os.path.getmtime(os.path.join(root, "fs/t1/output/submission.zip")) == before and any("already current" in l for l in s2.logs))

    with tempfile.TemporaryDirectory() as root:   # last night's cooling task: zip -r output/submission.zip output/
        tree(root, {"fs/t1/task.md": task_md, "fs/t1/output/.keep": "", "fs/t1/output/flush_plan.csv": "old\n", "fs/t1/output/design_basis.md": "# Basis\n"})
        subprocess.run("cd fs/t1 && zip -q -r output/submission.zip output/", shell=True, cwd=root, check=True)
        tree(root, {"fs/t1/output/flush_plan.csv": "new\n"})   # the model went on editing after it zipped
        s, a = packer(root); await a.pack()
        n = names(root)
        check("12 a model-made zip of the folder itself: the files are also at the top level of the zip", "flush_plan.csv" in n and "design_basis.md" in n)
        check("12 ...its own entries are kept, refreshed from disk; no folder or placeholder entries", "output/flush_plan.csv" in n and read(root, "output/flush_plan.csv") == "new\n" == read(root, "flush_plan.csv")
              and not any(x.endswith("/") or x.endswith(".keep") for x in n))

    with tempfile.TemporaryDirectory() as root:   # last night's cable task: zip -j of files kept in the task folder
        tree(root, {"fs/t1/task.md": task_md, "fs/t1/output/.keep": "", "fs/t1/wire_schedule.csv": "v1\n", "fs/t1/design_basis.md": "# Basis\n", "fs/t1/load_data.py": "x"})
        subprocess.run("cd fs/t1 && zip -q -j output/submission.zip wire_schedule.csv design_basis.md", shell=True, cwd=root, check=True)
        tree(root, {"fs/t1/wire_schedule.csv": "v2\n"})
        s, a = packer(root, wrote=["/fs/t1/wire_schedule.csv", "/fs/t1/design_basis.md", "/fs/t1/load_data.py"]); await a.pack()
        check("12 a model-made flat zip of files outside the output folder: kept, and refreshed from the files written", names(root) == ["design_basis.md", "wire_schedule.csv"] and read(root, "wire_schedule.csv") == "v2\n")

    with tempfile.TemporaryDirectory() as root:   # deliverables written beside the output folder, never zipped
        tree(root, {"fs/t1/task.md": task_md, "fs/t1/output/.keep": "", "fs/t1/flush_plan.csv": "x\n", "fs/t1/helper.py": "x", "fs/t1/site/input.csv": "in"})
        s, a = packer(root, wrote=["/fs/t1/flush_plan.csv", "/fs/t1/helper.py"]); await a.pack()
        check("12 deliverables the agent wrote elsewhere are packed; its scripts and the inputs are not", names(root) == ["flush_plan.csv"])

    with tempfile.TemporaryDirectory() as root:
        tree(root, {"fs/t1/task.md": task_md, "fs/t1/output/.keep": ""})
        s, a = packer(root); await a.pack()
        check("12 nothing to pack: no empty zip is created, and the log says so", not os.path.exists(os.path.join(root, "fs/t1/output/submission.zip")) and any("nothing to pack" in l for l in s.logs))

    with tempfile.TemporaryDirectory() as root:
        tree(root, {"fs/t1/task.md": "x", "fs/t1/files/report.md": "r"})
        s, a = packer(root, text="Write your report to /fs/t1/files/report.md."); await a.pack()
        check("12 a task that names no zip: nothing is run in the container", not s.commands)

    with tempfile.TemporaryDirectory() as root:   # the zip is built even when the run ends in an error
        tree(root, {"fs/t1/task.md": task_md, "fs/t1/output/.keep": "", "fs/t1/output/flush_plan.csv": "a\n"})
        s = Sess(root)
        class Failing(serve.Agent):
            async def run(self):
                self.messages = [{"role": "system", "content": "s"}, {"role": "user", "content": TASK + "\n" + task_md}]
                self.pinned, self.written = {"/fs/t1/task.md": 1}, []
                raise RuntimeError("model refused the request")
        real_agent, serve.Agent = serve.Agent, Failing
        try: out = await serve.solve(s)
        except RuntimeError as e: out = e
        serve.Agent = real_agent
        check("12 a run that ends in a harness error still leaves the zip, and the error is passed on", isinstance(out, RuntimeError) and names(root) == ["flush_plan.csv"])

    s = Sess(); a = serve.Agent(s)   # a packing failure never costs the answer
    a.messages = [{"role": "system", "content": "s"}, {"role": "user", "content": task_md + " You are working in /fs/t1."}]; a.pinned, a.written = {}, []
    async def boom(c, t=120): raise serve.taskbridge.TaskError("container gone")
    s.exec = boom
    check("12 if the container cannot be reached, pack() logs it and returns", await a.pack() is None and any("pack" in l for l in s.logs))

    print("ALL PASS" if ok else "SOME FAILED"); sys.exit(0 if ok else 1)
asyncio.run(main())
