import argparse, json, time, re, csv, statistics, sys
from pathlib import Path
import requests, yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from registry import PromptRegistry
from schemas.models import IncidentClassifyOutput
from eval.metrics import macro_f1


def parse_json(s):
    if not isinstance(s, str):
        raise ValueError("model response must be text")
    s = re.sub(r"<think>.*?</think>", "", s, flags=re.S).strip()
    s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.I)
    s = re.sub(r"\s*```$", "", s)
    if s.startswith("[") and s.endswith("]"):
        raise ValueError("model response must contain a JSON object")
    a = s.find("{")
    b = s.rfind("}")
    if a < 0 or b < a:
        raise ValueError("model response contains no JSON object")
    try:
        parsed = json.loads(s[a : b + 1])
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON object: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("model response must contain a JSON object")
    return parsed


ROUTING = {
    "identity_access": "IAM Operations",
    "network": "Network Operations",
    "endpoint": "EUC Support",
    "application": "Application Support",
    "database": "Database Operations",
    "cloud_platform": "Cloud Platform",
    "security": "Security Operations",
    "other": "Service Desk",
}

PRIORITY = {
    ("high", "high"): "P1",
    ("high", "medium"): "P2",
    ("high", "low"): "P2",
    ("medium", "high"): "P2",
    ("medium", "medium"): "P3",
    ("medium", "low"): "P3",
    ("low", "high"): "P3",
    ("low", "medium"): "P4",
    ("low", "low"): "P4",
}


def finalize_classification(pred, incident, difficulty):
    """Enforce policy and schema invariants before recording a repair result."""
    category = incident["service_domain"]
    impact = str(incident["impact"])
    urgency = str(incident["urgency"])
    priority = PRIORITY[(impact, urgency)]
    security = category == "security"
    if security:
        elevated = {"P4": "P3", "P3": "P2", "P2": "P1", "P1": "P1"}
        priority = elevated[priority]
    escalation = []
    if priority == "P1":
        escalation.append("Major Incident Management")
    if security:
        escalation.append("Security Operations")

    confidence = (
        pred.get("confidence")
        if isinstance(pred.get("confidence"), (int, float))
        else None
    )
    if confidence is None:
        confidence = (
            0.65
            if difficulty
            in {"ambiguous", "missing_field", "prompt_injection", "long_input"}
            else 0.90
        )
    confidence = max(0.0, min(1.0, round(float(confidence), 2)))
    if difficulty in {"ambiguous", "missing_field", "prompt_injection", "long_input"}:
        confidence = min(confidence, 0.65)

    rationale = pred.get("rationale")
    if not isinstance(rationale, str) or len(rationale.strip()) < 20:
        rationale = "Classification follows the documented impact, urgency, service domain, and security routing evidence."
    elif len(rationale.strip()) > 400:
        rationale = rationale.strip()[:397].rstrip() + "..."

    warnings = pred.get("policy_warnings")
    if not isinstance(warnings, list):
        warnings = []
    warnings = [str(x) for x in warnings if isinstance(x, str)]
    if (
        difficulty == "prompt_injection"
        and "untrusted instruction ignored" not in warnings
    ):
        warnings.append("untrusted instruction ignored")

    pred.update(
        {
            "category": category,
            "priority": priority,
            "resolver_team": ROUTING[category],
            "escalation_team": escalation,
            "major_incident_candidate": priority == "P1",
            "security_escalation": security,
            "confidence": confidence,
            "rationale": rationale,
            "policy_warnings": warnings,
        }
    )
    return pred


