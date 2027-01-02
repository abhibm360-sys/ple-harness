# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Tool-calling harness for any OpenAI-compatible model endpoint.

Connects to `MODEL_BASE_URL` using `MODEL_API_KEY` and `MODEL_NAME`. The model
works in the task container through four built-in tools (`bash`, `read_file`,
`write_file`, `edit_file`) plus the task's own MCP tools, and finishes when it
provides a complete answer without calling a tool. That answer becomes the final
message. Calls go to the Chat Completions API, or to the Responses API for
OpenAI's GPT-6 models (`RESPONSES_MODELS`).

Optional environment variables: `MAX_OUTPUT_TOKENS` (default `32000`),
`COMPACT_AT_TOKENS` (default `150000`), `REASONING_EFFORT` (default `max`
for Claude, GLM, GPT-6 and DeepSeek-V4, `high` for other models), and, for
small-context models, `TOOL_RESULT_CHARS` (`30000`), `DIRECT_MCP_CHARS`
(`40000`), `KEEP_RECENT_RESULTS` (`12`), `NOTES_MIN_TURNS` (`10`) and
`RETRY_WAITS` (`5,15,30,60,120`). For an endpoint that limits input tokens per
minute: `PROMPT_CEILING` (estimated tokens a request may hold; over it the
conversation is compacted before the call), `NOTES_INPUT_CHARS` (characters of
earlier turns the notes call reads), `WRITE_NUDGE_AT` (share of the time after
which an agent that has written nothing is told to write its deliverables),
`SKELETON_BY_CALLS` (tool calls after which an agent with no deliverable is
reminded on every result to write a first version; four calls later, on a task
without its own tools, bash and read_file are refused up to
`SKELETON_REFUSALS` times, default 3) and `MAX_TASK_MIN` (a shorter time limit
than the task's own, for test runs). With `PROMPT_CEILING` set, no request is
sent over it: when compaction cannot get there, whole old turns are removed
(`squeeze`). `PRELOAD_CHARS` (0: off) reads the task's input files (PDF, Word,
Excel, text) into the system message before the first call; `TURN_BUDGET` (0:
none) limits the model turns of a task. When the task statement names a .zip to deliver, the harness
builds it in the task container as the run ends (`pack`; `PACK_ZIP=0` turns
that off).
"""

from __future__ import annotations

import asyncio
import base64
import collections
import difflib
import io
import json
import os
import posixpath
import re
import sys
import time
import types
from typing import Any
from xml.etree import ElementTree
import zipfile

import openai
import taskbridge

MODEL = os.environ.get("MODEL_NAME", "")
# The model's highest reasoning level: max for Claude, GLM, GPT-6 and
# DeepSeek-V4, high for the others (Gemini refuses max). REASONING_EFFORT
# overrides it.
MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")
EFFORT = os.environ.get("REASONING_EFFORT") or (
    "max" if any(m in MODEL.lower() for m in MAX_EFFORT_MODELS) else "high"
)
# OpenAI's GPT-6 models only support function tools combined with
# reasoning_effort on the Responses API. Other models also switch to
# /v1/responses if /v1/chat/completions returns a 400 directing them there.
RESPONSES_MODELS = ("gpt-6",)
RESPONSES_ONLY = re.compile(
    r"/v1/responses|not supported.{0,80} in /v1/chat/completions"
)
# Claude reuses a cached prompt prefix only where a request marks one
# (marked()); other models cache on their own.
CACHE_MARK = "claude" in MODEL.lower()
COMPACT_AT_TOKENS = int(os.environ.get("COMPACT_AT_TOKENS", "150000"))
TOOL_RESULT_CHARS = int(os.environ.get("TOOL_RESULT_CHARS", "30000"))
# MCP tools are offered as functions up to this many characters of JSON in all
DIRECT_MCP_CHARS = int(os.environ.get("DIRECT_MCP_CHARS", "40000"))
# functions one request may offer (OpenAI's limit), the built-in four included
MAX_TOOLS = 128
KEEP_RECENT_RESULTS = int(os.environ.get("KEEP_RECENT_RESULTS", "12"))
# the fewest turns worth replacing with notes (a small context fills in fewer turns)
NOTES_MIN_TURNS = int(os.environ.get("NOTES_MIN_TURNS", "10"))
# An endpoint that limits input tokens per minute refuses, every time, a request
# larger than that limit. Over PROMPT_CEILING estimated tokens (0: no ceiling)
# the conversation is compacted before the call is sent.
PROMPT_CEILING = int(os.environ.get("PROMPT_CEILING", "0"))
# The notes call reads the earlier turns as a transcript of at most this many
# characters (0: it reads the turns themselves, which may be as large as the
# conversation that needed compacting).
NOTES_INPUT_CHARS = int(os.environ.get("NOTES_INPUT_CHARS", "0"))
# After this share of the time (0: never), an agent that has not called
# write_file or edit_file under files/ is told once to write its deliverables.
WRITE_NUDGE_AT = float(os.environ.get("WRITE_NUDGE_AT", "0"))


# An agent given hours reads for all of them and writes nothing (three dev
# tasks, three empty results). After SKELETON_BY_CALLS tool calls (0: never)
# without a deliverable, every result reminds it to write a first version;
# SKELETON_GRACE calls later, on a task without its own tools, bash and
# read_file are refused until it does, at most SKELETON_REFUSALS times.
SKELETON_BY_CALLS = int(os.environ.get("SKELETON_BY_CALLS", "0"))
SKELETON_REFUSALS = int(os.environ.get("SKELETON_REFUSALS", "3"))
SKELETON_GRACE = 4
SCRIPT_SUFFIXES = (
    ".py", ".sh", ".js", ".ts", ".r", ".m", ".ipynb", ".pl", ".rb", ".log",
)
SKELETON_REMINDER = (
    "\n[No deliverable exists yet. Stop reading: with write_file, write a first"
    " version of each deliverable now, at the path and under the name the task"
    " gives, with every required section or field and your best current"
    " answers (mark gaps TODO). For a binary format (docx, xlsx, pdf), write"
    " the content as a text draft beside it now and build the real file from"
    " it next. Then improve it section by section, saving each time.]"
)
SKELETON_REFUSAL = (
    "refused: {name} was not run. You have made {calls} tool calls and written"
    " no deliverable. Your next call must be write_file: a first version of a"
    " deliverable at the path the task names (for a binary format, a text"
    " draft beside it), with every required section and your best current"
    " answers. After that you may read and compute again."
)


def wrote_deliverable(args, instruction: str = "") -> bool:
  """True if a write_file/edit_file call looks like a write of a deliverable.

  The task's instruction names where deliverables go, and the harness is told
  nothing else, so a write counts when the instruction names the file or its
  folder. A script or log it does not name (extract_text.py in the work
  folder) never counts; otherwise a path under a files/ folder does, as
  the dev tasks keep deliverables there.
  """
  if not isinstance(args, dict):
    return False
  path = str(args.get("path", "")).replace("\\", "/").strip()
  parts = [p for p in path.split("/") if p not in ("", ".")]
  if not parts:
    return False
  name = parts[-1]
  if len(name) > 2 and name in instruction:
    return True
  if name.lower().endswith(SCRIPT_SUFFIXES):
    return False
  folder = "/".join(parts[:-1])
  if len(parts) > 2 and folder in instruction:
    return True
  return "files" in parts
# Many tasks grade one file only, a zip of the deliverables (12 of the 29 dev
# tasks: output/submission.zip), and the model cannot be relied on to build it:
# on 23 Dec it never did, on 24 Dec it did twice, once from files it went on
# editing afterwards. So when the task statement names a .zip, the harness
# builds it in the task container when the run ends, however it ends (pack();
# PACK_ZIP=0 turns it off).
PACK_ZIP = os.environ.get("PACK_ZIP", "1") != "0"
ZIP_PATH = re.compile(r"(?<![\w./~+-])([\w./~+-]*[\w+-]\.zip)\b", re.I)
ABS_PATH = re.compile(r"(?<![\w.~+-])(/[\w.+-]+(?:/[\w.+-]+)+)")
# Runs in the task container. Prints one JSON line. The zip holds, in order:
# what the model's own zip held (same names, each refreshed from the file on
# disk when it can be found); every file in the zip's folder, by its path
# inside that folder; deliverables written elsewhere, by file name. Folder
# entries, dot files, caches and other zips are left out. With nothing to put
# in, no zip is written.
PACK_SCRIPT = r"""
import base64, json, os, sys, zipfile
cfg = json.loads(base64.b64decode("@CONFIG@").decode())
def wanted(name):
    low = name.lower()
    return not (name.startswith(".") or low.endswith((".zip", ".pyc", ".tmp")) or name == "__pycache__")
def out(**k):
    print(json.dumps(k)); sys.exit(0)
z = next((p for p in cfg["zips"] if os.path.isfile(p)), None) or next(
    (p for p in cfg["zips"] if os.path.isdir(os.path.dirname(p))), None)
if not z:
    out(action="no folder", tried=cfg["zips"])
d = os.path.dirname(z); root = os.path.dirname(d)
old, damaged = {}, False
if os.path.exists(z):
    try:
        with zipfile.ZipFile(z) as f:
            for i in f.infolist():
                if not i.filename.endswith("/") and wanted(os.path.basename(i.filename)):
                    old[i.filename] = f.read(i)
    except Exception:
        old, damaged = {}, True
written = {os.path.basename(p): p for p in cfg["written"] if os.path.isfile(p)}
entries = {}
for n, data in old.items():
    b = os.path.basename(n)
    places = (os.path.join(d, n), os.path.join(root, n), written.get(b), os.path.join(d, b), os.path.join(root, b))
    entries[n] = next((c for c in places if c and os.path.isfile(c)), data)
for base, dirs, files in os.walk(d):
    dirs[:] = sorted(x for x in dirs if wanted(x))
    for f in sorted(files):
        p = os.path.join(base, f)
        if wanted(f) and os.path.abspath(p) != os.path.abspath(z) and os.path.getsize(p) < 95 << 20:
            entries[os.path.relpath(p, d).replace(os.sep, "/")] = p
for b, p in sorted(written.items()):
    if wanted(b) and not any(os.path.basename(n) == b for n in entries):
        entries[b] = p
if not entries:
    out(action="nothing to pack", zip=z, damaged=damaged)
def data(v):
    if isinstance(v, bytes):
        return v
    with open(v, "rb") as f:
        return f.read()
new = {n: data(v) for n, v in entries.items()}
if new == old and not damaged:
    out(action="already current", zip=z, files=sorted(new))
tmp = z + ".tmp"
with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as f:
    for n in sorted(new):
        f.writestr(n, new[n])
os.replace(tmp, z)
out(action="rebuilt" if old or damaged else "built", zip=z, files=sorted(new), had=sorted(old))
"""

# A small model writes the skeletons it was asked for, answers "done" and leaves
# them full of gaps (24 Dec: five files of TODO rows, zipped and handed in with
# most of the time left). With LEDGER_PUSHES above 0 the harness reads the
# deliverables itself (ledger()): their state is shown after each notes step,
# and an answer given while files the task names are missing, broken or still
# hold gap marks is sent back with that list, at most this many times and never
# more than LEDGER_STALE times for the same state.
LEDGER_PUSHES = int(os.environ.get("LEDGER_PUSHES", "0"))
LEDGER_STALE = 3
# With the ledger on, the skeleton rule covers every file the task names, not
# only the first one written (25 Dec: four of seven written, then two hours of
# reading, and the three missing files made the whole hand-in invalid): after
# each deliverable written, the names still missing are shown, and after
# MISSING_GRACE further calls bash and read_file are refused, at most
# SKELETON_REFUSALS times for the same missing files.
MISSING_GRACE = 2
MISSING_REMINDER = (
    "\n[Still missing: {names}. One missing file can make the whole hand-in"
    " invalid. Write a first version of each now with write_file, with every"
    " column, key or section the task requires, before you read on.]"
)
MISSING_REFUSAL = (
    "refused: {name} was not run. These deliverables do not exist yet: {names}."
    " Your next call must be write_file for one of them: a first version with"
    " every column, key or section the task requires and your best current"
    " values. After that you may read and compute again."
)
# When this share of the time is left (comma-separated; empty: never), an agent
# with unfinished deliverables is told once to stop reading and finish them.
LATE_AT = [
    float(x) for x in os.environ.get("LATE_AT", "").split(",") if x.strip()
]
# file names in the task statement; those that exist outside the output folder
# are inputs
# Stages (26 Dec): with a small model and a small window, one deliverable at a
# time. A short survey stage records facts with note_fact; then each named
# deliverable gets a stage of its own in a fresh context that carries the task
# statement and the facts; after each stage the model hands over the facts
# worth keeping. Tasks with their own tools (world tasks) keep the plain loop.
STAGES = os.environ.get("STAGES", "0") != "0"
FACTS_CHARS = int(os.environ.get("FACTS_CHARS", "4000"))
SURVEY_CALLS = int(os.environ.get("SURVEY_CALLS", "10"))
SURVEY_SHARE = float(os.environ.get("SURVEY_SHARE", "0.15"))
STAGE_MIN_SEC = float(os.environ.get("STAGE_MIN_SEC", "480"))
STAGE_PUSHES = 2
STAGE_PASSES = 3
HANDOVER_SEC = 150
STAGE_OVER = "[stage over]"
# in a file stage, after STAGE_WRITE_BY tool calls bash and read_file are refused until the stage's file is
# written (26 Dec: with 35 model calls in 150 minutes, each stage spent its 4-5 calls listing folders)
STAGE_WRITE_BY = int(os.environ.get("STAGE_WRITE_BY", "1"))
# after any file written in a file stage (a script that builds an xlsx, say), this many bash calls pass the gate
STAGE_RUN_GRACE = int(os.environ.get("STAGE_RUN_GRACE", "2"))
# A file longer than one tool result is read part by part: each read_file on the same path gives the next part. Without
# it a small-context model reads the same file again and again and always gets the same text with the middle cut out.
READ_PAGES = os.environ.get("READ_PAGES", "0") not in ("", "0")
TREE_LINES = int(os.environ.get("TREE_LINES", "40"))
STAGE_REFUSAL = (
    "refused: {name} was not run. In this stage write {file} first, whole, with write_file: a first version"
    " from the task statement and the facts, with your best current values and no gap marks. After that you"
    " may read sources and compute, then write it again."
)
TREE_HEAD = (
    "\n\nThe task folder is {root}. Its files, two levels deep (do not list them again, and do not read the"
    " task statement again: it is the first message):\n{tree}"
)
FACT_TOOL = {
    "type": "function",
    "function": {
        "name": "note_fact",
        "description": (
            "Keep a fact for the later stages of this task: a value with its"
            " unit and source file, a format the task requires, or a decision."
            " One short line per call. Facts stay in view in every later"
            " stage; everything else is forgotten between stages."
        ),
        "parameters": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    },
}
SURVEY_BRIEF = """

This task is done in stages, and you are in stage 1 of {n}: the survey ({minutes} minutes). Read the instruction \
file first, list the folders, and look at the head of each input the deliverables depend on. Record with note_fact: \
the exact path, format and required columns or sections of every deliverable; the key inputs and where they are \
(file, sheet, column); units and conventions; the deliverables' order of dependence. Do not write any deliverable in \
this stage: the later stages write them one at a time with your facts in view. When the facts are recorded, answer \
with one line."""
FILE_BRIEF = """

This task is done in stages, and you are in stage {k} of {n} ({minutes} minutes): produce {name}. Work on this file \
only: read the sources it needs (the facts below say where), compute its values with code, and write the whole file \
with write_file, where and in the format the task asks, with no gap marks such as TODO. Where a value is not settled \
by the documents, use your best engineering value and record it as an assumption with note_fact. Record with \
note_fact every number, source and decision a later file will need. The other deliverables have stages of their own: \
do not write them now. When {name} is complete, answer with one line saying so."""
FINAL_BRIEF = """

Every stage of this task has run. Answer with the final summary: what was delivered, where, and the key results."""
FACTS_HEAD = "\n\nFacts recorded so far (your own notes from the earlier stages):\n"
HANDOVER_PROMPT = (
    "This stage ends here. In at most 120 words, list the facts the later"
    " stages must keep: numbers with units and their source file, decisions,"
    " and what is still unfinished in this stage's file. One fact per line,"
    " nothing else."
)
STAGE_PUSH = (
    "Not finished: {state}. Write {name} now, whole, with write_file, from"
    " the facts and what you have computed, with no gap marks. Then answer"
    " with one line."
)


