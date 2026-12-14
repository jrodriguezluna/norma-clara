"""OCR con Amazon Textract `DetectDocumentText`, una llamada por página (Req. 4.4)."""
from __future__ import annotations

import boto3


class TextractOcr:
    service_label = "Amazon Textract"  # Recorrido (Req. 40.3)
    def __init__(self, region: str = "us-east-1", client=None) -> None:
        self._client = client
        self.region = region

    @property
    def client(self):
        if self._client is None:
            self._client = boto3.client("textract", region_name=self.region)
        return self._client

    def ocr_page(self, png_bytes: bytes, fallback_text: str = "") -> str:
        resp = self.client.detect_document_text(Document={"Bytes": png_bytes})
        lines = [b["Text"] for b in resp.get("Blocks", []) if b.get("BlockType") == "LINE" and b.get("Text")]
        return "\n".join(lines)
