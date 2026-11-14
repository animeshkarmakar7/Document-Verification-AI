from unittest.mock import MagicMock
import pytest
from app.services.ocr_extractor import LocalOCRExtractor


def test_image_ocr_success(monkeypatch):
    extractor = LocalOCRExtractor()
    monkeypatch.setattr("pytesseract.image_to_string", lambda image: "1. Rent Payment\nTenant agrees to pay $1000 monthly.")
    monkeypatch.setattr("PIL.Image.open", lambda image: object())
    result = extractor.extract(b"image-bytes", ".png")
    assert result.text.startswith("1. Rent Payment")
    assert result.page_count == 1