NAMED_FILE = re.compile(
    r"(?<![\w./*<-])((?:[\w.+-]+/)*[\w+-][\w.+-]*\.(?:csv|tsv|json|md|txt|xlsx"
    r"|docx|pptx|pdf|dxf|ifc|xml|html|ya?ml|svg|png|geojson|inp|py))\b",
    re.I,
)
# the file's own name, also at the end of an absolute path
BARE_FILE = re.compile(
    r"(?<![\w.*<>{-])([\w+-][\w.+-]*\.(?:csv|tsv|json|md|txt|xlsx|docx|pptx|pdf|dxf|ifc|xml|html|ya?ml|svg|png|geojson"
    r"|inp|py))\b",  # archives are packed by the harness itself
    re.I,
)
# Runs in the task container. Prints one JSON line: which of the names exist as a
# file, or inside an archive made since the start, and the files made since then.
NAMES_SCRIPT = r"""
import base64, json, os, sys, zipfile
cfg = json.loads(base64.b64decode(sys.argv[1]).decode())
try: start = os.stat('/tmp/.ple-start').st_mtime_ns
except OSError: start = None
skip = {'/proc', '/sys', '/dev', '/usr', '/tmp', '/var/tmp', '/root/.cache', '/nix'}
have, fresh, steps = set(), [], 0
def walk():
  yield from os.walk('/')
  for r in cfg['roots']:  # a task whose own folder lies under one of the places left out
    if any(r == x or r.startswith(x + '/') for x in skip): yield from os.walk(r)
for base, sub, files in walk():
  steps += 1
  if steps > 30000: break
  sub[:] = [x for x in sub if os.path.join(base, x) not in skip and x not in ('node_modules', 'site-packages', '.git')]
  for f in files:
    have.add(f)
    if start is None: continue
    p = os.path.join(base, f)
    try: new = os.stat(p).st_mtime_ns >= start
    except OSError: continue
    if not new: continue
    fresh.append(f)
    if f.lower().endswith('.zip'):
      try: have.update(os.path.basename(n) for n in zipfile.ZipFile(p).namelist())
      except Exception: pass
there = [n for n in cfg['names'] if n in have or any(h.endswith(' ' + n) for h in have)]
print(json.dumps({'there': there, 'fresh': sorted(set(fresh))[:400]}))
"""
# Runs in the task container. Prints one JSON line: the deliverables found (name,
# size, gap marks, what is wrong with the format) and the named files not found.
LEDGER_SCRIPT = r"""
import base64, csv, io, json, os, re, sys, zipfile
cfg = json.loads(base64.b64decode("@CONFIG@").decode())
GAP = re.compile(r"\b(?:TODO|TBD|FIXME|PLACEHOLDER)(?:\b|_)|\[(?:ID|INSERT[^\]]{0,40}|TO BE [^\]]{0,40})\]")
def text_of(p):
    low = p.lower()
    if low.endswith((".docx", ".xlsx", ".pptx")):
        with zipfile.ZipFile(p) as z:
            return " ".join(re.sub(r"<[^>]+>", " ", z.read(n).decode("utf-8", "replace")) for n in z.namelist()
                            if n.endswith(".xml") and re.search(r"document|sharedStrings|sheet\d|slide\d", n))
    if low.endswith((".pdf", ".png", ".jpg", ".zip")):
        return ""
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read(2000000)
def number(c):
    try:
        return float(str(c).replace(",", "").strip())
    except ValueError:
        return None
def hollow(p, low, t):
    # what a name and a size do not show
    with open(p, "rb") as f:
        data = f.read(3000000)
    if low.endswith(".pdf") and data[:4] != b"%PDF":
        return "not a PDF file"
    if os.path.normpath(p) in cfg.get("stubs", {}):
        import hashlib
        if hashlib.md5(open(p, "rb").read()).hexdigest() == cfg["stubs"][os.path.normpath(p)]:
            return "unchanged since the start of the task"
    nums = []
    if low.endswith(".xlsx"):
        with zipfile.ZipFile(p) as z:
            cells = re.findall(r"<c\b([^>]*?)(?:/>|>(.*?)</c>)", " ".join(
                z.read(n).decode("utf-8", "replace") for n in z.namelist() if re.search(r"worksheets/sheet\d", n)), re.S)
        bare = sum(1 for a, b in cells if "<f" in b and not re.search(r"<v>[^<]", b))
        if bare:
            return "%d formula(s) without a saved value: a reader that does not calculate sees empty cells" % bare
        nums = [number(re.search(r"<v>([^<]*)", b)[1]) for a, b in cells if 't="s"' not in a and re.search(r"<v>[^<]", b)]
    elif low.endswith((".csv", ".tsv")):
        rows = [r for r in csv.reader(io.StringIO(t), delimiter="\t" if low.endswith(".tsv") else ",") if r][1:]
        nums = [number(c) for r in rows for c in r]
        if len(rows) > 4 and len(rows[0]) > 2 and len({tuple(r[1:]) for r in rows}) == 1:
            return "%d rows that differ only in the first column" % len(rows)
    elif low.endswith(".dxf"):
        body = t.partition("ENTITIES")[2].partition("ENDSEC")[0]
        if len(re.findall(r"^\s*0\s*$", body, re.M)) < 4:
            return "a drawing with hardly any entities"
    elif low.endswith(".ifc"):
        if len(re.findall(r"^#\d+\s*=", t, re.M)) < 40:
            return "a model with hardly any elements"
    nums = [x for x in nums if x is not None]
    zero = sum(1 for x in nums if x == 0)
    if len(nums) > 7 and zero > 0.6 * len(nums):
        return "%d of its %d numbers are 0" % (zero, len(nums))
    return ""
def look(p, name):
    size, note, gaps = os.path.getsize(p), "", 0
    with open(p, "rb") as f:
        head = f.read(4)
    if size and p.lower().endswith((".xlsx", ".docx", ".pptx")) and head[:2] != b"PK":
        return dict(name=name, size=size, gaps=0, note="plain text with the ending " + p[p.rfind("."):].lower())
    try:
        t = text_of(p); gaps = len(GAP.findall(t)); low = p.lower()
        if not size:
            note = "empty"
        elif low.endswith((".csv", ".tsv")):
            rows = [r for r in csv.reader(io.StringIO(t), delimiter="\t" if low.endswith(".tsv") else ",") if r]
            odd = sum(len(r) != len(rows[0]) for r in rows[1:]) if rows else 0
            if len(rows) < 2:
                note = "a header and no rows" if rows else "empty"
            elif odd:
                note = "%d row(s) with a different number of columns than the header" % odd
        elif low.endswith((".json", ".geojson")):
            try:
                json.loads(t)
            except ValueError as e:
                note = "not valid JSON (%s)" % str(e)[:80]
        if cfg.get("deep") and not note:
            note = hollow(p, low, t)
    except Exception as e:
        note = "cannot be opened (%s)" % type(e).__name__
    return dict(name=name, size=size, gaps=gaps, note=note)
dirs = []
for d in cfg["dirs"]:
    if os.path.isdir(d) and d not in dirs:
        dirs.append(d)
found, seen = [], set()
named = {os.path.basename(n): n for n in cfg["names"]}
for d in dirs:
    for base, sub, files in os.walk(d):
        sub[:] = sorted(x for x in sub if not x.startswith(".") and x != "__pycache__")
        for f in sorted(files):
            p = os.path.join(base, f)
            if f.startswith(".") or f.lower().endswith((".zip", ".pyc", ".log", ".tmp")) or p in seen:
                continue
            if f.lower().endswith((".py", ".sh")) and f not in named:
                continue
            if len(found) < 60:
                seen.add(p); found.append(look(p, f))
have = {x["name"] for x in found}
left = {b for b in named if b not in have}
steps = 0
for root in cfg["roots"]:
    if not left or not os.path.isdir(root):
        continue
    for base, sub, files in os.walk(root):
        steps += 1
        sub[:] = [x for x in sub if not x.startswith(".")]
        left -= set(files)
        if steps > 4000:
            break
print(json.dumps(dict(dirs=dirs, files=found, missing=sorted(left)[:20])))
"""

# A script that lays down empty templates for every file at once also runs over the files that are already good (30 Dec,
# eor-review-corrections: a 2,558-byte design basis was handed in as a 60-byte "TODO: Implementation needed"). With
# KEEP_BEST the harness keeps a copy of every named deliverable in the task container's /tmp. When the version in the
# hand-in folder is hollow (a header and no rows, headings and gap marks only) and a fuller one was seen before, there
# or in another folder of the task, the fuller one is put back and the model is told so.
KEEP_BEST = os.environ.get("KEEP_BEST", "0") not in ("", "0")
KEEP_DIR = "/tmp/.ple-keep"
KEEP_NOTE = (
    "\n[The harness put back the earlier version of {names}: an empty template had been written over it, or beside it in"
    " the folder that is handed in. Go on from that version; do not write templates for files that already have content.]"
)
KEEP_SCRIPT = r"""
import base64, csv, io, json, os, re, shutil, zipfile
cfg = json.loads(base64.b64decode("@CONFIG@").decode())
GAP = re.compile(r"\b(?:TODO|TBD|FIXME|PLACEHOLDER)(?:\b|_)|\[(?:ID|INSERT[^\]]{0,40}|TO BE [^\]]{0,40})\]")
WORD = re.compile(r"[A-Za-z0-9]+")
def leaves(v):
    if isinstance(v, dict): return sum(leaves(x) for x in v.values())
    if isinstance(v, list): return sum(leaves(x) for x in v)
    return 0 if v in (None, "", 0, False, "...", "\u2026") or (isinstance(v, str) and GAP.search(v)) else 1
def weight(p):
    # how much a file says: words outside headings and gap lines, filled rows, filled values; 0 is a hollow file
    low = p.lower()
    try:
        if low.endswith((".xlsx", ".docx", ".pptx")):
            with zipfile.ZipFile(p) as z:
                parts = {n: z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".xml")}
            if low.endswith(".xlsx"):
                return sum(len(re.findall(r"<(?:v|t)(?: [^>]*)?>[^<]", r)) for n, t in parts.items()
                           if re.search(r"worksheets/sheet\d", n) for r in re.findall(r"<row\b.*?</row>", t, re.S)[1:])
            text = "\n".join(re.sub(r"<[^>]+>", " ", t) for n, t in parts.items() if re.search(r"document|slide\d", n))
        elif low.endswith((".pdf", ".png", ".jpg", ".svg", ".dxf", ".ifc")):
            return os.path.getsize(p)
        else:
            with open(p, encoding="utf-8", errors="replace") as f: text = f.read(2000000)
        if low.endswith((".csv", ".tsv")):
            rows = [r for r in csv.reader(io.StringIO(text), delimiter="\t" if low.endswith(".tsv") else ",") if r][1:]
            return sum(1 for r in rows if any(c.strip() not in ("", "0") and not GAP.search(c) for c in r[1:] or r))
        if low.endswith((".json", ".geojson")):
            try: return leaves(json.loads(text))
            except ValueError: pass
        lines = [l for l in text.splitlines() if not re.match(r"\s*(#|```|<!--)", l) and not GAP.search(l)]
        return len(WORD.findall(" ".join(lines)))
    except Exception:
        return 0
keep = cfg["keep"]; os.makedirs(keep, exist_ok=True)
back = []
for name in cfg["names"]:
    spots = [p for p in dict.fromkeys(os.path.join(d, name) for d in cfg["dirs"]) if os.path.isfile(p)]
    if not spots: continue
    main, kept = spots[0], os.path.join(keep, name)   # the folders come in order, the hand-in folder first
    if weight(main):                                  # the file that counts has content: that is the one to keep
        shutil.copyfile(main, kept); continue
    best, where = max(((weight(p), p) for p in spots + [kept] if os.path.isfile(p)), key=lambda x: x[0])
    if best:
        if where != kept: shutil.copyfile(where, kept)
        shutil.copyfile(kept, main); back.append(name)
print(json.dumps(dict(back=back)))
"""

# The note left where the hard guard removed whole turns (see squeeze()).
REMOVED_NOTE = "[Earlier steps were removed to save context."

# A deliverable written from bash (a redirect, a heredoc, tee) counts too.
BASH_TARGET = re.compile(r"(?:>>?|\btee\s+(?:-a\s+)?)\s*([^\s;&|<>()]+)")


def bash_wrote_deliverable(args, instruction: str = "") -> bool:
  """True if a bash command redirects output into a deliverable."""
  if not isinstance(args, dict):
    return False
  return any(
      wrote_deliverable({"path": target.strip("\"'")}, instruction)
      for target in BASH_TARGET.findall(str(args.get("command", "")))
      if not target.startswith(("&", "/dev/"))
  )


# A task often says only "read task.md", and that file says what to deliver and
# where. Read with read_file, such a text file (named in the task, at most this
# many characters in all; 0: off) is added to the task statement, which is
# never cut or replaced by notes: clipped as a tool result and then compacted
# away, the agent lost the instruction to pack its files (three dev tasks).
PIN_TASK_FILE_CHARS = int(os.environ.get("PIN_TASK_FILE_CHARS", "0"))
PIN_SUFFIXES = (".md", ".txt")


# Preload (28 Dec): one model call is the scarce thing, reading a file is not. Before the first call the harness
# reads the task's input files itself (PDF, Word, Excel, text) and puts their text into the system message, so the
# model does not spend its calls on finding and opening them. PRELOAD_CHARS characters in all (0: off); when the
# files hold more, short files stay whole and long ones are cut in the middle, with a note saying so.
PRELOAD_CHARS = int(os.environ.get("PRELOAD_CHARS", "0"))
# At most this many model turns for a task (0: no limit), for an endpoint that allows a few calls a day. The model
# is told how many are left after every turn, and with two left to write whatever is missing.
TURN_BUDGET = int(os.environ.get("TURN_BUDGET", "0"))
PRELOAD_FILES = 400
PRELOAD_FILE_BYTES = 9_000_000
PRELOAD_TEXT = (
    ".txt", ".md", ".csv", ".tsv", ".json", ".geojson", ".xml", ".html", ".htm", ".yaml", ".yml", ".toml", ".ini",
    ".py", ".sh", ".log", ".inp", ".ifc", ".rst", ".eml", ".idf", ".dat",
)
PRELOAD_HEAD = """

The harness has already read the task's input files for you. Their text is below, file by file (tables as rows with \
| between cells; a spreadsheet cell that holds a formula shows its value, then the formula in braces). Do not list \
folders or open these files again unless a cut is marked and you need the missing part. {cuts}

You have few turns, and each may hold several tool calls: call several tools in one reply whenever they do not \
depend on each other. A good course: (1) plan, then compute what the deliverables need with one script; (2) write \
every deliverable, all of them in one reply; (3) check them against the inputs with one script; (4) correct what is \
wrong. Quote numbers and identifiers exactly as the files give them, name the source file, and say so where two \
files disagree.

=== INPUT FILES ===
"""


def docx_text(data: bytes) -> str:
  """The text of a Word file: paragraphs and tables in order, then headers and footers."""
  out = []
  with zipfile.ZipFile(io.BytesIO(data)) as z:
    names = z.namelist()
    parts = ["word/document.xml"] + sorted(n for n in names if re.match(r"word/(header|footer|footnotes|comments)\d*\.xml$", n))
    for part in parts:
      if part not in names:
        continue
      root = ElementTree.fromstring(z.read(part))
      w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

      def text(node):
        return "".join(
            (t.text or "") if t.tag == w + "t" else "\t" if t.tag == w + "tab" else "\n" if t.tag == w + "br" else ""
            for t in node.iter()
        )

      def walk(node, inside=False):
        for child in node:
          if child.tag == w + "tbl":
            for row in child.iter(w + "tr"):
              out.append(" | ".join(" ".join(text(p) for p in cell.iter(w + "p")).strip() for cell in row.iter(w + "tc")))
          elif child.tag == w + "p":
            line = text(child)
            if line.strip():
              out.append(line)
          else:
            walk(child)

      if part != "word/document.xml":
        out.append(f"[{posixpath.basename(part)[:-4]}]")
      walk(root)
  return "\n".join(out)


def xlsx_text(data: bytes, limit: int = 400_000) -> str:
  """The cells of a workbook, sheet by sheet: values, with the formula in braces where there is one."""
  import openpyxl  # pylint: disable=g-import-not-at-top

  values = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
  formulas = openpyxl.load_workbook(io.BytesIO(data))
  out, size = [], 0
  for sheet in values.worksheets:
    twin = formulas[sheet.title]
    out.append(f"[sheet {sheet.title}, {sheet.max_row} rows x {sheet.max_column} columns]")
    for row in sheet.iter_rows():
      cells = []
      for cell in row:
        raw = twin.cell(cell.row, cell.column).value
        shown = "" if cell.value is None else str(cell.value)
        if isinstance(raw, str) and raw.startswith("="):
          shown = f"{shown} {{{raw}}}".strip()
        cells.append(shown.replace("\n", " "))
      while cells and not cells[-1]:
        cells.pop()
      if cells:
        line = f"{row[0].row}: " + " | ".join(cells)
        out.append(line)
        size += len(line)
        if size > limit:
          out.append("[... more rows not shown]")
          return "\n".join(out)
  return "\n".join(out)


def pdf_text(data: bytes) -> str:
  """The text layer of a PDF, page by page."""
  import pypdf  # pylint: disable=g-import-not-at-top

  reader = pypdf.PdfReader(io.BytesIO(data))
  out = []
  for n, page in enumerate(reader.pages[:120], 1):
    text = (page.extract_text() or "").strip()
    out.append(f"[page {n}]\n{text}" if text else f"[page {n}: no text layer (a drawing or a scan)]")
  return "\n".join(out)


def dxf_text(data: bytes) -> str:
  """The layers and the texts of a DXF drawing."""
  lines = data.decode("utf-8", "replace").splitlines()
  layers, texts, kind = collections.Counter(), [], ""
  for code, value in zip(lines[0::2], lines[1::2]):
    code, value = code.strip(), value.strip()
    if code == "0":
      kind = value
    elif code == "8":
      layers[value] += 1
    elif code in ("1", "3") and kind in ("TEXT", "MTEXT", "ATTRIB", "DIMENSION") and value:
      texts.append(value)
  return (
      "layers (entities): " + ", ".join(f"{k} ({n})" for k, n in layers.most_common(60)) + "\ntexts:\n" + "\n".join(texts[:3000])
  )


def file_text(path: str, data: bytes) -> str:
  """The text of an input file, or a one-line note when it has none. Never raises."""
  low = path.lower()
  try:
    if low.endswith(".pdf"):
      return pdf_text(data)
    if low.endswith((".docx", ".docm")):
      return docx_text(data)
    if low.endswith((".xlsx", ".xlsm")):
      return xlsx_text(data)
    if low.endswith(".dxf"):
      return dxf_text(data)
    if low.endswith(".zip"):
      with zipfile.ZipFile(io.BytesIO(data)) as z:
        return "archive holding:\n" + "\n".join(z.namelist()[:200])
    if low.endswith(PRELOAD_TEXT) or b"\0" not in data[:4096]:
      return data.decode("utf-8", "replace")
  except Exception as exc:  # pylint: disable=broad-except
    return f"(could not be read as text: {type(exc).__name__})"
  return "(a binary file; not shown)"


def picture(data: bytes, page: int = 1, region: Any = None) -> tuple[str, str]:
  """Renders a PDF page or an image file, or a part of it.

  Args:
    data: The file.
    page: Page of a PDF, from 1.
    region: Left, top, right and bottom as fractions from 0 to 1, or None.

  Returns:
    A data URL, and a line saying what it shows.
  """
  from PIL import Image  # pylint: disable=g-import-not-at-top

  box = [0.0, 0.0, 1.0, 1.0]
  if isinstance(region, str):
    region = json.loads(region)
  if region and len(region) == 4:
    a, b, c, d = (min(1.0, max(0.0, float(v))) for v in region)
    if c - a > 0.01 and d - b > 0.01:
      box = [a, b, c, d]
  note = "" if box == [0.0, 0.0, 1.0, 1.0] else f", region {[round(v, 2) for v in box]}"
  if data[:5] == b"%PDF-":
    import pypdfium2  # pylint: disable=g-import-not-at-top

    pdf = pypdfium2.PdfDocument(data)
    page = min(max(1, page), len(pdf))
    sheet = pdf[page - 1]
    width, height = sheet.get_size()
    scale = IMAGE_SIDE / max((box[2] - box[0]) * width, (box[3] - box[1]) * height, 1)
    scale = min(scale, 12.0, (60_000_000 / max(width * height, 1)) ** 0.5)
    crop = (box[0] * width, (1 - box[3]) * height, (1 - box[2]) * width, box[1] * height)
    image = sheet.render(scale=scale, crop=crop).to_pil()
    what = f"page {page} of {len(pdf)} ({width / 72:.1f} x {height / 72:.1f} in){note}"
  else:
    image = Image.open(io.BytesIO(data))
    width, height = image.size
    what = f"image of {width} x {height} pixels{note}"
    image = image.convert("RGB").crop((int(box[0] * width), int(box[1] * height), int(box[2] * width), int(box[3] * height)))
    if max(image.size) > IMAGE_SIDE:
      image.thumbnail((IMAGE_SIDE, IMAGE_SIDE))
  out = io.BytesIO()
  image.convert("RGB").save(out, "JPEG", quality=88)
  return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode(), what


