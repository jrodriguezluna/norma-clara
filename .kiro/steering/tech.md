---
inclusion: always
---

# Stack y forma de trabajo

- Backend: Python 3.13, FastAPI + Mangum, PyMuPDF, rapidfuzz, Pydantic. Pruebas con pytest + Hypothesis + moto.
- Frontend: React 19 + Vite + Tailwind 4, TypeScript, en español.
- Infra: AWS SAM (`template.yaml`), Lambda python3.13 x86_64, DynamoDB, S3, EventBridge Scheduler, SES, Bedrock (Claude Sonnet 4.6), Amplify Hosting para el frontend.
- No hay Docker en la máquina de desarrollo. PyMuPDF se empaqueta con `backend/scripts/package_lambda.py`.

## Arquitectura

- El núcleo (`backend/norma/core/`) es Python puro y determinístico. Nunca importa `boto3` ni hace I/O directo: todo pasa por los puertos de `norma/ports.py`, con implementación local y AWS.
- Toda regla nueva del núcleo lleva prueba. Si es una invariante (idempotencia, orden, subconjunto, round trip), va como propiedad de Hypothesis con `max_examples=100`.
- Las respuestas del modelo se validan con Pydantic y las citas pasan por el guardrail. No se muestra texto del modelo como cita sin verificar.

## Comandos

```bash
# Pruebas backend (desde backend/)
APP_MODE=local BEDROCK_MODE=mock ../.venv/bin/pytest
# Build frontend (desde frontend/)
npm run build
# API local (desde backend/)
APP_MODE=local BEDROCK_MODE=mock ../.venv/bin/uvicorn norma.api.app:create_app --factory --port 8000
```

## Reglas de operación

- No ejecutar comandos `aws`, `sam deploy` ni llamadas reales a Bedrock sin confirmación explícita del usuario en la conversación. Indicar antes el costo estimado.
- Presupuesto de la cuenta: alarma en 10 USD y créditos que vencen el 16-01-2027. Cualquier cambio que aumente llamadas a Bedrock o descargas programadas debe estimar su costo.
- Respetar a los portales oficiales: no descargar un documento si sus metadatos indican que no cambió, y limitar las revisiones manuales repetidas.
- Mantener la paridad Modo_Local / Modo_AWS: una función nueva del repositorio se implementa en SQLite y en DynamoDB, con prueba en ambos.
