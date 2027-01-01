"""Keeping the fuller version (31 Dec): the run of eor-review-corrections on 30 Dec, replayed. The model writes a good
design basis in the task folder and a filled plan in output/, then one script lays empty templates over all files in
output/. What is handed in must be the good versions. Scripted model; the scripts run for real in a temporary folder."""
import asyncio, os, shutil, sys, tempfile, zipfile
os.environ["KEEP_BEST"] = os.environ.get("KEEP_BEST", "1")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.update(STAGES="0", LEDGER_PUSHES="0")
import sim_stages_kit as kit
import harness as serve
serve.STAGES, serve.LEDGER_PUSHES, serve.SKELETON_BY_CALLS = False, 0, 0
serve.KEEP_BEST = os.environ["KEEP_BEST"] == "1"

BASIS = "# Design Basis\n\n```json\n{\"packages\": {\"BP-2\": {\"issue_state\": \"AMENDMENT\", \"change_number\": \"74213\"}}}\n```\n" + "The amendment reissues the package after bid. " * 20
PLAN = "PACKAGE,SHEET\nBP-2,S-001\nBP-3,S-002\n"
TEMPLATE = """import os
os.makedirs('output', exist_ok=True)
open('output/design_basis.md','w').write('# Design Basis\\n\\n```json\\n{}\\n```\\n\\nTODO: Implementation needed.')
open('output/issue_plan.csv','w').write('PACKAGE,SHEET\\n')
open('output/register.csv','w').write('PACKAGE,ID\\n')
"""

async def main():
    ok = True
    def check(name, cond):
        nonlocal ok; ok &= bool(cond); print(("PASS" if cond else "FAIL"), name)
    w = lambda p, c: ("write_file", {"path": p, "content": c})
    def task():
        root = tempfile.mkdtemp(prefix="keep-"); t = os.path.join(root, "task_a"); os.makedirs(os.path.join(t, "output"))
        serve.KEEP_DIR = os.path.join(root, ".keep")
        return t, f"Work in {t}. Deliver output/design_basis.md, output/issue_plan.csv and output/register.csv, packed as output/submission.zip."
    async def go(t, text, script):
        s = kit.Real(t, text); a, users, out, seen = await kit.run(s, script); await a.pack()
        z = zipfile.ZipFile(f"{t}/output/submission.zip"); return s, a, {n: z.read(n).decode() for n in z.namelist()}

    t, text = task()
    s, a, had = await go(t, text, [
        kit.reply([w(f"{t}/design_basis.md", BASIS)]), kit.reply([w(f"{t}/output/issue_plan.csv", PLAN)]),
        kit.reply([w(f"{t}/create_placeholders.py", TEMPLATE)]), kit.reply([("bash", {"command": f"cd {t} && python3 create_placeholders.py"})]),
        kit.reply(text="All seven files are complete."), kit.reply(text="done"), kit.reply(text="done")])
    note = [m["content"] for m in a.messages if m["role"] == "tool"][-1]
    check("the design basis from the task folder is handed in, not the template", had["design_basis.md"] == BASIS)
    check("the plan that was in output/ is put back", had["issue_plan.csv"] == PLAN)
    check("a file nobody ever filled stays a template", had["register.csv"] == "PACKAGE,ID\n")
    check("the model is told which files were put back", "put back the earlier version of design_basis.md, issue_plan.csv" in note)

    t, text = task(); short = "# Design Basis\nBP-2 is an amendment, BP-3 is not yet out for bid.\n"
    s, a, had = await go(t, text, [
        kit.reply([w(f"{t}/output/design_basis.md", BASIS)]), kit.reply([w(f"{t}/output/design_basis.md", short)]),
        kit.reply(text="done"), kit.reply(text="done"), kit.reply(text="done")])
    check("a shorter version with content is the model's own choice and stays", had["design_basis.md"] == short)

    t, text = task(); filled = PLAN + "BP-3,S-003\n"
    s, a, had = await go(t, text, [
        kit.reply([w(f"{t}/output/issue_plan.csv", PLAN)]), kit.reply([("bash", {"command": f"printf 'PACKAGE,SHEET\\nBP-2,TODO_SHEET\\n' > {t}/output/issue_plan.csv"})]),
        kit.reply([w(f"{t}/output/issue_plan.csv", filled)]), kit.reply(text="done"), kit.reply(text="done"), kit.reply(text="done")])
    check("a row of gap marks counts as empty, and later work is not undone", had["issue_plan.csv"] == filled and any("keep best: put back issue_plan.csv" in l for l in s.logs))
    # the ledger must see the same gaps: TODO_ID in a cell went through as finished on 30 Dec
    t, text = task(); s = kit.Real(t, text); a = serve.Agent(s); a.root = t
    open(f"{t}/output/register.csv", "w").write("PACKAGE,ID\nBP-2,TODO_ID\n"); a.written = [f"{t}/output/register.csv"]
    a.messages = [{"role": "user", "content": text}]; a.task_message = a.messages[0]
    bad, good = a.ledger_lines(await a.ledger())
    check("the ledger counts TODO_ID as a gap", any(b.startswith("register.csv: 1 gap mark") for b in bad))
    print("ALL PASS" if ok else "SOME FAILED"); sys.exit(0 if ok else 1)
asyncio.run(main())
