"""OCR simulado para Modo_Local (Req. 4.5)."""
from __future__ import annotations


class StubOcr:
    """Devuelve el texto que PyMuPDF ya tenía para la página.

    El Extractor marca igualmente la página como procesada con OCR, de modo que
    el flujo (y `ocr_used`) se ejercita sin depender de Textract.
    """
    service_label = "OCR simulado"  # Recorrido (Req. 40.3)

    def __init__(self) -> None:
        self.calls = 0

    def ocr_page(self, png_bytes: bytes, fallback_text: str = "") -> str:
        self.calls += 1
        return fallback_text
