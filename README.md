# plumbline — an agent harness for Physical-Engineering's Last Exam

Entry for the Kaggle hackathon *Google – Agent Harness on Physical-Engineering's Last Exam* (PLE).
A plumb line is the oldest verification tool in construction; this harness is built around the
same idea: every deliverable gets checked against something independent before it is handed in.

## Layout

```
submission.yaml   how the evaluator installs and starts the harness, and which sponsored model it calls
serve.py          the entry point the evaluator starts
harness.py        the agent: tools, context control, ledger of the deliverables, second engineer
taskbridge.py     the kit's serve-protocol implementation (from google-research/ple, Apache-2.0)
requirements.txt  Python dependencies installed at build time
dev/              free-tier model proxy, the small-context profile, simulated runs (python3 dev/tests/sim_*.py)
artifacts/        outputs on the 29 public dev tasks, exported by the kit's eval/run.py
.github/          dev-set evaluation workflows (GitHub Actions)
```

## Running the dev set

Follow the kit's quick start in [google-research/ple](https://github.com/google-research/ple):

```bash
uv tool install harbor==0.20.0 --with websockets
git clone https://github.com/google-research/ple
cd ple
uv run python -m kit check ../ple-harness --env-file local.env
uv run python eval/run.py ../ple-harness --env-file local.env
```

`local.env` holds the model key, judge settings and `HF_TOKEN` and never enters this repository.
The GitHub Actions workflow in `.github/workflows/dev-eval.yml` runs the same steps on a runner,
one dev task per job, with keys taken from repository secrets.

## License

Apache-2.0. `taskbridge.py` and the starting point of `harness.py` are from the PLE competition kit,
Copyright 2026 Google LLC, Apache-2.0.
