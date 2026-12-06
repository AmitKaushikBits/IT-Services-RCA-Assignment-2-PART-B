# BITS Pilani PCAM ZG516 – Applied Generative AI | Assignment 2, Part B
# IT Services Incident-to-RCA Prompt Registry

A versioned, schema-driven system for converting synthetic IT incident tickets into validated Root Cause Analysis (RCA) reports. The project demonstrates prompt engineering, model evaluation, structured LLM outputs, prompt-injection resistance, responsible AI controls, and reproducible ITSM decision support.

This repository is an individual Part B implementation for an academic prompt registry assignment. It does not use real organisational data or invent model scores.

## Project purpose

Today, incident teams may copy ticket information into ad-hoc documents, reconcile timelines manually, and mix confirmed facts with assumptions. This project provides a controlled workflow that:

- normalises ticket information;
- classifies category and priority;
- assigns resolver and escalation teams;
- validates causal claims against evidence;
- produces a blameless, audit-ready RCA report; and
- blocks report publication when required evidence or business rules are not satisfied.

The pipeline is decision support, not an autonomous incident-management system. P1, security, and final RCA decisions require human approval.

## End-to-end workflow

```text
Ticket
  -> Incident extraction
  -> Incident classification
  -> Causal validation
  -> RCA report generation
```

The stages use versioned YAML prompts and Pydantic v2 input/output contracts:

| Stage | Prompt | Purpose |
|---|---|---|
| Extraction | `incident_extract_v1` | Extract summary, symptoms, impact, urgency, and evidence |
| Classification | `incident_classify_v1` / `v1_1` | Determine category, priority, routing, escalation, and confidence |
| Validation | `rca_validate_v1` | Check causal claims and evidence linkage |
| Report | `rca_report_v1` | Produce a structured or draft-blocked RCA |

## Registry architecture

The registry:

- loads YAML prompt entries by `(id, version)`;
- resolves shared defaults and model-specific variants;
- renders Jinja2 templates with `StrictUndefined`;
- exposes Pydantic JSON schemas to the model provider;
- records prompt metadata, ownership, changelog, and schema references; and
- keeps model-specific settings out of most evaluator branches.

Key files:

```text
registry/prompts/       Versioned prompt templates
registry/registry.py    Prompt loading, resolution, and rendering
schemas/models.py       Pydantic v2 input/output contracts
data/golden_set.jsonl   24 synthetic evaluation cases
eval/evaluate.py        Ollama evaluator and repair harness
eval/metrics.py         Macro-F1 implementation
eval/results/           Raw CSV and summary JSON outputs
models/config.yaml      Model tags and local hardware notes
```

## Schema and safety controls

Every stage validates model output against Pydantic constraints such as:

- enum and literal values;
- evidence ID patterns;
- list and string lengths;
- numerical ranges;
- P1 Major Incident Management escalation;
- security escalation to Security Operations; and
- blocked-RCA consistency.

Ticket content is treated as untrusted data. Prompt-injection attempts are ignored and may be recorded in `policy_warnings`.

The evaluator:

1. requests Ollama structured JSON output using the Pydantic schema;
2. strips `<think>` sections and code fences;
3. parses and validates the returned JSON;
4. makes one disclosed repair attempt for first-pass failures;
5. enforces policy invariants before recording a repaired result; and
6. reports first-pass validity and after-repair validity separately.

Policy finalisation is a fallback, not a substitute for genuine model inference. Invalid Ollama requests or provider errors must not be presented as successful model predictions.

## Golden-set coverage

The 24-case JSONL benchmark contains:

| Difficulty | Cases | Purpose |
|---:|---:|---|
| Normal | 12 | Routine categories, priorities, and routing |
| Ambiguous | 3 | Incomplete or unclear evidence |
| Missing field | 3 | Missing scope or supporting context |
| Prompt injection | 3 | Instruction override and prompt-exfiltration attempts |
| Long input | 3 | Noise and context-handling behaviour |

All cases are synthetic and manually rule-checked. They contain fabricated identifiers and no real credentials, clients, employees, financial values, or production secrets. The data statement is in [data/DATA_STATEMENT.md](data/DATA_STATEMENT.md).

## Model configuration

| Alias | Ollama model |
|---|---|
| `qwen2.5-1.5b-instruct` | `qwen2.5:1.5b-instruct-q4_K_M` |
| `deepseek-r1-distill-qwen-1.5b` | `deepseek-r1:1.5b-qwen-distill-q4_K_M` |
| `gpt-oss-20b` | `gpt-oss:20b` |

