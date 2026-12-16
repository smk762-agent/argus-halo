"""The workflow settings that keep a secret or a deploy safe, read from the YAML.

.github/workflows/terraform.yml: the plan job runs a PR's own code with TF_API_TOKEN, so the token lives in the
terraform-plan environment (a reviewer approves each run), only on the steps that use it, and never for forks or
Dependabot. .github/workflows/pages.yml: a run that deploys nothing must not cancel one that does.
"""
import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
if not hasattr(yaml, "safe_load"):
    pytest.skip("PyYAML is required", allow_module_level=True)

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github/workflows"


def load(name):
    return yaml.safe_load((WORKFLOWS / name).read_text())


def test_the_plan_token_is_an_environment_secret_scoped_to_its_steps():
    job = load("terraform.yml")["jobs"]["plan"]
    assert job.get("environment") == "terraform-plan"
    assert "TF_API_TOKEN" not in str(job.get("env", {})), "a job-level env hands the token to every step"
    assert any("secrets.TF_API_TOKEN" in str(s) for s in job["steps"]), "the plan no longer reads TF_API_TOKEN"


def test_the_plan_never_runs_for_forks_or_dependabot():
    condition = re.sub(r"\s+", " ", load("terraform.yml")["jobs"]["plan"]["if"])
    assert "github.event.pull_request.head.repo.full_name == github.repository" in condition
    assert "github.event.pull_request.user.login != 'dependabot[bot]'" in condition


def test_no_other_job_reads_the_plan_token():
    for name, job in load("terraform.yml")["jobs"].items():
        if name != "plan":
            assert "TF_API_TOKEN" not in str(job), name


def test_a_pages_run_never_cancels_a_deploy_in_flight():
    doc = load("pages.yml")
    assert "concurrency" not in doc, "workflow-level concurrency cancels before the job can tell it has nothing to do"
    for name, job in doc["jobs"].items():
        group = job.get("concurrency")
        if group is not None:
            assert isinstance(group, dict) and group.get("cancel-in-progress") is False, name


def test_pages_checks_out_the_commit_it_was_triggered_for():
    doc = load("pages.yml")
    triggers = doc.get("on", doc.get(True))  # PyYAML reads a bare `on:` key as True
    assert "workflow_run" not in triggers
    assert "workflow_run" not in (WORKFLOWS / "pages.yml").read_text().split("jobs:", 1)[1]
