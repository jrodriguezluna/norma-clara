# 01. Arquitectura AWS, Embudo Anti-Ruido y Estructura de GitHub

> **Actualización (spec `.kiro/specs/norma-clara`)** — estas decisiones reemplazan lo indicado más abajo:
> - **Acciones 100% AWS nativas**: el "toolkit de integración" del Reto 5 (Agent Toolkit for AWS) no envía correos ni crea eventos. Las acciones se ejecutan con **Amazon SES** (correo + copia `.eml` en `outbox/`), **EventBridge Scheduler** (recordatorio de una sola ejecución a las 09:00 `America/Santiago` del día anterior, `ActionAfterCompletion = DELETE`, con rol de ejecución propio) y **DynamoDB** (checklist). No hay Secrets Manager ni OAuth.
> - **Una Lambda de API** (FastAPI + Mangum, 1024 MB / 29 s) atiende Radar, Inspector, acciones y demo; la **Lambda de ingesta** (1024 MB / 600 s) corre cada 6 horas con DLQ en SQS. Runtime `python3.13` x86_64.
> - **Sin API Key**: HTTP API no la soporta; se usa throttling 5 req/s, ráfaga 10, y CORS limitado al dominio de Amplify y `http://localhost:5173`.
> - **Presupuesto de tiempo**: 25 s por ciclo manual (corte de 30 s de API Gateway) y 120 s por fuente en el ciclo programado.
> - **Textract síncrono por página**: `DetectDocumentText` sobre PNG renderizados, máximo 15 páginas (`OCR_PAGE_LIMIT`).
> - **Frontend en AWS Amplify Hosting**, fuera del template SAM. Modelo por defecto `us.anthropic.claude-sonnet-4-6` (configurable con `BEDROCK_MODEL_ID`).
> - **PyMuPDF sin Docker**: wheels `manylinux` x86_64 con `backend/scripts/package_lambda.py`.
> - **Versión_Pendiente**: un `ANALYSIS_FAILED` no avanza `last_sha256`; el ciclo siguiente reanaliza la misma Versión.
> - Alarma de **AWS Budgets** de 10 USD/mes incluida en el template.


## 1. Propósito del Sistema
**Norma Clara**, un monitor de cambios silenciosos en normas chilenas, para equipos de licitaciones públicas, comercio exterior y empleadores. Funciona como un **"GitHub Pull Request autónomo" para anexos legales y normativos**: vigila fuentes oficiales en PDF, descarta modificaciones cosméticas sin generar fatiga de alertas, verifica determinísticamente cada cita extraída y propone acciones (correo, recordatorio de plazo, checklist) bajo aprobación humana (*Human-in-the-Loop*).

---

