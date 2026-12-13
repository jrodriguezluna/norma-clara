"""Lambda de la API: FastAPI detrás de API Gateway HTTP API vía Mangum (Req. 18.3)."""
from __future__ import annotations

import logging

from mangum import Mangum

from norma.api.app import create_app

logging.getLogger().setLevel(logging.INFO)

app = create_app()
handler = Mangum(app, lifespan="off")
