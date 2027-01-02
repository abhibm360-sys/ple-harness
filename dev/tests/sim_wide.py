"""For models with room to read (2 Jan): pictures of PDF pages and images, a ledger that judges content, a second engineer
who checks the finished files in a conversation of its own. Scripted model; files and the checking script are real."""
import asyncio, base64, io, json, os, subprocess, sys, tempfile, time
os.environ.update(MODEL_NAME="gemini-3.1-flash-lite", RETRY_WAITS="1", TOOL_RESULT_CHARS="5000", LEDGER_PUSHES="3", DEEP_LEDGER="1",
                  VISION="1", IMAGE_KEEP="2", REVIEWS="1", METHOD="engineer", PROMPT_CEILING="0", STAGES="0", SKELETON_BY_CALLS="0")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import openpyxl, harness as serve
from PIL import Image
ok = n = 0
def check(name, cond):
    global ok, n
    n += 1; ok += bool(cond); print(("PASS " if cond else "FAIL ") + str(n) + " " + name)
def reply(calls=None, text=""):
    r = serve.Reply(); r.text, r.finish = text, "tool_calls" if calls else "stop"
    for i, (a, b) in enumerate(calls or []): r.calls[i] = {"id": f"c{i}", "name": a, "arguments": json.dumps(b)}
    r.message = lambda: {"role": "assistant", "content": text or None, "tool_calls": [
        {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}} for c in r.calls.values()]}
    return r
class Real:
    def __init__(s, root, instruction, left=9000.0):
        s.instruction, s.workdir, s.limits, s.mcp_servers = instruction, root, {}, []
        s.deadline, s.final_message, s.logs = time.monotonic() + left, "", []
    def time_left(s): return s.deadline - time.monotonic()
    async def log(s, m): s.logs.append(m)
    async def usage(s, *a): pass
    async def exec(s, c, t):
        r = subprocess.run(["bash", "-c", c], capture_output=True, text=True, cwd=s.workdir)
        return {"exit_code": r.returncode, "output": r.stdout + r.stderr, "timed_out": False}
    async def read_file(s, p):
        try: return open(p, "rb").read()
        except OSError: raise serve.taskbridge.TaskError(f"no such file {p}")
    async def write_file(s, p, c, append=False):
        os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "a" if append else "w").write(c); return len(c)
def folder(stub=False):
    root = tempfile.mkdtemp(prefix="wide-", dir="/var/tmp"); t = os.path.join(root, "task_a"); os.makedirs(os.path.join(t, "output")); os.makedirs(os.path.join(t, "drawings"))
    if stub: open(os.path.join(t, "output", "solution.py"), "w").write("def solve():\n    raise NotImplementedError\n")
    return root, t, f"You are working in `{t}`. Deliver `output/plan.csv`, `output/report.md` and `output/solution.py`, packed as `output/submission.zip`."
TABLE = "CHECKLIST\n" + "".join(f"r{i} | spec | {i} | {i} | MET\n" for i in range(6))
async def run(sess, script):
    a = serve.Agent(sess); it = iter(script); seen = []
    async def nxt(*x, tool_choice="auto", **k):
        a.prompt_tokens = 0; item = next(it); r = item(a) if callable(item) else item
        seen.append((a.reviewing, [dict(m) for m in a.messages], tool_choice)); return r
    a.complete = nxt
    async def connect(): return ""
    a.connect_mcp = connect
    try: out = await a.run()
    except (StopIteration, RuntimeError) as e: out = f"SCRIPT ENDED {e}"
    return a, out, seen
