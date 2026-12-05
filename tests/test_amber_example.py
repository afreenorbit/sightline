"""examples/amber_calls_siteparakh.py: an MCP client runs the wrong-floor chiller case end to end over stdio."""
import os
import subprocess
import sys

from sightline.config import ROOT


def test_orchestrator_example_runs_the_chiller_case_over_stdio(tmp_path):
    # an empty store, as on CI: nothing checked or extracted before this run
    env = dict(os.environ, OFFLINE="1", PRIVACY_PROVIDER="opencv", VAR_DIR=str(tmp_path))
    out = subprocess.run([sys.executable, "-m", "examples.amber_calls_siteparakh", "--local"], cwd=ROOT, env=env,
                         capture_output=True, text=True, timeout=180)
    assert out.returncode == 0, out.stderr[-2000:]
    text = out.stdout
    assert "offers 15 tools" in text
    assert "verdict FAIL" in text and "WRONG_PLACE (planned L4-PLANT, scanned L3-PLANT)" in text
    assert "DRAFT_AWAITING_CONFIRMATION" in text
    assert "FOUND_ELSEWHERE" in text
    assert "MOVE MATCHED to this check; status PENDING_CONFIRMATION" in text
