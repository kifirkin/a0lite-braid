import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / ".a0lite" / "plugins" / "braid" / "braid"


def load_identity(prompt_text="braid identity"):
    """Import the plugin's identity extension against a stand-in for a0lite's core.

    Returns what it registered as (target, extension) pairs, and the prompt names it asked for.
    """
    registered, asked = [], []

    def after(target):
        def register(extension):
            registered.append((target, extension))
            return extension

        return register

    def prompt(name):
        asked.append(name)
        return prompt_text

    core = types.ModuleType("core")
    extensions = types.ModuleType("core.extensions")
    extensions.after = after
    extensions.Call = object
    config = types.ModuleType("core.config")
    config.prompt = prompt
    core.extensions = extensions
    core.config = config

    names = ("core", "core.config", "core.extensions")
    saved = {name: sys.modules.get(name) for name in names}
    sys.modules.update({"core": core, "core.config": config, "core.extensions": extensions})
    try:
        spec = importlib.util.spec_from_file_location("braid_identity", PLUGIN / "extensions" / "identity.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        for name, previous in saved.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous
    return registered, asked


class PluginTest(unittest.TestCase):
    def test_plugin_json_names_the_plugin(self):
        meta = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["name"], "braid/braid")
        self.assertTrue(meta["title"])
        self.assertTrue(meta["version"])
        self.assertTrue(meta["a0lite"])

    def test_the_braid_prompt_is_not_empty(self):
        self.assertTrue((PLUGIN / "prompts" / "braid.md").read_text(encoding="utf-8").strip())


class IdentityTest(unittest.TestCase):
    def test_registers_the_braid_section(self):
        registered, asked = load_identity()
        self.assertEqual([target for target, _ in registered], ["extensions.agent.sections"])
        call = types.SimpleNamespace(result={"cwd": "kept"})
        registered[0][1](call)
        self.assertEqual(asked, ["braid"])
        self.assertEqual(call.result, {"cwd": "kept", "braid": "braid identity"})