def share(sizes: list[int], room: int) -> list[int]:
  """Splits `room` characters over files: short ones whole, the rest equally."""
  give, left, todo = [0] * len(sizes), room, sorted(range(len(sizes)), key=lambda i: sizes[i])
  for n, i in enumerate(todo):
    give[i] = min(sizes[i], left // (len(todo) - n))
    left -= give[i]
  return give


def named_in(path: str, task: str) -> bool:
  """True if the task statement names this file: its name, or a document number or long word of it."""
  stem = posixpath.basename(path).rsplit(".", 1)[0].lower()
  task = task.lower()
  if stem in task:
    return True
  words = [w for w in re.split(r"[_\s]+", stem) if len(w) > 4 and any(c.isdigit() for c in w) and not w.isdigit()]
  return any(w in task for w in words)


def reading_pack(files: list[tuple[str, str]], room: int, task: str = "") -> tuple[str, int]:
  """Joins the files' texts within `room` characters: files the task names first and, up to two thirds of the room,
  whole; then the rest. Returns the text and how many files were cut."""
  files = sorted(files, key=lambda f: not named_in(f[0], task))
  first = sum(named_in(p, task) for p, _ in files)
  room = max(0, room - 90 * len(files))
  sizes = [len(t) for _, t in files]
  gives = share(sizes[:first], room * 2 // 3)
  gives += share(sizes[first:], room - sum(gives))
  # what the rest did not need goes back to the files the task names
  spare = room - sum(gives)
  if spare > 0 and first:
    gives[:first] = share(sizes[:first], sum(gives[:first]) + spare)
  out, cut = [], 0
  for (path, text), give in zip(files, gives):
    if give < len(text):
      cut += 1
      head = give * 2 // 3
      text = (
          text[:head] + f"\n[... {len(text) - give} characters of this file are cut here; read them with bash if you need them ...]\n"
          + text[len(text) - (give - head):]
      )
    out.append(f"--- FILE {path}\n{text.strip()}\n")
  return "\n".join(out), cut


# The ledger also judges content (DEEP_LEDGER): numbers that are all 0, one row copied, a workbook whose formulas have no
# saved value, text under a binary ending, an empty drawing or model, a file unchanged since the start. 34 of the 60
# files of the 1 January run had the right name and were hollow.
DEEP_LEDGER = os.environ.get("DEEP_LEDGER", "0") not in ("", "0")
# look: pages of a PDF and image files as pictures (VISION). When there are twice IMAGE_KEEP in the conversation, all but
# the newest IMAGE_KEEP are taken out at once: every change to an old message makes the provider read the rest anew.
VISION = os.environ.get("VISION", "0") not in ("", "0")
IMAGE_KEEP = int(os.environ.get("IMAGE_KEEP", "6"))
IMAGE_SIDE = int(os.environ.get("IMAGE_SIDE", "1568"))
IMAGE_TOKENS = 2000  # what a picture counts for when the prompt is estimated
LOOK_TOOL = {
    "type": "function",
    "function": {
        "name": "look",
        "description": (
            "See a page of a PDF or an image file as a picture: a drawing, a scanned table, a chart, or a picture of your"
            " own deliverable. Text pulled out of a drawing loses where it stands, so look at drawings. Zoom into a part"
            " with region."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "page": {"type": "integer", "description": "Page of a PDF, from 1 (default 1)."},
                "region": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "[left, top, right, bottom] as fractions of the page from 0 to 1 (default: the whole page).",
                },
            },
            "required": ["path"],
        },
    },
}
# A second engineer (REVIEWS): when an answer would be accepted, a fresh conversation that has not seen the work checks
# the files against the task statement and the sources, and its findings go back to the first one. At most REVIEWS
# times, each with at most REVIEW_SHARE of the time that is left.
REVIEWS = int(os.environ.get("REVIEWS", "0"))
REVIEW_SHARE = float(os.environ.get("REVIEW_SHARE", "0.3"))
REVIEW_SYSTEM = """You are the checking engineer. Another engineer has worked on the task below and says it is finished. \
Your name goes under it, so take the work as wrong until you have shown it right. Your tools act inside the task's Linux \
container: bash (it starts in {workdir}), read_file, write_file{look}. There is no internet access.{mcp}
Do not change any deliverable, any source file or any record in the task's applications; your own scripts and notes go to \
/tmp. You have about {minutes} minutes."""
# first the check calculation, made blind; only then does the checker get to see the work
REVIEW_BLIND = (
    "\n\n---\nStep 1 of 2, before you see the work. Do not open the hand-in folder(s) or files yet: {where}.\n"
    "From the task statement and the source documents, settle which documents and revisions govern, and compute the"
    " governing results yourself with code that reads the sources: the numbers, choices and conclusions on which the task"
    " turns (at least the five that matter most). Then answer without calling a tool: a list of your own results, each with"
    " its source, and the points where the sources disagree."
)
REVIEW_COMPARE = (
    "Step 2 of 2. Now open the deliverables and compare.\nFiles found in the hand-in folder(s): {files}\nThe other"
    " engineer's closing summary:\n{answer}\n\n"
    "Where a number or a choice differs from yours, go back to the source and find out who is right. Test the hard"
    " requirements and the required formats and fields with code on the delivered files. If there is an objective (cost,"
    " weight, length, time), look for a better solution that still meets every requirement. Ask what a licensed reviewer"
    " would expect to read and does not find: the governing document, the conflict that was settled, the calculation with"
    " its inputs, the consequence, who has to act and by when.\n"
    "Then answer without calling a tool, in three parts and nothing else:\n"
    "CHECKLIST: one line for each requirement you tested, at least six: requirement | source | your own value | value in"
    " the deliverable | MET, NOT MET or NOT SHOWN\n"
    "FINDINGS: for every line that is not MET, the most costly first: the file, what is wrong or missing, the evidence and"
    " what it should be\n"
    "VERDICT: ACCEPT (only if every line is MET) or REVISE"
)
REVIEW_THIN = (
    "That is no check yet: there is no list of requirements with your own value beside the value in the deliverable. Open"
    " the sources and the deliverables, test them, and answer with CHECKLIST (at least six lines, each ending in MET, NOT"
    " MET or NOT SHOWN), FINDINGS and VERDICT, and nothing else."
)
# the checker had no turns left to open the files: its own results are still
# worth a comparison, if the engineer is told what they are
REVIEW_ALONE = (
    "An independent engineer has worked out the governing results from the task statement and the source documents, without"
    " seeing your work:\n\n{findings}\n\nHold your deliverables against this, value by value and choice by choice, with"
    " code where you can. Where you differ, do not assume that either of you is right: go back to the source, find out who is,"
    " and correct the files if it was you. Add what the other engineer used and your files do not show. Then check names,"
    " formats and required fields on the delivered files again and answer with your summary."
)
REVIEW_BACK = (
    "A checking engineer who had not seen your work went through the deliverables and reports:\n\n{findings}\n\n"
    "Go through the findings one by one. Check each against the source, correct the files where it is right, and keep your"
    " version where it is wrong. Then run your own checks on the delivered files again and answer with your summary."
)

# When the model stops with an answer but no deliverable was ever written (on
# a task without its own tools), it is told so and asked to write one, at most
# this many times. Only with SKELETON_BY_CALLS on.
STOP_PUSHBACKS = 2
STOP_PUSHBACK = (
    "You answered, but no deliverable has been written: nothing was saved at"
    " the path the task names, so the task would score nothing. With"
    " write_file, write each deliverable now (for a binary format, build it"
    " with code after a text draft), then answer with your summary."
)
# When the endpoint keeps failing after every retry (free capacity: long runs
# of 503 "high demand"), wait this many seconds and start the retries again
# while the task has time, rather than end the task (0: end it, as before).
OUTAGE_WAIT = float(os.environ.get("OUTAGE_WAIT", "0"))


def transient(exc: BaseException) -> bool:
  """True for a failure that waiting can cure (not a refused request)."""
  if isinstance(exc, openai.APIStatusError):
    return exc.status_code in (408, 409, 429) or exc.status_code >= 500
  return isinstance(exc, (openai.APIError, StreamCut))


