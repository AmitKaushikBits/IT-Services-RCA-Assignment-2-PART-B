from pathlib import Path
import argparse, yaml

try:
    from transformers import AutoTokenizer
except ImportError:
    AutoTokenizer = None
ap = argparse.ArgumentParser()
ap.add_argument("--tokenizer", default="Qwen/Qwen2.5-1.5B-Instruct")
a = ap.parse_args()
total = 0
if AutoTokenizer:
    tok = AutoTokenizer.from_pretrained(a.tokenizer)
    count = lambda s: len(tok.encode(s))
else:
    print("transformers unavailable: reporting whitespace proxy, not submission proof")
    count = lambda s: len(s.split())
for p in sorted(Path("registry/prompts").glob("*.yaml")):
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    n = count(d["template"])
    total += n
    print(f"{p.name}: {n}")
print("TOTAL:", total)
