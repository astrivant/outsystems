"""
Resolve declared native tooling and install public tools into the repository cache.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
from pathlib import Path

from attrs import frozen
from cattrs import Converter

from scripts import env
from scripts.processes import run_tool

LOGGER = logging.getLogger(__name__)


@frozen
class Tools:
    """
    Name the single source of native verification versions.

    Attributes:
        go (str): Explicit Go toolchain version used by the module package manager.
        helm (str): CRD renderer version.
        kubeconform (str): Native Kubernetes/Go-regex validator module version.
        terraform (str): Terraform CLI release shared by local setup and CI.
        tfswitch (str): Maintained Terraform installer module version.
        tflint (str): Bundled-language Terraform linter module version.

    """

    go: str
    helm: str
    kubeconform: str
    terraform: str
    tfswitch: str
    tflint: str


def load(root: Path) -> Tools:
    """
    Read the project-owned native tool versions at the command boundary.

    Args:
        root (Path): Existing checkout containing native-tools.json.

    Returns:
        Tools: Bounded semantic versions without implicit latest selection.

    Raises:
        ValueError: A declared tool version is malformed.
    """
    tools = Converter(forbid_extra_keys=True).structure(json.loads((root / ".config/native-tools.json").read_bytes()), Tools)
    if (
        not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", tools.go)
        or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tools.helm)
        or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tools.kubeconform)
        or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", tools.terraform)
        or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tools.tfswitch)
        or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tools.tflint)
    ):
        raise ValueError("Native tools require explicit stable semantic versions")
    return tools


def go_environment(root: Path, tools: Tools) -> dict[str, str]:
    """
    Copy the central process snapshot and bind public Go builds to owned caches.

    Args:
        root (Path): Existing checkout owning ignored build and module caches.
        tools (Tools): Validated toolchain and package versions.

    Returns:
        dict[str, str]: Independent child inputs with checksum verification enabled.
    """
    destination = root / ".cache/tools/bin"
    destination.mkdir(parents=True, exist_ok=True)
    return {
        **env,
        "GOBIN": str(destination),
        "GOMODCACHE": str(root / ".cache/go/modules"),
        "GOCACHE": str(root / ".cache/go/build"),
        "GOTOOLCHAIN": "go" + tools.go,
        "GOPROXY": "https://proxy.golang.org,direct",
        "GOSUMDB": "sum.golang.org",
        "GONOSUMDB": "",
        "GONOPROXY": "",
        "GOPRIVATE": "",
        "GOINSECURE": "",
    }


def kubeconform(root: Path, tools: Tools) -> Path:
    """
    Build the pinned public validator through Go's checksum-verified module installer.

    Args:
        root (Path): Existing checkout owning ignored build and module caches.
        tools (Tools): Exact toolchain and validator versions.

    Returns:
        Path: Freshly installed local validator executable.
    """
    LOGGER.info("Installing pinned native schema validator: version=%s toolchain=%s", tools.kubeconform, tools.go)
    child = go_environment(root, tools)
    run_tool(["go", "install", "-trimpath", "github.com/yannh/kubeconform/cmd/kubeconform@" + tools.kubeconform], 240, child)
    return Path(child["GOBIN"]) / "kubeconform"


def terraform(root: Path, tools: Tools) -> Path:
    """
    Install the exact Terraform release through an isolated maintained TFSwitch.

    Tool failures and timeouts propagate after the existing process owner cleans up.

    Args:
        root (Path): Existing checkout owning ignored native tool and installer state.
        tools (Tools): Validated Go, TFSwitch and Terraform versions.

    Returns:
        Path: Repository-local executable whose observed version matches the declared pin.

    Raises:
        ValueError: The installed executable reports a different or malformed version.
    """
    root = root.resolve()
    child = go_environment(root, tools)
    directory = Path(child["GOBIN"])
    installer = directory / "terraform-switcher"
    binary = directory / "terraform"
    LOGGER.info("Installing pinned Terraform selector: version=%s toolchain=%s", tools.tfswitch, tools.go)
    run_tool(
        [
            "go",
            "install",
            "-trimpath",
            "-ldflags=-X main.version=" + tools.tfswitch.removeprefix("v"),
            "github.com/warrensbox/terraform-switcher@" + tools.tfswitch,
        ],
        600,
        child,
    )
    # TFSwitch reads its home TOML before CLI overrides and has a home/bin fallback.
    # Its isolated process home contains both effects while parent configuration remains intact.
    local_home = root / ".cache/tools/tfswitch-home"
    local_home.mkdir(parents=True, exist_ok=True)
    settings = {key: value for key, value in env.items() if not key.startswith("TF_")}
    settings.pop("FORCE_COLOR", None)
    settings.update(HOME=str(local_home), CHECKPOINT_DISABLE="1", NO_COLOR="1")
    LOGGER.debug("Terraform selector state is confined to the repository-local tools cache")
    LOGGER.info("Installing pinned Terraform release in the repository cache: version=%s", tools.terraform)
    run_tool(
        [
            str(installer),
            "--bin",
            str(binary),
            "--install",
            str(root / ".cache/tools"),
            "--chdir",
            str(local_home),
            "--product",
            "terraform",
            "--http-timeout",
            "60",
            tools.terraform,
        ],
        300,
        settings,
    )
    # Read-only version metadata verifies the selected executable without initializing providers or state.
    metadata = json.loads(subprocess.check_output([str(binary), "version", "-json"], env=settings, text=True, timeout=15))
    if not isinstance(metadata, dict) or metadata.get("terraform_version") != tools.terraform:
        raise ValueError("The installed Terraform executable differs from the declared version")
    LOGGER.info("Repository-local Terraform accepted: version=%s", tools.terraform)
    return binary


def terraform_directories(root: Path) -> tuple[Path, ...]:
    """
    Discover owned Terraform modules and project roots while excluding downloaded content.

    Args:
        root (Path): Existing checkout containing maintained Terraform boundaries.

    Returns:
        tuple[Path, ...]: Stable directory order including the synthetic mock root when present.
    """
    directories = {
        source.parent
        for boundary in (root / "terraform/modules", root / "terraform/projects")
        for source in boundary.rglob("*.tf")
        if ".terraform" not in source.parts
    }
    fixture = root / "tests/terraform"
    if any(fixture.glob("*.tf")):
        directories.add(fixture)
    return tuple(sorted(directories))


def lint_terraform(root: Path, tools: Tools) -> None:
    """
    Install pinned TFLint and check owned roots using only its bundled language rules.

    Args:
        root (Path): Existing checkout with explicit source-only linter configuration.
        tools (Tools): Validated toolchain and TFLint version.

    Returns:
        None: Every maintained module and root passes the selected language rules.

    Raises:
        ValueError: Source roots are absent or the dedicated bundled-rule plugin directory contains external files.
    """
    root = root.resolve()
    directories = terraform_directories(root)
    if not directories:
        raise ValueError("Terraform lint requires at least one maintained source root")
    plugins = root / ".cache/tflint/plugins"
    plugins.mkdir(parents=True, exist_ok=True)
    if any(plugins.iterdir()):
        raise ValueError("Bundled-rule Terraform lint requires its dedicated plugin directory to be empty")
    child = go_environment(root, tools)
    LOGGER.info("Installing pinned Terraform language linter: version=%s", tools.tflint)
    run_tool(["go", "install", "-trimpath", "github.com/terraform-linters/tflint@" + tools.tflint], 600, child)
    # An explicit empty plugin directory prevents user-installed provider rules from joining this source gate.
    settings = {key: value for key, value in env.items() if not key.startswith("TF_VAR_")}
    settings.update(TFLINT_PLUGIN_DIR=str(plugins), TFLINT_LOG="debug" if LOGGER.isEnabledFor(logging.DEBUG) else "info")
    binary = Path(child["GOBIN"]) / "tflint"
    configuration = root / ".config/tflint.hcl"
    for directory in directories:
        LOGGER.info("Terraform language lint started: directory=%s", directory.relative_to(root))
        run_tool(
            [str(binary), "--chdir", str(directory), "--config", str(configuration), "--format", "compact", "--no-color"], 60, settings
        )
    LOGGER.info("Terraform language lint passed: roots=%s", len(directories))


def main() -> None:
    """
    Export validated public tool versions, optionally to the provider's command file.

    Returns:
        None: Versions reach stdout and an explicitly requested GitHub output file.
    """
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--github-output", action="store_true")
    parser.add_argument("--install-terraform", action="store_true", help="install pinned Terraform into .cache/tools/bin")
    parser.add_argument("--lint-terraform", action="store_true", help="check owned Terraform roots with pinned bundled TFLint rules")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format="%(levelname)s %(message)s")
    LOGGER.info("Native tool version lookup started")
    root = Path(__file__).resolve().parents[1]
    tools = load(root)
    values = Converter().unstructure(tools)
    LOGGER.debug("Native tool declaration accepted: names=%s", ",".join(sorted(values)))
    if args.install_terraform:
        terraform(root, tools)
    if args.lint_terraform:
        lint_terraform(root, tools)
    if args.github_output:
        command_file = env.get("GITHUB_OUTPUT")
        if not command_file:
            parser.error("--github-output requires the GitHub-provided GITHUB_OUTPUT file")
        with Path(command_file).open("a") as output:
            output.writelines(f"{key}={value}\n" for key, value in values.items())
    print(json.dumps(values, sort_keys=True))
    LOGGER.info("Native tool version lookup passed")


if __name__ == "__main__":
    main()
