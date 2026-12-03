import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock


spec = importlib.util.spec_from_file_location(
    "configure_mods", Path(__file__).resolve().parents[1] / "files/configure-mods.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ModConfigurationTest(unittest.TestCase):
    def test_backup_does_not_require_metadata_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "ModConfig"
            config.mkdir()
            target = config / "example.json"
            target.write_text('{"rate": 1}')
            backup = config / "example.json.backup"
            backup.write_text("older backup")
            settings = root / "settings.json"
            settings.write_text('{"example.json": {"rate": 2}}')

            with mock.patch("os.utime", side_effect=PermissionError("Operation not permitted")):
                module.configure(settings, root)

            self.assertEqual(json.loads(target.read_text()), {"rate": 2})
            self.assertEqual(backup.read_text(), '{"rate": 1}')

    def test_create_merge_backup_and_preserve_unmanaged_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = root / "settings.json"
            settings.write_text(json.dumps({"example.json": {"enabled": True, "rate": 2}}))
            module.configure(settings, root)
            target = root / "ModConfig/example.json"
            self.assertEqual(json.loads(target.read_text()), {"enabled": True, "rate": 2})
            target.write_text('{"old": true}')
            target.chmod(0o640)
            unmanaged = root / "ModConfig/other.json"
            unmanaged.write_text("{}")
            module.configure(settings, root)
            backup = target.with_suffix(".json.backup")
            self.assertEqual(json.loads(target.read_text()), {"old": True, "enabled": True, "rate": 2})
            self.assertEqual(backup.read_text(), '{"old": true}')
            self.assertEqual(target.stat().st_mode & 0o777, 0o640)
            module.configure(settings, root)
            self.assertEqual(backup.read_text(), '{"old": true}')
            self.assertEqual(unmanaged.read_text(), "{}")
            settings.write_text("{}")
            module.configure(settings, root)
            self.assertTrue(target.exists())

    def test_recursive_merge_and_replacement_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "ModConfig").mkdir()
            target = root / "ModConfig/example.json"
            original = {"generated": 1, "nested": {"keep": 2, "change": 3}, "array": [1, 2], "nullable": 4}
            overrides = {"nested": {"change": 5}, "array": [3], "nullable": None}
            target.write_text(json.dumps(original))
            settings = root / "settings.json"
            settings.write_text(json.dumps({"example.json": overrides}))
            module.configure(settings, root)
            self.assertEqual(json.loads(target.read_text()), {
                "generated": 1, "nested": {"keep": 2, "change": 5}, "array": [3], "nullable": None,
            })
            module.configure(settings, root, merge_existing=False)
            self.assertEqual(json.loads(target.read_text()), overrides)

    def test_invalid_existing_json_is_preserved_in_merge_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "ModConfig").mkdir()
            target = root / "ModConfig/example.json"
            target.write_text("invalid json")
            settings = root / "settings.json"
            settings.write_text('{"example.json": {}}')
            with self.assertRaises(json.JSONDecodeError):
                module.configure(settings, root)
            self.assertEqual(target.read_text(), "invalid json")
            module.configure(settings, root, merge_existing=False)
            self.assertEqual(json.loads(target.read_text()), {})

    def test_nested_files_and_arrays(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Path(directory) / "settings.json"
            settings.write_text('{"example/options.json": [true, 2, "text"]}')
            module.configure(settings, directory)
            self.assertEqual(json.loads((Path(directory) / "ModConfig/example/options.json").read_text()), [True, 2, "text"])

    def test_rejects_traversal_and_symlinks_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "ModConfig"
            config.mkdir()
            (config / "linked.json").symlink_to(root / "outside.json")
            for name in ("../outside.json", "/outside.json", "file.txt", "linked.json"):
                with self.subTest(name=name):
                    settings = root / "settings.json"
                    settings.write_text(json.dumps({"valid.json": {}, name: {}}))
                    with self.assertRaises(ValueError):
                        module.configure(settings, root)
                    self.assertFalse((config / "valid.json").exists())


if __name__ == "__main__":
    unittest.main()
