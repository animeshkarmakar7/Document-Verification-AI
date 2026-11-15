import xml.etree.ElementTree as ET
from dataclasses import dataclass
from io import BytesIO
from zipfile import ZipFile

from pypdf import PdfReader

from app.config.settings import settings


class OCRExtractionError(Exception):
    pass


@dataclass(frozen=True)
class OCRExtraction:
    text: str
    page_count: int
    layout: dict


class LocalOCRExtractor:
    provider = "local-text-extractor"

    def extract(
        self,
        content: bytes,
        extension: str,
    ) -> OCRExtraction:

        if extension == ".pdf":
            return self._extract_pdf(content)

        if extension == ".docx":
            return self._extract_docx(content)

        if extension in {".png", ".jpg", ".jpeg", ".webp", ".tiff"}:
            return self._extract_image(content, extension)

        raise OCRExtractionError(
            f"Unsupported file format for OCR: {extension}"
        )

    def _extract_pdf(self, content: bytes) -> OCRExtraction:
        reader = PdfReader(BytesIO(content))
        pages = []
        empty_page_numbers = []

        for index, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            if not page_text.strip():
                empty_page_numbers.append(index)
            pages.append(
                {
                    "page_number": index,
                    "text": page_text,
                }
            )

        if empty_page_numbers:
            scanned_pages = self._extract_scanned_pdf_pages(
                content=content,
                page_numbers=empty_page_numbers,
            )
            scanned_by_page = {
                page["page_number"]: page["text"]
                for page in scanned_pages
            }
            for page in pages:
                if not page["text"].strip():
                    page["text"] = scanned_by_page.get(page["page_number"], "")

        joined_text = "\n\n".join(page["text"] for page in pages)
        leading_trim = len(joined_text) - len(joined_text.lstrip())
        text = joined_text.strip()

        if not text:
            raise OCRExtractionError(
                "No text was extracted. This may be a scanned PDF "
                "that needs image-based Document OCR."
            )

        page_offsets = []
        offset = -leading_trim
        for page in pages:
            page_text = page["text"]
            page_offsets.append(
                {
                    "page_number": page["page_number"],
                    "source_start": max(offset, 0),
                    "source_end": max(offset + len(page_text), 0),
                }
            )
            offset += len(page_text) + 2

        return OCRExtraction(
            text=text,
            page_count=len(pages),
            layout={
                "pages": pages,
                "page_offsets": page_offsets,
            },
        )

    def _extract_scanned_pdf_pages(
        self,
        content: bytes,
        page_numbers: list[int],
    ) -> list[dict]:
        try:
            import pypdfium2 as pdfium
        except ImportError as exc:
            raise OCRExtractionError(
                "PDF contains scanned pages. Install pypdfium2 and run this "
                "document through the GPU OCR worker."
            ) from exc

        rendered_pages = []
        pdf = pdfium.PdfDocument(content)

        for start in range(0, len(page_numbers), settings.SCANNED_PDF_OCR_PAGE_BATCH_SIZE):
            batch = page_numbers[start : start + settings.SCANNED_PDF_OCR_PAGE_BATCH_SIZE]
            for page_number in batch:
                page = pdf[page_number - 1]
                bitmap = page.render(scale=2).to_pil()
                buffer = BytesIO()
                bitmap.save(buffer, format="PNG")
                extraction = self._extract_image(buffer.getvalue(), ".png")
                rendered_pages.append(
                    {
                        "page_number": page_number,
                        "text": extraction.text,
                    }
                )

        return rendered_pages

    def _extract_docx(self, content: bytes) -> OCRExtraction:
        namespace = {
            "w": (
                "http://schemas.openxmlformats.org/"
                "wordprocessingml/2006/main"
            )
        }

        with ZipFile(BytesIO(content)) as archive:
            document_xml = archive.read("word/document.xml")

        root = ET.fromstring(document_xml)
        paragraphs = []

        for paragraph in root.findall(".//w:p", namespace):
            parts = [
                node.text
                for node in paragraph.findall(".//w:t", namespace)
                if node.text
            ]
            if parts:
                paragraphs.append("".join(parts))

        text = "\n".join(paragraphs).strip()

        if not text:
            raise OCRExtractionError(
                "No text was extracted from the DOCX file."
            )

        return OCRExtraction(
            text=text,
            page_count=1,
            layout={
                "pages": [
                    {
                        "page_number": 1,
                        "text": text,
                    }
                ]
            },
        )

    def _extract_image(self, content: bytes, extension: str) -> OCRExtraction:
        try:
            import pytesseract
            from PIL import Image

            extracted_text = pytesseract.image_to_string(Image.open(BytesIO(content))).strip()

            if not extracted_text:
                raise OCRExtractionError(
                    f"No text could be extracted from image ({extension})."
                )

            return OCRExtraction(
                text=extracted_text,
                page_count=1,
                layout={
                    "pages": [
                        {
                            "page_number": 1,
                            "text": extracted_text,
                        }
                    ]
                },
            )
        except OCRExtractionError:
            raise
        except Exception as exc:
            raise OCRExtractionError(
                f"Local image OCR failed for {extension}: {exc}"
            ) from exc
