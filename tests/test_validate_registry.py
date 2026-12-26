import json
import sys
import tempfile
import unittest
from pathlib import Path
import os
import shutil
import subprocess
from contextlib import redirect_stderr
from io import StringIO
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import validate_registry as registry


class ValidateRegistryTests(unittest.TestCase):
    def make_validator(self) -> registry.Validator:
        with (ROOT / "schemas" / "registry.schema.json").open(encoding="utf-8") as file:
            registry_schema = json.load(file)
        with (ROOT / "schemas" / "karnel-plugin.schema.json").open(encoding="utf-8") as file:
            manifest_schema = json.load(file)
        return registry.Validator(False, set(), registry_schema, manifest_schema)

    def test_load_json_accepts_unique_keys_at_every_object_depth(self) -> None:
        content = '{"top":1,"nested":{"child":2},"items":[{"first":3,"second":4}]}'
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "unique.json"
            path.write_text(content, encoding="utf-8")

            validator = self.make_validator()
            self.assertEqual(
                validator.load_json(path),
                {"top": 1, "nested": {"child": 2}, "items": [{"first": 3, "second": 4}]},
            )
            self.assertEqual(validator.errors, [])

    def test_load_json_rejects_duplicate_keys_at_every_object_depth(self) -> None:
        invalid_documents = {
            "top-level": '{"name":"first","name":"second"}',
            "nested": '{"nested":{"name":"first","name":"second"}}',
            "object-in-array": '{"items":[{"name":"first","name":"second"}]}',
        }
        with tempfile.TemporaryDirectory() as temporary:
            for label, content in invalid_documents.items():
                with self.subTest(label=label):
                    path = Path(temporary) / f"{label}.json"
                    path.write_text(content, encoding="utf-8")
                    validator = self.make_validator()
                    with patch.object(validator, "fail", wraps=validator.fail) as fail:
                        loaded = validator.load_json(path)

                    self.assertIsNone(loaded)
                    fail.assert_called_once()
                    self.assertEqual(len(validator.errors), 1)
                    self.assertIn("invalid JSON", validator.errors[0])
                    self.assertIn("duplicate object key", validator.errors[0])
                    self.assertNotIn("Traceback", validator.errors[0])

    def make_entry(self, path: str = "plugins/demo") -> dict[str, object]:
        return {
            "name": "demo",
            "repo": "ExampleOwner/example-plugin",
            "ref": "main",
            "path": path,
            "version": "1.0.0",
            "description": "Demo plugin",
            "commands": ["demo"],
            "minKarnelVersion": "4.13.0",
            "license": "MIT",
            "checksum": "sha256:" + "a" * 64,
        }

    def create_plugin(self, plugin_dir: Path) -> tuple[dict[str, object], dict[str, object]]:
        commands_dir = plugin_dir / "commands"
        commands_dir.mkdir(parents=True)
        (commands_dir / "demo.sh").write_text(
            "#!/usr/bin/env bash\ndemo_main() {\n  :\n}\n",
            encoding="utf-8",
        )
        (plugin_dir / "LICENSE").write_text("MIT License\n", encoding="utf-8")
        validator = self.make_validator()
        checksum = validator.payload_checksum(plugin_dir)
        self.assertIsNotNone(checksum)
        manifest: dict[str, object] = {
            "schemaVersion": 1,
            "name": "demo",
            "version": "1.0.0",
            "description": "Demo plugin",
            "commands": ["demo"],
            "minKarnelVersion": "4.13.0",
            "license": "MIT",
            "checksum": checksum,
            "capabilities": [],
        }
        (plugin_dir / "karnel-plugin.json").write_text(
            json.dumps(manifest, indent=2) + "\n",
            encoding="utf-8",
        )
        entry = {
            key: manifest[key]
            for key in (
                "name",
                "version",
                "description",
                "commands",
                "minKarnelVersion",
                "license",
                "checksum",
                "capabilities",
            )
        }
        return manifest, entry

    def run_main_with_local_commit(self, options: list[str]) -> tuple[int, str, list[list[str]]]:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            shutil.copytree(ROOT / "schemas", root / "schemas")
            _, entry = self.create_plugin(root / "plugins" / "demo")
            entry.update(
                {
                    "repo": "ExampleOwner/example-plugin",
                    "ref": "main",
                    "path": "plugins/demo",
                    "commit": "a" * 40,
                }
            )
            registry_path = root / "registry.json"
            registry_path.write_text(
                json.dumps(
                    {
                        "schemaVersion": 1,
                        "description": "Test registry",
                        "plugins": [entry],
                    }
                ),
                encoding="utf-8",
            )
            stderr = StringIO()
            with (
                patch.multiple(
                    registry,
                    ROOT=root,
                    REGISTRY_PATH=registry_path,
                    SCHEMA_PATHS=(
                        root / "schemas" / "registry.schema.json",
                        root / "schemas" / "karnel-plugin.schema.json",
                    ),
                ),
                patch.object(
                    sys,
                    "argv",
                    ["validate_registry.py", *options, "--local-repository", "ExampleOwner/example-plugin"],
                ),
                patch("subprocess.run", wraps=subprocess.run) as run,
                redirect_stderr(stderr),
            ):
                exit_code = registry.main()
            commands = [list(call.args[0]) for call in run.call_args_list]
            return exit_code, stderr.getvalue(), commands

    def test_local_main_entry_rejects_commit_without_resolving_head(self) -> None:
        exit_code, error_output, commands = self.run_main_with_local_commit([])

        self.assertEqual(exit_code, 1)
        self.assertIn("local entry at ref main must not define commit", error_output)
        self.assertFalse(any(command[0] == "git" for command in commands))

    def test_offline_local_repository_still_rejects_main_commit(self) -> None:
        exit_code, error_output, commands = self.run_main_with_local_commit(["--offline"])

        self.assertEqual(exit_code, 1)
        self.assertIn("local entry at ref main must not define commit", error_output)
        self.assertEqual(commands, [])

    def test_main_commit_pin_is_not_rejected_for_a_remote_repository(self) -> None:
        validator = self.make_validator()
        entry = self.make_entry()
        entry["commit"] = "a" * 40

        validator.validate_local_main_commit_pin([entry], "AnotherOwner/another-repository")

        self.assertEqual(validator.errors, [])

    def test_repository_identity_normalizes_https_ssh_case_and_git_suffix(self) -> None:
        forms = (
            "Korv-LabsOFC/karnel-plugins",
            "HTTPS://GITHUB.COM/korv-labsofc/KARNEL-PLUGINS.GIT/",
            "git@github.com:Korv-LabsOFC/karnel-plugins.git",
            "ssh://git@github.com/Korv-LabsOFC/karnel-plugins.git",
        )
        identities = {registry.normalize_repository_identity(value) for value in forms}
        self.assertEqual(identities, {("korv-labsofc", "karnel-plugins")})
        self.assertTrue(registry.repositories_match(forms[1], forms[0]))

    def test_repository_identity_rejects_query_and_explicit_port(self) -> None:
        for value in (
            "https://github.com/owner/repo?tab=readme",
            "https://github.com:443/owner/repo",
        ):
            with self.subTest(value=value):
                self.assertIsNone(registry.normalize_repository_identity(value))

    def test_repository_identity_requires_both_owner_and_repository(self) -> None:
        self.assertFalse(
            registry.repositories_match(
                "ForkOwner/karnel-plugins",
                "Korv-LabsOFC/karnel-plugins",
            )
        )
        self.assertFalse(
            registry.repositories_match(
                "Korv-LabsOFC/another-repository",
                "Korv-LabsOFC/karnel-plugins",
            )
        )
        self.assertIsNone(registry.normalize_repository_identity("https://example.com/owner/repo.git"))

    def test_canonical_owner_is_required_only_for_official_registry(self) -> None:
        official = self.make_validator()
        official.validate_official_repository_owner(
            [{"name": "karnel-hello", "repo": "Korv-LabsOFC/karnel-plugins"}],
            "https://github.com/Korv-LabsOFC/karnel-plugins.git",
        )
        self.assertEqual(official.errors, [])

        invalid_official = self.make_validator()
        invalid_official.validate_official_repository_owner(
            [{"name": "karnel-hello", "repo": "ForkOwner/karnel-plugins"}],
            "https://github.com/Korv-LabsOFC/karnel-plugins.git",
        )
        self.assertTrue(any("canonical repository" in error for error in invalid_official.errors))

        fork = self.make_validator()
        fork.validate_official_repository_owner(
            [{"name": "karnel-hello", "repo": "ForkOwner/karnel-plugins"}],
            "git@github.com:ForkOwner/karnel-plugins.git",
        )
        self.assertEqual(fork.errors, [])

    def test_registry_path_traversal_is_rejected(self) -> None:
        validator = self.make_validator()
        entry = self.make_entry("plugins/../../outside")
        self.assertIsNone(validator.validate_entry(entry, 0))
        self.assertTrue(any("path is invalid" in error for error in validator.errors))

    def test_payload_checksum_matches_and_detects_payload_changes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            plugin_dir = Path(temporary) / "plugin"
            plugin_dir.mkdir()
            _, entry = self.create_plugin(plugin_dir)

            valid = self.make_validator()
            valid.validate_manifest(plugin_dir, entry)
            self.assertEqual(valid.errors, [])

            command_path = plugin_dir / "commands" / "demo.sh"
            command_path.write_text(
                "#!/usr/bin/env bash\ndemo_main() {\n  printf '%s\\n' changed\n}\n",
                encoding="utf-8",
            )
            changed = self.make_validator()
            changed.validate_manifest(plugin_dir, entry)
            self.assertTrue(any("payload checksum does not match" in error for error in changed.errors))

    def test_karnel_hello_pin_resolves_tag_to_recorded_commit(self) -> None:
        pin_ref = "registry-pin-karnel-hello-9af3209"
        pin_commit = "9af3209120329790b86bfa17715e9b2be028aa85"
        with (ROOT / "registry.json").open(encoding="utf-8") as file:
            official_entry = next(
                entry for entry in json.load(file)["plugins"] if entry["name"] == "karnel-hello"
            )
        self.assertEqual(official_entry["repo"], "Korv-LabsOFC/karnel-plugins")
        self.assertEqual(official_entry["ref"], pin_ref)
        self.assertEqual(official_entry["commit"], pin_commit)
        self.assertEqual(official_entry["path"], "plugins/karnel-hello")

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            bare = root / "mirror.git"
            subprocess.run(
                ["git", "init", "--initial-branch=main", str(source)],
                check=True,
                capture_output=True,
                text=True,
            )
            plugin_dir = source / official_entry["path"]
            plugin_dir.parent.mkdir(parents=True)
            shutil.copytree(ROOT / official_entry["path"], plugin_dir)
            subprocess.run(
                ["git", "-C", str(source), "add", official_entry["path"]],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            git_identity = [
                "-c",
                "user.name=Karnel Test",
                "-c",
                "user.email=karnel-test@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "tag.gpgSign=false",
            ]
            subprocess.run(
                ["git", "-C", str(source), *git_identity, "commit", "-m", "fixture"],
                check=True,
                capture_output=True,
                text=True,
            )
            resolved_commit = subprocess.run(
                ["git", "-C", str(source), "rev-parse", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            subprocess.run(
                ["git", "-C", str(source), *git_identity, "tag", "-a", pin_ref, resolved_commit, "-m", "fixture pin"],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["git", "init", "--bare", str(bare)],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["git", "-C", str(source), "remote", "add", "origin", str(bare)],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["git", "-C", str(source), "push", "origin", "refs/heads/main", f"refs/tags/{pin_ref}"],
                check=True,
                capture_output=True,
                text=True,
            )

            resolution_entry = dict(official_entry)
            resolution_entry["repo"] = "ExampleOwner/example-plugin"
            resolution_entry["commit"] = resolved_commit
            remote_url = f"https://github.com/{resolution_entry['repo']}.git"
            git_url_config = f"url.{bare.as_uri()}.insteadOf"
            validator = self.make_validator()
            with patch.dict(
                os.environ,
                {
                    "GIT_CONFIG_COUNT": "1",
                    "GIT_CONFIG_KEY_0": git_url_config,
                    "GIT_CONFIG_VALUE_0": remote_url,
                    "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_CONFIG_SYSTEM": os.devnull,
                },
            ):
                validator.validate_remote_entry(resolution_entry)
            self.assertEqual(validator.errors, [])

            mismatched_entry = dict(resolution_entry)
            mismatched_entry["commit"] = "0" * 40
            mismatched = self.make_validator()
            with patch.dict(
                os.environ,
                {
                    "GIT_CONFIG_COUNT": "1",
                    "GIT_CONFIG_KEY_0": git_url_config,
                    "GIT_CONFIG_VALUE_0": remote_url,
                    "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_CONFIG_SYSTEM": os.devnull,
                },
            ):
                mismatched.validate_remote_entry(mismatched_entry)
            self.assertTrue(
                any("fetched commit does not match registry commit" in error for error in mismatched.errors)
            )

    def test_symbolic_links_in_plugin_payload_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plugin_dir = root / "plugin"
            plugin_dir.mkdir()
            external_file = root / "outside.txt"
            external_file.write_text("outside\n", encoding="utf-8")
            (plugin_dir / "linked.txt").symlink_to(external_file)

            validator = self.make_validator()
            validator.validate_plugin_symlinks(plugin_dir)
            self.assertTrue(any("symbolic links" in error for error in validator.errors))


if __name__ == "__main__":
    unittest.main()
