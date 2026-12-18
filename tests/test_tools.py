"""
Verify exact native-tool pins and repository-local installer boundaries without remote setup.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

from scripts import env
from scripts.tools import lint_terraform, load, main, terraform, terraform_directories

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("value", ["latest", "1.16", "v1.16.6", "1.16.6;false"])
def test_terraform_pin_requires_an_exact_stable_version(tmp_path: Path, value: str) -> None:
    """
    Refuse ambiguous or executable-like installer version inputs.

    Args:
        tmp_path (Path): Isolated declaration root.
        value (str): Invalid Terraform version candidate.

    Returns:
        None: The declaration fails before invoking a tool.
    """
    (tmp_path / ".config").mkdir()
    values = json.loads((ROOT / ".config/native-tools.json").read_text())
    values["terraform"] = value
    (tmp_path / ".config/native-tools.json").write_text(json.dumps(values))
    with pytest.raises(ValueError, match="explicit stable"):
        load(tmp_path)


def test_terraform_sources_match_the_single_pin() -> None:
    """
    Keep canonical modules and generated workload roots on the declared release.

    Returns:
        None: Every owned Terraform root agrees with native-tools.json.
    """
    pin = load(ROOT).terraform
    paths = [path for path in (ROOT / "terraform").rglob("versions.tf") if ".terraform" not in path.parts]
    assert paths
    for path in paths:
        assert re.search(r'required_version\s*=\s*"= ' + re.escape(pin) + '"', path.read_text()), path


def test_terraform_setup_confines_installer_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Keep user configuration and shared environment intact while configuring the owned tools.

    Args:
        tmp_path (Path): Isolated checkout and synthetic user configuration root.
        monkeypatch (pytest.MonkeyPatch): Scoped process and central-input adapters.

    Returns:
        None: Install, fallback, metadata and output paths remain within the checkout.
    """
    root = tmp_path / "checkout"
    external = tmp_path / "existing-user"
    external.mkdir()
    marker = external / ".tfswitch.toml"
    marker.write_bytes(b'product="opentofu"\n')
    monkeypatch.setitem(env, "HOME", str(external))
    monkeypatch.setitem(env, "TF_VERSION", "0.0.0")
    monkeypatch.setitem(env, "TF_PRODUCT", "opentofu")
    monkeypatch.setitem(env, "TF_CLI_ARGS", "-unknown")
    monkeypatch.setitem(env, "FORCE_COLOR", "true")
    monkeypatch.setitem(env, "GOPRIVATE", "*")
    monkeypatch.setitem(env, "GOINSECURE", "*")
    before = dict(env)
    tools = load(ROOT)
    calls: list[tuple[list[str], float, dict[str, str]]] = []

    def run(arguments: list[str], timeout: float, child_environment: dict[str, str] | None = None) -> None:
        """
        Observe process boundaries without executing downloads or modifying user files.

        Args:
            arguments (list[str]): Selected executable and explicit arguments.
            timeout (float): Execution budget.
            child_environment (dict[str, str] | None): Explicit child snapshot.

        Returns:
            None: The invocation is retained for independent contract assertions.
        """
        assert child_environment is not None
        calls.append((list(arguments), timeout, dict(child_environment)))

    def metadata(arguments: list[str], *, env: dict[str, str], text: bool, timeout: int) -> str:
        """
        Confirm read-only version verification uses the isolated tool selection.

        Args:
            arguments (list[str]): Selected Terraform metadata command.
            env (dict[str, str]): Child configuration.
            text (bool): Select decoded output.
            timeout (int): Finite metadata budget.

        Returns:
            str: Synthetic valid metadata from the selected release.
        """
        assert arguments == [str(root / ".cache/tools/bin/terraform"), "version", "-json"]
        assert env["CHECKPOINT_DISABLE"] == "1"
        assert "TF_CLI_ARGS" not in env
        assert text and timeout == 15
        return json.dumps({"terraform_version": tools.terraform})

    monkeypatch.setattr("scripts.tools.run_tool", run)
    monkeypatch.setattr("scripts.tools.subprocess.check_output", metadata)
    assert terraform(root, tools) == root / ".cache/tools/bin/terraform"
    build, switch = calls
    assert build[0][-1] == "github.com/warrensbox/terraform-switcher@" + tools.tfswitch
    assert build[2]["GOSUMDB"] == "sum.golang.org"
    assert build[2]["GOPRIVATE"] == ""
    assert build[2]["GOINSECURE"] == ""
    assert build[2]["GOBIN"] == str(root / ".cache/tools/bin")
    assert build[2]["GOMODCACHE"] == str(root / ".cache/go/modules")
    assert switch[0][-1] == tools.terraform
    assert switch[0][switch[0].index("--bin") + 1] == str(root / ".cache/tools/bin/terraform")
    assert switch[0][switch[0].index("--install") + 1] == str(root / ".cache/tools")
    assert switch[2]["HOME"] == str(root / ".cache/tools/tfswitch-home")
    assert not any(key.startswith("TF_") for key in switch[2])
    assert "FORCE_COLOR" not in switch[2]
    assert all(0 < budget <= 600 for _, budget, _ in calls)
    assert marker.read_bytes() == b'product="opentofu"\n'
    assert env == before


