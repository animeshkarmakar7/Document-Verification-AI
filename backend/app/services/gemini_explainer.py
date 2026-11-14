import json
import logging
import math
import re
from dataclasses import dataclass

from google import genai
from google.genai import types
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
    key_points: list[VerifiedSummaryItem]
    important_dates_fees: list[VerifiedSummaryItem]
    user_obligations: list[VerifiedSummaryItem]
    user_rights: list[VerifiedSummaryItem]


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


class GeminiExplainer:

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
        router: LLMRouter | None = None,
    ):
        self.api_key = api_key if api_key is not None else settings.GEMINI_API_KEY
        self.model_name = model_name or settings.GEMINI_MODEL
        self.router = router or LLMRouter(
            gemini_api_key=self.api_key,
            gemini_model=self.model_name,
        )

    @property
    def client(self):
        return self.router.gemini_client

    @client.setter
    def client(self, value):
        self.router.gemini_client = value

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

        if not self.client and not self.router.groq_client and not self.router._check_ollama():
            raise ExplanationError("No LLM provider is configured for clause explanations.")

        results: list[ClauseExplanationItem] = []

        # Split into chunks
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

        if not self.client and not self.router.groq_client and not self.router._check_ollama():
            raise ExplanationError("No LLM provider is configured for document summaries.")

        full_text = "\n\n".join(
            f"[{c.clause_id} | Page {c.page_number or 'unknown'} | {c.category}]: {c.text}" for c in clauses
        )
        prompt = (
            "You are a senior legal analyst synthesizing an Executive Document Summary Report for a user.\n"
            "For full transparency and user verification, EVERY summary point must provide verifiable proof linking back to the exact text in the document.\n\n"
            "Provide:\n"
            "- title: Clear title of the contract/agreement\n"
            "- document_type: e.g. Lease Agreement, Terms of Service, NDA, Employment Contract\n"
            "- executive_summary: A 3-4 sentence high-level overview of the scope and main terms\n"
            "- key_points: Array of items, each containing:\n"
            "    * statement: Summary of the core provision\n"
            "    * clause_id: Matching clause_id from input\n"
            "    * source_location: The exact page reference supplied with the clause, or 'Page unknown' if no page is known\n"
            "    * verbatim_proof: Exact verbatim sentence quoted directly from the input text as evidence\n"
            "- important_dates_fees: Array of VerifiedSummaryItem for payment terms, fees, notice periods, or dates\n"
            "- user_obligations: Array of VerifiedSummaryItem for what the user is required to do or pay\n"
            "- user_rights: Array of VerifiedSummaryItem for what rights, remedies, or services the user receives\n\n"
            f"Document Clauses:\n{full_text}"
        )

        try:
            result = self.router.generate_structured(
                prompt=prompt,
                schema=DocumentSummaryOutput,
                temperature=0.2,
            )
            clauses_by_id = {clause.clause_id: clause for clause in clauses}
            for field_name in ("key_points", "important_dates_fees", "user_obligations", "user_rights"):
                for item in getattr(result, field_name):
                    source_clause = clauses_by_id.get(item.clause_id)
                    if source_clause is None:
                        raise ExplanationError(f"Summary item references unknown clause '{item.clause_id}'.")
                    if not item.verbatim_proof or item.verbatim_proof not in source_clause.text:
                        raise ExplanationError(f"Summary evidence is not an exact quote from clause '{item.clause_id}'.")
                    expected_location = f"Page {source_clause.page_number or 'unknown'}"
                    if item.source_location != expected_location:
                        raise ExplanationError(f"Summary item for clause '{item.clause_id}' has an invalid source location.")
            return result
        except Exception as e:
            logger.warning(f"LLM document summary generation failed: {e}")
            raise ExplanationError(f"LLM document summary generation failed: {e}") from e


