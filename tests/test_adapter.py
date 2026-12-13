import json
import re
from pathlib import Path

import jsonschema
import yaml

from mood import cli
from mood.config import Config

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "integration" / "opstend" / "adapter.yaml"


def adapter() -> dict[str, object]:
    found: dict[str, object] = yaml.safe_load(ADAPTER.read_text())
    return found


def test_follows_opstends_schema() -> None:
    schema = json.loads((ROOT / "integration" / "opstend" / "adapter.schema.json").read_text())
    jsonschema.validate(adapter(), schema)


def test_image_and_version_agree() -> None:
    found = adapter()
    services = found["services"]
    assert isinstance(services, list)
    assert services[0]["image"] == f"ghcr.io/grethel-labs/mood:{found['version']}"


def test_every_setting_is_a_variable_the_service_reads() -> None:
    source = (ROOT / "src" / "mood" / "config.py").read_text()
    known = set(re.findall(r'"(MOOD_[A-Z_]+)"', source))
    settings = adapter()["settings"]
    assert isinstance(settings, list)
    for setting in settings:
        assert setting["env"] in known, setting["name"]
    env = {s["env"]: str(s["default"]) for s in settings if s.get("default") is not None}
    Config.from_env(env)  # the defaults are valid


def test_every_action_runs_a_command_of_the_service() -> None:
    actions = adapter()["actions"]
    assert isinstance(actions, list)
    for action in actions:
        command = action["command"]
        assert command[0] == "mood"
        args = command[1:]
        if args and args[-1] == "--":
            args = [*args, "example-client"]
        parser = cli._parser()
        parser.parse_args(args)