async def main():
    # ---- pictures
    pdf = io.BytesIO(); a = Image.new("RGB", (1700, 1100), "white"); a.paste("red", (850, 0, 1700, 550)); b = Image.new("RGB", (1100, 1700), "blue"); a.save(pdf, "PDF", save_all=True, append_images=[b], resolution=100)
    url, what = serve.picture(pdf.getvalue()); im = Image.open(io.BytesIO(base64.b64decode(url.split(",")[1])))
    check(f"a PDF page becomes a picture with its longer side at {serve.IMAGE_SIDE} ({im.size}, {what})", max(im.size) in range(serve.IMAGE_SIDE - 3, serve.IMAGE_SIDE + 3) and "page 1 of 2" in what)
    url, what = serve.picture(pdf.getvalue(), 1, [0.5, 0, 1, 0.5]); im = Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))); px = [im.getpixel((int(im.size[0] * f), int(im.size[1] * g))) for f in (.1, .9) for g in (.1, .9)]
    check(f"a region is cut from the right corner and drawn larger ({im.size}, {px[0]})", all(q[0] > 200 and q[1] < 60 for q in px) and max(im.size) > 1500)
    url, what = serve.picture(pdf.getvalue(), 9); check("a page past the end shows the last page", "page 2 of 2" in what)
    png = io.BytesIO(); Image.new("RGBA", (3000, 900), (0, 255, 0, 255)).save(png, "PNG"); url, what = serve.picture(png.getvalue(), 1, "[0, 0, 0.5, 1]"); im = Image.open(io.BytesIO(base64.b64decode(url.split(",")[1])))
    check("an image with transparency, region given as text", im.size == (1500, 900) and "3000 x 900" in what)
    root, t, text = folder(); open(os.path.join(t, "drawings", "S1.pdf"), "wb").write(pdf.getvalue()); open(os.path.join(t, "notes.txt"), "w").write("x")
    sess = Real(root, text); ag = serve.Agent(sess); ag.root = t; r1 = await ag.run_tool("look", {"path": os.path.join(t, "drawings", "S1.pdf")}); r2 = await ag.run_tool("look", {"path": os.path.join(t, "notes.txt")}); r3 = await ag.run_tool("look", {"path": "/nowhere.pdf"})
    check(f"look answers in words; a text file is an error, not a crash ({r2[:60]})", "picture follows" in r1 and r2.startswith("error") and (r3.startswith("error")))
    ag.messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "t"}]
    for k in range(4): ag.pictures = [(f"p{k}", url)]; ag.show_pictures()
    four = [isinstance(m["content"], list) for m in ag.messages[2:]]; ag.pictures = [("p4", url)]; ag.show_pictures(); shown = [isinstance(m["content"], list) for m in ag.messages[2:]]
    check(f"up to twice {serve.IMAGE_KEEP} pictures stay, then only the newest {serve.IMAGE_KEEP} {four} {shown}", all(four) and shown == [False, False, False, True, True] and "look again" in ag.messages[2]["content"])
    check(f"a picture counts as {serve.IMAGE_TOKENS} tokens, not as its text ({ag.estimate_prompt_tokens()})", 2 * serve.IMAGE_TOKENS < ag.estimate_prompt_tokens() < 2 * serve.IMAGE_TOKENS + 300)
    serve.CACHE_MARK = True; m = serve.marked(ag.messages); serve.CACHE_MARK = False
    check("for Claude the cache mark sits on the last part of a message with pictures", m[-1]["content"][-1].get("cache_control") and "cache_control" not in ag.messages[-1]["content"][-1])
    check("a model that refuses pictures goes on without them", await ag.remedy("Invalid content type. image_url is only supported by certain models") and not any(isinstance(m["content"], list) for m in ag.messages) and serve.LOOK_TOOL not in ag.tools)
    check("the notes transcript holds words only", "base64" not in serve.Agent.transcript([{"role": "user", "content": [{"type": "text", "text": "[picture: a]"}, {"type": "image_url", "image_url": {"url": url}}]}], 9000))
    # ---- the ledger judges content
    root, t, text = folder(stub=True); o = os.path.join(t, "output"); sess = Real(root, text); ag = serve.Agent(sess); ag.root = t; await ag.note_stubs(); w = openpyxl.Workbook(); s = w.active
    for i in range(12): s.append([f"r{i}", 0, 0 if i else 5])
    w.save(os.path.join(o, "zeros.xlsx")); w = openpyxl.Workbook(); w.active["A1"] = 2; w.active["A2"] = "=A1*2"; w.save(os.path.join(o, "formula.xlsx")); w = openpyxl.Workbook(); [w.active.append([f"r{i}", i + 1, 2.5 * i + 1]) for i in range(9)]; w.save(os.path.join(o, "good.xlsx"))
    put = lambda f, x: open(os.path.join(o, f), "w").write(x)
    put("copy.csv", "id,len,size\n" + "".join(f"C{i},120,500\n" for i in range(9))); put("plan.csv", "id,len,size\n" + "".join(f"C{i},{100 + i},500\n" for i in range(9))); put("census.csv", "type,qty,x\n" + "".join(f"T{i},0,{i}\n" for i in range(16)))
    put("calc.pdf", "my calculation"); put("book.xlsx", "a,b\n1,2"); put("plan.dxf", "0\nSECTION\n2\nENTITIES\n0\nENDSEC\n0\nEOF\n"); put("m.ifc", "ISO-10303-21;\n#1=IFCPROJECT();\n"); put("report.md", "All done.")
    st = await ag.ledger(); note = {f["name"]: f["note"] for f in st["files"]}
    for f, want in [("zeros.xlsx", "are 0"), ("formula.xlsx", "without a saved value"), ("copy.csv", "differ only in the first"), ("calc.pdf", "not a PDF"), ("book.xlsx", "plain text with the ending .xlsx"), ("plan.dxf", "hardly any entities"), ("m.ifc", "hardly any elements"), ("solution.py", "unchanged since the start")]:
        check(f"{f}: {note.get(f)}", want in (note.get(f) or ""))
    put("solution.py", "def solve():\n    return 42\n"); st = await ag.ledger(); note2 = {f["name"]: f["note"] for f in st["files"]}
    check(f"good files stay without a remark {[note2[f] for f in ('good.xlsx', 'plan.csv')]}", note2["good.xlsx"] == "" and note2["plan.csv"].startswith("") and note2["good.xlsx"] == note2["plan.csv"] == "")
    # ---- names, letter by letter
    import glob, shutil
    def place():
        r = tempfile.mkdtemp(prefix="wide-", dir="/opt")
        for n in ("Old_Screening_Memo_v1.docx", "load.xlsx"): open(f"{r}/{n}", "w").write("x")
        return r
    def call(c): return reply([("bash", {"command": c})])
    def made(r, n): return f"sleep 0.02; python3 -c \"import zipfile; z = zipfile.ZipFile('{r}/{n}', 'w'); z.writestr('word/document.xml', '<a>text</a>'); z.close()\""
    memo = "Review Old_Screening_Memo_v1.docx against load.xlsx. Return a Word document named {r}/Kelso_Commons_Screen_Memo.docx."
    serve.REVIEWS = 0; root = place()
    ag, out, seen = await run(Real(root, memo.format(r=root)), [call(made(root, "Kelso_Commons_Screening_Memo.docx")), reply(text="Delivered the memo."), call(f"mv {root}/Kelso_Commons_Screening_Memo.docx {root}/Kelso_Commons_Screen_Memo.docx"), reply(text="Renamed.")])
    last = seen[2][1][-1]["content"] if len(seen) > 2 else ""
    check(f"a file named one word wrong is found by the harness and sent back ({ag.named})", out == "Renamed." and "`Kelso_Commons_Screen_Memo.docx` (the nearest file you made is `Kelso_Commons_Screening_Memo.docx`)" in last)
    root = place(); ag, out, seen = await run(Real(root, "Compare Old_Screening_Memo_v1.docx with load.xlsx and tell me."), [call("true"), reply(text="Done.")])
    check(f"files that were there at the start are inputs, not deliverables ({ag.named})", out == "Done." and ag.named == [])
    root = place(); ag, out, seen = await run(Real(root, f"Put part_a.csv and part_b.csv into {root}/bundle_x.zip."), [call(f"sleep 0.02; cd /tmp && printf 'a,b\n1,2\n' > part_a.csv && printf 'a,b\n1,3\n' > part_b.csv && python3 -c \"import zipfile; z = zipfile.ZipFile('{root}/bundle_x.zip', 'w'); z.write('part_a.csv'); z.write('part_b.csv'); z.close()\""), reply(text="Packed.")])
    check(f"a file inside the archive counts as delivered ({ag.named}, {ag.names_pushed})", ag.names_pushed == 0 and len(ag.named) == 2)
    root = place(); ag, out, seen = await run(Real(root, "Return gone_file_q.docx."), [call("true"), reply(text="A."), reply(text="B."), reply(text="C.")])
    check("after two reminders the harness lets go", out == "C." and ag.names_pushed == 2)
    serve.REVIEWS = 1
    for d in glob.glob("/opt/wide-*"): shutil.rmtree(d)
    # ---- the second engineer
    root, t, text = folder(); good = [("write_file", {"path": f"{t}/output/plan.csv", "content": "id,len\nA,1\nB,2\n"}), ("write_file", {"path": f"{t}/output/report.md", "content": "Report. Governing: rev C."}), ("write_file", {"path": f"{t}/output/solution.py", "content": "x = 1\n"})]
    sess = Real(root, text); ag, out, seen = await run(sess, [reply(good), reply(text="Delivered three files."), reply(text="Own results: B is 3 (rev C)."),
        reply([("bash", {"command": "wc -l output/plan.csv"}), ("write_file", {"path": f"{t}/output/plan.csv", "content": "spoiled"}), ("write_file", {"path": "/tmp/ple_check.py", "content": "1"})]),
        reply(text="VERDICT: ACCEPT"), reply(text=TABLE + "length of B | rev C | 3 | 2 | NOT MET\nFINDINGS\n1. plan.csv: B is 3 by rev C.\nVERDICT: ACCEPT"), reply([("write_file", {"path": f"{t}/output/plan.csv", "content": "id,len\nA,1\nB,3\n"})]), reply(text="Corrected B.")])
    rv = [q for q in seen if q[0]]; back = seen[6][1][-1]["content"] if len(seen) > 6 else ""
    check(f"findings go back and the answer is the corrected one ({out!r}, {len(seen)} calls)", out == "Corrected B." and len(seen) == 8 and "B is 3 by rev C" in back)
    check("a verdict without evidence is sent back to the checker, and a line NOT MET outweighs the word ACCEPT", "no check yet" in rv[3][1][-1]["content"])
    first, second = json.dumps(rv[0][1]), rv[1][1][-1]["content"]
    check("the checker calculates blind: task only, no summary, no file list, told which folder to leave shut", len(rv) == 4 and len(rv[0][1]) == 2 and "Delivered three files." not in first and "plan.csv (" not in first and f"{t}/output" in rv[0][1][1]["content"] and "checking engineer" in rv[0][1][0]["content"] and "senior engineer" not in first)
    check("then it gets the summary and the files to compare with its own results", "Delivered three files." in second and "plan.csv (" in second and any("Own results" in (m.get("content") or "") for m in rv[1][1]))
    check("the checker cannot overwrite a deliverable with write_file, but may write to /tmp", "refused" in [m for m in rv[2][1] if m["role"] == "tool"][1]["content"] and "refused" not in [m for m in rv[2][1] if m["role"] == "tool"][2]["content"] and open(f"{t}/output/plan.csv").read().endswith("B,3\n"))
    check("the engineer's own conversation is back after the check", any("Delivered three files." == (m.get("content") or "") for m in seen[6][1]) and not ag.reviewing)
    root, t, text = folder(); good = [(a, {**b, "path": b["path"].replace(os.path.dirname(os.path.dirname(good[0][1]["path"])), t)}) for a, b in good]; sess = Real(root, text)
    ag, out, seen = await run(sess, [reply(good), reply(text="Done."), reply(text="Own results: none differ."), reply(text=TABLE)])
    check("an accepted work ends the run with the engineer's answer", out == "Done." and sess.final_message == "Done." and len(seen) == 4)
    # ---- a turn budget is shared: 62% first version, 20% check, the rest corrections
    serve.TURN_BUDGET = 20; step = lambda n: [reply([("bash", {"command": f"echo {k}"})]) for k in range(n)]
    ag, out, seen = await run(Real(folder()[0], "Answer in one line."), step(11) + [reply(text="First version.")] + step(2) + [reply(text=TABLE + "x | y | 1 | 2 | NOT MET\n")] * 2 + [reply([("bash", {"command": "echo fixed"})]), reply(text="Corrected.")] + step(20))
    check(f"a turn budget keeps turns for the check and the corrections ({out}, {ag.turns} turns, {len(seen)} calls)", out == "Corrected." and ag.reviews == 1 and ag.turns < 20 and any("x | y | 1 | 2 | NOT MET" in str(m.get("content")) for m in seen[-1][1]))
    ag, out, seen = await run(Real(folder()[0], "Answer in one line."), step(11) + [reply(text="First version.")] + step(3) + [reply(text="Own results: load 43.7 by rev 2.")] + [reply([("bash", {"command": "echo compared"})]), reply(text="Compared and corrected.")] + step(20))
    said = next((m["content"] for m in seen[-1][1] if "independent engineer" in str(m.get("content"))), "")
    check(f"a checker without turns to compare hands over its own results, and says what they are ({out})", out == "Compared and corrected." and "load 43.7 by rev 2" in said and "value by value" in said and "own results so far" in seen[15][1][-1]["content"])
    serve.TURN_BUDGET = 0
    sess = Real(folder()[0], "Answer in one line.", left=300.0); ag, out, seen = await run(sess, [reply(text="Short of time.")]); check("no check when the time is nearly over", out == "Short of time." and len(seen) == 1)
    root, t, text = folder(); sess = Real(root, text); good = [(a, {**b, "path": f"{t}/output/" + b["path"].split("/")[-1]}) for a, b in good]
    async def boom(*a, **k): raise RuntimeError("gone")
    ag = serve.Agent(sess); ag.root = t; ag.total = 9000; ag.finish_margin = 180; ag.messages = [{"role": "system", "content": "s"}]; ag.complete = boom; r = await ag.review("x"); check("a checker that fails costs nothing", r is None and ag.messages == [{"role": "system", "content": "s"}] and not ag.reviewing)
    sysm = serve.Agent(sess); sysm.root = t; c = sysm.system_message()["content"]; check("the working method names the picture tool and the time", "look (a PDF page" in c and "minutes in total" in c and "{" not in c)
    print("ALL PASS" if ok == n else f"{n - ok} FAILED"); sys.exit(ok != n)
asyncio.run(main())
