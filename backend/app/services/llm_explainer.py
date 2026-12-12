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
            # Three clauses per request caused dozens of serial provider calls
            # on large documents and made the executive overview prone to rate
            # limits. Ten matches the clause explanation batch size while
            # keeping source quotes verifiable per input clause.
            batch_size = 10
            chunks = [clauses[index : index + batch_size] for index in range(0, len(clauses), batch_size)]
            results = []
            failed_summary_batches = 0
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
                prompt = (
                    "Summarize only the supplied document clauses for a non-lawyer. "
                    "The executive_summary field is required: write 1-2 concise sentences "
                    "describing what this batch actually covers, even when no legal rights or "
                    "obligations are stated. Then extract supported key points, dates and fees, "
                    "user obligations, and user rights. Every item must identify its clause_id and "
                    "use an exact contiguous quote from that clause as verbatim_proof. Do not invent "
                    "terms or generic boilerplate. Set source_location to Page N only when the "
                    "supplied page_number is known; otherwise use Page unknown. Never infer a page. "
                    "Use empty arrays when no supported item exists. Return only the requested JSON schema.\n"
                    f"Clauses: {json.dumps(clause_payload, ensure_ascii=False)}"
                )
                rate_limited = False
                overview_retry_attempted = False
                try:
                    result = self.router.generate_structured(
                        prompt=prompt,
                        schema=DocumentSummaryBatchOutput,
                        temperature=0.0,
                    )
                except Exception as first_error:
                    error_text = str(first_error).casefold()
                    rate_limited = any(marker in error_text for marker in ("429", "rate limit", "rate_limit"))
                    if rate_limited:
                        logger.warning("Summary generation was rate limited; using a source-derived outline.")
                        remaining_batches = len(chunks) - len(results)
                        results.extend(DocumentSummaryBatchOutput() for _ in range(remaining_batches))
                        failed_summary_batches += remaining_batches
                        break
                    logger.warning("Summary batch returned invalid output; retrying once: %s", first_error)
                    overview_retry_attempted = True
                    try:
                        result = self.router.generate_structured(
                            prompt=(
                                f"{prompt}\n\nRetry requirement: return valid JSON matching the schema. "
                                "The executive_summary must contain 1-2 non-empty sentences."
                            ),
                            schema=DocumentSummaryBatchOutput,
                            temperature=0.0,
                        )
                    except Exception as retry_error:
                        logger.warning("Summary retry failed; retaining the source-derived fallback: %s", retry_error)
                        result = DocumentSummaryBatchOutput()
                if not result.executive_summary.strip() and not rate_limited and not overview_retry_attempted:
                    logger.warning("Summary batch omitted executive_summary; retrying once with a direct completion instruction.")
                    overview_retry_attempted = True
                    try:
                        result = self.router.generate_structured(
                            prompt=(
                                f"{prompt}\n\nThe previous response omitted executive_summary. "
                                "Return a non-empty 1-2 sentence executive_summary based only on these clauses."
                            ),
                            schema=DocumentSummaryBatchOutput,
                            temperature=0.0,
                        )
                    except Exception as retry_error:
                        logger.warning("Summary overview retry failed; retaining the source-derived fallback: %s", retry_error)
                        result = DocumentSummaryBatchOutput()
                if not result.executive_summary.strip():
                    failed_summary_batches += 1
                results.append(result)

            clauses_by_id = {clause.clause_id: clause for clause in clauses}
            verified_items = {"key_points": [], "important_dates_fees": [], "user_obligations": [], "user_rights": []}
            seen_proofs = set()
            rejected_summary_items = 0
            for field_name in verified_items:
                for result in results:
                    for item in getattr(result, field_name):
                        source_clause = clauses_by_id.get(item.clause_id)
                        if source_clause is None:
                            rejected_summary_items += 1
                            logger.warning("Omitting summary item for unknown clause %s.", item.clause_id)
                            continue
                        if not item.verbatim_proof or item.verbatim_proof not in source_clause.text:
                            rejected_summary_items += 1
                            logger.warning("Omitting summary item with non-matching source quote for clause %s.", item.clause_id)
                            continue
                        expected_location = f"Page {source_clause.page_number}" if source_clause.page_number else "Page unknown"
                        if item.source_location != expected_location:
                            rejected_summary_items += 1
                            logger.warning("Omitting summary item with invalid source location for clause %s.", item.clause_id)
                            continue
                        proof_key = (item.clause_id, item.verbatim_proof.strip().casefold())
                        if proof_key in seen_proofs:
                            continue
                        seen_proofs.add(proof_key)
                        verified_items[field_name].append(item)

            executive_summary = " ".join(result.executive_summary.strip() for result in results if result.executive_summary.strip())
            first_nonempty = next((clause.text.strip() for clause in clauses if clause.text.strip()), "")
            structural_fallback = not executive_summary
            if structural_fallback:
                section_labels = []
                for clause in clauses:
                    source_heading = clause.heading or next(
                        (line.strip() for line in clause.text.splitlines() if line.strip()),
                        "",
                    )
                    if source_heading and source_heading not in section_labels:
                        section_labels.append(source_heading[:120])
                    if len(section_labels) == 6:
                        break
                if section_labels:
                    executive_summary = "Extracted sections: " + "; ".join(section_labels) + "."
                else:
                    executive_summary = (
                        f"The document contains {len(clauses)} extracted clauses. "
                        "A narrative overview was not returned; review the clause text and summaries below."
                    )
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
            if structural_fallback:
                summary_warnings.append(
                    "The model did not return a narrative overview. The displayed overview is a source-derived outline."
                )
            if failed_summary_batches:
                summary_warnings.append(
                    f"The model failed to return valid structured data for {failed_summary_batches} clause batch(es); any listed items come only from batches that passed source-quote validation."
                )
            if rejected_summary_items:
                summary_warnings.append(
                    f"{rejected_summary_items} generated summary item(s) were omitted because their clause reference, quote, or source location did not match the document."
                )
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