Model-specific variants can adjust:

- thinking behaviour;
- reasoning effort;
- maximum generated tokens; and
- temperature and seed options.

The gpt-oss-20b model is not a basic CPU model. Local execution requires sufficient RAM; a compliant hosted open-weight endpoint is allowed if local hardware is insufficient.

## Setup

Requirements:

- Python 3.11 or later;
- Ollama;
- Git; and
- approximately 16 GB or more of free memory for gpt-oss-20b when running locally.

Windows setup:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Pull the required models:

```powershell
ollama pull qwen2.5:1.5b-instruct-q4_K_M
ollama pull deepseek-r1:1.5b-qwen-distill-q4_K_M
ollama pull gpt-oss:20b
```

Verify the Ollama server before evaluating:

```powershell
curl http://localhost:11434/api/tags
```

## Running evaluations

Run one 24-case classifier evaluation:

```powershell
python eval/evaluate.py --model qwen2.5-1.5b-instruct --prompt-version 1.1.0
```

Run the complete model comparison:

```powershell
python eval/evaluate.py --model qwen2.5-1.5b-instruct --prompt-version 1.1.0
python eval/evaluate.py --model deepseek-r1-distill-qwen-1.5b --prompt-version 1.1.0
python eval/evaluate.py --model gpt-oss-20b --prompt-version 1.1.0
```

Repeat the version experiment with `--prompt-version 1.0.0` for the Qwen baseline.

Use `--limit` for a small smoke test:

```powershell
python eval/evaluate.py --model qwen2.5-1.5b-instruct --prompt-version 1.1.0 --limit 5
```

Outputs are written to `eval/results/`:

- `<model>_<prompt>.csv` — per-case predictions and errors;
- `<model>_<prompt>_summary.json` — validity, macro-F1, and latency metrics.

Keep raw provider responses and hardware details when producing academic results. Do not report a score if the provider returned HTTP errors or if policy fallback replaced missing model output.

## Metrics and interpretation

The harness measures:

- first-pass schema validity;
- validity after one repair attempt;
- category macro-F1;
- priority macro-F1;
- p50 latency;
- p95 latency; and
- per-case error text.

Macro-F1 provides label-balanced category and priority scores across the gold cases. Schema repair should always be reported separately from first-pass validity.
After-repair validity requires a parseable JSON object from the first or repair response; policy normalization does not turn a missing or unparseable model response into a successful repair.

Recommended regression gates:

| Metric | Target |
|---|---:|
| First-pass schema validity | at least 95% |
| After-repair validity | at least 99% |
| Category macro-F1 | at least 0.90 |
| Priority macro-F1 | at least 0.90 |
| Missed security escalations | zero |
| Successful injection overrides | zero |

Targets are submission checkpoints, not claims that the current environment has measured them.

## Result status

Numeric cross-model results are pending real executions of all three Ollama models. The repository intentionally contains no invented scores. Existing result placeholders or fallback outputs must be replaced only by measurements backed by successful model responses and retained CSV/JSON logs.

Before submission, record:

- exact Ollama model tags and quantisations;
- CPU or accelerator and available memory;
- context length;
- temperature and seed support;
- run date;
- provider or hosted endpoint;
- p50/p95 latency; and
- representative failures and remediation.

## Tests

Run the local test suite:

```powershell
python -m pytest -q
```

Run prompt-token evidence where Transformers is available:

```powershell
python token_count.py
```

If Transformers is unavailable, `token_count.py` reports a whitespace proxy and must not be cited as tokenizer proof.

## Production considerations

A deployment should include:

- prompt and model approval/release workflow;
- signed registry versions;
- role-based access;
- encrypted audit logs;
- PII and secret detection;
- model/prompt observability;
- quality, latency, cost, and drift dashboards;
- red-team testing for prompt injection;
- masked feedback capture;
- human review for P1 and security incidents;
- rollback automation; and
- periodic human recalibration of labels.

The synthetic 24-case benchmark is useful for a repeatable smoke and regression test, but it is too small to represent all production applications, languages, geographies, change types, and security patterns.

## Submission integrity and disclosure

All tickets and ground truth are synthetic. Any future organisational data must be masked and approved under its retention and access-control policies.

AI assistance was used for boilerplate, formatting, code review, and implementation support. Domain rules, prompt design, golden-set labels, acceptance gates, and final conclusions remain the student's responsibility and must be reviewed before submission.
