"""Pages (27 Dec): a file longer than one tool result is handed out part by part. In the data-centre task of 27 Dec the
model read the same 11.5 KB file five times and got the same clipped text each time, with the middle cut out."""
import asyncio, os, sys, tempfile
os.environ.update(MODEL_NAME="gemma-4-26b", TOOL_RESULT_CHARS="5000", READ_PAGES="1", PIN_TASK_FILE_CHARS="0")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import harness as serve
class Sess:
    def __init__(s, root): s.instruction, s.workdir, s.limits, s.mcp_servers, s.logs = f"Work in {root}.", root, {}, [], []
    def time_left(s): return 9000.0
    async def log(s, m): s.logs.append(m)
    async def read_file(s, p): return open(p, "rb").read()
n = bad = 0
def check(what, ok):
    global n, bad; n += 1; bad += not ok; print("ok  " if ok else "FAIL", what)
async def main():
    root = tempfile.mkdtemp(prefix="pages-"); p = os.path.join(root, "view.json")
    text = "".join(f"line {i:05d} value {i * 7}\n" for i in range(480)); open(p, "w").write(text)
    a = serve.Agent(Sess(root)); read = lambda q=p: a.run_tool("read_file", {"path": q})
    parts = [await read() for _ in range(3)]
    body = "".join(x.split("\n", 1)[1] for x in parts)
    check("every part fits in one tool result", all(len(x) <= 5000 for x in parts))
    check("the parts together are the whole file, nothing cut", body == text)
    check("the first line says which part it is and how to get the next", "part 1 of 3" in parts[0] and "again" in parts[0].split("\n")[0])
    check("the last part says it is the last", "part 3 of 3" in parts[2] and "again" not in parts[2].split("\n")[0])
    again = await read(); check("after the last part it starts over", "part 1 of 3" in again)
    open(p, "a").write("x\n"); fresh = await read(); check("a changed file starts at part 1", "part 1 of 3" in fresh)
    await read(); a.pages.clear(); check("a new stage starts at part 1", "part 1 of 3" in await read())
    q = os.path.join(root, "short.txt"); open(q, "w").write("hello\n"); check("a short file is given as it is", await read(q) == "hello\n")
    serve.READ_PAGES = False; old = await read(); check("switched off: clipped in the middle as before", "characters cut" in old)
    print(f"{n - bad} of {n} checks pass"); sys.exit(bool(bad))
asyncio.run(main())
