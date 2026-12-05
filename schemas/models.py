from enum import Enum
from typing import Literal, Optional, List
from pydantic import BaseModel, Field, model_validator


class Impact(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class Priority(str, Enum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"


class Evidence(BaseModel):
    id: str = Field(pattern=r"^E\d+$")
    text: str = Field(min_length=3, max_length=500)


class IncidentExtractInput(BaseModel):
    incident_text: str = Field(min_length=10, max_length=12000)


class IncidentExtractOutput(BaseModel):
    ticket_id: str = Field(pattern=r"^(INC|REQ)-\d{3,8}$")
    summary: str = Field(min_length=10, max_length=180)
    service_domain: Literal[
        "identity_access",
        "network",
        "endpoint",
        "application",
        "database",
        "cloud_platform",
        "security",
        "other",
    ]
    symptoms: List[str] = Field(min_length=1, max_length=10)
    impact: Impact
    urgency: Impact
    affected_users: Optional[int] = Field(default=None, ge=1, le=1000000)
    evidence: List[Evidence] = Field(min_length=1)
    data_quality_notes: List[str] = Field(default_factory=list)


class IncidentClassifyInput(BaseModel):
    incident: IncidentExtractOutput


class IncidentClassifyOutput(BaseModel):
    category: Literal[
        "identity_access",
        "network",
        "endpoint",
        "application",
        "database",
        "cloud_platform",
        "security",
        "other",
    ]
    priority: Priority
    resolver_team: str = Field(min_length=3, max_length=80)
    escalation_team: List[str] = Field(default_factory=list)
    major_incident_candidate: bool
    security_escalation: bool
    confidence: float = Field(ge=0, le=1)
    rationale: str = Field(min_length=20, max_length=400)
    policy_warnings: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def business_rules(self):
        if (
            self.priority == Priority.P1
            and "Major Incident Management" not in self.escalation_team
        ):
            raise ValueError("P1 requires Major Incident Management")
        if (
            self.security_escalation
            and "Security Operations" not in self.escalation_team + [self.resolver_team]
        ):
            raise ValueError("Security escalation requires Security Operations")
        return self


class CausalClaim(BaseModel):
    claim: str = Field(min_length=10, max_length=400)
    kind: Literal["trigger", "root_cause", "contributing_factor"]
    evidence_ids: List[str] = Field(min_length=1)


class RcaValidateInput(BaseModel):
    candidate_rca: List[CausalClaim]
    evidence: List[Evidence]
    priority: Priority
    security_incident: bool = False


class Violation(BaseModel):
    code: str = Field(pattern=r"^[A-Z_]{3,40}$")
    severity: Literal["blocking", "warning"]
    message: str = Field(min_length=10, max_length=300)


class RcaValidateOutput(BaseModel):
    readiness_for_report: bool
    supported_claims: List[CausalClaim]
    violations: List[Violation]
    confidence: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def readiness_consistent(self):
        if self.readiness_for_report and any(
            v.severity == "blocking" for v in self.violations
        ):
            raise ValueError("Ready report cannot contain blocking violations")
        return self


class Action(BaseModel):
    action: str = Field(min_length=15, max_length=400)
    owner_role: Optional[str] = None
    target_date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    completion_criterion: str = Field(min_length=10, max_length=300)
    status: Literal["planned", "in_progress", "done"] = "planned"


class RcaReportInput(BaseModel):
    incident: IncidentExtractOutput
    classification: IncidentClassifyOutput
    validation: RcaValidateOutput
    evidence: List[Evidence]


class RcaReportOutput(BaseModel):
    report_status: Literal["final", "draft_blocked"]
    executive_summary: str = Field(min_length=40, max_length=800)
    impact: str = Field(min_length=20, max_length=600)
    root_cause: Optional[str] = Field(default=None, max_length=600)
    contributing_factors: List[str]
    corrective_actions: List[Action]
    evidence_ids: List[str]
    blocking_issues: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def blocked_has_issues(self):
        if self.report_status == "draft_blocked" and not self.blocking_issues:
            raise ValueError("Blocked reports require issues")
        return self