## 2. Diagrama de Arquitectura
Versión editable con íconos oficiales de AWS: [`docs/diseno/arquitectura.drawio`](diseno/arquitectura.drawio) (páginas "Arquitectura AWS" y "Flujo de una Revisión").
```mermaid
flowchart TD
    FE[Frontend React + Vite<br/>AWS Amplify Hosting] -->|REST| APIGW[API Gateway HTTP API<br/>throttling 5 rps / ráfaga 10]
    APIGW --> APIL[Lambda API<br/>FastAPI + Mangum]
    EB[EventBridge Scheduler<br/>rate 6 h] --> ING[Lambda Ingesta]
    EB -. fallo tras 2 reintentos .-> DLQ[(SQS DLQ)]
    APIL --> CORE[Núcleo de compliance]
    ING --> CORE
    CORE -->|1. Descarga| EXT[Portales oficiales<br/>BCN Ley Chile, DT, ChileCompra, Aduanas]
    CORE --> S3[(Amazon S3<br/>raw, parsed, diffs, outbox, uploads)]
    CORE --> DDB[(Amazon DynamoDB<br/>4 tablas)]
    CORE -->|solo PDFs escaneados| TXT[Amazon Textract]
    CORE -->|solo hunks| BDR[Amazon Bedrock<br/>Claude Sonnet 4.6]
    ING -->|Aviso al owner_email| SES[Amazon SES]
    APIL -->|acción aprobada: correo| SES
    APIL -->|acción aprobada: recordatorio| SCH[EventBridge Scheduler<br/>una sola ejecución]
    SCH -->|09:00 America/Santiago| SES
    APIL -->|acción aprobada: checklist| DDB
    BUD[AWS Budgets 10 USD/mes]
```
---
## 3. Arquitectura Serverless en AWS (Detalle Técnico)
Todo el sistema opera bajo demanda (*pay-per-use*). Si no hay cambios en los documentos vigilados, el costo en reposo tiende a cero. La fuente de verdad es `template.yaml`.
| Capa | Servicio AWS | Configuración | Responsabilidad |
| :--- | :--- | :--- | :--- |
| **Frontend** | AWS Amplify Hosting | Fuera del template SAM; la URL de la API va en `VITE_API_URL` | Sirve la app React (Radar, Inspector, consola de acciones). |
| **API** | Amazon API Gateway (HTTP API) | Ruta `/api/{proxy+}`, throttling 5 req/s y ráfaga 10, CORS limitado al dominio de Amplify y `http://localhost:5173`. Sin API Key | Entrada única de la interfaz. |
| **Lógica de API** | AWS Lambda `ApiFunction` | Python 3.13 x86_64, 1024 MB, 29 s (corte de API Gateway) | FastAPI + Mangum: Radar, Inspector, revisión manual, subida manual, URLs prefirmadas, aprobación o descarte de acciones y reinicio de la demo. Las acciones aprobadas se ejecutan aquí, no en otra Lambda. |
| **Orquestación** | EventBridge Scheduler (`ScheduleV2`) | `rate(6 hours)`, 2 reintentos, edad máxima del evento 3600 s | Dispara el ciclo de vigilancia. |
| **Ingesta y Diff** | AWS Lambda `IngestFunction` | 1024 MB, 600 s; 120 s por fuente | Descarga, SHA-256, normalización, diff, Bedrock, guardrail y Aviso por correo de cambios críticos. |
| **Fallos de ingesta** | Amazon SQS | Cola DLQ, retención 14 días, cifrada | Recibe los disparos programados que fallan. |
| **OCR condicional** | Amazon Textract | `DetectDocumentText` síncrono sobre PNG, máximo 15 páginas (`OCR_PAGE_LIMIT`) | Solo si PyMuPDF extrae menos de 100 caracteres por página. |
| **Análisis semántico** | Amazon Bedrock | Converse API, inference profile `us.anthropic.claude-sonnet-4-6`, `temperature = 0`, Tool Use | Evalúa solo los hunks modificados con 2 párrafos de contexto. Las respuestas se validan con Pydantic. |
| **Almacenamiento** | Amazon S3 | Versionado, SSE-S3, acceso público bloqueado, TLS obligatorio, versiones antiguas expiran a los 30 días | PDFs y artefactos. Se entregan con URLs prefirmadas de 15 minutos. |
| **Persistencia** | Amazon DynamoDB | `PAY_PER_REQUEST`, 4 tablas | `WatchSources`, `DocumentVersions`, `ComplianceEvents` (índice `StatusIndex`) y `CheckRuns` (TTL de 90 días). |
| **Correo** | Amazon SES | Remitente verificado; tope diario `DAILY_EMAIL_CAP` (20) para acciones y `DAILY_NOTICE_CAP` (10) para avisos | Correo de una acción aprobada, y Aviso por correo al `owner_email` con texto fijo (no es una acción). Cada envío deja una copia `.eml` en `outbox/`. |
| **Recordatorios** | EventBridge Scheduler (grupo `<stack>-actions`) | Una sola ejecución a las 09:00 `America/Santiago` del día anterior al plazo, `ActionAfterCompletion = DELETE`, rol `SchedulerSesRole` | Envía el recordatorio por SES. Solo se crea tras la aprobación de una persona. |
| **Costos** | AWS Budgets | 10 USD/mes; aviso al 80% real y al 100% proyectado | Alarma por correo. |

**Fuentes de datos externas.** El conector `bcn://` (BCN Ley Chile) consulta primero los metadatos de vigencia y no descarga el PDF si no hay una vigencia nueva. Los conectores HTTP (`CHILE_HTTP`, `CHILE_ADUANA`) leen `Last-Modified` para la fecha de publicación. También existe la subida manual.

**Carga_Historica.** Es un script local (`backend/scripts/backfill.py`), no un servicio de AWS. Procesa las versiones reales de `history/` en orden y guarda `analysis_cache/` para que el análisis sea reproducible. Las llamadas a Bedrock de este script requieren confirmación y estimación de costo.
---
## 4. El Embudo Anti-Ruido de 4 Etapas (Núcleo Diferenciador)

