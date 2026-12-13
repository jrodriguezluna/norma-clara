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
**Agente de Compliance Silencioso** para equipos de licitaciones públicas y comercio exterior. Funciona como un **"GitHub Pull Request autónomo" para anexos legales y normativos**: vigila fuentes oficiales en PDF, descarta modificaciones cosméticas sin generar fatiga de alertas, verifica determinísticamente cada cita extraída y propone acciones ejecutables (correo, calendario, checklist) bajo aprobación humana (*Human-in-the-Loop*).

---

## 2. Diagrama de Arquitectura (Listo para `README.md` en GitHub)

```mermaid
flowchart TD
    EB[Amazon EventBridge Scheduler] -->|Cron 6h / Trigger Manual API| L1[Lambda: Ingest & Diff Engine]
    UI[Frontend Web: Legal PR Diff] -->|API Gateway HTTP API| L1
    
    L1 -->|1. Descarga PDF| EXT[(Portales Oficiales Chile: Mercado Público / Aduanas)]
    L1 -->|2. SHA-256 + Historial| DDB[(Amazon DynamoDB)]
    L1 -->|3. Guarda v1/v2 y parsed| S3[(Amazon S3 - Versioning ON)]
    L1 -->|Solo si < 100 chars/pág| TXT[Amazon Textract OCR]
    
    L1 -->|4. Solo Hunks Modificados| BDR[Amazon Bedrock Converse API]
    BDR -->|JSON Estricto Tool Use| L1
    L1 -->|5. Guardrail Determinístico Python| DDB
    
    UI -->|6. Aprobar Acción| L2[Lambda: Action Dispatcher]
    L2 -->|Leer Acción + Secrets| DDB
    L2 -->|Ejecutar| TK[Toolkit de Integración Reto 5: Correo / Calendar / Tasks]
```

---

## 3. Arquitectura Serverless en AWS (Detalle Técnico)

Todo el sistema opera bajo demanda (*pay-per-use*). Si no hay cambios en los documentos vigilados, el costo en reposo tiende a cero.

| Capa | Servicio AWS | Configuración Recomendada | Responsabilidad Exacta |
| :--- | :--- | :--- | :--- |
| **Orquestación** | Amazon EventBridge Scheduler | Regla `rate(6 hours)` + disparo manual vía API | Ejecuta el ciclo de vigilancia de forma autónoma sin servidores encendidos. |
| **Ingesta y Diff** | AWS Lambda (Python 3.12) | Memoria: `1024 MB`, Timeout: `60 s`, Layer con `PyMuPDF` (`fitz`) + `rapidfuzz` | Descarga PDF, calcula `SHA-256`, limpia encabezados/pies, calcula diff por párrafos, invoca Bedrock y ejecuta el guardrail de citas. |
| **OCR Condicional** | Amazon Textract | `DetectDocumentText` (síncrono para PDFs cortos) o `StartDocumentTextDetection` (asíncrono para multipágina) | Se invoca **únicamente** si el texto extraído por `PyMuPDF` promedia menos de $100$ caracteres por página (PDF escaneado). |
| **Almacenamiento Forense** | Amazon S3 | Versioning habilitado, cifrado SSE-S3, CORS habilitado para pre-signed URLs | Guarda binarios inmutables (`raw/`), texto normalizado (`parsed/`) y artefactos de diff (`diffs/`). |
| **Análisis Semántico** | Amazon Bedrock | Converse API (`Claude 3.5 Sonnet` o `Amazon Nova Pro`), `temperature = 0.0` | Evalúa exclusivamente los *hunks* modificados + 2 párrafos de contexto; devuelve clasificación y acciones en JSON estricto. |
| **Persistencia** | Amazon DynamoDB | Modo `On-Demand` (PAY_PER_REQUEST), 3 tablas | Almacena fuentes vigiladas, historial de versiones, log de ruido descartado, hallazgos y estado de acciones. |
| **Ejecución de Acciones** | Lambda Action Dispatcher | Memoria: `256 MB`, Timeout: `30 s` + AWS Secrets Manager | Traduce acciones aprobadas por el usuario en ejecuciones reales usando el toolkit oficial del Reto 5. |
| **API y Frontend** | API Gateway (HTTP API) + S3/CloudFront (o AWS Amplify) | Rutas REST protegidas por API Key simple de demo | Expone el dashboard "Legal PR Diff", descarga de PDFs vía Pre-Signed URLs y disparo manual. |

---

## 4. El Embudo Anti-Ruido de 4 Etapas (Núcleo Diferenciador)

El fallo más común en monitores normativos es la fatiga de alertas por cambios irrelevantes (re-subidas con nueva fecha de impresión, logos o correcciones tipográficas). El sistema aplica cuatro filtros secuenciales:

### Etapa 0: Identidad de Bytes ($0\text{ ms}$ LLM, $\$0$)
1. Consulta encabezados HTTP (`ETag`, `Last-Modified`) o descarga el binario del PDF.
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

* **Reintentos ante Throttling:** Backoff exponencial (máximo 3 intentos) para `ThrottlingException` de Amazon Bedrock y errores HTTP transitorios (`502/503/504`) en portales estatales.
* **Dead Letter Queue (DLQ):** Cola SQS simple conectada a la Lambda de Ingesta para no perder fallos silenciosos durante ejecuciones programadas.
* **Logs Estructurados (CloudWatch JSON):** Cada ejecución emite un evento JSON con `source_id`, `stage_stopped` (`STAGE_0_HASH`, `STAGE_1_DIFF`, `STAGE_2_COSMETIC`, `STAGE_3_CRITICAL`), `ocr_used`, `tokens_saved_pct` y `latency_ms`. Esto sirve como evidencia técnica directa para el jurado.

