import logging
import copy
import hashlib
import json
from collections import OrderedDict
from threading import RLock

from app.models.enums import DocumentStatus
from app.models.explanation import ClauseExplanation
from app.repositories.clause_repository import ClauseRepository
from app.repositories.classification_repository import ClassificationRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.explanation_repository import ExplanationRepository
from app.repositories.ocr_repository import OCRRepository
from app.services.llm_explainer import (
    CONFIDENCE_THRESHOLD,
    ExplanationError,
    LLMExplainer,
    InputClauseToExplain,
)
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)
_SUMMARY_CACHE_MAX_ENTRIES = 32
_summary_cache: OrderedDict[tuple[str, str], dict] = OrderedDict()
_summary_cache_lock = RLock()


def _val(x) -> str:
    if x is None:
        return "OTHER"
    return x.value if hasattr(x, "value") else str(x)


class ExplanationServiceError(Exception):
    pass


class DocumentNotFoundError(ExplanationServiceError):
    pass


class InvalidDocumentStatusError(ExplanationServiceError):
    pass


class ExplanationGenerationError(ExplanationServiceError):
    pass


class ExplanationService:

    def __init__(self, db: Session, explainer: LLMExplainer | None = None):
        self.db = db
        self.doc_repo = DocumentRepository(db)
        self.clause_repo = ClauseRepository(db)
        self.class_repo = ClassificationRepository(db)
        self.expl_repo = ExplanationRepository(db)
        self.ocr_repo = OCRRepository(db)
        self.explainer = explainer or LLMExplainer()

    def explain_document(
        self, document_id: str, force: bool = False
    ) -> list[ClauseExplanation]:
        doc = self.doc_repo.get_by_id(document_id)
        if not doc:
            raise DocumentNotFoundError(f"Document '{document_id}' not found")

        existing = self.expl_repo.list_by_document(document_id)
        if existing and not force:
            if doc.status != DocumentStatus.EXPLAINED:
                doc.status = DocumentStatus.EXPLAINED
                self.db.commit()
            return existing

        valid_statuses = {
            DocumentStatus.CLAUSES_SEGMENTED,
            DocumentStatus.CLASSIFIED,
            DocumentStatus.RISK_SCORED,
            DocumentStatus.EXPLAINED,
        }
        if doc.status not in valid_statuses:
            raise InvalidDocumentStatusError(
                f"Document '{document_id}' status is '{doc.status.value}'. "
                "Must be RISK_SCORED, CLASSIFIED, or EXPLAINED."
            )

        clauses = self.clause_repo.list_by_document(document_id)
        if not clauses:
            return []

        classifications = self.class_repo.list_by_document(document_id)
        class_map = {c.clause_pk: c for c in classifications}

        inputs = []
        clause_map = {}
        for clause in clauses:
            classification = class_map.get(clause.id)
            cat = _val(classification.category) if classification else "OTHER"
            inputs.append(
                InputClauseToExplain(
                    clause_id=clause.clause_id,
                    category=cat,
                    text=clause.text,
                    source_start=clause.source_start,
                    source_end=clause.source_end,
                )
            )
            clause_map[clause.clause_id] = clause

        try:
            explained_items = self.explainer.explain_batch(inputs)
        except ExplanationError as exc:
            raise ExplanationGenerationError(str(exc)) from exc

        expected_ids = set(clause_map)
        returned_ids = {item.clause_id for item in explained_items}
        if returned_ids != expected_ids or len(explained_items) != len(inputs):
            raise ExplanationServiceError("Explanation results did not cover every clause exactly once.")

        entities = []
        for item in explained_items:
            clause_obj = clause_map.get(item.clause_id)
            if not clause_obj:
                continue
            original_fk = self.explainer.compute_readability(clause_obj.text)
            summary_fk = self.explainer.compute_readability(item.plain_summary)

            if item.confidence < CONFIDENCE_THRESHOLD and item.is_grounded:
                item = item.model_copy(update={"is_grounded": False})

            entities.append(
                ClauseExplanation(
                    document_id=document_id,
                    clause_id=item.clause_id,
                    clause_pk=clause_obj.id,
                    plain_summary=item.plain_summary,
                    source_span_start=clause_obj.source_start,
                    source_span_end=clause_obj.source_end,
                    readability_score_original=original_fk,
                    readability_score_summary=summary_fk,
                    confidence=item.confidence,
                    is_grounded=item.is_grounded,
                    model_version=self.explainer.model_name,
                )
            )

        if existing and force:
            self.expl_repo.delete_by_document(document_id)
        saved = self.expl_repo.create_many(entities)
        doc.status = DocumentStatus.EXPLAINED
        self.db.commit()
        return saved

    def get_clause_explanation(self, clause_id: str) -> ClauseExplanation | None:
        expl = self.expl_repo.get_by_clause_id(clause_id)
        if not expl:
            expl = self.expl_repo.get_by_clause_pk(clause_id)
        return expl

    def get_readability_report(self, document_id: str) -> dict:
        doc = self.doc_repo.get_by_id(document_id)
        if not doc:
            raise DocumentNotFoundError(f"Document '{document_id}' not found")

        explanations = self.expl_repo.list_by_document(document_id)
        if not explanations:
            return {
                "document_id": document_id,
                "total_clauses": 0,
                "average_original_grade": None,
                "average_summary_grade": None,
                "average_improvement": None,
                "grounded_count": 0,
                "ungrounded_count": 0,
                "clauses": [],
            }

        originals = [e.readability_score_original for e in explanations if e.readability_score_original is not None]
        summaries = [e.readability_score_summary for e in explanations if e.readability_score_summary is not None]

        avg_orig = round(sum(originals) / len(originals), 2) if originals else None
        avg_sum = round(sum(summaries) / len(summaries), 2) if summaries else None
        avg_improvement = round(avg_orig - avg_sum, 2) if avg_orig and avg_sum else None

        return {
            "document_id": document_id,
            "total_clauses": len(explanations),
            "average_original_grade": avg_orig,
            "average_summary_grade": avg_sum,
            "average_improvement": avg_improvement,
            "grounded_count": sum(1 for e in explanations if e.is_grounded),
            "ungrounded_count": sum(1 for e in explanations if not e.is_grounded),
            "clauses": [
                {
                    "clause_id": e.clause_id,
                    "plain_summary": e.plain_summary,
                    "source_span_start": e.source_span_start,
                    "source_span_end": e.source_span_end,
                    "readability_score_original": e.readability_score_original,
                    "readability_score_summary": e.readability_score_summary,
                    "confidence": e.confidence,
                    "is_grounded": e.is_grounded,
                }
                for e in explanations
            ],
        }

    def get_document_summary(self, document_id: str) -> dict:
        doc = self.doc_repo.get_by_id(document_id)
        if not doc:
            raise DocumentNotFoundError(f"Document '{document_id}' not found")

        clauses = self.clause_repo.list_by_document(document_id)
        classifications = self.class_repo.list_by_document(document_id)
        class_map = {c.clause_pk: _val(c.category) for c in classifications}
        ocr_res = self.ocr_repo.get_by_document_id(document_id)
        layout = ocr_res.layout if ocr_res and ocr_res.layout else {}
        page_map = layout.get("page_offsets", [])
        if page_map:
            page_fingerprint = [
                (page.get("source_start"), page.get("source_end"), page.get("page_number"))
                for page in page_map
            ]
        else:
            page_fingerprint = [
                (page.get("page_number", 1), len(page.get("text", "")))
                for page in layout.get("pages", [])
            ]

        # Cache by the actual clause and category content. A re-segmentation or
        # re-classification produces a different key and naturally invalidates
        # the previous overview without another database table.
        cache_payload = [
            (
                clause.clause_id,
                clause.text,
                class_map.get(clause.id, "OTHER"),
                clause.source_start,
                clause.source_end,
            )
            for clause in clauses
        ]
        cache_key = (
            document_id,
            hashlib.sha256(
                json.dumps(
                    {"clauses": cache_payload, "page_map": page_fingerprint},
                    ensure_ascii=False,
                ).encode("utf-8")
            ).hexdigest(),
        )
        with _summary_cache_lock:
            cached = _summary_cache.get(cache_key)
            if cached is not None:
                _summary_cache.move_to_end(cache_key)
                return copy.deepcopy(cached)

        page_offsets: list[tuple[int, int, int]] = []  # (start_char, end_char, page_num)
        if layout and "pages" in layout:
            stored_offsets = layout.get("page_offsets", [])
            if stored_offsets:
                page_offsets = [
                    (int(page["source_start"]), int(page["source_end"]), int(page["page_number"]))
                    for page in stored_offsets
                ]
            else:
                curr_pos = 0
                for page in layout["pages"]:
                    page_number = page.get("page_number", 1)
                    page_text_length = len(page.get("text", ""))
                    page_offsets.append((curr_pos, curr_pos + page_text_length, page_number))
                    curr_pos += page_text_length + 2

        def _get_page_num(start: int) -> int | None:
            for p_start, p_end, p_num in page_offsets:
                if p_start <= start < p_end:
                    return p_num
            return None

        inputs = []
        for clause in clauses:
            cat = class_map.get(clause.id, "OTHER")
            page_num = _get_page_num(clause.source_start)
            inputs.append(
                InputClauseToExplain(
                    clause_id=clause.clause_id,
                    category=cat,
                    text=clause.text,
                    source_start=clause.source_start,
                    source_end=clause.source_end,
                    page_number=page_num,
                )
            )

        try:
            summary_output = self.explainer.generate_document_summary(inputs)
        except ExplanationError as exc:
            raise ExplanationGenerationError(str(exc)) from exc
        result = {
            "document_id": document_id,
            "original_filename": doc.original_filename,
            "title": summary_output.title,
            "document_type": summary_output.document_type,
            "executive_summary": summary_output.executive_summary,
            "summary_warnings": summary_output.summary_warnings,
            "key_points": [item.model_dump() for item in summary_output.key_points],
            "important_dates_fees": [item.model_dump() for item in summary_output.important_dates_fees],
            "user_obligations": [item.model_dump() for item in summary_output.user_obligations],
            "user_rights": [item.model_dump() for item in summary_output.user_rights],
            "total_clauses": len(clauses),
        }
        with _summary_cache_lock:
            _summary_cache[cache_key] = copy.deepcopy(result)
            _summary_cache.move_to_end(cache_key)
            while len(_summary_cache) > _SUMMARY_CACHE_MAX_ENTRIES:
                _summary_cache.popitem(last=False)
        return result