El fallo más común en monitores normativos es la fatiga de alertas por cambios irrelevantes (re-subidas con nueva fecha de impresión, logos o correcciones tipográficas). El sistema aplica cuatro filtros secuenciales:

### Etapa 0: Identidad de Bytes ($0\text{ ms}$ LLM, $\$0$)
1. Descarga el PDF. En BCN Ley Chile consulta antes los metadatos de vigencia y, si no hay una vigencia nueva, reutiliza los bytes ya guardados (la exportación incluye la fecha de generación y sus bytes cambian cada día).
2. Calcula el hash `SHA-256` del archivo.
3. Compara contra `last_sha256` en `WatchSources` (DynamoDB).
4. **Si coincide:** registra `NO_CHANGE` en logs estructurados y finaliza en $< 500\text{ ms}$.

### Etapa 1: Normalización y Diff Determinístico (Python puro, $\$0$)
1. Extrae texto página por página conservando `(page_number, raw_text)`.
2. Si el promedio de caracteres por página es $< 100$, activa **Amazon Textract** y marca `ocr_used = true`.
3. **Limpieza de ruido estructural:**
   * Detecta líneas repetitivas que aparecen en más del $70\%$ de las páginas (encabezados institucionales, numeración `"Página X de Y"`, fechas de emisión en pie de página) y las excluye del cálculo de diff.
   * Normaliza espacios múltiples, saltos de línea rotos (`-\n`) y caracteres invisibles.
4. Ejecuta `difflib.SequenceMatcher` a nivel de párrafo/cláusula entre `v1` y `v2`.
5. **Si no existen diferencias tras normalizar:** registra `COSMETIC_DISCARDED` en `ComplianceEvents` (log de ruido) y finaliza **sin alertar al usuario**.

### Etapa 2: Evaluación Semántica Focalizada (Amazon Bedrock)
1. Empaqueta únicamente los bloques modificados (*hunks* eliminados e insertados), sus números de página en `v1` y `v2`, y 2 párrafos adyacentes de contexto.
2. Registra la métrica `token_reduction_pct` comparando el tamaño del documento completo vs. el tamaño de los *hunks* enviados (típicamente $> 85\%$ de ahorro).
3. Invoca Bedrock Converse API con **Tool Use** forzado para garantizar salida JSON estricta.
4. Bedrock clasifica el cambio en:
   * `COSMETIC`: ortografía, redacción equivalente o renumeración sin efecto → se guarda en **Ruido Descartado** (0 alertas).
   * `OPERATIONAL`: altera plazos, multas, garantías, aranceles, certificados exigidos o criterios de evaluación → pasa a Etapa 3.

### Etapa 3: Guardrail Determinístico Anti-Alucinaciones (Python puro)
Ningún equipo legal o de aduanas confía a ciegas en un resumen generado por IA. Antes de persistir cualquier hallazgo:
1. El validador busca literalmente `verbatim_before` en el texto extraído de `page_v1` y `verbatim_after` en `page_v2`.
2. Si la coincidencia exacta falla por saltos de línea menores, aplica `rapidfuzz.fuzz.partial_ratio` con umbral mínimo $\ge 92$.
3. **Si pasa:** marca `citation_verified = true` y guarda `verification_score`.
4. **Si falla:** ejecuta un único reintento con Bedrock indicando el error de cita; si vuelve a fallar, marca `citation_verified = false` con advertencia explícita en la UI. Jamás oculta un fallo de verificación.

---

