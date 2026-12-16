"""stack/demo/compose.yaml and stack/core/compose.yaml, read as text.

No PyYAML: the validator's environment does not have it, and these assertions
are string checks on the lines compose interpolates.
"""
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _text(rel):
    return (REPO / rel).read_text()


def test_demo_node_exporter_binds_the_private_address():
    text = _text("stack/demo/compose.yaml")
    assert "--web.listen-address=:9100" not in text
    assert "--web.listen-address=10.0.1.20:9100" in text
    assert 'demo_private_ip = "10.0.1.20"' in _text("main.tf")


def test_core_node_exporter_binds_its_private_address():
    text = _text("stack/core/compose.yaml")
    assert "--web.listen-address=:9100" not in text
    assert "--web.listen-address=${PRIVATE_IP}:9100" in text


def test_forge_does_not_enable_cors():
    command = next(line for line in _text("stack/demo/compose.yaml").splitlines()
                   if "argus-forge" in line and line.strip().startswith("command:"))
    assert "--cors" not in command
    assert '"--port", "8103"' in command


def test_proof_dirs_are_children_of_the_mount():
    text = _text("stack/demo/compose.yaml")
    assert "ARGUS_PROOF_REPORTS_DIR=${PROOF_HOME}/reports" in text
    assert "ARGUS_PROOF_EXPORTS_DIR=${PROOF_HOME}/exports" in text
    assert "ARGUS_PROOF_RUNS_DIR=${PROOF_HOME}/runs" in text
    assert "/srv/argus/proof:${PROOF_HOME}:ro" in text
