# The evaluator starts this file (see submission.yaml). The agent itself is in harness.py.
"""Serves the agent in harness.py to the evaluator over taskbridge."""
import taskbridge
from harness import solve

if __name__ == "__main__":
  taskbridge.run(solve)
