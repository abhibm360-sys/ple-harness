"""Preload (28 Dec): the harness reads the input files itself and puts their text in the system message before the first model call."""
import asyncio, io, os, sys, tempfile, zipfile
os.environ.update(MODEL_NAME="gemini-3.8-flash", PRELOAD_CHARS="20000", STAGES="0")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import harness as serve, openpyxl, subprocess
class Sess:
    def __init__(s, root): s.instruction, s.workdir, s.limits, s.mcp_servers, s.logs = f"You are working in {root}. Write output/memo.md.", root, {}, [], []
    def time_left(s): return 9000.0
    async def log(s, m): s.logs.append(m)
    async def read_file(s, p): return open(p, "rb").read()
    async def exec(s, c, t=120):
        r = subprocess.run(["bash", "-c", c], capture_output=True, text=True); return dict(output=r.stdout + r.stderr, exit_code=r.returncode)
n = bad = 0
def check(what, ok):
    global n, bad; n += 1; bad += not ok; print("ok  " if ok else "FAIL", what)
def docx(path):
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    p = lambda t: f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"
    body = p("Design basis") + "<w:tbl><w:tr><w:tc>" + p("Load") + "</w:tc><w:tc>" + p("42 kPa") + "</w:tc></w:tr></w:tbl>" + p("After the table")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {w}><w:body>{body}</w:body></w:document>"); z.writestr("word/header1.xml", f"<w:hdr {w}>{p('Rev 3')}</w:hdr>")
def pdf(path, text):
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>"]
    st = b"BT /F1 12 Tf 72 700 Td (" + text.encode() + b") Tj ET"; objs += [b"<</Length %d>>stream\n" % len(st) + st + b"\nendstream", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, off = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1): off.append(len(out)); out += b"%d 0 obj" % i + o + b"endobj\n"
    x = len(out); out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % v for v in off) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % x
    open(path, "wb").write(out)
async def main():
    root = tempfile.mkdtemp(prefix="pre-"); j = lambda *a: os.path.join(root, *a); os.makedirs(j("in", "deep")); os.makedirs(j(".hid"))
    open(j("task.md"), "w").write("Deliver output/memo.md\n"); open(j(".hid", "x.txt"), "w").write("SECRET"); docx(j("in", "basis.docx")); pdf(j("in", "deep", "report.pdf"), "Settlement 38 mm")
    wb = openpyxl.Workbook(); s = wb.active; s.title = "Calc"; s.append(["Item", "Value"]); s.append(["A", 2]); s["B3"] = "=B2*3"; wb.save(j("in", "calc.xlsx"))
    open(j("in", "long.csv"), "w").write("".join(f"{i},{i * i}\n" for i in range(6000))); open(j("in", "pic.png"), "wb").write(b"\x89PNG\0\0"); open(j("in", "bad.pdf"), "wb").write(b"not a pdf")
    a = serve.Agent(Sess(root)); a.mcp_text = ""; await a.find_root(); await a.preload(); t = a.system_message()["content"]
    check("log says what was read", any(m.startswith("preload: 7 files") for m in a.session.logs)); check("the task file is there whole", "Deliver output/memo.md" in t)
    check("Word: paragraphs, table row, header", "Design basis\nLoad | 42 kPa\nAfter the table" in t and "Rev 3" in t); check("PDF text by page", "[page 1]\nSettlement 38 mm" in t)
    check("Excel: rows and formulas", "[sheet Calc" in t and "2: A | 2" in t and "{=B2*3}" in t); check("a long file is cut in the middle and marked", "characters of this file are cut here" in t and "5999,35988001" in t and "\n0,0\n" in t)
    check("pictures are named, not shown", "in/pic.png" in t and "not shown" in t); check("a broken file does not stop it", "could not be read as text" in t); check("hidden folders are left out", "SECRET" not in t)
    check("the whole pack stays within the limit", len(a.pack_text) < 20000 + 2500); check("the task statement is not touched", "FILE in/" not in a.session.instruction)
    check("short files whole, long ones share the rest", serve.share([10, 50, 1000, 2000], 1060) == [10, 50, 500, 500])
    pack, cut = serve.reading_pack([("a/other.txt", "o" * 5000), ("b/CB-GEO-007_Settle.xlsx", "g" * 5000), ("c/short.txt", "s" * 10)], 9270, "Check calculation CB-GEO-007.")
    check("a file the task names comes first and whole", pack.index("CB-GEO-007") < pack.index("other.txt") and "g" * 5000 in pack and "o" * 5000 not in pack and cut == 1)
    serve.PRELOAD_CHARS = 0; b = serve.Agent(Sess(root)); b.mcp_text = ""; await b.preload(); check("switched off: nothing added", b.pack_text == "")
    print(f"{n - bad} of {n} checks pass"); sys.exit(bool(bad))
asyncio.run(main())