---

## 6. Estructura de Buckets S3 y Seguridad IAM

### Prefijos en S3
```text
s3://compliance-sentinel-{env}/
├── raw/{source_id}/{version_ts}.pdf          # PDF original inmutable (Versioning ON)
├── parsed/{source_id}/{version_ts}.json      # Texto limpio por página + metadatos OCR
└── diffs/{source_id}/{v1_ts}_vs_{v2_ts}.json # Hunks determinísticos enviados a Bedrock
```

### Principio de Mínimo Privilegio (IAM)
* **`IngestLambdaRole`:** `s3:PutObject`, `s3:GetObject` (solo en el bucket del proyecto), `dynamodb:GetItem/PutItem/UpdateItem/Query`, `textract:DetectDocumentText`, `bedrock:InvokeModel`.
* **`ActionDispatcherRole`:** `dynamodb:GetItem/UpdateItem` en `ComplianceEvents`, `secretsmanager:GetSecretValue` (solo para el secreto del toolkit de integración).
* **Acceso a PDFs desde Frontend:** Nunca hacer público el bucket S3. La API genera **Pre-Signed URLs** con expiración de 15 minutos cuando el usuario hace clic en `Ver PDF v1` o `Ver PDF v2`.

---

## 7. Estructura del Repositorio GitHub (Nivel Ganador)

Un jurado técnico siempre revisa el repositorio de GitHub. Esta estructura demuestra orden, reproducibilidad y separación de responsabilidades:

```text
compliance-sentinel-aws/
├── README.md                          # Pitch visual, diagrama Mermaid, capturas, guía de despliegue en 3 comandos
├── template.yaml                      # Infraestructura como Código (AWS SAM) lista para `sam build && sam deploy`
├── .env.example                       # Variables requeridas sin exponer secretos reales
├── .gitignore                         # Ignora .env, __pycache__, node_modules, .aws-sam/
├── docs/                              # Documentación de arquitectura y decisiones técnicas
│   ├── 01_arquitectura_aws.md
│   ├── 02_contratos_datos_y_prompts.md
│   ├── 03_ux_ui_y_puntos_wow.md
│   └── 04_datos_reales_y_guion_demo.md
├── backend/
│   ├── requirements.txt               # PyMuPDF, rapidfuzz, boto3, requests
│   ├── connectors/
│   │   ├── base.py                    # Interfaz abstracta BaseConnector
│   │   ├── chile_mercado_publico.py   # Conector real para bases/modificaciones de ChileCompra
│   │   ├── chile_aduanas.py           # Conector real para resoluciones de Aduanas Chile
│   │   └── manual_upload.py           # Respaldo por subida directa / reenvío
│   ├── engine/
│   │   ├── extractor.py               # PyMuPDF + limpieza headers/footers + fallback Textract
│   │   ├── diff_engine.py             # difflib por párrafos + extracción de hunks con contexto
│   │   ├── bedrock_client.py          # Converse API + Tool Use + System Prompt
│   │   └── citation_guardrail.py      # Verificador determinístico exacto + rapidfuzz
│   ├── handlers/
│   │   ├── ingest_handler.py          # Entrypoint Lambda de vigilancia
│   │   ├── api_handler.py             # Endpoints REST (radar, detalle PR diff, pre-signed URLs)
│   │   └── action_dispatcher.py       # Adaptador hacia el toolkit de integración del Reto 5
│   └── tests/
│       ├── test_noise_filter.py       # Tests unitarios: verifica que ruido cosmético = 0 alertas
│       └── test_citation_guardrail.py # Tests unitarios: verifica rechazo de citas inventadas
├── frontend/                          # React + Vite + Tailwind CSS (estética Legal PR Diff)
│   ├── src/
│   │   ├── pages/RadarPage.tsx
│   │   ├── pages/LegalDiffPage.tsx
│   │   └── components/ActionConsole.tsx
│   └── package.json
└── samples/                           # Casos reales precargados para reproducir la demo en 1 clic
    ├── case_1_no_change/
    ├── case_2_cosmetic_noise/
    └── case_3_critical_change/
```

### Qué debe incluir el `README.md` principal en GitHub
1. **Resumen de 3 líneas** con la analogía *"GitHub Pull Request autónomo para anexos legales"*.
2. **Diagrama Mermaid** de la arquitectura AWS.
3. **Tabla de los 3 casos de prueba** (sin cambios, ruido cosmético, cambio crítico) con instrucciones para correr `pytest` y ver pasar los tests del guardrail anti-alucinaciones.
4. **Despliegue reproducible** en 3 comandos (`sam build`, `sam deploy --guided`, `npm run dev`).

---

## 8. Estimación Real de Costos (Hackathon y Operación)

| Escenario | Servicios Activados | Costo Estimado |
| :--- | :--- | :--- |
| **100 revisiones sin cambios** | EventBridge + Lambda (`SHA-256`) + DynamoDB | $\approx \$0.00$ (dentro de AWS Free Tier) |
| **10 cambios cosméticos descartados en Etapa 1** | Lambda + S3 + DynamoDB | $\approx \$0.00$ (0 tokens de Bedrock) |
| **1 cambio crítico en PDF de 70 páginas** | Lambda + S3 + Bedrock (solo ~1.500 tokens de hunks en lugar de ~45.000) | $< \$0.02\text{ USD}$ por evento |