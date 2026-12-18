"""Contract tests with synthetic ZIPs; no licensed sources or Docker required."""

import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/o11/build-image.py"
SPEC = importlib.util.spec_from_file_location("o11_build", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class BundleTests(unittest.TestCase):
    """Exercise the offline build entry point and rejection paths."""

    def write_bundle(self, path, filenames):
        """Create a small local fixture and return its actual hash."""
        with ZipFile(path, "w") as bundle:
            for name in filenames:
                bundle.writestr(name, "fixture")
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def test_verified_bundle_uses_vendor_dockerfile(self):
        with tempfile.TemporaryDirectory() as scratch:
            bundle = Path(scratch) / "app.zip"
            sha = self.write_bundle(bundle, ["Dockerfile", "app/index.html"])
            with (
                patch.object(MODULE.subprocess, "check_output", return_value="windows") as info,
                patch.object(MODULE.subprocess, "run") as build,
            ):
                MODULE.build(bundle, sha, "o11-catalog:v1")
                info.assert_called_once()
                build.assert_called_once()
                command = build.call_args.args[0]
                self.assertIn("windows/amd64", command)
                self.assertIn(f"org.astrivant.o11.bundle.sha256={sha}", command)

    def test_reject_unverified_bundle_before_docker(self):
        with tempfile.TemporaryDirectory() as scratch:
            bundle = Path(scratch) / "app.zip"
            self.write_bundle(bundle, ["Dockerfile"])
            with patch.object(MODULE.subprocess, "check_output") as info:
                with self.assertRaisesRegex(ValueError, "mismatch"):
                    MODULE.build(bundle, "0" * 64, "o11-catalog:v1")
                info.assert_not_called()

    def test_reject_unsafe_zip_members(self):
        for unsafe in ("../escaped", "folder\\escaped", "C:/escaped", "bad:stream", "dir/NUL.txt", "path. /app"):
            with self.subTest(unsafe=unsafe), tempfile.TemporaryDirectory() as scratch:
                bundle = Path(scratch) / "app.zip"
                sha = self.write_bundle(bundle, ["Dockerfile", unsafe])
                with self.assertRaisesRegex(ValueError, "Unsafe"):
                    MODULE.build(bundle, sha, "o11-catalog:v1")

    def test_reject_ambiguous_case_and_layout(self):
        for names, expected in [
            (["Dockerfile", "dockerfile"], "duplicate"),
            (["nested/Dockerfile"], "bundle root"),
        ]:
            with self.subTest(names=names), tempfile.TemporaryDirectory() as scratch:
                bundle = Path(scratch) / "app.zip"
                sha = self.write_bundle(bundle, names)
                with self.assertRaisesRegex(ValueError, expected):
                    MODULE.build(bundle, sha, "o11-catalog:v1")


if __name__ == "__main__":
    unittest.main()
