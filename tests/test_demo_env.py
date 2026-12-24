"""The demo host's rendered .env holds a secret only when a service on that host reads it."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_every_secret_on_the_demo_host_has_a_consumer():
    variables = (ROOT / "modules/demo/variables.tf").read_text()
    blocks = re.findall(r'^variable "(\w+)" \{\n(.*?)^\}', variables, re.S | re.M)
    secret = {name for name, body in blocks if re.search(r"^\s*sensitive\s*=\s*true", body, re.M)}
    template = (ROOT / "modules/demo/cloud-init.yaml.tftpl").read_text()
    keys = {key for key, var in re.findall(r"^\s*([A-Z][A-Z0-9_]*)='?\$\{(\w+)\}", template, re.M) if var in secret}
    assert {"ARGUS_LENS_API_TOKEN", "TAPE_DUMP_URL"} <= keys, "the template is no longer read correctly"
    stack = "".join(p.read_text() for p in (ROOT / "stack/demo").iterdir() if p.is_file())
    assert sorted(k for k in keys if f"${{{k}" not in stack and f"${k}" not in stack) == []


def test_no_store_credential_reaches_the_demo_host():
    template = (ROOT / "modules/demo/cloud-init.yaml.tftpl").read_text()
    assert not re.search(r"^\s*CORTEX_\w+=", template, re.M)
