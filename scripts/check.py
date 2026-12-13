"""
Run reproducible source, chart and mocked infrastructure checks without cloud credentials.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

import yaml

from scripts.processes import run_tool
from scripts.schemas.discovery import read, resolve
from scripts.security import prepare as audit_requirements
from scripts.tools import kubeconform, load

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[1]


def check(stage: str, kubernetes_version: str | None = None, coverage: bool = False) -> None:
    """
    Execute the selected validation boundary with inherited, visible tool output.

    Tool failures propagate as CalledProcessError or TimeoutExpired after owned cleanup.

    Args:
        stage (str): Source, Helm property, Terraform mock, documentation or dependency-audit stage.
        kubernetes_version (str | None): One frozen GKE target, otherwise every selected minor.
        coverage (bool): Measure runtime lines during the source contract suite.

    Returns:
        None: Every selected tool returned success.

    Raises:
        ValueError: A dependency repository uses an unsupported transport.
    """
    LOGGER.info("Validation started: stage=%s", stage)
    if stage == "source":
        coverage_options: list[str] = []
        if coverage:
            (ROOT / ".cache/coverage").mkdir(parents=True, exist_ok=True)
            coverage_options = ["--cov", "--cov-report=json:.cache/coverage/coverage.json", "--cov-report=xml:.cache/coverage/coverage.xml"]
        run_tool(
            [sys.executable, "-m", "ruff", "check", "scripts", "tests", "pkg/outsystems", "pkg/outsystems-client/outsystems_client"], 60
        )
        run_tool(
            [
                sys.executable,
                "-m",
                "ruff",
                "format",
                "--check",
                "scripts",
                "tests",
                "pkg/outsystems",
                "pkg/outsystems-client/outsystems_client",
            ],
            60,
        )
        run_tool([sys.executable, "-m", "mypy", "scripts", "tests", "pkg/outsystems", "pkg/outsystems-client/outsystems_client"], 60)
        run_tool([sys.executable, "-m", "pydocstyle", "scripts", "tests", "pkg/outsystems", "pkg/outsystems-client/outsystems_client"], 60)
        run_tool(
            [
                str(Path(sys.executable).with_name("pydoclint")),
                "scripts",
                "tests",
                "pkg/outsystems",
                "pkg/outsystems-client/outsystems_client",
            ],
            60,
        )
        run_tool(
            [
                sys.executable,
                "-m",
                "pytest",
                "tests/test_processes.py",
                "tests/test_workflows.py",
                "tests/test_coverage.py",
                "tests/test_security.py",
                "tests/crds",
                "tests/schemas",
                "tests/runtime",
                "tests/backups",
                "tests/client",
                "tests/benchmark",
                "-q",
                *coverage_options,
            ],
            60,
        )
        run_tool([str(Path(sys.executable).with_name("shellcheck")), "tests/services/nginx/test-service.sh"], 60)
        run_tool([str(Path(sys.executable).with_name("shfmt")), "-d", "-i", "4", "tests/services/nginx/test-service.sh"], 60)
        run_tool([str(Path(sys.executable).with_name("actionlint"))], 60)
        run_tool(["npm", "run", "check:markdown"], 60)
        run_tool(["npm", "run", "lint"], 60)
        run_tool(["npm", "test"], 60)
    elif stage == "helm":
        # Bootstrap only chart-declared upstream indexes in a repository-owned cache.
        cache = ROOT / ".cache/helm"
        cache.mkdir(parents=True, exist_ok=True)
        repository_flags = ["--repository-config", str(cache / "chart-repositories.yaml"), "--repository-cache", str(cache / "indexes")]
        chart = yaml.safe_load((ROOT / "helm/outsystems/Chart.yaml").read_text())
        # This generated file contains only source-declared public repositories and no credentials.
        (cache / "chart-repositories.yaml").write_text(
            yaml.safe_dump(
                {
                    "apiVersion": "v1",
                    "repositories": [{"name": item["name"], "url": item["repository"]} for item in chart["dependencies"]],
                }
            )
        )
        for item in chart["dependencies"]:
            repository = item["repository"]
            if not isinstance(repository, str) or not repository.startswith("https://"):
                raise ValueError("Chart dependencies require HTTPS repository URLs")
            run_tool(["helm", "repo", "add", item["name"], repository, "--force-update", *repository_flags], 90)
        run_tool(["helm", "dependency", "build", "helm/outsystems", *repository_flags], 180)
        run_tool(["helm", "lint", "helm/outsystems", "--strict"], 60)
        run_tool(
            ["helm", "lint", "helm/outsystems-restore", "--strict", "-f", "helm/outsystems-restore/references/values-property-tests.yaml"],
            60,
        )
        kubeconform(ROOT, load(ROOT))
        manifest = read(ROOT, int(time.time())) if kubernetes_version else resolve(ROOT, int(time.time()))
        versions = [kubernetes_version] if kubernetes_version else [target.kubernetes for target in manifest.targets]
        if any(version not in {target.kubernetes for target in manifest.targets} for version in versions):
            raise ValueError("Requested Kubernetes version is outside the frozen GKE matrix")
        run_tool([sys.executable, "-m", "scripts.crds", "--kubernetes-version", versions[0], "--check-chart"], 180)
        run_tool([sys.executable, "-m", "scripts.observability", "--native"], 180)
        for version in versions:
            evidence = ROOT / ".cache/validation/helm" / version
            evidence.mkdir(parents=True, exist_ok=True)
            run_tool(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "tests/helm",
                    "-q",
                    "--kubernetes-version",
                    version,
                    "--junitxml",
                    str(evidence / "junit.xml"),
                ],
                240,
            )
    elif stage == "terraform":
        run_tool([sys.executable, "scripts/refresh-roots.py", "--check"], 30)
        run_tool(["terraform", "fmt", "-check", "-recursive", "terraform", "tests/terraform"], 60)
        for directory in [
            "terraform/modules/cluster",
            "terraform/modules/platform",
            "terraform/modules/backups",
            "terraform/projects/outsystems/cluster",
            "terraform/projects/outsystems/platform",
            "tests/terraform",
        ]:
            run_tool(["terraform", "-chdir=" + directory, "init", "-backend=false", "-lockfile=readonly", "-input=false"], 180)
            run_tool(["terraform", "-chdir=" + directory, "validate"], 60)
        run_tool(["terraform", "-chdir=tests/terraform", "test", "-no-color"], 180)
    elif stage == "security":
        (ROOT / ".cache/validation").mkdir(parents=True, exist_ok=True)
        run_tool(
            [
                sys.executable,
                "-m",
                "pip_audit",
                "--requirement",
                str(audit_requirements(ROOT)),
                "--no-deps",
                "--disable-pip",
                "--strict",
                "--format",
                "json",
                "--output",
                ".cache/validation/python-audit.json",
            ],
            180,
        )
        run_tool(["npm", "audit"], 120)
    else:
        run_tool([sys.executable, "scripts/documentation/update-contents.py", "--check"], 30)
        run_tool(["node", "scripts/documentation/check-chart.mjs"], 60)
    LOGGER.info("Validation passed: stage=%s", stage)


def main() -> None:
    """
    Parse one validation stage and enable bounded stderr diagnostics.

    Returns:
        None: The selected stage succeeded; failed tools preserve a nonzero exit.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["source", "helm", "terraform", "docs", "security"])
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--coverage", action="store_true", help="Measure Python runtime lines during source checks")
    parser.add_argument("--kubernetes-version", help="One target from the fresh frozen GKE schema matrix")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format="%(levelname)s %(message)s")
    if Path.cwd().resolve() != ROOT:
        parser.error("Run validation from the repository root")
    check(args.stage, args.kubernetes_version, args.coverage)


if __name__ == "__main__":
    main()
