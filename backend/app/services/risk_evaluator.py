import logging
from dataclasses import dataclass
from pydantic import BaseModel, Field

from app.config.settings import settings
from app.models.enums import ClauseCategory, RiskFlagType, RiskLevel

from app.services.llm_router import LLMRouter

logger = logging.getLogger(__name__)
MAX_MISSING_CLAUSE_RETRIES = 2


class RiskEvaluationError(Exception):
    pass


class ClauseRiskItem(BaseModel):
    clause_id: str
    risk_level: RiskLevel
    risk_score: float = Field(..., ge=0.0, le=1.0)
    risk_reason: str
    flag_type: RiskFlagType
    risk_category: str = Field(
        default="OPERATIONAL",
        description="Enterprise risk category: OPERATIONAL, FINANCIAL, STRATEGIC, COMPLIANCE, or REPUTATIONAL",
    )
    suggested_mitigation: str | None = None


class ClauseRiskBatchOutput(BaseModel):
    evaluations: list[ClauseRiskItem]


@dataclass
class InputClauseToEvaluate:
    clause_id: str
    category: ClauseCategory
    text: str


HIGH_RISK_KEYWORDS = [
    "unilateral", "without notice", "at any time", "sole discretion",
    "non-refundable", "waive all rights", "indemnify and hold harmless",
    "entire liability", "arbitration", "penalty", "automatic renewal",
    "forfeit", "no liability", "unlimited liability", "without cause"
]

MEDIUM_RISK_KEYWORDS = [
    "may terminate", "late payment fee", "subject to change",
    "written notice", "interest rate", "grace period", "limitation of liability"
]


class LLMRiskEvaluator:

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
        router: LLMRouter | None = None,
    ):
        self.api_key = api_key if api_key is not None else settings.GROQ_API_KEY
        self.model_name = model_name or settings.GROQ_MODEL
        self.router = router or LLMRouter(
            groq_api_key=self.api_key,
            groq_model=self.model_name,
        )

    @property
    def client(self):
        return self.router.groq_client

    @client.setter
    def client(self, value: any) -> None:
        self.router.groq_client = value

    def evaluate_batch(
        self, clauses: list[InputClauseToEvaluate]
    ) -> list[ClauseRiskItem]:
        if not clauses:
            return []
        if not self.client:
            raise RiskEvaluationError("GROQ_API_KEY is required for risk evaluation.")

        prompt_prefix = (
            "You are an enterprise legal risk auditor analyzing contract clauses for fairness, liability, and compliance.\n"
            "For each clause, assign an enterprise risk category from:\n"
            "['OPERATIONAL', 'FINANCIAL', 'STRATEGIC', 'COMPLIANCE', 'REPUTATIONAL'].\n"
            "Guidelines for categories:\n"
            "- FINANCIAL: Rent, fees, uncapped penalties, deposits, non-refundability, interest, taxes\n"
            "- OPERATIONAL: Maintenance, delivery timelines, unilateral alterations, inspections, access\n"
            "- COMPLIANCE: Governing laws, regulatory filings, licenses, dispute jurisdiction, data/privacy\n"
            "- STRATEGIC: Exclusivity, lock-in terms, termination without cause, non-compete, IP ownership\n"
            "- REPUTATIONAL: Confidentiality leaks, public disclosures, non-disparagement, ethical covenants\n\n"
            "Evaluate each clause for:\n"
            "- risk_level: 'LOW', 'MEDIUM', or 'HIGH'\n"
            "- risk_score: float between 0.0 (minimal risk) and 1.0 (dangerous exposure)\n"
            "- risk_reason: clear, non-legalese explanation of the risk\n"
            "- flag_type: 'UNFAIR_TERM', 'ONE_SIDED', 'AMBIGUOUS', or 'FAIR'\n"
            "- risk_category: exactly one of OPERATIONAL, FINANCIAL, STRATEGIC, COMPLIANCE, REPUTATIONAL\n"
            "- suggested_mitigation: concrete, actionable contract wording change\n\n"
            "Return JSON object matching schema.\n\n"
            "Clauses to evaluate:\n"
        )

        try:
            evaluated_map: dict[str, ClauseRiskItem] = {}
            remaining_clauses = clauses

            for attempt in range(MAX_MISSING_CLAUSE_RETRIES + 1):
                prompt = prompt_prefix
                requested_ids = {clause.clause_id for clause in remaining_clauses}
                for clause in remaining_clauses:
                    cat_str = (
                        clause.category.value
                        if hasattr(clause.category, "value")
                        else str(clause.category)
                    )
                    prompt += (
                        f"--- Clause ID: {clause.clause_id} | Type: {cat_str} ---\n"
                        f"{clause.text}\n\n"
                    )

                batch = self.router.generate_structured(
                    prompt=prompt,
                    schema=ClauseRiskBatchOutput,
                    system="You are a legal risk compliance auditor. Return valid JSON matching requested schema.",
                    temperature=0.0,
                )

                response_ids = [item.clause_id for item in batch.evaluations]
                response_id_set = set(response_ids)
                unexpected_ids = sorted(response_id_set - requested_ids)
                duplicate_ids = sorted(
                    clause_id for clause_id in response_id_set
                    if response_ids.count(clause_id) > 1
                )
                if unexpected_ids or duplicate_ids:
                    raise RiskEvaluationError(
                        "Risk model response contained unexpected or duplicate clause IDs; "
                        f"unexpected={unexpected_ids}, duplicates={duplicate_ids}."
                    )

                evaluated_map.update(
                    (item.clause_id, item) for item in batch.evaluations
                )
                remaining_clauses = [
                    clause for clause in remaining_clauses
                    if clause.clause_id not in response_id_set
                ]
                if not remaining_clauses:
                    return [evaluated_map[clause.clause_id] for clause in clauses]

                missing_ids = [clause.clause_id for clause in remaining_clauses]
                if attempt < MAX_MISSING_CLAUSE_RETRIES:
                    logger.warning(
                        "Risk model omitted clauses; retrying only missing clauses",
                        extra={"missing_clause_ids": missing_ids, "retry": attempt + 1},
                    )

            raise RiskEvaluationError(
                "Risk model response omitted clauses after targeted retries; "
                f"missing={sorted(clause.clause_id for clause in remaining_clauses)}."
            )
        except Exception as e:
            logger.warning(f"LLM risk evaluation failed: {e}")
            if isinstance(e, RiskEvaluationError):
                raise
            raise RiskEvaluationError(f"LLM risk evaluation failed: {e}") from e

