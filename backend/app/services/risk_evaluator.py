import json
import logging
from dataclasses import dataclass
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from app.config.settings import settings
from app.models.enums import ClauseCategory, RiskFlagType, RiskLevel

from app.services.llm_router import LLMRouter

logger = logging.getLogger(__name__)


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


class GeminiRiskEvaluator:

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
        router: LLMRouter | None = None,
    ):
        self.api_key = api_key or settings.GEMINI_API_KEY
        self.model_name = model_name or settings.GEMINI_MODEL
        self._client: genai.Client | None = None
        self.router = router or LLMRouter(
            gemini_api_key=self.api_key,
            gemini_model=self.model_name,
        )

    @property
    def client(self) -> genai.Client:
        if self._client is not None:
            return self._client
        if self.api_key:
            self._client = self.router.gemini_client
        return self._client

    @client.setter
    def client(self, value: any) -> None:
        self._client = value
        self.router.gemini_client = value

    def evaluate_batch(
        self, clauses: list[InputClauseToEvaluate]
    ) -> list[ClauseRiskItem]:
        if not clauses:
            return []

        prompt = (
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
        for c in clauses:
            cat_str = c.category.value if hasattr(c.category, "value") else str(c.category)
            prompt += f"--- Clause ID: {c.clause_id} | Type: {cat_str} ---\n{c.text}\n\n"

        try:
            # If a mock client was explicitly injected (unit tests), isolate to it
            if self._client is not None and getattr(self._client, "_is_mock", False) or (self._client is not None and hasattr(self._client, "models")):
                resp = self._client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=ClauseRiskBatchOutput,
                        temperature=0.0,
                    ),
                )
                raw_text = resp.text or "{}"
                batch = ClauseRiskBatchOutput(**json.loads(raw_text))
            else:
                batch = self.router.generate_structured(
                    prompt=prompt,
                    schema=ClauseRiskBatchOutput,
                    system="You are a legal risk compliance auditor. Return valid JSON matching requested schema.",
                    temperature=0.0,
                )

            evaluated_map = {item.clause_id: item for item in batch.evaluations}
            expected_ids = {clause.clause_id for clause in clauses}
            returned_ids = set(evaluated_map)
            if returned_ids != expected_ids or len(batch.evaluations) != len(clauses):
                missing_ids = sorted(expected_ids - returned_ids)
                unexpected_ids = sorted(returned_ids - expected_ids)
                raise RiskEvaluationError(
                    f"Risk model response clause IDs did not match request; missing={missing_ids}, unexpected={unexpected_ids}."
                )
            return [evaluated_map[clause.clause_id] for clause in clauses]
        except Exception as e:
            logger.warning(f"LLM risk evaluation failed: {e}")
            if isinstance(e, RiskEvaluationError):
                raise
            raise RiskEvaluationError(f"LLM risk evaluation failed: {e}") from e

