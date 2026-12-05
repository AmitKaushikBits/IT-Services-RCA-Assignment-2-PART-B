from pathlib import Path
import yaml
from jinja2 import Environment, StrictUndefined
from importlib import import_module


class PromptRegistry:
    def __init__(self, path=None):
        self.path = Path(path or Path(__file__).parent / "prompts")
        self.entries = self._load()
        self._environment = Environment(undefined=StrictUndefined)

    def _load(self):
        out = {}
        for p in self.path.glob("*.yaml"):
            d = yaml.safe_load(p.read_text(encoding="utf-8"))
            out[(d["id"], d["version"])] = d
        return out

    def list(self):
        return sorted(self.entries)

    def get(self, prompt_id, version=None, model=None):
        versions = sorted([v for i, v in self.entries if i == prompt_id])
        if not versions:
            raise KeyError(prompt_id)
        d = dict(self.entries[(prompt_id, version or versions[-1])])
        d["resolved_params"] = {
            **d.get("default_params", {}),
            **d.get("model_variants", {}).get(model, {}),
        }
        return d

    def render(self, prompt_id, version=None, model=None, **variables):
        d = self.get(prompt_id, version, model)
        return self._environment.from_string(d["template"]).render(**variables)
