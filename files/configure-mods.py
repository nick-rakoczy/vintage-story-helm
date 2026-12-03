"""Install chart-managed mod JSON files before the game starts."""

import json
from pathlib import Path
import shutil
import sys


def merge(existing, overrides):
    """Recursively merge objects; explicit scalar, null, and array values win."""
    if isinstance(existing, dict) and isinstance(overrides, dict):
        result = existing.copy()
        for key, value in overrides.items():
            result[key] = merge(existing.get(key), value)
        return result
    return overrides


def configure(settings_path, data_path, merge_existing=True):
    settings = json.loads(Path(settings_path).read_text())
    root = Path(data_path) / "ModConfig"
    root.mkdir(parents=True, exist_ok=True)
    root = root.resolve()
    targets = []
    for name, value in settings.items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts or relative.suffix != ".json":
            raise ValueError(f"Invalid mod configuration filename: {name}")
        target = root / relative
        if not target.resolve().is_relative_to(root) or target.is_symlink():
            raise ValueError(f"Mod configuration escapes its directory: {name}")
        for suffix in (".backup", ".tmp"):
            if target.with_suffix(target.suffix + suffix).is_symlink():
                raise ValueError(f"Mod configuration auxiliary file is a symlink: {name}")
        if merge_existing and target.exists():
            value = merge(json.loads(target.read_text()), value)
        targets.append((target, json.dumps(value, indent=2, ensure_ascii=False) + "\n"))

    for target, content in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.read_text() == content:
            continue
        if target.exists():
            # Back up contents only: the volume may allow writes while denying
            # metadata changes on backups owned by the game server's UID.
            shutil.copyfile(target, target.with_suffix(target.suffix + ".backup"))
        temporary = target.with_suffix(target.suffix + ".tmp")
        try:
            temporary.write_text(content)
            if target.exists():
                temporary.chmod(target.stat().st_mode & 0o777)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    configure(sys.argv[1], sys.argv[2], sys.argv[3] == "true")