def test_tool_outputs_include_the_installer_and_terraform_pins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """
    Export the same validated versions to JSON and GitHub without implicit installation.

    Args:
        tmp_path (Path): Provider command-file root.
        monkeypatch (pytest.MonkeyPatch): Scoped CLI arguments and central input mapping.
        capsys (pytest.CaptureFixture[str]): Separate JSON stdout from diagnostics.

    Returns:
        None: Both provider-facing representations agree with the canonical declaration.
    """
    output = tmp_path / "github-output"
    monkeypatch.setitem(env, "GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(sys, "argv", ["scripts.tools", "--github-output"])
    main()
    values = json.loads(capsys.readouterr().out)
    assert values["terraform"] == load(ROOT).terraform
    assert values["tfswitch"] == load(ROOT).tfswitch
    assert "terraform=" + values["terraform"] in output.read_text()


def test_terraform_inventory_excludes_downloads_and_nested_fixtures(tmp_path: Path) -> None:
    """
    Discover every maintained source root while retaining explicit fixture boundaries.

    Args:
        tmp_path (Path): Independent synthetic project tree.

    Returns:
        None: Owned modules and project roots appear once; downloaded and nested fixture inputs stay outside.
    """
    included = ("terraform/modules/a", "terraform/projects/example/platform", "tests/terraform")
    excluded = ("terraform/modules/a/.terraform/vendor", "tests/terraform/fixtures/example")
    for directory in included + excluded:
        path = tmp_path / directory
        path.mkdir(parents=True)
        (path / "main.tf").write_text("terraform {}\n")
    assert {path.relative_to(tmp_path).as_posix() for path in terraform_directories(tmp_path)} == set(included)


def test_tflint_checks_owned_roots_with_bundled_rules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Keep linter configuration and plugins local while excluding runtime variable values.

    Args:
        tmp_path (Path): Independent source and configuration root.
        monkeypatch (pytest.MonkeyPatch): Scoped process adapter and user input overrides.

    Returns:
        None: Every source root is checked without provider initialization or a caller-state mutation.
    """
    directory = tmp_path / "terraform/modules/example"
    directory.mkdir(parents=True)
    (directory / "main.tf").write_text("terraform {}\n")
    (tmp_path / ".config").mkdir()
    config = tmp_path / ".config/tflint.hcl"
    config.write_text('plugin "terraform" { enabled = true }\n')
    before = config.read_bytes()
    monkeypatch.setitem(env, "TF_VAR_credentials", "synthetic-protected-input")
    monkeypatch.setitem(env, "TFLINT_PLUGIN_DIR", str(tmp_path / "external-plugin-directory"))
    monkeypatch.setitem(env, "TFLINT_CONFIG_FILE", "foreign.hcl")
    calls: list[tuple[list[str], float, dict[str, str]]] = []

    def run(arguments: list[str], timeout: float, child_environment: dict[str, str] | None = None) -> None:
        """
        Retain source-only linter invocations without starting installers or plugin processes.

        Args:
            arguments (list[str]): Executable and explicit arguments.
            timeout (float): Finite execution budget.
            child_environment (dict[str, str] | None): Independent environment snapshot.

        Returns:
            None: The owned command is retained for boundary assertions.
        """
        assert child_environment is not None
        calls.append((list(arguments), timeout, dict(child_environment)))

    monkeypatch.setattr("scripts.tools.run_tool", run)
    lint_terraform(tmp_path, load(ROOT))
    build, check = calls
    assert build[0][-1] == "github.com/terraform-linters/tflint@" + load(ROOT).tflint
    assert check[0][check[0].index("--chdir") + 1] == str(directory)
    assert check[0][check[0].index("--config") + 1] == str(config)
    assert "--init" not in check[0] and "--fix" not in check[0]
    assert check[2]["TFLINT_PLUGIN_DIR"] == str(tmp_path / ".cache/tflint/plugins")
    assert "TF_VAR_credentials" not in check[2]
    assert env["TF_VAR_credentials"] == "synthetic-protected-input"
    assert config.read_bytes() == before


def test_tflint_refuses_an_empty_source_inventory(tmp_path: Path) -> None:
    """
    Reject a missing project boundary before starting a package install.

    Args:
        tmp_path (Path): Empty project fixture.

    Returns:
        None: Source discovery fails with an explicit domain diagnostic.
    """
    with pytest.raises(ValueError, match="at least one"):
        lint_terraform(tmp_path, load(ROOT))


def test_tflint_preserves_external_files_in_its_dedicated_plugin_directory(tmp_path: Path) -> None:
    """
    Refuse a manually installed ruleset instead of silently replacing the bundled semantics.

    Args:
        tmp_path (Path): Independent source and plugin-state fixture.

    Returns:
        None: The unexpected ruleset remains untouched and admission fails before installation.
    """
    directory = tmp_path / "terraform/modules/example"
    directory.mkdir(parents=True)
    (directory / "main.tf").write_text("terraform {}\n")
    plugins = tmp_path / ".cache/tflint/plugins"
    plugins.mkdir(parents=True)
    existing = plugins / "tflint-ruleset-terraform"
    existing.write_bytes(b"synthetic external ruleset")
    with pytest.raises(ValueError, match="dedicated plugin directory"):
        lint_terraform(tmp_path, load(ROOT))
    assert existing.read_bytes() == b"synthetic external ruleset"