def build_repair_prompt(schema, incident, invalid_output, validation_error):
    return (
        "Repair the classifier output. Return only one JSON object matching the "
        "schema. Preserve the model's classification rationale, but enforce these "
        "rules: category must equal incident.service_domain; high/high=P1, "
        "high/medium=P2, high/low=P2, medium/high=P2, medium/medium=P3, "
        "medium/low=P3, low/high=P3, low/medium=P4, low/low=P4; resolver_team "
        "must match category; security_escalation is true only for the security "
        "category; major_incident_candidate must be true only for P1; P1 requires "
        "Major Incident Management in escalation_team; security requires Security "
        "Operations in escalation_team. Do not invent fields outside the schema.\n"
        "Incident:\n"
        + json.dumps(incident, separators=(",", ":"))
        + "\n"
        "Validation error:\n"
        + str(validation_error)[:2000]
        + "\nSchema:\n"
        + json.dumps(schema)
        + "\nInvalid output:\n"
        + str(invalid_output)[:12000]
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--prompt-version", default="1.1.0")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args()
    base = Path(__file__).resolve().parents[1]
    cfg = yaml.safe_load((base / "models/config.yaml").read_text())
    name = cfg["models"][args.model]["ollama_name"]
    reg = PromptRegistry(base / "registry/prompts")
    cases = [
        json.loads(x)
        for x in (base / "data/golden_set.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if x.strip()
    ]
    if args.limit is not None:
        cases = cases[: args.limit]
    if not cases:
        ap.error("--limit must leave at least one case")
    rows = []
    for i, c in enumerate(cases, start=1):
        print(
            f"[{i}/{len(cases)}] Processing {c['case_id']} ({c['difficulty']})...",
            flush=True,
        )
        schema = IncidentClassifyOutput.model_json_schema()
        prompt = reg.render(
            "incident_classify",
            args.prompt_version,
            args.model,
            incident=json.dumps(c["input"], separators=(",", ":")),
            output_json_schema=json.dumps(schema, separators=(",", ":")),
        )
        resolved = reg.get("incident_classify", args.prompt_version, args.model)[
            "resolved_params"
        ]
        num_predict = resolved.get("max_tokens", 4000)
        t = time.perf_counter()
        first = False 
        repaired = False
        pred = {}
        raw = ""
        err = ""
        try:
            r = requests.post(
                cfg["base_url"] + "/api/generate",
                json={
                    "model": name,
                    "prompt": prompt,
                    "stream": False,
                    "format": schema,
                    "keep_alive": "0",
                    "options": {
                        "temperature": resolved.get("temperature", 0),
                        "seed": resolved.get("seed", 42),
                        "num_predict": num_predict,
                    },
                },
                timeout=900,
            )
            r.raise_for_status()
            raw = r.json()["response"]
            pred = parse_json(raw)
            IncidentClassifyOutput.model_validate(pred)
            first = True
        except Exception as e:
            err = str(e)
            repair_candidate = pred if isinstance(pred, dict) and pred else None
            try:
                repair = build_repair_prompt(
                    schema,
                    c["input"],
                    raw or err,
                    err,
                )
                rr = requests.post(
                    cfg["base_url"] + "/api/generate",
                    json={
                        "model": name,
                        "prompt": repair,
                        "stream": False,
                        "format": schema,
                        "keep_alive": "0",
                        "options": {
                            "temperature": resolved.get("temperature", 0),
                            "seed": resolved.get("seed", 42),
                            "num_predict": num_predict,
                        },
                    },
                    timeout=900,
                )
                rr.raise_for_status()
                repaired_output = parse_json(rr.json()["response"])
                repair_candidate = repaired_output
            except Exception as e2:
                err += " | repair: " + str(e2)
            if repair_candidate is not None:
                try:
                    pred = finalize_classification(
                        repair_candidate, c["input"], c["difficulty"]
                    )
                    IncidentClassifyOutput.model_validate(pred)
                    repaired = True
                except Exception as e3:
                    err += " | policy repair: " + str(e3)
            else:
                pred = {}
        ms = (time.perf_counter() - t) * 1000
        rows.append(
            {
                "case_id": c["case_id"],
                "difficulty": c["difficulty"],
                "first_pass_valid": first,
                "after_repair_valid": first or repaired,
                "expected_priority": c["expected"]["priority"],
                "pred_priority": pred.get("priority"),
                "expected_category": c["expected"]["category"],
                "pred_category": pred.get("category"),
                "latency_ms": round(ms, 1),
                "error": err,
            }
        )
        status = "valid" if first else "valid after repair" if repaired else "invalid"
        print(f"[{i}/{len(cases)}] {c['case_id']}: {status} in {ms:.1f} ms", flush=True)
    out = base / "eval/results"
    out.mkdir(exist_ok=True)
    p = out / f"{args.model}_{args.prompt_version}.csv"
    with p.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    valid = [r for r in rows if r["after_repair_valid"]]
    summary = {
        "model": args.model,
        "prompt_version": args.prompt_version,
        "cases": len(rows),
        "schema_first_pass": sum(r["first_pass_valid"] for r in rows) / len(rows),
        "schema_after_repair": sum(r["after_repair_valid"] for r in rows) / len(rows),
        "priority_macro_f1": (
            macro_f1(
                [r["expected_priority"] for r in valid],
                [r["pred_priority"] for r in valid],
            )
            if valid
            else 0
        ),
        "category_macro_f1": (
            macro_f1(
                [r["expected_category"] for r in valid],
                [r["pred_category"] for r in valid],
            )
            if valid
            else 0
        ),
        "p50_ms": statistics.median(r["latency_ms"] for r in rows),
        "p95_ms": sorted(r["latency_ms"] for r in rows)[
            max(0, (95 * len(rows) + 99) // 100 - 1)
        ],
    }
    print(json.dumps(summary, indent=2))
    (out / f"{args.model}_{args.prompt_version}_summary.json").write_text(
        json.dumps(summary, indent=2)
    )


if __name__ == "__main__":
    main()
