import importlib.util
import os
import sys


def test_the_worked_example_runs_and_its_cheat_is_caught():
    path = os.path.join(os.path.dirname(__file__), "..", "examples", "custom_strategy.py")
    spec = importlib.util.spec_from_file_location("custom_strategy", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    out = module.main(start="2022-01-03", end="2022-12-30", paths=30)
    assert out["honest"] == [] and out["cheat"]
    assert out["trials"] == 10 and out["card"]["n_trials"] == 10 and len(out["account"]) == 3