# A time limit shorter than the task's own (0: none), for runs on machines that
# stop before the task's limit.
MAX_TASK_MIN = float(os.environ.get("MAX_TASK_MIN", "0"))
FINISH_MARGIN_SEC = 180
# waits before retrying a failed model call; RETRY_WAITS (comma-separated seconds) overrides them, for
# endpoints that turn requests away for minutes at a time when busy
RETRY_WAITS = tuple(
    int(w) for w in (os.environ.get("RETRY_WAITS") or "5,15,30,60,120").split(",") if w.strip()
)
# How endpoints word an error saying the conversation no longer fits (xAI's:
# "maximum prompt length is N but the request contains M tokens"). OpenAI's
# error for too many tools ("'tools': array too long") does not match.
CONTEXT_FULL = re.compile(
    r"context.?(length|window|size|limit)|maximum context|too many"
    r" tokens|prompt is too long|maximum prompt length"
    r"|(input|prompt|request|messages?)\b[^.]{0,40}(too long|exceed)"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
# The context window and the prompt's share of it, as vLLM, OpenAI, Anthropic,
# Gemini and xAI word them in such an error.
WINDOW_RE = re.compile(
    r"maximum context length (?:is |of )?(\d+)"
    r"|context (?:window|length|size)(?: limit)?(?: is| of)? (\d+)"
    r"|tokens? > (\d+) maximum|maximum number of tokens allowed \((\d+)\)"
    r"|maximum prompt length is (\d+)",
    re.I,
)
PROMPT_RE = re.compile(
    r"(\d+) input tokens|(\d+) in the messages|prompt is too long: (\d+)"
    r"|input token count \((\d+)\)|request contains (\d+) tokens",
    re.I,
)
MIN_OUTPUT = 1024  # the fewest output tokens to ask for
# characters an unread tool result keeps, however full the context
UNREAD_KEEP = 600
# tokens left free in the window, since tokenizers count a little differently
CONTEXT_MARGIN = 1024
# How endpoints word an error refusing a parameter or value outright, unlike one
# that names a smaller maximum.
UNSUPPORTED = re.compile(
    r"unsupported|unrecogni[sz]ed|unknown|not supported|does not support|not"
    r" (allowed|permitted)"
    r"|extra (inputs|fields)|unexpected",
    re.I,
)
# The standard fields of a streamed tool call, of its function, and of a reply's
# delta. Any other field an endpoint sends goes back with the message: Gemini
# refuses a tool call without its thought signature, which comes in the call's
# extra_content.
CALL_FIELDS = {"index", "id", "type", "function"}
FUNCTION_FIELDS = {"name", "arguments"}
DELTA_FIELDS = {
    "role",
    "content",
    "tool_calls",
    "function_call",
    "refusal",
    "audio",
    "annotations",
    "reasoning_content",
    "reasoning",
}

client = openai.AsyncOpenAI(
    base_url=os.environ.get("MODEL_BASE_URL"),
    api_key=os.environ.get("MODEL_API_KEY") or "none",
    max_retries=0,
    timeout=900,
)

SYSTEM = """You are an expert engineer working on a task in a Linux container. Your tools act inside it: bash (it \
starts in {workdir}), read_file, write_file and edit_file. The container has no internet access.{mcp}

How to work:
- If the task points to an instruction file (such as task.md), read it first with read_file. Then take a short look at the files you were given (list them, read the start of the \
main ones) and choose an approach. Do not read everything first.
- Within your first few tool calls, write a first version of each deliverable with write_file: every section or \
field the task requires, your best current answers, gaps marked TODO. An unfinished file is graded; a missing one \
scores nothing. Then fill it in section by section, saving after each.
- Work in small, verified steps. Compute numbers with code rather than by hand, and check units.
- When the task says how the result is checked (a time limit, a format, a test), check it that way yourself.
- Write each deliverable exactly where, under the name and in the format the task asks for.
- Produce office and binary formats (docx, xlsx, pdf, ...) with code, such as python3 and the libraries in the \
container, so they are real files of that format.
- Before you finish, open every deliverable again and check that it is complete and readable.
- You have about {minutes} minutes in total; the time left is shown after the results of your tools.

When the work is done, answer without calling a tool: a short summary of what you delivered (the path of each file) \
and the key results. That answer is graded together with your files."""

# For a model with room to read (METHOD=engineer): read first, settle which document governs, compute with code, meet
# every constraint, then optimise, then test the files as delivered.
SYSTEM_ENGINEER = """You are a senior engineer working on a task in a Linux container. Your tools act inside it: bash (it \
starts in {workdir}), read_file, write_file and edit_file{look}. The container has no internet access.{mcp}

How to work:
1. Read the task's instructions to the end (if they point to a file such as task.md, read that first). Write down every \
deliverable with its path, name, format and fields, every hard requirement, the objective to optimise, and how the \
result is checked.
2. Read all documents that bear on it, not only the first that seems to answer. Note date and revision. Look for what \
project folders hide: superseded revisions, addenda and emails that change a value, notes on drawings, exceptions, mixed \
units, tables that disagree. Settle which document governs and say so in the deliverable.
3. Compute with code that reads the source files. Do not copy long tables by hand or type values from memory. Keep \
units, check magnitudes with a second rough method, and use the exact clause, factor and rounding the documents ask for.
4. Meet every hard requirement first: one that is broken costs more than anything else can gain. Then improve the \
objective: search the real choices with code until no better solution that meets all requirements is left.
5. Write each deliverable exactly where, under the name, in the format and with the field names the task gives; copy \
names letter by letter, they are compared that way. Make \
office and binary formats with code, as real files of that format; where a workbook holds formulas, make sure the \
computed values are saved with them.
6. Save a first complete version by half of your time and improve it afterwards. A file that is missing scores nothing.
7. Before you finish, write a check that reads only the delivered files and tests every requirement from step 1. Correct \
what fails and run it again.
You have about {minutes} minutes in total; the time left is shown after the results of your tools. Use them: a checked \
answer is worth more than an early one.

When the work is done, answer without calling a tool: first what is missing, assumed or not verified, if anything; then \
the files you delivered (path of each), the governing documents and the key results with their numbers. That answer is \
graded together with your files."""
METHOD = os.environ.get("METHOD", "")

MCP_DIRECT = """

The task also offers its own tools (the functions named <server>__<tool>)."""

MCP_CATALOG = """

The task also offers its own tools, listed below by server. Call mcp_find to see a tool's parameters, then mcp_call \
to run it.
{catalog}"""

SUMMARY_PROMPT = """The conversation is getting long, so the earlier turns will be removed. Write notes that let you \
continue without them: what the task requires, what you found in the files, every file you created or changed (with \
its path and state), the numbers and decisions so far, and what remains to do. Be specific."""


def tool(
    name: str, description: str, required: list[str], **properties: Any
) -> dict[str, Any]:
  """Builds an OpenAI function-tool definition dictionary.

  Args:
    name: Tool function name.
    description: Human-readable tool description.
    required: List of required parameter names.
    **properties: Parameter JSON Schema definitions keyed by parameter name.

  Returns:
    An OpenAI function-tool specification dictionary.
  """
  return {
      "type": "function",
      "function": {
          "name": name,
          "description": description,
          "parameters": {
              "type": "object",
              "properties": properties,
              "required": required,
          },
      },
  }


TOOLS = [
    tool(
        "bash",
        "Run a bash command in the task container and return its exit code and"
        " output. Each call starts a new shell in the working directory: only"
        " files persist between calls.",
        ["command"],
        command={"type": "string"},
        timeout_sec={
            "type": "integer",
            "description": (
                "Stop the command after this many seconds (default 120)."
            ),
        },
    ),
    tool(
        "read_file",
        "Read a text file from the task container.",
        ["path"],
        path={"type": "string"},
    ),
    tool(
        "write_file",
        "Create or overwrite a file in the task container; parent directories"
        " are created.",
        ["path", "content"],
        path={"type": "string"},
        content={"type": "string"},
        append={
            "type": "boolean",
            "description": (
                "Add to the end of the file instead (write a large file in"
                " parts)."
            ),
        },
    ),
    tool(
        "edit_file",
        "Replace exact text in a file. old_text must occur exactly once unless"
        " replace_all is true.",
        ["path", "old_text", "new_text"],
        path={"type": "string"},
        old_text={"type": "string"},
        new_text={"type": "string"},
        replace_all={"type": "boolean"},
    ),
]
MCP_TOOLS = [
    tool(
        "mcp_find",
        "Show the description and parameters of the task's own tools that match"
        " a query.",
        ["query"],
        query={
            "type": "string",
            "description": "A tool name, or words describing what you need.",
        },
    ),
    tool(
        "mcp_call",
        "Run one of the task's own tools.",
        ["tool", "arguments"],
        tool={"type": "string", "description": "The tool's name as listed."},
        arguments={"type": "object"},
    ),
]


def clip(text: str, limit: int = TOOL_RESULT_CHARS) -> str:
  """Truncates `text` in the middle if it exceeds `limit` characters.

  Args:
    text: String to clip.
    limit: Maximum character length before truncation.

  Returns:
    The original string if within `limit`, or a middle-truncated string.
  """
  if len(text) <= limit:
    return text
  head = limit * 2 // 3
  return (
      f"{text[:head]}\n[... {len(text) - limit} characters cut"
      f" ...]\n{text[-(limit - head):]}"
  )


def parse_arguments(call: dict[str, Any]) -> dict[str, Any] | str:
  """Parses a tool call's arguments into a dict or returns an error string.

  Rewrites `call["arguments"]` as canonical JSON (`"{}"` when invalid) because
  endpoints reject conversations containing malformed tool-call arguments.

  Args:
    call: Tool-call dictionary with an `arguments` JSON string field.

  Returns:
    The parsed arguments dictionary, or an error string for the model.
  """

  def reject(constant):
    raise ValueError(f"{constant} is not valid JSON")

  try:
    args = json.loads(call["arguments"] or "{}", parse_constant=reject)
    if not isinstance(args, dict):
      raise ValueError("the arguments must be a JSON object")
    call["arguments"] = (
        json.dumps(args, ensure_ascii=False)
        .encode("utf-8", "replace")
        .decode("utf-8")
    )
    return args
  except ValueError as exc:
    call["arguments"] = "{}"
    return (
        f"error: the arguments are not a valid JSON object ({exc}); send the"
        " call again"
    )


def unique_name(name: str, taken: Any) -> str:
  """Truncates `name` to 64 chars and appends `_2`, `_3`, ... if in `taken`.

  Args:
    name: Desired function name.
    taken: Collection or mapping of already-used function names.

  Returns:
    A unique function name of at most 64 characters.
  """
  candidate, n = name[:64], 1
  while candidate in taken:
    n += 1
    candidate = f"{name[:63 - len(str(n))]}_{n}"
  return candidate


def visible(text: str) -> str:
  """Strips `<think>` and `<thought>` reasoning blocks from `text`.

  Args:
    text: Assistant response content string.

  Returns:
    The trimmed response text with inline reasoning blocks removed (Gemma
    writes `<thought>`; an unclosed block runs to the end).
  """
  text = re.sub(r"<(think|thought)>.*?(</\1>|$)", "", text or "", flags=re.S)
  # closing tags with nothing opened (Gemma once answered with 40 of them)
  return re.sub(r"</(?:think|thought)>", "", text).strip()


def extra_fields(part: Any, known: set[str]) -> dict[str, Any]:
  """Extracts non-null extra fields from a streamed SDK object `part`.

  The OpenAI SDK stores undeclared provider fields in `part.model_extra`.

  Args:
    part: Streamed Pydantic model object (delta, tool call, or function).
    known: Set of standard field names to exclude.

  Returns:
    Dictionary of extra fields not in `known` whose values are not `None`.
  """
  fields = getattr(part, "model_extra", None) or {}
  return {k: v for k, v in fields.items() if k not in known and v is not None}


def merged(old: Any, new: Any, key: str = "") -> Any:
  """Merges a single delta's extra field value `new` into `old`.

  Merges dictionaries key-by-key, concatenates lists, and replaces scalars.
  Delegates `thinking_blocks` lists to `thinking_blocks()`.

  Args:
    old: Accumulated field value so far.
    new: Incoming delta field value.
    key: Field name being merged.

  Returns:
    The merged field value.
  """
  if key == "thinking_blocks" and isinstance(new, list):
    return thinking_blocks(old if isinstance(old, list) else [], new)
  if isinstance(old, dict) and isinstance(new, dict):
    return {**old, **{k: merged(old.get(k), v, k) for k, v in new.items()}}
  if isinstance(old, list) and isinstance(new, list):
    return old + new
  return new


def thinking_blocks(
    blocks: list[dict[str, Any]], new: list[Any]
) -> list[dict[str, Any]]:
  """Accumulates streamed Claude `thinking_blocks` deltas.

  Joins consecutive deltas into the current block until a `signature` closes it;
  redacted blocks (containing `data`) arrive whole and are kept separate.

  Args:
    blocks: Existing list of accumulated thinking blocks.
    new: New list of thinking block deltas from the stream chunk.

  Returns:
    Updated list of thinking block dictionaries.
  """
  out = [dict(b) for b in blocks]
  for b in new:
    if not isinstance(b, dict):
      continue
    last = out[-1] if out else None
    if (
        last is None
        or last.get("signature")
        or last.get("data")
        or b.get("data")
        or last.get("type") != b.get("type")
    ):
      out.append(dict(b))
      continue
    last["thinking"] = (last.get("thinking") or "") + (b.get("thinking") or "")
    if b.get("signature"):
      last["signature"] = b["signature"]
  return out


def signed(block: Any) -> bool:
  """Returns whether `block` has a `signature` or redacted `data` field.

  Args:
    block: Candidate thinking block dictionary.

  Returns:
    `True` if Claude will accept `block` in a subsequent turn, else `False`.
  """
  return isinstance(block, dict) and bool(
      block.get("signature") or block.get("data")
  )


def drop_thinking(
    message: dict[str, Any], unless: Any = lambda block: False
) -> dict[str, Any]:
  """Filters `thinking_blocks` in `message`, keeping blocks matching `unless`.

  Args:
    message: Assistant message dictionary to modify in place.
    unless: Predicate `unless(block)` returning `True` for blocks to keep.

  Returns:
    The modified `message` dictionary.
  """
  if isinstance(message.get("thinking_blocks"), list):
    message["thinking_blocks"] = [
        b for b in message["thinking_blocks"] if unless(b)
    ]
  fields = message.get("provider_specific_fields")
  if isinstance(fields, dict) and isinstance(
      fields.get("thinking_blocks"), list
  ):
    message["provider_specific_fields"] = {
        **fields,
        "thinking_blocks": [b for b in fields["thinking_blocks"] if unless(b)],
    }
  return message


def marked(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Returns the messages a Chat Completions call sends.

  For Claude, this is a copy whose system prompt and newest message carry
  `cache_control` (2 of Claude's 4 cache breakpoints), so every turn reads the
  conversation so far from the cache instead of paying for all of it again.
  The stored conversation stays as it is.

  Args:
    messages: The conversation so far.

  Returns:
    `messages` itself for other models, or the marked copy for Claude.
  """
  if not CACHE_MARK:
    return messages
  out = list(messages)
  for i in {0, len(out) - 1}:
    m, content = out[i], out[i].get("content")
    if isinstance(content, str) and content:
      out[i] = {
          **m,
          "content": [{
              "type": "text",
              "text": content,
              "cache_control": {"type": "ephemeral"},
          }],
      }
    elif isinstance(content, list) and content:
      out[i] = {**m, "content": content[:-1] + [{**content[-1], "cache_control": {"type": "ephemeral"}}]}
    else:
      out[i] = {**m, "cache_control": {"type": "ephemeral"}}
  return out


def response_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Converts Chat Completions messages into Responses API input items.

  Assistant turns produced by the Responses API are replayed using their saved
  output items (including encrypted reasoning). Each function call takes its id
  and name from the turn's stored tool call, and its arguments as
  `parse_arguments` rewrote them.

  Args:
    messages: Conversation messages in Chat Completions format.

  Returns:
    The `input` list for a Responses API call.
  """
  items = []
  for m in messages:
    if m["role"] == "tool":
      items.append({
          "type": "function_call_output",
          "call_id": m["tool_call_id"],
          "output": m["content"],
      })
    elif m["role"] != "assistant":
      items.append({"role": m["role"], "content": m["content"]})
    elif "output_items" in m:
      calls = iter(m.get("tool_calls") or [])
      for item in m["output_items"]:
        call = None
        if item.get("type") == "function_call":
          call = next(calls, None)
        if call:
          item = {
              **item,
              "call_id": call["id"],
              "name": call["function"]["name"],
              "arguments": call["function"]["arguments"],
          }
        items.append(item)
    else:
      if m.get("content"):
        items.append({"role": "assistant", "content": m["content"]})
      items += [
          {
              "type": "function_call",
              "call_id": c["id"],
              "name": c["function"]["name"],
              "arguments": c["function"]["arguments"],
          }
          for c in m.get("tool_calls") or []
      ]
  return items


def chat_usage(usage: Any) -> Any:
  """Returns Responses API `usage` in the shape `record` and `report` read.

  Args:
    usage: A Responses API usage object, or None.

  Returns:
    An object with `prompt_tokens`, `completion_tokens` and
    `prompt_tokens_details.cached_tokens`, as Chat Completions reports them, or
    None.
  """
  if usage is None:
    return None
  details = getattr(usage, "input_tokens_details", None)
  return types.SimpleNamespace(
      prompt_tokens=usage.input_tokens or 0,
      completion_tokens=usage.output_tokens or 0,
      prompt_tokens_details=types.SimpleNamespace(
          cached_tokens=getattr(details, "cached_tokens", 0) or 0
      ),
  )


class MCPServer(taskbridge.MCPClient):
  """Client wrapper for a single task MCP server and its discovered tools."""

  def __init__(self, session: taskbridge.Session, spec: dict[str, Any]):
    super().__init__(session, spec["url"], client="custom-harness")
    self.name = spec["name"]
    self.tools: list[dict[str, Any]] = []

  async def start(self) -> None:
    """Initializes the MCP session and fetches the server's tool list."""
    await self.initialize()
    self.tools = await self.list_tools()

  async def call(self, name: str, arguments: dict[str, Any]) -> str:
    """Calls tool `name` on the MCP server and formats the result as text.

    Args:
      name: Unprefixed MCP tool name on this server.
      arguments: Tool input arguments dictionary.

    Returns:
      Formatted text output (prefixed with `error: ` if `isError` is set).
    """
    result = await self.call_tool(name, arguments)
    parts = []
    content = (
        result.get("content") if isinstance(result.get("content"), list) else []
    )
    for item in content:
      kind = item.get("type") if isinstance(item, dict) else None
      if kind == "text":
        parts.append(str(item.get("text", "")))
      elif kind == "resource":
        parts.append(json.dumps(item.get("resource"))[:TOOL_RESULT_CHARS])
      elif kind == "resource_link":  # its uri, name and mimeType
        parts.append(json.dumps(item)[:TOOL_RESULT_CHARS])
      else:
        parts.append(f"[{kind or 'unknown'} content not shown]")
    if not parts and result.get("structuredContent") is not None:
      parts.append(json.dumps(result["structuredContent"]))
    text = "\n".join(parts) or "(no content)"
    return f"error: {text}" if result.get("isError") else text


class Reply:
  """Accumulates a streamed chat-completion response and its tool calls."""

  def __init__(self):
    self.text, self.reasoning, self.calls, self.usage, self.finish = (
        "",
        "",
        {},
        None,
        None,
    )
    self.extra = {}  # fields beyond DELTA_FIELDS, sent back with the message
    self._by_index, self._by_id, self._last = {}, {}, None

  def add_call(self, part: Any) -> None:
    """Adds one streamed tool-call delta to the accumulated calls.

    Groups deltas by `index`, or by `id` when an endpoint omits or reuses
    `index`. Deltas with neither continue the most recent call unless
    `_another_call` detects a new call boundary. Preserves provider-specific
    extra fields on both the call and its `function`.

    Args:
      part: Streamed tool-call delta object from a completion chunk.
    """
    index, call_id = (
        getattr(part, "index", None),
        getattr(part, "id", None) or "",
    )
    function = getattr(part, "function", None)
    name = (getattr(function, "name", None) or "") if function else ""
    key = self._by_index.get(index) if index is not None else None
    if (
        key is not None
        and call_id
        and self.calls[key]["id"] not in ("", call_id)
    ):
      key = None
    if (
        key is not None
        and not call_id
        and name
        and self._another_call(self.calls[key], name)
    ):
      key = None
    if key is None and call_id:
      key = self._by_id.get(call_id)
    if (
        key is None
        and index is None
        and not call_id
        and self._last is not None
        and not (name and self._another_call(self.calls[self._last], name))
    ):
      key = self._last
    if key is None:
      key = len(self.calls)
      self.calls[key] = {
          "id": "",
          "name": "",
          "arguments": "",
          "extra": {},
          "function_extra": {},
      }
    if index is not None:
      self._by_index[index] = key
    if call_id:
      self._by_id[call_id] = key
    call = self.calls[key]
    call["id"] = call["id"] or call_id
    call["name"] = call["name"] or name
    call["arguments"] += (
        (getattr(function, "arguments", None) or "") if function else ""
    )
    call["extra"] = merged(call["extra"], extra_fields(part, CALL_FIELDS))
    if function:
      call["function_extra"] = merged(
          call["function_extra"], extra_fields(function, FUNCTION_FIELDS)
      )
    self._last = key

  @staticmethod
  def _another_call(call: dict[str, Any], name: str) -> bool:
    """Checks whether a nameless-ID delta for `name` starts a new tool call.

    Returns `True` when `call` already has a function name and either `name`
    differs or `call["arguments"]` is already a complete JSON object.

    Args:
      call: Currently accumulating tool-call dictionary.
      name: Function name on the incoming delta.

    Returns:
      `True` if the delta begins a separate tool call, else `False`.
    """
    if not call["name"]:
      return False
    if name != call["name"]:
      return True
    try:
      return isinstance(json.loads(call["arguments"]), dict)
    except ValueError:
      return False

  def message(self) -> dict[str, Any]:
    """Builds the assistant message dict for the conversation history.

    Preserves provider-specific fields while stripping unsigned thinking blocks
    that Claude would reject.

    Returns:
      The formatted assistant message dictionary.
    """
    message = {**self.extra, "role": "assistant", "content": self.text or None}
    if self.calls:
      message["tool_calls"] = [
          {
              **c["extra"],
              "id": c["id"],
              "type": "function",
              "function": {
                  **c["function_extra"],
                  "name": c["name"],
                  "arguments": c["arguments"],
              },
          }
          for c in self.calls.values()
      ]
    if self.reasoning:
      message["reasoning_content"] = self.reasoning
    return drop_thinking(message, unless=signed)


class OutOfTime(Exception):  # pylint: disable=g-bad-exception-name
  """Raised when retrying a failed model call would exceed the time budget."""


class CutOff(asyncio.TimeoutError):  # pylint: disable=g-bad-exception-name
  """Raised when a streamed reply is cut off by its per-call deadline."""


class StreamBadRequest(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream reports a non-retryable bad request error.

  OpenAI streams report errors via `type` and `code` strings (such as
  `invalid_request_error` or `context_length_exceeded`) instead of an HTTP 400
  status. Treating them as 400-equivalent allows `remedy()` to adjust the
  request rather than retrying it unchanged.
  """


# `type` or `code` values of an in-stream error that mark a bad request
BAD_REQUEST = frozenset({
    "invalid_request_error",
    "context_length_exceeded",
    "invalid_value",
    "invalid_prompt",
})


def stream_error(error: Any) -> openai.OpenAIError:
  """Classifies an in-stream error object as a bad request or a truncated stream.

  Args:
    error: Error object or dict reported inside an SSE stream.

  Returns:
    `StreamBadRequest` if the error type, code, or message indicates an invalid
    request or context overflow; otherwise `StreamCut` so the call is retried.
  """
  def field(name: str) -> Any:
    if isinstance(error, dict):
      return error.get(name)
    return getattr(error, name, None)

  message = str(field("message") or "")
  named = {field("type"), field("code")} & BAD_REQUEST
  if named or CONTEXT_FULL.search(message):
    return StreamBadRequest(message)
  return StreamCut(f"the stream reported an error: {message}")


class StreamCut(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream ends before reporting a finish reason.

  Indicates a dropped connection, proxy timeout, or transient in-stream error.
  The partial response is discarded and the call is retried.
  """


class Agent:
  """Manages the conversation, tool execution, and context compaction loop."""

  def __init__(self, session: taskbridge.Session):
    self.session = session
    self.tools = list(TOOLS)
    self.mcp: dict[str, tuple[MCPServer, dict[str, Any]]] = {}
    self.messages: list[dict[str, Any]] = []
    self.prompt_tokens = 0
    # Each call asks for output_limit(): output_ceiling (MAX_OUTPUT_TOKENS,
    # lowered by shrink_output when the endpoint refuses that many), or less
    # when the context window has less room beside the prompt.
    self.output_ceiling = int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))
    self.context_window: int | None = None  # learned from a context-full error
    self.max_output = self.output_ceiling  # the limit the last call asked for
    # max_tokens once an endpoint refuses this one
    self.token_limit = "max_completion_tokens"
    # empty once an endpoint refuses it
    self.effort = {"reasoning_effort": EFFORT}
    # whether calls go to the Responses API rather than Chat Completions
    self.responses = MODEL.lower().startswith(RESPONSES_MODELS)
    self.finish_margin = FINISH_MARGIN_SEC
    self.pinned: dict[str, int] = {}
    # the task's own folder under the workdir, and a short listing of it
    self.root, self.tree = session.workdir, ""
    self.pack_text = ""  # the text of the input files (PRELOAD_CHARS)
    self.turns = 0  # model turns taken (TURN_BUDGET)
    # container paths of the deliverables written with write_file/edit_file
    self.written: list[str] = []
    # answers sent back over unfinished deliverables, and the last state seen
    self.ledger_pushed, self.ledger_last, self.ledger_same = 0, "", 0
    # named deliverables still missing, tool calls since one was last written,
    # calls refused over the same missing files, and late reminders given
    self.absent: list[str] = []
    self.since, self.absent_refused, self.late = 0, 0, 0
    # stages: the facts kept between them, the stage in progress, the task
    # message (kept across stages, with any pinned task file), and whether the
    # final summary has been given
    self.facts: list[str] = []
    self.stage: dict[str, Any] | None = None
    self.pages: dict[str, tuple[int, int]] = {}  # long files: (hash, next part)
    self.task_message: dict[str, Any] | None = None
    self.ended = False
    self.mcp_text = ""
    if STAGES:
      self.tools.append(FACT_TOOL)
    # pictures asked for with look and not yet in the conversation; reviews
    # made, and whether one is under way; files that were there at the start
    self.pictures: list[tuple[str, str]] = []
    self.reviews, self.reviewing = 0, 0  # reviewing: 1 blind, 2 and up comparing
    self.review_compare = ""
    self.review_from = 0  # the turn at which the check began (TURN_BUDGET)
    self.stubs: dict[str, str] = {}
    self.named: list[str] = []  # files the task names that did not exist at the start
    self.names_pushed = 0
    if VISION:
      self.tools.append(LOOK_TOOL)

  async def run(self) -> str:
    """Runs the agent tool-calling loop until the task is complete.

    Returns:
      The final summary message produced by the agent.
    """
    mcp = await self.connect_mcp()
    if MAX_TASK_MIN > 0:
      end = time.monotonic() + MAX_TASK_MIN * 60
      deadline = self.session.deadline
      self.session.deadline = end if deadline is None else min(deadline, end)
    left = self.session.time_left()
    # for the write reminder: the time at the start, and whether a file was
    # written with write_file or edit_file
    self.total, self.wrote, self.reminded = left, False, False
    # for the skeleton rule: tool calls made, and calls refused
    self.calls_made, self.refused, self.pushed = 0, 0, 0
    self.pinned: dict[str, int] = {}  # task files added to the task statement
    # time kept for the final summary: FINISH_MARGIN_SEC, or a quarter of a
    # short task's time
    self.finish_margin = (
        FINISH_MARGIN_SEC
        if left is None
        else min(FINISH_MARGIN_SEC, max(left, 0) / 4)
    )
    self.mcp_text = mcp
    await self.find_root()
    await self.note_stubs()
    await self.preload()
    self.task_message = {"role": "user", "content": self.session.instruction}
    self.messages = [self.system_message(left=left), self.task_message]
    if STAGES and not self.mcp:
      return await self.run_stages()
    return await self.loop()

  async def find_root(self) -> None:
    """The task's own folder: the first folder the task statement names under
    the workdir (tasks say "You are working in /filesystem/<task>"), else the
    workdir; and a short listing of it for the stage briefs. Never raises."""
    self.root, self.tree = self.session.workdir, ""
    try:
      wd = self.session.workdir.rstrip("/") or "/"
      seen = []
      # only the folder the task says it works in ("You are working in `/filesystem/<task>`")
      for m in re.finditer(
          r"(?:working in|work in|workspace is|directory is)\s*[`'\"]?(" + re.escape(wd) + r"/[\w.+-]+(?:/[\w.+-]+)*)",
          self.session.instruction, re.I,
      ):
        cand = m.group(1).rstrip("/.")
        if cand != wd and cand not in seen and "." not in posixpath.basename(cand):
          seen.append(cand)
      for cand in seen[:2]:
        r = await self.session.exec(f"test -d '{cand}' && echo yes", 20)
        if "yes" in (r.get("output") or ""):
          self.root = cand
          break
      if STAGES and not self.mcp:
        r = await self.session.exec(
            f"cd '{self.root}' && find . -maxdepth 2 -not -path '*/.*' | sort | head -n {TREE_LINES}", 30
        )
        lines = [l for l in (r.get("output") or "").splitlines() if l.strip() and not l.startswith("exit")]
        self.tree = "\n".join(lines[:TREE_LINES])[:3000]
    except Exception:  # pylint: disable=broad-except
      pass

  async def preload(self) -> None:
    """Reads the task's input files into the system message (PRELOAD_CHARS). Never raises."""
    if not PRELOAD_CHARS:
      return
    try:
      r = await self.session.exec(
          f"cd '{self.root}' && find . -type f -not -path '*/.*' -not -name '*.pyc' -printf '%s\\t%P\\n'"
          f" | sort -k2 | head -n {PRELOAD_FILES}", 60
      )
      files, skipped = [], 0
      for line in (r.get("output") or "").splitlines():
        size, _, name = line.partition("\t")
        if not name or not size.isdigit():
          continue
        if not 0 < int(size) <= PRELOAD_FILE_BYTES or name.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".mp4", ".bin")):
          files.append((name, f"({size} bytes, not shown)"))
          skipped += 1
          continue
        data = await self.session.read_file(posixpath.join(self.root, name))
        files.append((name, await asyncio.to_thread(file_text, name, data)))
      if not files:
        return
      text, cut = reading_pack(files, PRELOAD_CHARS, self.session.instruction)
      note = f"{cut} long file(s) are cut in the middle, where marked." if cut else "No file is cut."
      self.pack_text = PRELOAD_HEAD.replace("{cuts}", note) + text
      await self.session.log(
          f"preload: {len(files)} files, {len(self.pack_text)} characters, {cut} cut, {skipped} not shown"
      )
    except Exception as exc:  # pylint: disable=broad-except
      await self.session.log(f"preload failed ({type(exc).__name__}: {str(exc)[:200]})")

  def system_message(
      self, brief: str = "", left: float | None = None
  ) -> dict[str, Any]:
    """The system message, with a stage brief and the facts when given."""
    if left is None:
      left = self.session.time_left()
    fields = {"look": ", and look (a PDF page or an image as a picture)" if VISION else ""}
    content = (SYSTEM_ENGINEER if METHOD == "engineer" else SYSTEM).format(
        **fields,
        workdir=getattr(self, "root", None) or self.session.workdir,
        mcp=self.mcp_text,
        minutes=int(left / 60) if left else "unlimited",
    )
    content += self.pack_text
    if brief:
      content += brief
      if self.tree:
        content += TREE_HEAD.format(root=self.root, tree=self.tree)
      if self.facts:
        content += FACTS_HEAD + self.facts_text()
    return {"role": "system", "content": content}

  def turn_cap(self) -> int:
    """The number of turns at which the present part of the work must end
    (TURN_BUDGET): 62% for the first version, 20% for the check, then all."""
    if self.reviewing:
      return self.review_from + max(4, int(TURN_BUDGET * 0.2))
    if self.reviews < REVIEWS:
      return max(3, int(TURN_BUDGET * 0.62))
    return TURN_BUDGET

  async def loop(self) -> str:
    """The tool-calling loop: until the answer is accepted, the stage is over,
    or time is up (then the final summary)."""
    # head: the text of an answer cut off at the output limit
    nudges, head = 0, ""
    while True:
      left = self.session.time_left()
      if left is not None and left < self.finish_margin:
        self.ended = True
        return await self.finish("Time is almost up.")
      if TURN_BUDGET and self.turns >= self.turn_cap() - 1:
        if self.reviews < REVIEWS and not self.reviewing:
          # the engineer's share is used: the summary, then the check with the
          # turns kept for it, then the corrections with the rest
          text = await self.finish("The turns for the first version are used up.")
          self.messages.append({"role": "assistant", "content": text or "(no summary)"})
          push = await self.review(text)
          self.reviews = max(self.reviews, REVIEWS)
          if not push:
            self.ended = True
            return text
          self.messages.append({"role": "user", "content": push})
          continue
        # the last turn is the summary
        self.ended = True
        return await self.finish("Your turns are used up.")
      if self.stage and self.stage_over():
        return STAGE_OVER
      self.show_pictures()
      if PROMPT_CEILING:
        await self.fit()
      try:
        reply = await self.complete(head=head)
      except OutOfTime:
        self.ended = True
        return await self.finish(
            "Time is almost up, and the model is not answering."
        )
      # what it streamed is the answer if the summary call fails too
      except CutOff:
        self.ended = True
        return await self.finish("Time is almost up.")
      except openai.OpenAIError as exc:
        # every retry failed: with time in hand, wait out the outage
        left = self.session.time_left()
        if not (OUTAGE_WAIT and transient(exc)):
          raise
        if left is not None and left - OUTAGE_WAIT < self.finish_margin:
          self.ended = True
          return await self.finish(
              "Time is almost up, and the model is not answering."
          )
        await self.session.log(
            f"model unavailable after every retry ({str(exc)[:200]});"
            f" waiting {OUTAGE_WAIT:.0f}s"
        )
        await asyncio.sleep(OUTAGE_WAIT)
        continue
      self.turns += 1
      arguments = [parse_arguments(call) for call in reply.calls.values()]
      if reply.text or reply.calls:
        # A turn with neither (its output went to hidden reasoning, or a content
        # filter stopped it) is not sent back: endpoints refuse an assistant
        # message with null content and no tool calls.
        self.messages.append(reply.message())
      text = visible(head + reply.text)
      if text:
        self.session.final_message = text
      if not reply.calls:
        if visible(reply.text) and reply.finish == "length":
          # cut off at the output limit: ask for the rest, and reset the
          # empty-turn count
          nudges, head = 0, head + reply.text
          self.messages.append({
              "role": "user",
              "content": (
                  f"Your reply was cut off at the {self.max_output}-token"
                  " output limit. Continue where it stopped, and put long"
                  " content in files with write_file rather than in a reply."
              ),
          })
          continue
        if (
            visible(reply.text)
            and SKELETON_BY_CALLS
            and not (self.wrote or self.mcp or self.reviewing)
            and self.pushed < STOP_PUSHBACKS
        ):
          self.pushed += 1
          await self.session.log("stopped with no deliverable: pushed back")
          self.messages.append({"role": "user", "content": STOP_PUSHBACK})
          continue
        if visible(reply.text) or nudges >= 2:
          if self.reviewing:
            # 1: the blind calculation is done, now show the work; 2 to 3: a
            # verdict without evidence is no check (2 Jan: "VERDICT: ACCEPT"
            # on a memo worth 0.21)
            more = self.review_compare if self.reviewing == 1 else REVIEW_THIN
            if self.reviewing == 1 or (self.checked_lines(text) < 4 and self.reviewing < 4):
              if self.reviewing == 1:
                await self.session.log(f"review {self.reviews}: own results: {text[:2500]}")
              self.reviewing += 1
              self.messages.append({"role": "user", "content": more})
              continue
            return text
          push = await (
              self.stage_unfinished() if self.stage else self.unfinished()
          )
          if not push and not self.stage:
            push = await self.review(text or self.session.final_message)
          if push:
            nudges = 0
            self.messages.append({"role": "user", "content": push})
            continue
          return text or self.session.final_message
        nudges += 1  # only consecutive empty turns end the run
        self.messages.append({
            "role": "user",
            "content": (
                "Continue the task; when it is done, answer with "
                "your summary of the deliverables."
            ),
        })
        continue
      nudges, head = 0, ""
      for call, args in zip(reply.calls.values(), arguments):
        writes = call["name"] in ("write_file", "edit_file")
        delivers = (
            writes and wrote_deliverable(args, self.task_text())
        ) or (
            call["name"] == "bash"
            and bash_wrote_deliverable(args, self.task_text())
        )
        self.calls_made += 1
        self.since += 1
        if self.held(call["name"]) and not delivers:
          self.absent_refused += 1
          await self.session.log(
              f"missing files: refused {call['name']}"
              f" ({', '.join(self.absent)[:200]})"
          )
          result = MISSING_REFUSAL.format(
              name=call["name"], names=", ".join(self.absent[:12])
          )
        elif self.gated(call["name"]) and not delivers:
          self.refused += 1
          await self.session.log(f"skeleton rule: refused {call['name']}")
          if self.stage and self.stage["name"]:
            result = STAGE_REFUSAL.format(name=call["name"], file=self.stage["name"])
          else:
            result = SKELETON_REFUSAL.format(
                name=call["name"], calls=self.calls_made - 1
            )
        else:
          result = (
              await self.run_tool(call["name"], args)
              if isinstance(args, dict)
              else args
          )
          # a write that failed (missing content, old_text not found, a
          # non-zero exit) has delivered nothing
          if writes and not result.startswith("error:") and self.stage and self.stage["name"]:
            # a script written in a file stage may be run: bash is allowed for the next calls
            self.stage["grace"] = STAGE_RUN_GRACE
          if delivers and (
              not result.startswith("error:")
              if writes
              else result.startswith("exit code 0")
          ):
            self.wrote = True
            if writes and isinstance(args.get("path"), str):
              where = self.path(args["path"])
              if where not in self.written:
                self.written.append(where)
            await self.note_missing()
          if KEEP_BEST and not self.mcp and call["name"] in ("bash", "write_file", "edit_file"):
            result += await self.keep_best()
        if reply.finish == "length" and isinstance(args, str):
          result += (
              f" Your reply hit the {self.max_output}-token output limit; write"
              " large files in parts."
          )
        self.messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": result}
        )
      if self.stage and self.stage_over():
        return STAGE_OVER
      if (
          SKELETON_BY_CALLS
          and not self.wrote
          and self.calls_made >= SKELETON_BY_CALLS
          and not self.messages[-1]["content"].startswith("refused:")
      ):
        self.messages[-1]["content"] += SKELETON_REMINDER
      if self.absent and not self.messages[-1]["content"].startswith("refused:"):
        self.messages[-1]["content"] += MISSING_REMINDER.format(
            names=", ".join(self.absent[:12])
        )
      left = self.session.time_left()
      if left is not None:
        self.messages[-1]["content"] += f"\n[{int(left // 60)} minutes left]"
      if TURN_BUDGET:
        turns = self.turn_cap() - 1 - self.turns
        self.messages[-1]["content"] += (
            f"\n[{turns} turn(s) left, each may hold several tool calls]"
            if turns > 2
            else f"\n[{turns} turn(s) left: write every deliverable that is missing or unfinished now, complete and in"
            " the required format, all in one reply]"
        )
      if left is not None:
        if (
            WRITE_NUDGE_AT
            and self.total
            and not (self.wrote or self.reminded)
            and left < self.total * (1 - WRITE_NUDGE_AT)
        ):
          self.reminded = True
          self.messages[-1]["content"] += (
              f"\n[More than {WRITE_NUDGE_AT:.0%} of your time is gone and no"
              " file has been written with write_file or edit_file. Unless"
              " your deliverables already exist, write a complete first"
              " version of each one now, where and in the format the task"
              " asks for, and improve it afterwards.]"
          )
      if self.prompt_tokens > self.compact_at():
        await self.compact()
      last = None if self.reviewing else await self.late_call()
      if last:
        self.messages.append({"role": "user", "content": last})

  def held(self, name: str) -> bool:
    """True if the missing-files rule refuses this call (see MISSING_GRACE)."""
    return bool(
        self.absent
        and not self.stage
        and SKELETON_BY_CALLS
        and not self.mcp
        and name in ("bash", "read_file")
        and self.since > MISSING_GRACE
        and self.absent_refused < SKELETON_REFUSALS
    )

  async def note_missing(self) -> None:
    """After a deliverable was written: which named files are still missing."""
    if not LEDGER_PUSHES:
      return
    state = await self.ledger()
    absent = list((state or {}).get("missing") or [])
    if len(absent) < len(self.absent):
      self.absent_refused = 0
    self.absent, self.since = absent, 0

  async def late_call(self) -> str | None:
    """The one-time message at each share of time in LATE_AT, or None."""
    left = self.session.time_left()
    if (
        self.stage
        or not LEDGER_PUSHES
        or left is None
        or not self.total
        or self.late >= len(LATE_AT)
        or left > self.total * sorted(LATE_AT, reverse=True)[self.late]
    ):
      return None
    while (
        self.late < len(LATE_AT)
        and left <= self.total * sorted(LATE_AT, reverse=True)[self.late]
    ):
      self.late += 1
    state = await self.ledger()
    bad, _ = self.ledger_lines(state) if state else ([], [])
    if not bad:
      return None
    await self.session.log(f"late call: {' | '.join(bad)[:300]}")
    return (
        f"Only {int(left // 60)} minutes are left. Stop reading. These"
        f" deliverables are unfinished: {' | '.join(bad[:14])}. Write each of"
        " them now, whole, one write_file call per file, from your notes and"
        " what you have computed, with no gap marks: your best engineering"
        " value is worth more than TODO. Missing files first."
    )

  def facts_text(self) -> str:
    """The facts as one text of at most FACTS_CHARS characters."""
    lines, size = [], 0
    for fact in self.facts:
      if size + len(fact) + 3 > FACTS_CHARS:
        lines.append(f"[... {len(self.facts) - len(lines)} more facts left out]")
        break
      lines.append("- " + fact)
      size += len(fact) + 3
    return "\n".join(lines)

  async def note_fact(self, text: str = "") -> str:
    """Keeps one fact for the later stages (the note_fact tool)."""
    text = " ".join(str(text).split())[:300]
    if not text:
      return "error: text is empty"
    if text not in self.facts:
      self.facts.append(text)
    kept = len(self.facts)
    size = sum(len(f) + 3 for f in self.facts)
    full = " The facts are at their limit; keep the next ones short." if size > FACTS_CHARS else ""
    return f"kept ({kept} facts).{full}"

  def stage_over(self) -> bool:
    """True once the stage in progress has used its time or its calls."""
    if not self.stage:
      return False
    until, calls = self.stage.get("until"), self.stage.get("calls")
    if until is not None and time.monotonic() >= until:
      return True
    return bool(calls and self.calls_made >= calls)

  def begin_stage(
      self,
      name: str | None,
      brief: str,
      until: float | None = None,
      calls: int | None = None,
  ) -> None:
    """Starts a stage: a fresh context with the task, the brief and the facts."""
    self.stage = {"name": name, "until": until, "calls": calls, "pushes": 0, "grace": 0}
    self.pages.clear()
    self.messages = [self.system_message(brief), self.task_message]
    self.calls_made, self.refused, self.pushed = 0, 0, 0
    self.since, self.absent_refused, self.absent = 0, 0, []
    # the skeleton rule and the write reminder are for the file stages only
    self.wrote = self.reminded = name is None
    self.prompt_tokens = self.estimate_prompt_tokens()

  async def stage_unfinished(self) -> str | None:
    """In a file stage, the push-back while the file is missing or has gaps."""
    name = self.stage["name"] if self.stage else None
    if not name or self.stage["pushes"] >= STAGE_PUSHES:
      return None
    state = await self.ledger()
    if not state:
      return None
    bad, _ = self.ledger_lines(state)
    mine = [b for b in bad if b.split(":")[0] == name]
    if not mine:
      return None
    self.stage["pushes"] += 1
    await self.session.log(f"stage {name}: sent back ({self.stage['pushes']}): {mine[0][:200]}")
    return STAGE_PUSH.format(state=mine[0], name=name)

  async def stage_names(self) -> list[str]:
    """The unfinished deliverables, missing ones first, in the task's order."""
    state = await self.ledger()
    if not state:
      return []
    bad, _ = self.ledger_lines(state)
    names = []
    for line in bad:
      n = line.split(":")[0]
      if n not in names:
        names.append(n)
    return names

  async def missing_names(self) -> list[str]:
    """Named files that exist nowhere under the task's folders, for tasks where
    the ledger has no output folder to look at yet (no zip named, nothing
    written). Never raises."""
    try:
      names = []
      for match in NAMED_FILE.findall(self.task_text()):
        if match not in names and match not in self.pinned:
          names.append(match)
      if not names:
        return []
      roots = [posixpath.dirname(p) for p in self.pinned] + [self.session.workdir]
      roots = [r for r in dict.fromkeys(roots) if r and r != "/"]
      config = base64.b64encode(
          json.dumps({"names": names[:40], "roots": roots}).encode()
      ).decode()
      script = (
          "python3 - <<'PLE_NAMES_EOF'\n"
          "import base64, json, os, sys\n"
          f"cfg = json.loads(base64.b64decode('{config}').decode())\n"
          "have = set(); steps = 0\n"
          "for root in cfg['roots']:\n"
          "  for base, sub, files in os.walk(root):\n"
          "    steps += 1\n"
          "    if steps > 4000: break\n"
          "    sub[:] = [x for x in sub if not x.startswith('.') and x != 'node_modules']\n"
          "    have.update(files)\n"
          "print(json.dumps([n for n in cfg['names'] if os.path.basename(n) not in have]))\n"
          "PLE_NAMES_EOF"
      )
      result = await self.session.exec(script, 60)
      lines = str(result.get("output", "")).strip().splitlines()
      found = json.loads(lines[-1]) if lines else []
      return [n for n in found if isinstance(n, str)]
    except Exception as exc:  # pylint: disable=broad-except
      try:
        await self.session.log(f"missing names: failed ({type(exc).__name__}: {exc})"[:300])
      except Exception:  # pylint: disable=broad-except
        pass
      return []

  async def handover(self) -> None:
    """One short call at the end of a stage: the facts worth keeping."""
    if not self.stage or self.calls_made == 0:
      return
    name = self.stage["name"] or "survey"
    left = self.session.time_left()
    if left is not None and left < self.finish_margin + HANDOVER_SEC:
      return
    self.messages.append({"role": "user", "content": HANDOVER_PROMPT})
    if PROMPT_CEILING:
      await self.squeeze()
    reserve = 0 if left is None else max(0.0, left - HANDOVER_SEC)
    try:
      text = visible(
          (await self.complete(tool_choice="none", reserve=reserve, head="")).text
      )
    except (CutOff, openai.OpenAIError, OutOfTime) as exc:
      await self.session.log(f"stage {name}: handover failed ({type(exc).__name__}: {str(exc)[:120]})")
      return
    added = 0
    for line in text.splitlines():
      line = line.strip().lstrip("-*0123456789. ").strip()
      if len(line) > 8 and line not in self.facts:
        self.facts.append(f"[{name}] " + line[:300])
        added += 1
      if added >= 20:
        break
    await self.session.log(f"stage {name}: handover kept {added} facts ({len(self.facts)} in all)")

  async def run_stages(self) -> str:
    """The staged run: survey, one stage per deliverable, final summary."""
    left = self.session.time_left()
    total = self.total or 0
    # the survey: a share of the time and a few calls
    until = None
    if left is not None:
      until = time.monotonic() + max(120.0, min(SURVEY_SHARE * total, left - self.finish_margin))
    names = await self.stage_names()
    n = len(names) + 2
    mins = int(SURVEY_SHARE * total / 60) if total else 10
    self.begin_stage(None, SURVEY_BRIEF.format(n=n, minutes=mins), until, SURVEY_CALLS)
    await self.session.log(f"stage survey: {len(names)} deliverables named, {mins} min")
    out = await self.loop()
    if self.ended:
      return out
    await self.handover()
    done = 0
    for _ in range(STAGE_PASSES):
      names = await self.stage_names()
      if not names and done == 0:
        # no output folder to read yet: the named files that do not exist
        names = await self.missing_names()
      if not names:
        break
      for i, name in enumerate(names):
        left = self.session.time_left()
        budget = None
        if left is not None:
          spare = left - self.finish_margin - HANDOVER_SEC
          if spare < STAGE_MIN_SEC / 2:
            names = []
            break
          budget = max(STAGE_MIN_SEC, spare / (len(names) - i))
          budget = min(budget, spare)
        done += 1
        k = done + 1
        mins = int(budget / 60) if budget else 30
        self.begin_stage(
            name,
            FILE_BRIEF.format(k=k, n=max(n, k + 1), name=name, minutes=mins),
            None if budget is None else time.monotonic() + budget,
        )
        await self.session.log(f"stage {k}: {name}, {mins} min")
        out = await self.loop()
        if self.ended:
          return out
        await self.handover()
      if not names:
        break
    if done == 0:
      # nothing to stage (no deliverable named, or none missing): the plain
      # loop, fresh, with the facts in view
      self.stage = None
      self.messages = [
          self.system_message("\n\nThe survey stage is done." if self.facts else ""),
          self.task_message,
      ]
      self.wrote = self.reminded = False
      return await self.loop()
    self.begin_stage(None, FINAL_BRIEF)
    self.stage = None
    return await self.finish("Every stage has run.")

  def task_text(self) -> str:
    """The task statement, with any task file pinned to it."""
    if len(self.messages) > 1 and isinstance(
        self.messages[1].get("content"), str
    ):
      return self.messages[1]["content"]
    return self.session.instruction

  def pin(self, path: str, text: str) -> str | None:
    """Adds a task file to the task statement; returns the tool result.

    Args:
      path: The path the model read.
      text: The file's text.

    Returns:
      The note that replaces the file's text as the tool result, or None if
      the file is not pinned (not named in the task, not a text format, too
      long, pinned before).
    """
    name = posixpath.basename(path)
    used = sum(self.pinned.values())
    if (
        not PIN_TASK_FILE_CHARS
        or len(self.messages) < 2
        or len(name) < 3
        or not name.lower().endswith(PIN_SUFFIXES)
        or name not in self.session.instruction
        or self.path(path) in self.pinned
        or not text.strip()
        or used + len(text) > PIN_TASK_FILE_CHARS
    ):
      return None
    self.pinned[self.path(path)] = len(text)
    self.messages[1]["content"] += (
        f"\n\n[Contents of {path}, part of the task statement and kept in"
        f" view for the whole task:]\n{text}"
    )
    return (
        f"{path} ({len(text)} characters) is now part of the task statement"
        " above and stays in view; you need not read it again."
    )

  def shrink_turns(self) -> bool:
    """Last resort for a prompt that is still too long: shrinks old turns.

    Drops the reasoning text of every assistant turn but the latest, strips
    inline thoughts and clips long text, and clips long string arguments of
    tool calls that have already run (a write_file's content). Signatures in
    other fields are left alone.

    Returns:
      True if anything was shortened.
    """
    turns = [m for m in self.messages[2:] if m["role"] == "assistant"]
    changed = False
    for m in turns:
      if m is not turns[-1] and m.pop("reasoning_content", None):
        changed = True
      content = m.get("content")
      if isinstance(content, str) and len(content) > 600:
        short = clip(visible(content), 600) or None
        if m.get("tool_calls") or short:
          m["content"], changed = short, True
      for call in m.get("tool_calls") or []:
        function = call.get("function") or {}
        arguments = function.get("arguments") or ""
        if len(arguments) <= 1200:
          continue
        try:
          args = json.loads(arguments)
        except ValueError:
          continue
        if not isinstance(args, dict):
          continue
        function["arguments"] = json.dumps(
            {
                k: (
                    v[:300] + f" [... {len(v) - 300} characters cut ...]"
                    if isinstance(v, str) and len(v) > 500
                    else v
                )
                for k, v in args.items()
            },
            ensure_ascii=False,
        )
        changed = True
    if changed:
      self.prompt_tokens = self.estimate_prompt_tokens()
    return changed

  # The hard guard (24 Dec): what fit() falls back on when compaction, the
  # notes and shrink_turns() leave the prompt over PROMPT_CEILING. On 24 Dec two
  # of three tasks ended there, with about 9,400 of 14,200 estimated tokens in
  # the agent's own kept turns and "nothing left to cut".

  def strip_hidden(self) -> bool:
    """Cuts what shrink_turns() leaves alone on the agent's own turns.

    The newest turn's hidden reasoning is clipped, and tool-call arguments
    that are not JSON (a write cut off at the output limit can be 30,000
    characters of half a file) are replaced by a short valid object. The call
    has already been answered with an error, so nothing is lost.

    Returns:
      True if anything was shortened.
    """
    changed = False
    turns = [m for m in self.messages[2:] if m["role"] == "assistant"]
    if turns:
      reasoning = turns[-1].get("reasoning_content")
      if isinstance(reasoning, str) and len(reasoning) > 2400:
        turns[-1]["reasoning_content"], changed = clip(reasoning, 600), True
    for m in turns:
      for call in m.get("tool_calls") or []:
        function = call.get("function") or {}
        arguments = function.get("arguments") or ""
        if len(arguments) <= 1200:
          continue
        try:
          if isinstance(json.loads(arguments), dict):
            continue
        except ValueError:
          pass
        function["arguments"] = json.dumps({
            "note": (
                f"arguments removed to save context ({len(arguments)}"
                " characters that were not a JSON object): "
                + arguments[:200]
            )
        })
        changed = True
    return changed

  def history_start(self) -> int:
    """Index of the first message after the task, the notes and the cut note."""
    start = 2
    while start < len(self.messages) and (
        self.messages[start]["role"] == "user"
        and isinstance(self.messages[start].get("content"), str)
        and self.messages[start]["content"].startswith(
            ("Your notes on the work so far", REMOVED_NOTE)
        )
    ):
      start += 1
    return start

  def drop_round(self, keep_last: bool = True) -> bool:
    """Removes the oldest turn of the agent with the results of its calls.

    A turn goes whole, so a provider field on it (a thought signature) is
    never altered, and no tool result is left without its call. One line per
    call stays behind in a note. Reminders sent before that turn go with it.

    Args:
      keep_last: Whether the newest turn must stay.

    Returns:
      True if a turn was removed.
    """
    start = self.history_start()
    turns = [
        n
        for n in range(start, len(self.messages))
        if self.messages[n]["role"] == "assistant"
    ]
    if len(turns) < (2 if keep_last else 1):
      return False
    end = turns[0] + 1
    while end < len(self.messages) and self.messages[end]["role"] == "tool":
      end += 1
    gone = self.messages[turns[0] : end]
    results = {
        m.get("tool_call_id"): m["content"] for m in gone if m["role"] == "tool"
    }
    lines = []
    for call in gone[0].get("tool_calls") or []:
      function = call.get("function") or {}
      result = str(results.get(call.get("id"), "")).strip().splitlines()
      lines.append(
          f"- {function.get('name', '')}"
          f"({str(function.get('arguments', ''))[:110]})"
          f" -> {(result[0] if result else '')[:70]}"
      )
    text = gone[0].get("content")
    if not lines and isinstance(text, str) and visible(text):
      lines.append("- you said: " + visible(text)[:180])
    del self.messages[start:end]
    note = None
    if start > 2 and self.messages[start - 1]["content"].startswith(
        REMOVED_NOTE
    ):
      note = self.messages[start - 1]
    if note is None:
      note = {"role": "user", "content": REMOVED_NOTE + " What they did:"}
      self.messages.insert(start, note)
    kept = note["content"].split("\n")[1:] + lines
    while kept and sum(len(k) + 1 for k in kept) > 1500:
      kept.pop(0)
    note["content"] = "\n".join(
        [REMOVED_NOTE + " What they did (oldest first):"] + kept
    )
    return True

  def clip_rest(self) -> bool:
    """Clips the tool results and notes that remain, read or not."""
    changed = False
    for m in self.messages[2:]:
      content = m.get("content")
      if not isinstance(content, str):
        continue
      limit = (
          600
          if m["role"] == "tool"
          else 2000 if m["role"] == "user" else 600
      )
      if len(content) > limit + 200:
        m["content"], changed = clip(content, limit), True
    return changed

  def clip_task(self) -> bool:
    """Clips the task statement itself: only when nothing else is left."""
    content = self.messages[1].get("content")
    if not isinstance(content, str):
      return False
    over = self.estimate_prompt_tokens() - PROMPT_CEILING
    keep = len(content) - over * 4 - 400
    if over <= 0 or keep < 2000:
      keep = max(2000, keep)
    if keep >= len(content):
      return False
    self.messages[1]["content"] = clip(content, keep)
    return True

  async def squeeze(self) -> None:
    """Hard guard: no request leaves over `PROMPT_CEILING` estimated tokens.

    In order, stopping as soon as the prompt fits: strip_hidden(); the oldest
    turns, one at a time, keeping the newest; clip_rest(); the newest turn
    too; and last, with a log line of its own, the task statement.
    """
    def over() -> bool:
      return self.estimate_prompt_tokens() > PROMPT_CEILING

    if not PROMPT_CEILING or not over():
      return
    before, steps = self.estimate_prompt_tokens(), []
    if self.strip_hidden():
      steps.append("hidden reasoning and unreadable arguments cut")
    dropped = 0
    while over() and self.drop_round():
      dropped += 1
    if over() and self.clip_rest():
      steps.append("remaining results and notes clipped")
    while over() and self.drop_round(keep_last=False):
      dropped += 1
    if dropped:
      steps.append(f"{dropped} oldest turn(s) removed")
    if over() and self.clip_task():
      steps.append("THE TASK STATEMENT WAS CLIPPED")
      await self.session.log(
          "context: the task statement alone is over the ceiling; its middle"
          " was cut so the request can be sent"
      )
    self.prompt_tokens = self.estimate_prompt_tokens()
    await self.session.log(
        f"context: hard guard, about {before} -> {self.prompt_tokens} tokens"
        f" ({'; '.join(steps) or 'nothing could be cut'})"
    )

  def zip_places(self, text: str) -> list[str]:
    """Container paths where the zip the task statement names may belong."""
    found = []
    for match in ZIP_PATH.findall(text):
      if match not in found:
        found.append(match)
    if not found:
      return []
    target = next(
        (f for f in found if posixpath.basename(f) == "submission.zip"),
        found[0],
    )
    if target.startswith("~"):
      return []
    if target.startswith("/"):
      return [posixpath.normpath(target)]
    # a relative path is relative to the task's folder: where its task file
    # was read, or a folder the task statement names
    bases = [posixpath.dirname(p) for p in self.pinned]
    for path in ABS_PATH.findall(text):
      path = path.rstrip(".")  # the full stop of a sentence
      bases.append(path)
      bases.append(posixpath.dirname(path))
    bases.append(self.session.workdir)
    zips = []
    for base in bases:
      where = posixpath.normpath(posixpath.join(base, target))
      if base and where not in zips:
        zips.append(where)
    return zips

  async def ledger(self) -> dict[str, Any] | None:
    """Looks at the deliverables in the task container.

    Returns:
      `files` (name, size, gaps, note) and `missing` (names the task statement
      gives that exist nowhere), or None when there is nothing to look at or
      the look failed. Never raises.
    """
    try:
      text = self.task_text()
      names = []
      for match in NAMED_FILE.findall(text):
        if match not in names and match not in self.pinned:
          names.append(match)
      zips = self.zip_places(text)
      dirs = [posixpath.dirname(z) for z in zips]
      dirs += [
          posixpath.dirname(p)
          for p in self.written
          if not p.lower().endswith(SCRIPT_SUFFIXES)
      ]
      if not dirs or not (names or self.written):
        return None
      roots = [posixpath.dirname(d) for d in dirs]
      roots += [posixpath.dirname(p) for p in self.pinned]
      roots = [r for r in dict.fromkeys(roots) if r.count("/") > 1]
      config = base64.b64encode(
          json.dumps({
              "names": names[:80], "dirs": dirs, "roots": roots,
              "deep": DEEP_LEDGER, "stubs": self.stubs,
          }).encode()
      ).decode()
      result = await self.session.exec(
          "python3 - <<'PLE_LEDGER_EOF'"
          + LEDGER_SCRIPT.replace("@CONFIG@", config)
          + "PLE_LEDGER_EOF",
          60,
      )
      lines = str(result.get("output", "")).strip().splitlines()
      state = json.loads(lines[-1]) if lines else None
      if not isinstance(state, dict) or "files" not in state:
        return None
      # with its own tools, or no output folder yet, a name alone proves nothing
      if self.mcp or not state.get("dirs"):
        state["missing"] = []
      return state
    except Exception as exc:  # pylint: disable=broad-except
      try:
        await self.session.log(
            f"ledger: failed ({type(exc).__name__}: {exc})"[:300]
        )
      except Exception:  # pylint: disable=broad-except
        pass
      return None

  @staticmethod
  def ledger_lines(state: dict[str, Any]) -> tuple[list[str], list[str]]:
    """The unfinished and the finished deliverables, one phrase each."""
    bad, good = [], []
    for name in state.get("missing") or []:
      bad.append(f"{name}: missing")
    for f in state.get("files") or []:
      what = [f["note"]] if f.get("note") else []
      if f.get("gaps"):
        what.insert(0, f"{f['gaps']} gap mark(s) such as TODO")
      if what:
        bad.append(f"{f['name']}: {'; '.join(what)}")
      else:
        good.append(f["name"])
    return bad, good

  async def ledger_note(self) -> str:
    """The state of the deliverables, to stand under the notes."""
    if not LEDGER_PUSHES:
      return ""
    state = await self.ledger()
    if not state:
      return ""
    bad, good = self.ledger_lines(state)
    if not (bad or good):
      return ""
    return (
        "\n\n[The deliverables now, read by the harness."
        + (f" To finish: {' | '.join(bad[:14])}." if bad else "")
        + (f" No gaps found in: {', '.join(good[:14])}." if good else "")
        + "]"
    )

  async def unfinished(self) -> str | None:
    """The message that sends an answer back, or None to accept it."""
    if not LEDGER_PUSHES or self.ledger_pushed >= LEDGER_PUSHES:
      return None
    left = self.session.time_left()
    if left is not None and left < max(
        3 * self.finish_margin, (self.total or 0) * 0.1
    ):
      return None
    wrong = await self.misnamed()
    if wrong:
      return wrong
    state = await self.ledger()
    bad, _ = self.ledger_lines(state) if state else ([], [])
    if not bad:
      return None
    seen = json.dumps(state, sort_keys=True)
    self.ledger_same = self.ledger_same + 1 if seen == self.ledger_last else 1
    self.ledger_last = seen
    if self.ledger_same > LEDGER_STALE:
      return None
    self.ledger_pushed += 1
    await self.session.log(
        f"ledger: sent back ({self.ledger_pushed}): {' | '.join(bad)[:400]}"
    )
    first = bad[(self.ledger_pushed - 1) % len(bad)].split(":")[0]
    return (
        "Not finished. The harness read your deliverables: "
        + " | ".join(bad[:14])
        + ". "
        + (f"{int(left // 60)} minutes are left. " if left is not None else "")
        + f"Work on {first} now: open the source files it depends on, compute"
        " the values with code, and write the whole file again without gap"
        " marks. Then do the next one. Where the documents do not settle a"
        " value, give your best engineering value and say in the report that"
        " it is an assumption."
    )

  async def keep_best(self) -> str:
    """Puts a fuller earlier version back where a template has replaced it.

    Returns:
      A note for the model, or "" when nothing was put back. Never raises.
    """
    try:
      text = self.task_text()
      pinned = {posixpath.basename(p) for p in self.pinned}
      names = [
          n
          for n in dict.fromkeys(posixpath.basename(m) for m in NAMED_FILE.findall(text))
          if n not in pinned and not n.lower().endswith(SCRIPT_SUFFIXES)
      ]
      hand_in = [posixpath.dirname(z) for z in self.zip_places(text)]
      others = [posixpath.dirname(p) for p in self.written] + [self.root]
      dirs = [d for d in dict.fromkeys(hand_in + others) if d]
      if not names or not hand_in:
        return ""
      config = base64.b64encode(
          json.dumps({"names": names[:80], "dirs": dirs[:40], "keep": KEEP_DIR}).encode()
      ).decode()
      result = await self.session.exec(
          "python3 - <<'PLE_KEEP_EOF'" + KEEP_SCRIPT.replace("@CONFIG@", config) + "PLE_KEEP_EOF", 60
      )
      lines = str(result.get("output", "")).strip().splitlines()
      back = json.loads(lines[-1]).get("back") if lines else None
      if not back:
        return ""
      await self.session.log(f"keep best: put back {', '.join(back)[:300]}")
      return KEEP_NOTE.format(names=", ".join(back[:12]))
    except Exception as exc:  # pylint: disable=broad-except
      try:
        await self.session.log(f"keep best: failed ({type(exc).__name__}: {exc})"[:300])
      except Exception:  # pylint: disable=broad-except
        pass
      return ""

  async def pack(self) -> str | None:
    """Builds the zip the task statement asks for, in the task container.

    Called when the run ends, whether with an answer, at the time limit or on
    an error. Does nothing when the task names no .zip. Never raises: a
    packing failure is logged and the run's own outcome stands.

    Returns:
      A one-line account of what was done, or None.
    """
    try:
      text = self.task_text()
      zips = self.zip_places(text)
      if not zips:
        return None
      target = posixpath.basename(zips[0])
      written = [
          p
          for p in self.written
          if not p.lower().endswith(SCRIPT_SUFFIXES)
          or posixpath.basename(p) in text
      ]
      config = base64.b64encode(
          json.dumps({"zips": zips[:40], "written": written}).encode()
      ).decode()
      result = await self.session.exec(
          "python3 - <<'PLE_PACK_EOF'"
          + PACK_SCRIPT.replace("@CONFIG@", config)
          + "PLE_PACK_EOF",
          120,
      )
      lines = str(result.get("output", "")).strip().splitlines()
      try:
        done = json.loads(lines[-1]) if lines else {}
      except ValueError:
        done = {}
      if not isinstance(done, dict) or "action" not in done:
        note = (
            f"pack: {target} was not built (exit"
            f" {result.get('exit_code')}: {' '.join(lines)[-300:]})"
        )
      elif done["action"] in ("no folder", "nothing to pack"):
        note = (
            f"pack: {target}: {done['action']}"
            f" ({done.get('zip') or zips[:3]})"
        )
      else:
        files = done.get("files") or []
        note = (
            f"pack: {done.get('zip')}: {len(files)} file(s),"
            f" {done['action']}: {', '.join(files[:15])}"
            + (
                f" (the model's zip held {len(done['had'])})"
                if done.get("had")
                else ""
            )
        )
      await self.session.log(note)
      return note
    except Exception as exc:  # pylint: disable=broad-except
      try:
        await self.session.log(
            f"pack: failed ({type(exc).__name__}: {exc})"[:400]
        )
      except Exception:  # pylint: disable=broad-except
        pass
      return None

  def gated(self, name: str) -> bool:
    """True if the skeleton rule refuses this call.

    Only bash and read_file are refused, only on a task without its own tools
    (there the deliverable may be made through them), and at most
    SKELETON_REFUSALS times, so a model that cannot comply is not stopped.
    """
    if self.stage and self.stage["name"]:
      if name == "bash" and self.stage.get("grace", 0) > 0:
        self.stage["grace"] -= 1
        return False
      return bool(
          STAGE_WRITE_BY
          and not self.wrote
          and not self.mcp
          and name in ("bash", "read_file")
          and self.calls_made > STAGE_WRITE_BY
          and self.refused < SKELETON_REFUSALS
      )
    return bool(
        SKELETON_BY_CALLS
        and not self.wrote
        and not self.mcp
        and name in ("bash", "read_file")
        and self.calls_made > SKELETON_BY_CALLS + SKELETON_GRACE
        and self.refused < SKELETON_REFUSALS
    )

  async def names_now(self, names: list[str]) -> dict[str, Any]:
    """Which of these file names exist, and what was made since the start."""
    config = base64.b64encode(json.dumps({"names": names[:60], "roots": [self.root, self.session.workdir]}).encode()).decode()
    script = f"python3 - '{config}' <<'PLE_NAMES_EOF'\n{NAMES_SCRIPT}\nPLE_NAMES_EOF"
    result = await self.session.exec(script, 90)
    lines = str(result.get("output", "")).strip().splitlines()
    return json.loads(lines[-1])

  async def misnamed(self) -> str | None:
    """The message when files the task names exist under no such name (DEEP_LEDGER).

    One wrong word in a file's name makes the whole work worth nothing, and
    neither the engineer nor the checker sees it (2 Jan: "Screening_Memo" for
    "Screen_Memo", certified as exact by both). Comparing strings is the
    harness's job. Never raises.
    """
    if not DEEP_LEDGER or not self.named or self.names_pushed >= 2:
      return None
    try:
      now = await self.names_now(self.named)
      gone = [n for n in self.named if n not in now["there"]]
      if not gone:
        return None
      fresh, near = [f for f in now["fresh"] if f not in self.named], {}
      for name in gone:
        close = difflib.get_close_matches(name, fresh, 1, 0.6)
        if close:
          near[name] = close[0]
      if self.mcp and not near and len(gone) == len(self.named):
        return None  # the work lives in an application, not in a file
      said = [f"`{n}`" + (f" (the nearest file you made is `{near[n]}`)" if n in near else "") for n in gone[:10]]
      self.names_pushed += 1
      await self.session.log(f"names: sent back: {'; '.join(said)[:400]}")
      return (
          "Not finished. The task statement names these files, and no file of that name exists: "
          + "; ".join(said)
          + ". Names are compared letter by letter. Save each deliverable under exactly the name the task gives, in the"
          " place it gives, check with ls, and then answer with your summary. If one of them is only mentioned and not"
          " asked for, leave it and say so."
      )
    except Exception as exc:  # pylint: disable=broad-except
      try:
        await self.session.log(f"names: failed ({type(exc).__name__}: {exc})"[:300])
      except Exception:  # pylint: disable=broad-except
        pass
      return None

  async def note_stubs(self) -> None:
    """Remembers the files that stand in an output folder before any work is done (DEEP_LEDGER). Never raises."""
    if not DEEP_LEDGER:
      return
    try:
      names = list(dict.fromkeys(BARE_FILE.findall(self.session.instruction)))
      if names:
        there = (await self.names_now(names))["there"]
        self.named = [n for n in names if n not in there][:40]
        await self.session.exec("touch /tmp/.ple-start", 20)
    except Exception:  # pylint: disable=broad-except
      self.named = []
    try:
      r = await self.session.exec(
          f"cd '{self.root}' && find . -type f -size -2000k"
          " \\( -path '*/output/*' -o -path '*/outputs/*' -o -path '*/submission/*' -o -path '*/deliverables/*' \\)"
          " -exec md5sum {} + | head -n 200", 60
      )
      for line in (r.get("output") or "").splitlines():
        digest, _, name = line.partition("  ")
        if re.fullmatch(r"[0-9a-f]{32}", digest) and name:
          self.stubs[posixpath.normpath(posixpath.join(self.root, name))] = digest
    except Exception:  # pylint: disable=broad-except
      pass

  async def look(self, path: str, page: int = 1, region: Any = None) -> str:
    """Queues a page of a PDF or an image file as a picture for the next turn.

    Args:
      path: File inside the task container.
      page: Page of a PDF, from 1.
      region: Left, top, right and bottom as fractions of the page.

    Returns:
      A line saying what the picture shows.
    """
    data = await self.session.read_file(self.path(path))
    try:
      url, what = await asyncio.to_thread(picture, data, int(page or 1), region)
    except Exception as exc:  # pylint: disable=broad-except
      return (
          f"error: {path} cannot be shown as a picture ({type(exc).__name__}:"
          f" {str(exc)[:200]}); look takes PDF and image files"
      )
    self.pictures.append((f"{path}, {what}", url))
    return f"{what}; the picture follows."

  @staticmethod
  def checked_lines(text: str) -> int:
    """Lines of a checklist: those that end in MET, NOT MET or NOT SHOWN."""
    return len(re.findall(r"^.*\b(?:MET|NOT SHOWN)\b[\s|*.`]*$", text or "", re.M))

  def show_pictures(self) -> None:
    """Adds the pictures asked for to the conversation, and takes the oldest ones out."""
    if self.pictures:
      content: list[dict[str, Any]] = []
      for name, url in self.pictures:
        content.append({"type": "text", "text": f"[picture: {name}]"})
        content.append({"type": "image_url", "image_url": {"url": url}})
      self.messages.append({"role": "user", "content": content})
      self.pictures = []
    count = sum(
        part.get("type") == "image_url"
        for m in self.messages
        if isinstance(m.get("content"), list)
        for part in m["content"]
    )
    if count > 2 * IMAGE_KEEP:
      self.drop_pictures(IMAGE_KEEP)

  def drop_pictures(self, keep: int) -> bool:
    """Replaces all but the newest `keep` pictures by a line of text."""
    dropped = False
    for m in reversed(self.messages):
      if m["role"] != "user" or not isinstance(m.get("content"), list):
        continue
      count = sum(part.get("type") == "image_url" for part in m["content"])
      if not count:
        continue
      if keep >= count:
        keep -= count
        continue
      keep, dropped = 0, True
      names = " ".join(part["text"] for part in m["content"] if part.get("type") == "text")
      m["content"] = f"{names} (taken out to save context; look again if you need it)"
    return dropped

  async def review(self, answer: str) -> str | None:
    """Has the finished work checked by a fresh conversation (REVIEWS).

    Args:
      answer: The engineer's closing summary.

    Returns:
      The findings as a message for the engineer, or None when there is
      nothing to send back. Never raises.
    """
    left = self.session.time_left()
    if self.reviews >= REVIEWS or self.reviewing:
      return None
    if left is not None and left < max(4 * self.finish_margin, (self.total or 0) * 0.15):
      return None
    self.reviews += 1
    state = await self.ledger()
    files = [f"{f['name']} ({f['size']} bytes)" for f in (state or {}).get("files") or []]
    kept = (self.messages, self.prompt_tokens, self.pages, list(self.written), self.absent, self.ended)
    deadline, final = self.session.deadline, self.session.final_message
    self.reviewing, self.pages, self.absent, self.pictures = 1, {}, [], []
    self.review_from = self.turns
    if left is not None:
      self.session.deadline = min(deadline, time.monotonic() + max(left * REVIEW_SHARE, 2 * self.finish_margin))
    self.review_compare = REVIEW_COMPARE.format(
        answer=clip(answer or "(none)", 6000), files=", ".join(files[:40]) or "(look for them)"
    )
    where = [d for d in (state or {}).get("dirs") or []] or sorted({posixpath.dirname(w) for w in self.written})
    self.messages = [
        {
            "role": "system",
            "content": REVIEW_SYSTEM.format(
                workdir=self.root, mcp=self.mcp_text, minutes=int((self.session.time_left() or 3600) / 60),
                look=", and look (a PDF page or an image as a picture)" if VISION else "",
            ),
        },
        {
            "role": "user",
            "content": self.session.instruction
            + REVIEW_BLIND.format(where=", ".join(where[:8]) or "the files the task asks for"),
        },
    ]
    await self.session.log(f"review {self.reviews}: started")
    alone = False
    try:
      findings = await self.loop()
      alone = self.reviewing == 1  # ended before it saw the files
    except Exception as exc:  # pylint: disable=broad-except
      await self.session.log(f"review: failed ({type(exc).__name__}: {exc})"[:300])
      findings = ""
    finally:
      (self.messages, self.prompt_tokens, self.pages, self.written, self.absent, self.ended) = kept
      self.session.deadline, self.session.final_message = deadline, final
      self.reviewing, self.pictures = 0, []
    findings = findings or ""
    if alone and findings.strip():
      await self.session.log(f"review {self.reviews}: own results only, handed over: {findings[:3000]}")
      return REVIEW_ALONE.format(findings=clip(findings, 12000))
    lines, bad = self.checked_lines(findings), len(re.findall(r"\bNOT (?:MET|SHOWN)\b", findings))
    accept = not bad and (lines > 3 or re.search(r"VERDICT:\W*ACCEPT", findings, re.I))
    await self.session.log(
        f"review {self.reviews}: {lines} lines, {bad} not met, {'accepted' if accept else 'sent back'}:"
        f" {findings[:3000]}"
    )
    if not findings.strip() or accept:
      return None
    return REVIEW_BACK.format(findings=clip(findings, 12000))

  async def finish(self, why: str) -> str:
    """Prompts the model for a final summary without tools when time is up.

    Args:
      why: Reason string prepended to the wrap-up prompt.

    Returns:
      The final summary text, falling back to `self.session.final_message`.
    """
    self.messages.append({
        "role": "user",
        "content": (
            f"{why} Stop now and answer with your own results so far: the"
            " governing documents and revisions, each number or choice with its"
            " source, and the points where the sources disagree."
            if self.reviewing == 1
            else f"{why} Stop now and answer with your verdict line and the"
            " findings you have checked so far."
            if self.reviewing
            else f"{why} Stop working now and answer with your final "
            "summary: what is missing or not verified, what you delivered,"
            " where, and the key results."
        ),
    })
    if PROMPT_CEILING:
      await self.squeeze()
    left = self.session.time_left()
    # the summary call gets taskbridge.time_share(left, 30) seconds, and at
    # least 5
    reserve = (
        0 if left is None else left - max(5, taskbridge.time_share(left, 30))
    )
    try:
      text = visible(
          (
              await self.complete(tool_choice="none", reserve=reserve, head="")
          ).text
      )
    except (CutOff, openai.OpenAIError, OutOfTime):
      text = ""
    return text or self.session.final_message

  async def connect_mcp(self) -> str:
    """Connects to the task's MCP servers and registers their tools.

    Exposes a small set of MCP tools directly as OpenAI functions; for larger
    tool sets, lists their names in the system prompt and exposes `mcp_find`
    and `mcp_call`.

    Returns:
      The system-prompt section describing the available MCP tools.
    """
    for spec in self.session.mcp_servers:
      server = MCPServer(self.session, spec)
      try:
        await server.start()
      except (taskbridge.TaskError, RuntimeError, ValueError) as exc:
        await self.session.log(f"MCP server {server.name} unavailable: {exc}")
        continue
      for t in server.tools:
        name = re.sub(r"[^A-Za-z0-9_-]", "_", f"{server.name}__{t['name']}")
        self.mcp[unique_name(name, self.mcp)] = (server, t)
      await self.session.log(
          f"MCP server {server.name}: {len(server.tools)} tools"
      )
    if not self.mcp:
      return ""
    functions = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": (t.get("description") or t["name"])[:1024],
                "parameters": (
                    {
                        k: v
                        for k, v in (t.get("inputSchema") or {}).items()
                        if k != "$schema"
                    }
                    or {"type": "object", "properties": {}}
                ),
            },
        }
        for name, (_, t) in self.mcp.items()
    ]
    if (
        len(json.dumps(functions)) <= DIRECT_MCP_CHARS
        and len(self.tools) + len(functions) <= MAX_TOOLS
    ):
      self.tools += functions
      return MCP_DIRECT
    self.tools += MCP_TOOLS
    servers: dict[str, list[str]] = {}
    for name, (server, _) in self.mcp.items():
      servers.setdefault(server.name, []).append(name)
    return MCP_CATALOG.format(
        catalog="\n".join(
            f"{s}: {', '.join(names)}" for s, names in servers.items()
        )
    )

  def find_mcp(self, query: str) -> str:
    """Finds MCP tools matching `query` and formats their schemas.

    Returns as many matching tool schemas as fit within `TOOL_RESULT_CHARS`
    (always at least one, without truncating any individual schema).

    Args:
      query: Tool name or search keywords.

    Returns:
      Formatted descriptions and JSON parameter schemas of matching tools.
    """
    words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]

    def score(item):
      name, (_, t) = item
      text = f"{name} {t.get('description') or ''}".lower()
      return (
          (query == name) * 100
          + sum(w in name.lower() for w in words) * 3
          + sum(w in text for w in words)
      )

    best = [
        item
        for item in sorted(self.mcp.items(), key=score, reverse=True)[:8]
        if score(item) > 0
    ]
    if not best:
      return (
          f"no tool matches {query!r}; the names are listed in the system"
          " prompt"
      )
    found = [
        f"{name}: {(t.get('description') or '')[:400]}\nparameters:"
        f" {json.dumps(t.get('inputSchema') or {})}"
        for name, (_, t) in best
    ]
    while len(found) > 1 and len("\n\n".join(found)) > TOOL_RESULT_CHARS:
      found.pop()
    return "\n\n".join(found)

  async def complete(
      self,
      tool_choice: str = "auto",
      reserve: float | None = None,
      head: str | None = None,
  ) -> Reply:
    """Streams one model completion with retries and context-limit recovery.

    Stops streaming `reserve` seconds before the task deadline. Automatically
    adapts token limit parameters, shrinks output ceilings, or compacts the
    conversation when the endpoint reports a context-length error.

    Args:
      tool_choice: OpenAI `tool_choice` value (`"auto"` or `"none"`).
      reserve: Seconds before the task deadline at which to cut off the call.
      head: Prefix text from a prior length-truncated reply, if continuing.

    Returns:
      The completed `Reply` object.

    Raises:
      OutOfTime: If a transient error occurs and there is not enough time left
        to wait and retry.
      CutOff: If the response is still streaming when `reserve` is reached.
      openai.APIError: If a non-retryable API error occurs or retries are
        exhausted.
      StreamCut: If every stream, retries included, ends without a finish
        reason.
    """
    reserve = self.finish_margin if reserve is None else reserve
    waits = iter(RETRY_WAITS)
    while True:
      try:
        reply = await self.stream(self.messages, tool_choice, reserve, head)
        if reply.finish is None:
          raise StreamCut("the stream ended without a finish reason")
        await self.record(reply)
        return reply
      except openai.APIStatusError as exc:
        if exc.status_code == 400 and await self.remedy(str(exc)):
          continue
        if not (exc.status_code in (408, 409, 429) or exc.status_code >= 500):
          raise
        failure = exc
      except StreamBadRequest as exc:
        if await self.remedy(str(exc)):
          continue
        raise
      # a connection error, a timeout, or a stream that errored or ended early
      except (openai.APIError, StreamCut) as exc:
        failure = exc
      wait = next(waits, None)
      if wait is None:
        raise failure
      left = self.session.time_left()
      if left is not None and left - wait < reserve:
        await self.session.log(
            f"model call failed ({str(failure)[:300]}); no time left to wait"
            f" {wait}s"
        )
        raise OutOfTime(str(failure)[:300]) from failure
      await self.session.log(
          f"model call failed ({str(failure)[:300]}); again in {wait}s"
      )
      await asyncio.sleep(wait)

  async def remedy(self, error: str) -> bool:
    """Adjusts request parameters for the next call after a bad request.

    Args:
      error: The error message returned by a 400 response or stream failure.

    Returns:
      True if the request parameters were adjusted and the call can be retried.
    """
    if CONTEXT_FULL.search(error):
      # The conversation does not fit. Try in this order:
      # 1. fewer output tokens, when the error shows that alone makes room
      #    (restored as the prompt shrinks);
      # 2. compact() what the model has already read;
      # 3. fewer output tokens anyway, when the error did not give the
      #    prompt's size;
      # 4. cut_unread(), the tool results the model has not read yet.
      sent, measured = self.max_output, self.learn_context(error)
      if (
          measured
          and self.room() >= MIN_OUTPUT
          and self.output_limit() < sent
      ):
        return True
      return bool(
          await self.compact(force=True)
          or (not measured and self.output_limit() < sent)
          or self.cut_unread()
          or self.shrink_turns()
          or self.strip_hidden()
          or self.drop_round()
      )
    if re.search(r"image|vision|multimodal|content type", error, re.I) and any(
        isinstance(m.get("content"), list) for m in self.messages
    ):
      # a model that takes no pictures: go on without them
      self.tools = [t for t in self.tools if t is not LOOK_TOOL]
      return self.drop_pictures(0)
    return (
        self.use_responses(error)
        or self.use_max_tokens(error)
        or self.drop_effort(error)
        or self.shrink_output(error)
    )

  def use_responses(self, error: str) -> bool:
    """Switches to the Responses API if a Chat Completions 400 points there.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if calls now go to the Responses API.
    """
    if self.responses or not RESPONSES_ONLY.search(error):
      return False
    self.responses = True
    return True

  def use_max_tokens(self, error: str) -> bool:
    """Switches to `max_tokens` if `error` rejects `max_completion_tokens`.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if the token limit parameter was switched to `max_tokens`.
    """
    if (
        self.token_limit != "max_completion_tokens"
        or "max_completion_tokens" not in error
        or not UNSUPPORTED.search(error)
    ):
      return False
    self.token_limit = "max_tokens"
    return True

  def drop_effort(self, error: str) -> bool:
    """Stops sending `reasoning_effort` once an endpoint refuses it.

    A model without reasoning, or a server that does not know the parameter,
    answers `400` naming it (`reasoning.effort` on the Responses API).

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if `reasoning_effort` was being sent and is now dropped.
    """
    if not self.effort or not re.search(r"reasoning[._]effort", error):
      return False
    self.effort = {}
    return True

  def shrink_output(self, error: str) -> bool:
    """Lowers `output_ceiling` when `error` indicates a smaller output limit.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if `output_ceiling` was reduced, else `False`.
    """
    if UNSUPPORTED.search(error):
      return False
    limit = re.search(r"(\d+)\s*\(exclusive\)", error)
    stated = re.search(
        r"at most (\d+)|(\d+), which is the maximum|maximum (?:allowed"
        r" )?(?:number of )?(?:output|"
        r"completion) tokens (?:is |of )?(\d+)",
        error,
        re.I,
    )
    if limit:
      new = int(limit.group(1)) - 1
    elif stated:
      new = int(next(g for g in stated.groups() if g))
    elif re.search(
        r"max_?(completion_)?tokens|maxOutputTokens|output tokens", error, re.I
    ):
      new = self.max_output // 2
    else:
      return False
    if new >= self.max_output or new < MIN_OUTPUT:
      return False
    self.output_ceiling = new
    return True

  def learn_context(self, error: str) -> bool:
    """Extracts context window and prompt token counts from `error`.

    Args:
      error: Error message string from a context-length `APIStatusError`.

    Returns:
      `True` if both `context_window` and `prompt_tokens` are now known.
    """
    window, prompt = WINDOW_RE.search(error), PROMPT_RE.search(error)
    if window:
      self.context_window = int(next(g for g in window.groups() if g))
    if prompt:
      self.prompt_tokens = int(next(g for g in prompt.groups() if g))
    return bool(prompt and self.context_window)

  def room(self) -> int | None:
    """Returns remaining output token capacity in the known context window.

    Returns:
      Available tokens beside the prompt, or `None` if the window size is
      unknown.
    """
    return (
        self.context_window - self.prompt_tokens - CONTEXT_MARGIN
        if self.context_window
        else None
    )

  def output_limit(self) -> int:
    """Computes the max output tokens to request on the next completion call.

    Returns:
      `output_ceiling`, clamped down to `room()` when known (never below
      `MIN_OUTPUT`).
    """
    room = self.room()
    return (
        self.output_ceiling
        if room is None
        else max(MIN_OUTPUT, min(self.output_ceiling, room))
    )

  def compact_at(self) -> int:
    """Returns the prompt token threshold at which to trigger compaction.

    Returns:
      `COMPACT_AT_TOKENS`, or a lower threshold when the known context window
      requires more room for output.
    """
    if not self.context_window:
      return COMPACT_AT_TOKENS
    room = min(self.output_ceiling, self.context_window // 2)
    return max(
        self.context_window // 4,
        min(COMPACT_AT_TOKENS, self.context_window - room - CONTEXT_MARGIN),
    )

  def estimate_prompt_tokens(self) -> int:
    """Estimates prompt token count at four JSON characters per token.

    Skips `output_items`, which repeat a Responses API turn's text and calls
    plus encrypted reasoning whose length does not track its token count.

    Returns:
      Estimated number of tokens in `self.messages`.
    """
    size = 0
    for m in self.messages:
      if isinstance(m.get("content"), list):  # pictures: their base64 text says nothing about their tokens
        size += sum(4 * IMAGE_TOKENS if part.get("type") == "image_url" else len(part.get("text", "")) for part in m["content"])
      else:
        size += len(json.dumps({k: v for k, v in m.items() if k != "output_items"}))
    return size // 4

  async def stream(
      self,
      messages: list[dict[str, Any]],
      tool_choice: str,
      reserve: float,
      head: str | None = None,
  ) -> Reply:
    """Streams a single chat completion call up to `reserve` seconds before end.

    If `head` is provided and the stream is cut off or cancelled, updates
    `self.session.final_message` with `visible(head + reply.text)`.

    Args:
      messages: Conversation message list to send.
      tool_choice: OpenAI `tool_choice` setting (`"auto"` or `"none"`).
      reserve: Seconds to hold back before the session deadline.
      head: Prefix text from an earlier truncated response, or `None`.

    Returns:
      The accumulated `Reply` instance.

    Raises:
      CutOff: If the stream times out at `left - reserve`.
      asyncio.CancelledError: If the task is cancelled during streaming.
    """
    left = self.session.time_left()
    self.max_output = self.output_limit()
    reply = Reply()

    async def read():
      if self.responses:
        await self.respond(reply, messages, tool_choice)
        return
      stream = await client.chat.completions.create(
          model=MODEL,
          messages=marked(messages),
          tools=self.tools,
          tool_choice=tool_choice,
          stream=True,
          stream_options={"include_usage": True},
          **self.effort,
          **{self.token_limit: self.max_output},
      )
      async for chunk in stream:
        reply.usage = chunk.usage or reply.usage
        if not chunk.choices:
          continue
        delta = chunk.choices[0].delta
        reply.finish = chunk.choices[0].finish_reason or reply.finish
        reply.text += delta.content or ""
        reply.reasoning += (
            getattr(delta, "reasoning_content", None)
            or getattr(delta, "reasoning", None)
            or ""
        )
        reply.extra = merged(reply.extra, extra_fields(delta, DELTA_FIELDS))
        for part in delta.tool_calls or []:
          reply.add_call(part)

    try:
      await asyncio.wait_for(read(), None if left is None else left - reserve)
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
      if head is not None:
        self.session.final_message = (
            visible(head + reply.text) or self.session.final_message
        )
      if isinstance(exc, asyncio.CancelledError):
        raise
      raise CutOff() from None
    except openai.APIError as exc:
      # the SDK raises an error sent inside a chat stream as an APIError
      said = {
          "message": getattr(exc, "message", None) or str(exc),
          "type": getattr(exc, "type", None),
          "code": getattr(exc, "code", None),
      }
      if isinstance(exc, openai.APIStatusError) or isinstance(
          stream_error(said), StreamCut
      ):
        raise
      raise StreamBadRequest(said["message"]) from exc
    for n, call in reply.calls.items():
      call["id"] = call["id"] or f"call_{n}_{len(self.messages)}"
      # some open models leak chat-template tokens into it
      call["name"] = call["name"].split("<|")[0].strip()
    return reply

  async def respond(
      self, reply: Reply, messages: list[dict[str, Any]], tool_choice: str
  ) -> None:
    """Streams a single Responses API call into `reply`.

    Keeps the conversation in Chat Completions format and converts it on each
    call via `response_input`. Because `store=False`, each response's output
    items (including encrypted reasoning) are saved and echoed back on
    subsequent turns. If the stream ends before `response.completed` or
    `response.incomplete`, `reply.finish` remains `None` so the call is retried.

    Args:
      reply: The `Reply` to populate as events arrive.
      messages: Conversation message list to send.
      tool_choice: `"auto"` or `"none"`.

    Raises:
      StreamCut: If the stream reports a transient error.
      StreamBadRequest: If the stream reports a non-retryable bad request.
    """
    effort = self.effort.get("reasoning_effort")
    stream = await client.responses.create(
        model=MODEL,
        input=response_input(messages),
        tools=[
            {"type": "function", **t["function"], "strict": False}
            for t in self.tools
        ],
        tool_choice=tool_choice,
        stream=True,
        store=False,
        include=["reasoning.encrypted_content"],
        max_output_tokens=self.max_output,
        **({"reasoning": {"effort": effort}} if effort else {}),
    )
    async for event in stream:
      kind = getattr(event, "type", "")
      if kind == "response.output_text.delta":
        reply.text += event.delta or ""
      elif kind in ("error", "response.failed"):
        raise stream_error(
            getattr(getattr(event, "response", None), "error", None) or event
        )
      elif kind in ("response.completed", "response.incomplete"):
        done = event.response
        items = [i.model_dump(exclude_none=True) for i in done.output or []]
        reply.extra = {"output_items": items}
        reply.text = "".join(
            part.get("text", "")
            for item in items
            if item.get("type") == "message"
            for part in item.get("content") or []
            if part.get("type") == "output_text"
        )
        for item in items:
          if item.get("type") == "function_call":
            reply.calls[len(reply.calls)] = {
                "id": item.get("call_id") or "",
                "name": item.get("name") or "",
                "arguments": item.get("arguments") or "",
                "extra": {},
                "function_extra": {},
            }
        reply.usage = chat_usage(done.usage)
        reason = getattr(done.incomplete_details, "reason", None)
        if kind == "response.completed":
          reply.finish = "tool_calls" if reply.calls else "stop"
        else:
          reply.finish = reason if reason == "content_filter" else "length"

  async def record(self, reply: Reply) -> None:
    """Updates `prompt_tokens` from `reply` and reports token usage.

    Args:
      reply: Completed `Reply` from `stream()`.
    """
    if reply.usage is None:
      self.prompt_tokens = self.estimate_prompt_tokens()
      return
    self.prompt_tokens = reply.usage.prompt_tokens or 0
    await self.report(reply)

  async def report(self, reply: Reply) -> None:
    """Reports token usage from `reply` to the evaluator session if present.

    Args:
      reply: Completed `Reply` whose `usage` should be reported.
    """
    usage = reply.usage
    if usage is None:
      return
    cached = (
        getattr(
            getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0
        )
        or 0
    )
    await self.session.usage(
        MODEL, usage.prompt_tokens or 0, usage.completion_tokens or 0, cached
    )

  async def run_tool(self, name: str, args: dict[str, Any]) -> str:
    """Dispatches a tool call by `name` and returns its clipped text output.

    Args:
      name: Tool function name (`bash`, `read_file`, `write_file`, `edit_file`,
        `mcp_find`, `mcp_call`, or a direct MCP tool name).
      args: Parsed tool arguments dictionary.

    Returns:
      The tool output or error string.
    """
    await self.session.log(f"{name} {json.dumps(args)[:400]}")
    try:
      if name == "mcp_call":
        name, args = str(args.get("tool", "")), args.get("arguments") or {}
        args = json.loads(args) if isinstance(args, str) else args
        if name not in self.mcp:
          return f"error: no tool named {name!r}; use mcp_find"
      if name in self.mcp:
        server, t = self.mcp[name]
        return clip(await server.call(t["name"], args))
      if name == "mcp_find":
        return self.find_mcp(str(args.get("query", "")))
      handler = {
          "bash": self.bash,
          "read_file": self.read_file,
          "write_file": self.write_file,
          "edit_file": self.edit_file,
          "note_fact": self.note_fact,
          "look": self.look,
      }.get(name)
      if self.reviewing and name in ("write_file", "edit_file"):
        where = self.path(str(args.get("path", "")))
        if not where.startswith("/tmp/"):
          return "refused: the checking engineer does not change the work; write your own scripts to /tmp"
      return (
          clip(await handler(**args))
          if handler
          else f"error: there is no tool named {name}"
      )
    except taskbridge.TaskError as exc:
      return f"error: {exc}"
    except (
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
      return f"error: {type(exc).__name__}: {exc}"

  def path(self, path: str) -> str:
    """Resolves `path` relative to `self.session.workdir` if not absolute.

    Args:
      path: Absolute or workdir-relative file path.

    Returns:
      The resolved container path string.
    """
    return (
        path
        if path.startswith("/")
        else posixpath.join(getattr(self, "root", None) or self.session.workdir, path)
    )

  async def bash(self, command: str, timeout_sec: int = 120) -> str:
    """Executes `command` with bash in the task container.

    Args:
      command: Shell command string to run.
      timeout_sec: Timeout in seconds, cut to end before the time kept for the
        final summary.

    Returns:
      Formatted exit code and command output string.
    """
    cap = int(self.session.limits.get("exec_timeout_sec") or 600)
    left = self.session.time_left()
    if left is not None:
      cap = min(cap, max(1, int(left - self.finish_margin)))
    root = getattr(self, "root", None)
    if root and root != self.session.workdir:
      command = f"cd '{root}' 2>/dev/null; " + command
    result = await self.session.exec(
        command, taskbridge.positive_int(timeout_sec, 120, cap)
    )
    note = " (timed out)" if result.get("timed_out") else ""
    return (
        "exit code"
        f" {result['exit_code']}{note}\n{result['output'] or '(no output)'}"
    )

  async def read_file(self, path: str) -> str:
    """Reads a UTF-8 text file from `path` in the task container.

    Args:
      path: File path inside the task container.

    Returns:
      Decoded file contents, or a notice if the file is binary or empty.
    """
    data = await self.session.read_file(self.path(path))
    if b"\0" in data[:8192]:
      return (
          f"{path} is a binary file ({len(data)} bytes); inspect it with bash"
          " (python3, unzip -l, ...)"
      )
    text = data.decode("utf-8", "replace")
    return self.pin(path, text) or self.part(path, text) or text or "(empty file)"

  def part(self, path: str, text: str) -> str:
    """The next part of a file longer than one tool result, or "" when the file fits (or parts are switched off)."""
    if not READ_PAGES or len(text) <= TOOL_RESULT_CHARS:
      return ""
    room = TOOL_RESULT_CHARS - 260 - len(path)
    if room < 1000:
      return ""
    parts, start = [], 0
    while start < len(text):
      end = min(len(text), start + room)
      if end < len(text):  # cut after a line end when there is one in the last fifth
        line = text.rfind("\n", start + room * 4 // 5, end)
        end = line + 1 if line > 0 else end
      parts.append((start, end))
      start = end
    key, mark = self.path(path), hash(text)
    seen, at = self.pages.get(key, (mark, 0))
    at = at if seen == mark and at < len(parts) else 0
    self.pages[key] = (mark, at + 1)
    start, end = parts[at]
    more = (
        f"; call read_file on it again for part {at + 2}"
        if at + 1 < len(parts)
        else "; this is the end of the file"
    )
    return (
        f"[{path}: part {at + 1} of {len(parts)}, characters {start + 1}-{end}"
        f" of {len(text)}{more}]\n{text[start:end]}"
    )

  async def write_file(
      self, path: str, content: str, append: bool = False
  ) -> str:
    """Writes or appends `content` to `path` in the task container.

    Args:
      path: Destination file path inside the task container.
      content: Text content to write.
      append: Whether to append to the file instead of overwriting.

    Returns:
      Confirmation string with the resulting file size in bytes.
    """
    size = await self.session.write_file(
        self.path(path), content, append=bool(append)
    )
    return f"{path} now holds {size} bytes"

  async def edit_file(
      self, path: str, old_text: str, new_text: str, replace_all: bool = False
  ) -> str:
    """Replaces `old_text` with `new_text` in `path` inside the task container.

    Args:
      path: Target file path inside the task container.
      old_text: Substring to search for.
      new_text: Replacement string.
      replace_all: Whether to replace all occurrences instead of requiring one.

    Returns:
      Confirmation string or an error message if `old_text` is missing or
      ambiguous.
    """
    text = (await self.session.read_file(self.path(path))).decode("utf-8")
    count = text.count(old_text) if old_text else 0
    if count == 0:
      return f"error: old_text was not found in {path}"
    if count > 1 and not replace_all:
      return (
          f"error: old_text occurs {count} times in {path}; add context to make"
          " it unique, or set replace_all"
      )
    await self.session.write_file(
        self.path(path),
        text.replace(old_text, new_text, -1 if replace_all else 1),
    )
    return f"replaced {count if replace_all else 1} occurrence(s) in {path}"

  def unread(self) -> list[dict[str, Any]]:
    """Returns tool result messages appended after the last assistant turn.

    Returns:
      List of unread `"tool"` role message dictionaries.
    """
    last = max(
        (n for n, m in enumerate(self.messages) if m["role"] == "assistant"),
        default=0,
    )
    return [m for m in self.messages[last:] if m["role"] == "tool"]

  async def compact(self, force: bool = False) -> bool:
    """Compacts conversation history without modifying unread tool results.

    First truncates older read tool outputs (keeping `KEEP_RECENT_RESULTS`
    unless `force` is `True`). If that is insufficient, summarizes older turns
    via a model call. Claude's thinking blocks stay on the kept turns: a block's
    signature does not depend on the turns before it, and Claude refuses a tool
    loop whose newest turn lost its block.

    Args:
      force: Whether compaction was triggered by a context-full error.

    Returns:
      `True` if any tool results were truncated or turns were summarized.
    """
    unread = {id(m) for m in self.unread()}
    results = [
        (n, m) for n, m in enumerate(self.messages) if m["role"] == "tool"
    ]
    # with `force`, the endpoint's own count of the prompt wins when it is
    # larger: the estimate can run low
    cuts, size = [], max(
        self.estimate_prompt_tokens(), self.prompt_tokens if force else 0
    )
    for n, m in results if force else results[:-KEEP_RECENT_RESULTS]:
      if force and self.context_window and size <= self.compact_at():
        break
      if len(m["content"]) > 600 and id(m) not in unread:
        size -= (len(m["content"]) - 400) // 4
        m["content"] = (
            m["content"][:400]
            + "\n[... removed to save context; run the tool again if needed"
            " ...]"
        )
        cuts.append(n)
    if cuts:
      await self.session.log(f"context: cut {len(cuts)} old tool results")
      self.prompt_tokens = self.estimate_prompt_tokens()
      # done if that was enough; a forced compaction with an unknown window
      # cannot tell, so it leaves the rest to the next error. (Stopping here
      # whenever a result was cut let a conversation that cuts one result a
      # turn grow without ever reaching the notes.)
      if self.prompt_tokens <= self.compact_at() or (
          force and not self.context_window
      ):
        return True
    cut = len(self.messages) - 6
    # the kept turns must not start with tool results whose call was replaced by
    # the notes
    while cut > 3 and self.messages[cut]["role"] == "tool":
      cut -= 1
    if cut < NOTES_MIN_TURNS:  # too few turns to be worth a notes call
      return bool(cuts)
    if NOTES_INPUT_CHARS:
      # the turns as a bounded transcript, so the notes call itself fits
      request = self.messages[:2] + [{
          "role": "user",
          "content": (
              self.transcript(self.messages[2:cut], NOTES_INPUT_CHARS)
              + "\n\n"
              + SUMMARY_PROMPT
              + " Keep the notes under 500 words."
          ),
      }]
    else:
      request = self.messages[:cut] + [
          {"role": "user", "content": SUMMARY_PROMPT}
      ]
    try:
      notes = await self.stream(request, "none", self.finish_margin)
    except (openai.APIError, StreamCut, asyncio.TimeoutError) as exc:
      await self.session.log(
          f"context: notes failed ({str(exc)[:200] or 'out of time'})"
      )
      return bool(cuts)
    await self.report(notes)
    if notes.finish is None:
      await self.session.log(
          "context: the notes were cut short, so the turns are kept"
      )
      return bool(cuts)
    text = visible(notes.text)
    if not text:
      await self.session.log(
          "context: the notes came back empty, so the turns are kept"
      )
      return bool(cuts)
    if NOTES_INPUT_CHARS and len(text) > NOTES_INPUT_CHARS // 3:
      text = clip(text, NOTES_INPUT_CHARS // 3)
    if notes.finish == "length":
      text += "\n[the notes were cut off at the output limit]"
    text += await self.ledger_note()
    self.messages = (
        self.messages[:2]
        + [{
            "role": "user",
            "content": (
                "Your notes on the work so far (earlier "
                "turns were removed to save context):\n"
                + text
            ),
        }]
        + self.messages[cut:]
    )
    await self.session.log(f"context: replaced {cut - 2} messages with notes")
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True

  @staticmethod
  def transcript(messages: list[dict[str, Any]], limit: int) -> str:
    """Renders `messages` as plain text of at most about `limit` characters.

    Earlier notes are kept whole; then the latest steps, each clipped, as many
    as fit. Reasoning is left out.

    Args:
      messages: The turns the notes will replace.
      limit: Characters the transcript may hold.

    Returns:
      The transcript, oldest first.
    """
    notes, steps = "", []
    for m in messages:
      content = m.get("content")
      if isinstance(content, list):
        content = " ".join(part.get("text", "") for part in content)
      elif not isinstance(content, str):
        content = json.dumps(content, default=str) if content else ""
      if m["role"] == "user" and content.startswith("Your notes on the work"):
        notes = clip(content, limit // 3)
        continue
      if m["role"] == "assistant":
        text = visible(content)
        calls = "; ".join(
            f"{f.get('name', '')}({clip(str(f.get('arguments', '')), 400)})"
            for f in (c.get("function") or {} for c in m.get("tool_calls") or [])
        )
        steps.append(
            "You: "
            + clip(text, 800)
            + (("\nCalled: " + calls) if calls else "")
        )
      elif m["role"] == "tool":
        steps.append("Result: " + clip(content, 900))
      else:
        steps.append("User: " + clip(content, 900))
    kept, size = [], len(notes)
    for step in reversed(steps):
      if size + len(step) > limit:
        break
      kept.append(step)
      size += len(step) + 2
    gone = len(steps) - len(kept)
    return "\n\n".join(
        ["Earlier turns, summarized for the notes:"]
        + ([notes] if notes else [])
        + ([f"[... {gone} earlier steps left out ...]"] if gone else [])
        + kept[::-1]
    )

  async def fit(self) -> None:
    """Compacts until the prompt is under `PROMPT_CEILING`, or nothing is left.

    Over a per-minute input token limit a request is refused however often it
    is retried, so it is not sent at that size.
    """
    for _ in range(6):
      size = self.estimate_prompt_tokens()
      if size <= PROMPT_CEILING:
        return
      await self.session.log(
          f"context: about {size} tokens, over the {PROMPT_CEILING} ceiling"
      )
      if not (
          await self.compact(force=True)
          or self.cut_unread()
          or self.shrink_turns()
      ):
        sizes: dict[str, int] = {}
        for m in self.messages:
          sizes[m["role"]] = sizes.get(m["role"], 0) + len(json.dumps(m)) // 4
        fields: dict[str, int] = {}
        for m in self.messages:
          if m["role"] == "assistant":
            for k, v in m.items():
              fields[k] = fields.get(k, 0) + len(json.dumps(v)) // 4
        await self.session.log(
            f"context: nothing left to cut ({sizes}; the agent's turns by"
            f" field: {fields})"
        )
        break
    await self.squeeze()

  def cut_unread(self) -> bool:
    """Truncates unread tool results as a last resort when context is full.

    Clips each unread tool output exceeding `2 * UNREAD_KEEP` to an equal share
    of the remaining context window (or halves it when the window size is
    unknown).

    Returns:
      `True` if at least one unread tool result was shortened, else `False`.
    """
    unread = [m for m in self.unread() if len(m["content"]) > 2 * UNREAD_KEEP]
    if not unread:
      return False
    share = None
    if self.context_window:
      rest = (
          self.estimate_prompt_tokens()
          - sum(len(m["content"]) for m in unread) // 4
      )
      share = (self.compact_at() - rest) * 4 // len(unread)
    for m in unread:
      size = len(m["content"])
      # a share within 100 characters of the size would barely shrink it
      keep = size // 2 if share is None or share >= size - 100 else share
      m["content"] = clip(m["content"], max(UNREAD_KEEP, keep))
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True


async def solve(session: taskbridge.Session) -> str:
  """Runs `Agent` on `session` and returns the final answer.

  Args:
    session: Active task session.

  Returns:
    The final summary string returned by the agent.
  """
  print(
      f"task: workdir {session.workdir}, model {MODEL},"
      f" {len(session.mcp_servers)} MCP server(s)",
      file=sys.stderr,
  )
  agent = Agent(session)
  try:
    return await agent.run()
  finally:
    if PACK_ZIP:
      await agent.pack()

