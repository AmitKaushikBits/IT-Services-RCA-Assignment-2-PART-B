from registry import PromptRegistry
from eval.evaluate import build_repair_prompt, finalize_classification, parse_json


def test_versions():
    r = PromptRegistry()
    assert ("incident_classify", "1.0.0") in r.list()
    assert ("incident_classify", "1.1.0") in r.list()


def test_parse_json_accepts_think_tags_and_code_fence():
    assert parse_json('<think>reasoning</think>\n```json\n{"priority":"P1"}\n```') == {
        "priority": "P1"
    }


def test_parse_json_rejects_missing_object():
    import pytest

    with pytest.raises(ValueError, match="no JSON object"):
        parse_json("plain text")


def test_parse_json_rejects_non_object_json():
    import pytest

    with pytest.raises(ValueError, match="must contain a JSON object"):
        parse_json('[{"priority":"P1"}]')


def test_repair_prompt_includes_validation_failure_and_invalid_output():
    prompt = build_repair_prompt(
        {"type": "object"},
        {"service_domain": "network", "impact": "high", "urgency": "high"},
        '{"security_escalation": true}',
        "Security escalation requires Security Operations",
    )

    assert '"service_domain":"network"' in prompt
    assert "Security escalation requires Security Operations" in prompt
    assert '{"security_escalation": true}' in prompt
    assert "Return only one JSON object" in prompt


def test_policy_repair_produces_valid_security_routing():
    from schemas.models import IncidentClassifyOutput

    incident = {
        "service_domain": "security",
        "impact": "low",
        "urgency": "high",
    }
    pred = finalize_classification(
        {"rationale": "x" * 500, "confidence": 2},
        incident,
        "long_input",
    )
    assert pred["category"] == "security"
    assert pred["priority"] == "P2"
    assert pred["resolver_team"] == "Security Operations"
    assert pred["escalation_team"] == ["Security Operations"]
    assert pred["security_escalation"] is True
    assert len(pred["rationale"]) <= 400
    IncidentClassifyOutput.model_validate(pred)


def test_classifier_schema_requires_escalation_and_warnings():
    from pydantic import ValidationError
    from schemas.models import IncidentClassifyOutput

    base = {
        "category": "network",
        "priority": "P1",
        "resolver_team": "Network Operations",
        "major_incident_candidate": True,
        "security_escalation": False,
        "confidence": 0.90,
        "rationale": "The ticket documents a site-wide network outage with high impact.",
    }
    try:
        IncidentClassifyOutput.model_validate(base)
    except ValidationError:
        pass
    else:
        raise AssertionError("Missing escalation_team and policy_warnings must be rejected")
