import json
import logging
import math
import re
from dataclasses import dataclass

from pydantic import BaseModel, Field

from app.config.settings import settings
from app.services.llm_router import LLMRouter

logger = logging.getLogger(__name__)

CONFIDENCE_THRESHOLD = 0.65


class ExplanationError(Exception):
    pass


class ClauseExplanationItem(BaseModel):
    clause_id: str
    plain_summary: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    is_grounded: bool


class ClauseExplanationBatchOutput(BaseModel):
    explanations: list[ClauseExplanationItem]


class VerifiedSummaryItem(BaseModel):
    statement: str
    clause_id: str
    source_location: str
    verbatim_proof: str


class DocumentSummaryOutput(BaseModel):
    title: str
    document_type: str
    executive_summary: str
    summary_warnings: list[str]
    key_points: list[VerifiedSummaryItem]
    important_dates_fees: list[VerifiedSummaryItem]
    user_obligations: list[VerifiedSummaryItem]
    user_rights: list[VerifiedSummaryItem]


class DocumentSummaryBatchOutput(BaseModel):
    executive_summary: str = ""
    key_points: list[VerifiedSummaryItem] = Field(default_factory=list)
    important_dates_fees: list[VerifiedSummaryItem] = Field(default_factory=list)
    user_obligations: list[VerifiedSummaryItem] = Field(default_factory=list)
    user_rights: list[VerifiedSummaryItem] = Field(default_factory=list)


@dataclass
class InputClauseToExplain:
    clause_id: str
    category: str
    text: str
    source_start: int
    source_end: int
    page_number: int | None = None


def _flesch_kincaid_grade(text: str) -> float:
    sentences = max(len(re.findall(r"[.!?]+", text)), 1)
    words_list = re.findall(r"\b\w+\b", text)
    words = max(len(words_list), 1)
    syllables = sum(_count_syllables(w) for w in words_list)
    return 0.39 * (words / sentences) + 11.8 * (syllables / words) - 15.59


def _count_syllables(word: str) -> int:
    word = word.lower()
    count = len(re.findall(r"[aeiou]+", word))
    if word.endswith("e") and count > 1:
        count -= 1
    return max(count, 1)