## 5. Resiliencia, Límites y Observabilidad
* **Reintentos:** backoff exponencial ante `ThrottlingException` de Bedrock y errores HTTP transitorios (`502/503/504`) de los portales.
* **Presupuesto de tiempo:** 25 s por ciclo manual y 120 s por fuente en el ciclo programado. Si Bedrock falla o se acaba el tiempo, la Versión queda pendiente (`ANALYSIS_FAILED` no avanza `last_sha256`) y se reanaliza en el ciclo siguiente.
* **Dead Letter Queue:** cola SQS conectada al schedule de la Lambda de Ingesta para no perder fallos silenciosos.
* **Revisiones:** cada pasada de vigilancia queda en `CheckRuns` con TTL de 90 días, con el detalle de las 4 etapas (`hash`, `diff`, `semantic`, `guardrail`).
* **Logs estructurados (CloudWatch JSON):** cada ciclo emite `source_id`, `stage_stopped` (`STAGE_0_HASH`, `STAGE_1_DIFF`, `STAGE_2_COSMETIC`, `STAGE_3_CRITICAL`), `ocr_used`, `tokens_saved_pct` y `latency_ms`.
---
## 6. Estructura de Buckets S3 y Seguridad IAM
### Prefijos en S3
```text
s3://<bucket>/
├── raw/{source_id}/...        # PDF original inmutable (versionado)
├── parsed/{source_id}/...     # Texto limpio por página + metadatos OCR
├── diffs/{source_id}/...      # Hunks determinísticos enviados a Bedrock
├── outbox/...                 # Copia .eml de cada correo enviado, y archivos .ics
├── uploads/...                # PDFs subidos a mano
└── analysis_cache/...         # Análisis reproducibles de la Carga_Historica
```
### Principio de mínimo privilegio (IAM)
* **`ApiFunction`:** CRUD sobre las 4 tablas y el bucket; `bedrock:InvokeModel` solo sobre el inference profile y el modelo base en `us-east-1`, `us-east-2` y `us-west-2`; `textract:DetectDocumentText`; `ses:SendEmail` solo sobre la identidad del remitente y la de `owner_email`; `scheduler:CreateSchedule` solo en el grupo de acciones; `iam:PassRole` solo para `SchedulerSesRole` y solo hacia `scheduler.amazonaws.com`.
* **`IngestFunction`:** lo mismo, sin `scheduler:CreateSchedule` ni `iam:PassRole`.
* **`SchedulerSesRole`:** puede ser asumido solo por `scheduler.amazonaws.com` desde esta cuenta, y solo permite `ses:SendEmail` sobre las mismas identidades.
* **Bucket:** nunca público. La API genera URLs prefirmadas de 15 minutos para `Ver PDF v1` y `Ver PDF v2`.
---
## 7. Estructura del Repositorio
```text
norma-clara/
├── README.md                  # Pitch, diagrama, embudo, fuentes reales
├── template.yaml              # Infraestructura como código (AWS SAM)
├── amplify.yml                # Build del frontend en Amplify
├── samconfig.toml
├── config/                    # sources.demo.yaml, history.demo.yaml, analysis_cache/
├── history/                   # PDFs reales de versiones anteriores (verificados por SHA-256)
├── samples/                   # Casos de prueba: sin cambios, ruido cosmético, cambio crítico
├── docs/                      # Esta documentación y docs/diseno/arquitectura.drawio
├── backend/
│   ├── handlers/              # api_handler.py (Mangum), ingest_handler.py
│   ├── scripts/               # package_lambda.py, seed.py, backfill.py, verify_deploy.py, ...
│   ├── tests/                 # pytest + Hypothesis + moto
│   └── norma/
│       ├── core/              # Núcleo puro: extractor, normalizer, diff_engine, citation_guardrail, pipeline, notice, deadline
│       ├── ports.py           # Puertos: repositorio, almacén de objetos, OCR, analizador, acciones, notificador
│       ├── adapters/local/    # SQLite + sistema de archivos
│       ├── adapters/aws/      # DynamoDB, S3, Textract, SES, Scheduler
│       ├── analysis/          # Cliente Bedrock, mock, cache, prompts
│       ├── connectors/        # bcn, http_connector, manual, demo_connector
│       ├── actions/           # Dispatcher de acciones aprobadas y artefactos (.eml, .ics)
│       └── api/               # app.py (FastAPI)
└── frontend/                  # React 19 + Vite + Tailwind 4 (Home, Radar, Activity, Inspector)
```
El núcleo nunca importa `boto3`: todo pasa por los puertos, con implementación local (Modo_Local) y AWS (Modo_AWS).
---
## 8. Estimación Real de Costos (Hackathon y Operación)

| Escenario | Servicios Activados | Costo Estimado |
| :--- | :--- | :--- |
| **100 revisiones sin cambios** | EventBridge + Lambda (`SHA-256`) + DynamoDB | $\approx \$0.00$ (dentro de AWS Free Tier) |
| **10 cambios cosméticos descartados en Etapa 1** | Lambda + S3 + DynamoDB | $\approx \$0.00$ (0 tokens de Bedrock) |
| **1 cambio crítico en PDF de 70 páginas** | Lambda + S3 + Bedrock (solo ~1.500 tokens de hunks en lugar de ~45.000) | $< \$0.02\text{ USD}$ por evento |