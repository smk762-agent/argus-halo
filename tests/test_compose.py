"""stack/demo/compose.yaml and stack/core/compose.yaml, read as text.

No PyYAML: the validator's environment does not have it, and these assertions
are string checks on the lines compose interpolates.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _text(rel):
    return (REPO / rel).read_text()


def listen_addresses(text):
    """Every --web.listen-address value outside a comment."""
    code = "\n".join(line.split("#", 1)[0] for line in text.splitlines())
    return re.findall(r"--web\.listen-address[= ]\s*[\"']?((?:\$\{[^}]*\}|[^\s\"'])+)", code)


def test_listen_addresses_are_read_from_code_not_comments():
    text = '# "--web.listen-address=10.0.1.20:9100"\n      - "--web.listen-address=0.0.0.0:9100"\n'
    assert listen_addresses(text) == ["0.0.0.0:9100"]


def test_a_quoted_listen_address_is_read():
    assert listen_addresses('- --web.listen-address="0.0.0.0:9100"') == ["0.0.0.0:9100"]
    assert listen_addresses("- --web.listen-address '0.0.0.0:9100'") == ["0.0.0.0:9100"]


def test_demo_node_exporter_binds_the_private_address():
    assert listen_addresses(_text("stack/demo/compose.yaml")) == ["10.0.1.20:9100"]
    assert 'demo_private_ip = "10.0.1.20"' in _text("main.tf")


def test_core_node_exporter_binds_its_private_address():
    assert listen_addresses(_text("stack/core/compose.yaml")) == [
        "${PRIVATE_IP:?PRIVATE_IP must be set}:9100"]


def test_core_refuses_to_start_without_a_private_address():
    # An unset ${PRIVATE_IP} leaves ":5432:5432", which publishes on every interface.
    code = "\n".join(line.split("#", 1)[0] for line in _text("stack/core/compose.yaml").splitlines())
    uses = re.findall(r"\$\{?PRIVATE_IP[^}]*\}?", code)
    assert len(uses) == 5  # postgres, qdrant, minio, prometheus, node-exporter
    assert all(use.startswith("${PRIVATE_IP:?") for use in uses), uses


def test_forge_does_not_enable_cors():
    command = next(line for line in _text("stack/demo/compose.yaml").splitlines()
                   if "argus-forge" in line and line.strip().startswith("command:"))
    assert "--cors" not in command
    assert '"--port", "8103"' in command


def test_browser_write_services_trust_the_demo_host():
    # Same-origin POSTs carry Origin: https://$DOMAIN. The suite's DNS-rebinding
    # guard allows that host only when it is listed; without it, /config (and
    # caption/scan) answer 403 to the demo's own frontend.
    text = _text("stack/demo/compose.yaml")
    assert "LENS_TRUSTED_HOSTS=${DOMAIN}" in text
    assert "CURATOR_TRUSTED_HOSTS=${DOMAIN}" in text
    assert "ARGUS_FORGE_TRUSTED_HOSTS=${DOMAIN}" in text


def test_proof_dirs_are_children_of_the_mount():
    text = _text("stack/demo/compose.yaml")
    assert "ARGUS_PROOF_REPORTS_DIR=${PROOF_HOME}/reports" in text
    assert "ARGUS_PROOF_EXPORTS_DIR=${PROOF_HOME}/exports" in text
    assert "ARGUS_PROOF_RUNS_DIR=${PROOF_HOME}/runs" in text
    assert "/srv/argus/proof:${PROOF_HOME}:ro" in text


def test_postgres_healthcheck_probes_the_configured_user():
    # Pack pack-argus-halo-50759af218: a literal `-U argus` probes a role the
    # service may not have; $$ defers to the container's POSTGRES_USER.
    text = _text("stack/core/compose.yaml")
    assert "pg_isready -U argus" not in text
    assert 'pg_isready -U \\"$$POSTGRES_USER\\"' in text
    assert "- POSTGRES_USER=${POSTGRES_USER}" in text


def test_grafana_publishes_onto_the_port_it_listens_on():
    # Pack pack-argus-halo-ca7cdc8544: the container side of the mapping is the
    # variable Grafana listens on, not a second copy of the host port.
    text = _text("stack/core/compose.yaml")
    assert 'ports: ["${GRAFANA_PORT}:${GF_SERVER_HTTP_PORT}"]' in text
    assert "- GF_SERVER_HTTP_PORT=${GF_SERVER_HTTP_PORT}" in text
