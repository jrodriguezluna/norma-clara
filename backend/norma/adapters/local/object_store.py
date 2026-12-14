"""ObjectStore sobre disco local (`local_data/s3/`)."""
from __future__ import annotations

import shutil
from pathlib import Path
from urllib.parse import quote


class LocalObjectStore:
    service_label = "Disco local"  # Recorrido (Req. 40.3)
    def __init__(self, root: str | Path, public_base_url: str = "http://localhost:8000") -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.public_base_url = public_base_url.rstrip("/")

    def path_for(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents and path != self.root:
            raise ValueError(f"Clave fuera del almacenamiento: {key}")
        return path

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        path = self.path_for(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)

    def get(self, key: str) -> bytes:
        path = self.path_for(key)
        if not path.is_file():
            raise KeyError(key)
        return path.read_bytes()

    def exists(self, key: str) -> bool:
        try:
            return self.path_for(key).is_file()
        except ValueError:
            return False

    def presigned_url(self, key: str, expires_s: int = 900) -> str:
        # Mismo contrato que una URL firmada: la ruta local sirve el archivo
        # con Content-Type correcto y Content-Disposition inline (Req. 18.4).
        return f"{self.public_base_url}/api/local-files/{quote(key)}"

    def delete_prefix(self, prefix: str) -> int:
        path = self.path_for(prefix.rstrip("/"))
        if path.is_dir():
            count = sum(1 for p in path.rglob("*") if p.is_file())
            shutil.rmtree(path)
            return count
        if path.is_file():
            path.unlink()
            return 1
        return 0
