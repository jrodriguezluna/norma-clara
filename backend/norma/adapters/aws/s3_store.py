"""ObjectStore sobre Amazon S3 con URLs firmadas de 15 minutos (Req. 13.9, 19.2)."""
from __future__ import annotations

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

CONTENT_TYPES = {".pdf": "application/pdf", ".ics": "text/calendar", ".eml": "message/rfc822", ".json": "application/json"}


S3_CONFIG = Config(signature_version="s3v4", s3={"addressing_style": "virtual"})


def _content_type(key: str) -> str:
    for ext, ctype in CONTENT_TYPES.items():
        if key.lower().endswith(ext):
            return ctype
    return "application/octet-stream"


class S3ObjectStore:
    service_label = "Amazon S3"  # Recorrido (Req. 40.3)
    def __init__(self, bucket: str, region: str = "us-east-1", client=None) -> None:
        if not bucket:
            raise ValueError("BUCKET_NAME es obligatorio en Modo_AWS")
        self.bucket = bucket
        self.s3 = client or boto3.client("s3", region_name=region, config=S3_CONFIG)

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def get(self, key: str) -> bytes:
        try:
            return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                raise KeyError(key) from exc
            raise

    def exists(self, key: str) -> bool:
        try:
            self.s3.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return False
            raise

    def presigned_url(self, key: str, expires_s: int = 900) -> str:
        filename = key.rsplit("/", 1)[-1]
        return self.s3.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ResponseContentType": _content_type(key),
                "ResponseContentDisposition": f'inline; filename="{filename}"',
            },
            ExpiresIn=expires_s,
        )

    def delete_prefix(self, prefix: str) -> int:
        count = 0
        paginator = self.s3.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            objects = [{"Key": o["Key"]} for o in page.get("Contents", [])]
            if objects:
                self.s3.delete_objects(Bucket=self.bucket, Delete={"Objects": objects, "Quiet": True})
                count += len(objects)
        return count