class LLMExplainer:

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
    def client(self, value):
        self.router.groq_client = value

    def explain_batch(
        self, clauses: list[InputClauseToExplain]
    ) -> list[ClauseExplanationItem]:
        """
        Explain clauses in small batches and fail the operation when a
        complete grounded response cannot be produced.
        """
        batch_size = 10

        if not clauses:
            return []

        if not self.client:
            raise ExplanationError("GROQ_API_KEY is required for clause explanations.")

        results: list[ClauseExplanationItem] = []

        chunks = [
            clauses[i: i + batch_size]
            for i in range(0, len(clauses), batch_size)
        ]

        for chunk_idx, chunk in enumerate(chunks):
            prompt = (
                "You are a legal document expert who writes plain-English explanations for non-lawyers.\n"
                "For each clause below, write a 2-3 sentence plain summary that:\n"
                "- Uses no legal jargon\n"
                "- Explains what the clause means for the user in practical terms\n"
                "- Is strictly grounded in the clause text (do not add facts not in the text)\n"
                "- Sets confidence to < 0.65 and is_grounded to false if the clause is too vague to explain reliably\n\n"
                "Return JSON with 'explanations' array matching the schema.\n\n"
                "Clauses:\n"
            )
            for c in chunk:
                page_info = f" | Page {c.page_number}" if c.page_number else ""
                prompt += f"--- Clause ID: {c.clause_id}{page_info} | Category: {c.category} ---\n{c.text}\n\n"

            try:
                batch = self.router.generate_structured(
                    prompt=prompt,
                    schema=ClauseExplanationBatchOutput,
                    temperature=0.2,
                )
                result_map = {item.clause_id: item for item in batch.explanations}
                expected_ids = {clause.clause_id for clause in chunk}
                returned_ids = set(result_map)
                if returned_ids != expected_ids or len(batch.explanations) != len(chunk):
                    missing_ids = sorted(expected_ids - returned_ids)
                    unexpected_ids = sorted(returned_ids - expected_ids)
                    raise ExplanationError(f"Explanation response clause IDs did not match request; missing={missing_ids}, unexpected={unexpected_ids}.")
                chunk_results = [result_map[c.clause_id] for c in chunk]
            except Exception as e:
                logger.warning(
                    f"LLM explanation chunk {chunk_idx + 1}/{len(chunks)} failed: {e}"
                )
                raise ExplanationError(
                    f"LLM explanation chunk {chunk_idx + 1}/{len(chunks)} failed: {e}"
                ) from e

            results.extend(chunk_results)

        return results

    def compute_readability(self, text: str) -> float:
        return round(_flesch_kincaid_grade(text), 2)

    def generate_document_summary(
        self, clauses: list[InputClauseToExplain]
    ) -> DocumentSummaryOutput:
        if not clauses:
            raise ExplanationError("No clause content is available for summary generation.")

        if not self.client:
            raise ExplanationError("GROQ_API_KEY is required for document summaries.")

        try:
            chunks = [clauses[index : index + 3] for index in range(0, len(clauses), 3)]
            results = []
            for chunk in chunks:
                clause_payload = [
                    {
                        "clause_id": clause.clause_id,
                        "page_number": clause.page_number,
                        "category": clause.category,
                        "text": clause.text,
                    }
                    for clause in chunk
                ]
                result = self.router.generate_structured(
                    prompt=(
                        "Summarize only the legal clauses in this batch for a non-lawyer. "
                        "Give a useful overview of these clauses, then extract key points, dates and fees, "
                        "user obligations, and user rights. Every item must identify its clause_id and "
                        "use an exact contiguous quote from that clause as verbatim_proof. Do not invent "
                        "terms or generic boilerplate. Set source_location to Page N only when the "
                        "supplied page_number is known; otherwise use Page unknown. Never infer a page. "
                        "Use empty arrays when no "
                        "supported item exists. Return only the requested JSON schema.\n"
                        f"Clauses: {json.dumps(clause_payload, ensure_ascii=False)}"
                    ),
                    schema=DocumentSummaryBatchOutput,
                    temperature=0.0,
                )
                results.append(result)

            clauses_by_id = {clause.clause_id: clause for clause in clauses}
            verified_items = {"key_points": [], "important_dates_fees": [], "user_obligations": [], "user_rights": []}
            seen_proofs = set()
            for field_name in verified_items:
                for result in results:
                    for item in getattr(result, field_name):
                        source_clause = clauses_by_id.get(item.clause_id)
                        if source_clause is None:
                            raise ExplanationError(f"Summary item references unknown clause '{item.clause_id}'.")
                        if not item.verbatim_proof or item.verbatim_proof not in source_clause.text:
                            raise ExplanationError(f"Summary evidence is not an exact quote from clause '{item.clause_id}'.")
                        expected_location = f"Page {source_clause.page_number}" if source_clause.page_number else "Page unknown"
                        if item.source_location != expected_location:
                            raise ExplanationError(f"Summary item for clause '{item.clause_id}' has an invalid source location.")
                        proof_key = (item.clause_id, item.verbatim_proof.strip().casefold())
                        if proof_key in seen_proofs:
                            continue
                        seen_proofs.add(proof_key)
                        verified_items[field_name].append(item)

            executive_summary = " ".join(result.executive_summary.strip() for result in results if result.executive_summary.strip())
            if not executive_summary:
                raise ExplanationError("The model returned no document overview.")
            first_nonempty = next((clause.text.strip() for clause in clauses if clause.text.strip()), "")
            title = "Legal document"
            document_type = "Legal document"
            header = re.search(r"(?im)^\s*(?:title|agreement|contract)\s*:\s*(.+?)\s*$", first_nonempty)
            if header:
                title = header.group(1)[:120]
            normalized = first_nonempty.lower()
            document_patterns = (
                ("Residential Rent Agreement", ("house rent agreement", "rent agreement", "lease agreement", "residential lease", "tenancy agreement")),
                ("Employment Agreement", ("employment agreement", "employment contract")),
                ("Non-Disclosure Agreement", ("non-disclosure agreement", "confidentiality agreement")),
                ("Service Agreement", ("service agreement", "services agreement")),
                ("Loan Agreement", ("loan agreement", "promissory note")),
                ("Agreement for Sale", ("agreement for sale", "sale agreement")),
                ("Sale Deed", ("sale deed", "deed of sale")),
                ("Terms of Service", ("terms of service", "terms and conditions")),
            )
            detected = next((name for name, terms in document_patterns if any(term in normalized for term in terms)), None)
            summary_warnings = []
            if detected:
                document_type = detected
                if title == "Legal document":
                    title = detected
            else:
                summary_warnings.append("The document type could not be determined reliably from the extracted text.")
            if any(not result.key_points for result in results):
                summary_warnings.append("Some clause batches returned no verified key points; review the clause inventory directly.")
            if sum(len(getattr(result, field)) for result in results for field in ("important_dates_fees", "user_obligations", "user_rights")) == 0:
                summary_warnings.append("No dates, fees, obligations, or rights were verified in the extracted clauses.")
            return DocumentSummaryOutput(
                title=title,
                document_type=document_type,
                executive_summary=executive_summary,
                summary_warnings=summary_warnings,
                **verified_items,
            )
        except Exception as e:
            logger.warning(f"LLM document summary generation failed: {e}")
            raise ExplanationError(f"LLM document summary generation failed: {e}") from e


