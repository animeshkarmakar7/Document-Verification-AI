import json
import logging
from dataclasses import dataclass
from typing import Any
from pydantic import BaseModel, Field

from app.config.settings import settings
from app.models.enums import ClauseCategory

from app.services.llm_router import LLMRouter

logger = logging.getLogger(__name__)


class ClassificationError(Exception):
    pass


class ClauseClassificationItem(BaseModel):
    clause_id: str
    category: ClauseCategory
    reasoning: str = Field(
        default="",
        description="Brief legal reasoning for assigned category",
    )


class ClauseClassificationBatchOutput(BaseModel):
    classifications: list[ClauseClassificationItem]


@dataclass(frozen=True)
class ClassificationResult:
    clause_id: str
    category: ClauseCategory
    raw_response: dict


class LLMClassifier:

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
    def client(self, value: Any) -> None:
        self.router.groq_client = value

    def classify_batch(
        self,
        clauses: list[dict[str, str]],
        document_context: str | None = None,
    ) -> list[ClassificationResult]:
        if not clauses:
            return []

        if not self.router.groq_client:
            raise ClassificationError("GROQ_API_KEY is required for classification.")

        prompt_payload = [
            {
                "clause_id": c["clause_id"],
                "heading": c.get("heading") or "",
                "text": c["text"],
            }
            for c in clauses
        ]

        system_instruction = (
            "You are an expert legal contract analyst. "
            "Classify each provided legal clause into exactly one category from the allowed taxonomy: "
            f"{[e.value for e in ClauseCategory]}. "
            "Use document context to prefer domain-specific categories when supported: "
            "loan documents may use LOAN_TERMS, INTEREST_RATE, REPAYMENT_TERMS, "
            "COLLATERAL_SECURITY, or DEFAULT_REMEDIES; rental agreements may use "
            "RENTAL_TERMS, TENANCY_POSSESSION, MAINTENANCE_REPAIRS, "
            "LANDLORD_TENANT_DUTIES, or UTILITIES_SERVICES; property-sale provisions "
            "may use PROPERTY_TRANSFER. Do not force a specialized category when the "
            "clause does not support it; use the best general category or OTHER. "
            "Return a JSON object containing a 'classifications' array matching the requested schema."
        )
        classification_input = {
            "document_context": document_context or "Not available",
            "clauses": prompt_payload,
        }

        try:
            batch_output = self.router.generate_structured(
                prompt=json.dumps(classification_input, ensure_ascii=False),
                schema=ClauseClassificationBatchOutput,
                system=system_instruction,
                temperature=0.0,
            )
        except Exception as exc:
            logger.warning(f"Classification LLM call failed: {exc}")
            raise ClassificationError(f"Groq API error: {exc}") from exc

        result_map = {item.clause_id: item for item in batch_output.classifications}
        expected_ids = {clause["clause_id"] for clause in clauses}
        returned_ids = set(result_map)
        if returned_ids != expected_ids or len(batch_output.classifications) != len(clauses):
            missing_ids = sorted(expected_ids - returned_ids)
            unexpected_ids = sorted(returned_ids - expected_ids)
            raise ClassificationError(
                f"Classification response clause IDs did not match request; missing={missing_ids}, unexpected={unexpected_ids}."
            )

        results = []
        for clause in clauses:
            cid = clause["clause_id"]
            if cid in result_map:
                item = result_map[cid]
                results.append(
                    ClassificationResult(
                        clause_id=cid,
                        category=item.category,
                        raw_response=item.model_dump(),
                    )
                )
            else:
                raise ClassificationError(f"Classification response omitted clause '{cid}'.")

        return results

