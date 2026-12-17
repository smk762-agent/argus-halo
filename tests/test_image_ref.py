"""scripts/check-cloud-init.sh image_ref: a registry port is not a tag."""
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts/check-cloud-init.sh"


def split(image):
    text = SCRIPT.read_text()
    start = text.index("image_ref() {")
    fn = text[start:text.index("\n}\n", start) + 3]
    proc = subprocess.run(["bash", "-c", fn + '\nimage_ref "$1"', "bash", image],
                          check=True, capture_output=True, text=True)
    name, tag = proc.stdout.splitlines()
    return name, tag


def test_a_registry_port_without_a_tag_is_not_the_tag():
    # Way in: check-cloud-init.sh's pullability loop. `${ref%:*}` turned
    # registry.example:5000/app into repository registry.example and tag 5000/app.
    assert split("registry.example:5000/app") == ("registry.example:5000/app", "latest")
    assert split("registry.example:5000/app:1.2") == ("registry.example:5000/app", "1.2")
    assert split("ghcr.io/smk762/argus-lens:0.19.1") == ("ghcr.io/smk762/argus-lens", "0.19.1")
    assert split("caddy:2.11.9") == ("caddy", "2.11.9")
    assert split("prom/node-exporter:v1.13.1") == ("prom/node-exporter", "v1.13.1")
    assert split("nginx") == ("nginx", "latest")
    assert split("ghcr.io/a/b@sha256:abc") == ("ghcr.io/a/b", "sha256:abc")
