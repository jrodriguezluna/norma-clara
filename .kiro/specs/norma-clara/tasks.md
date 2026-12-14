# Implementation Plan: Norma Clara

## Overview

Implementación en Python 3.13 (backend, Hypothesis y pytest) y TypeScript (frontend React + Vite + Tailwind). El orden es: datos de muestra, núcleo determinístico sin AWS, adaptadores locales, pipeline, API, adaptadores AWS (probados con moto), frontend, infraestructura y entregables. Hasta la tarea 14 todo es offline (Fase 1 del documento `05`): no se ejecutan comandos `aws` ni `sam deploy`. La tarea 13 agrega los perfiles de despliegue (`demo` y `produccion`) y la instalación para empresas. La tarea 14 es una pausa obligatoria para confirmar con el usuario antes de desplegar. Las tareas 16 a 24 implementan la segunda ampliación (fuentes reales, historial y línea de tiempo); la tarea 23 es otra pausa obligatoria antes de usar Bedrock real y AWS. Las tareas 27 a 30 implementan el aviso por correo de cambios críticos (Requirements 41 y 42); la tarea 29 es una pausa obligatoria antes de `sam deploy`, y el video (25.1) se graba después para mostrar el aviso. Las tareas marcadas con `*` son opcionales (pruebas de propiedades y pruebas de ejemplo adicionales).

Prerrequisito del entorno (lo instala el usuario, ver README): Python 3.13 en el PATH, AWS SAM CLI, AWS CLI v2 y Node 22.

## Tasks

- [x] 1. Estructura del proyecto, contratos base y datos de muestra
  - [x] 1.1 Crear el esqueleto del repositorio y la configuración
    - Crear `backend/`, `frontend/`, `samples/`, `docs/`, `.github/workflows/` y el entorno virtual con `python3.13 -m venv .venv`
    - `backend/requirements.txt` solo con dependencias de ejecución (fastapi, mangum, pydantic, pymupdf, rapidfuzz, boto3, httpx, python-multipart); `backend/requirements-dev.txt` con `-r requirements.txt` más pytest, hypothesis y moto
    - Verificar que `.gitignore` excluye `.env`, `local_ops/`, `local_data/`, `.aws-sam/`, `.venv/`, `node_modules/` y `__pycache__/`, y crear `.env.example` sin valores reales (incluye `DAILY_EMAIL_CAP`, `SES_SENDER`, `SCHEDULER_ROLE_ARN`, `SCHEDULE_GROUP`)
    - Implementar `config.py` que lee `APP_MODE`, `BEDROCK_MODE`, `BEDROCK_MODEL_ID` (por defecto `us.anthropic.claude-sonnet-4-6`) y demás variables
    - _Requirements: 7.4, 15.10, 18.2, 19.7, 19.8, 20.2, 20.3_
  - [x] 1.2 Definir modelos Pydantic y puertos
    - `models.py`: WatchSource (con `connector_type` restringido a `CHILE_MP`, `CHILE_ADUANA`, `MANUAL`, `DEMO`, `latest_version_ts`, `latest_critical_event_id`, `checklist`, `demo_cursor`), Version (con `ocr_warning` y `pipeline_outcome` incluido `ANALYSIS_FAILED`; `version_ts` en formato `YYYYMMDDTHHMMSSZ`), Event (con `event_type`, `stage_stopped`, `latency_ms`, `hunks_truncated`, `analysis_cached`), Change (con `score_before`, `score_after`, `numeric_mismatch`), ProposedAction (con `due_date_past`, `artifact_key`, `external_id`), `EditedPayload` con `extra="forbid"` y largos máximos, y esquema del Tool Schema
    - Generador de `event_id` `evt-{YYYYMMDDTHHMMSSZ}-{6 hex}`
    - `ports.py`: `ObjectStore`, `Repository`, `OcrProvider`, `Connector` (con `advance`), `ActionAdapter` según el diseño
    - _Requirements: 1.1, 1.2, 2.1, 3.6, 9.2, 9.3, 9.4, 9.8, 9.9, 14.10, 15.1, 18.1_
  - [x] 1.3 Obtener los PDFs oficiales y crear los casos de muestra
    - El usuario descarga los PDFs oficiales reales (Mercado Público o Aduanas, de 3 o más páginas) y la resolución modificatoria que sirve de base al caso 3
    - `scripts/make_cosmetic_variant.py` (solo pie o fecha de impresión) y `scripts/make_critical_variant.py` (redacción e inserción con PyMuPDF según `samples/case_3_critical_change/replacements.json`, con fechas posteriores a la evaluación del jurado)
    - Poblar `samples/case_1_no_change`, `case_2_cosmetic_noise` y `case_3_critical_change`, y registrar en `samples/README.md` la fuente oficial de cada PDF
    - _Requirements: 17.1, 17.2, 17.6_

- [x] 2. Núcleo de compliance determinístico
  - [x] 2.1 Implementar el Normalizador
    - `normalize_page` (NFC, invisibles, guiones de corte, espacios) y `comparable_paragraphs` (líneas repetidas >70% con dígitos enmascarados solo si hay 3 o más páginas, patrón "Página X de Y", página de origen por párrafo)
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8_
  - [x] 2.2 Escribir prueba de propiedad: idempotencia de normalización
    - **Property 1: Idempotencia de normalización**
    - **Validates: Requirements 5.6**
  - [x] 2.3 Escribir prueba de propiedad: NFC sin invisibles
    - **Property 2: Normalización produce NFC sin invisibles**
    - **Validates: Requirements 5.1, 5.2, 5.3**
  - [x] 2.4 Escribir prueba de propiedad: página válida por párrafo
    - **Property 3: Cada párrafo comparable conserva una página válida**
    - **Validates: Requirements 5.7**
  - [x] 2.5 Escribir prueba de propiedad: encabezados y pies repetidos
    - **Property 4: Encabezados y pies repetidos no afectan el texto comparable**
    - **Validates: Requirements 5.4, 5.5**
  - [x] 2.16 Escribir prueba de propiedad: documentos cortos
    - **Property 20: Documentos cortos conservan todo su contenido**
    - **Validates: Requirements 5.8**
  - [x] 2.6 Implementar el Extractor
    - `extract` con PyMuPDF `get_text("blocks", sort=True)`, `pages_needing_ocr` (función pura, límite de 15 páginas y advertencia `OCR_PAGE_LIMIT`), render PNG de páginas y guardado de JSON en `parsed/{source_id}/{version_ts}.json`
    - _Requirements: 4.1, 4.2, 4.3, 4.6, 4.7_
  - [x] 2.7 Escribir prueba de propiedad: decisión de OCR
    - **Property 14: Decisión de OCR**
    - **Validates: Requirements 4.3, 4.6, 4.7**
  - [x] 2.8 Implementar el Diff_Engine
    - `diff` con `difflib.SequenceMatcher`, Hunks con `removed_text`, `added_text`, `page_v1`, `page_v2` y dos párrafos de contexto por lado; truncado a 24.000 caracteres con `hunks_truncated`; `token_reduction_pct` con un decimal; guardado en `diffs/{source_id}/{v1_ts}_vs_{v2_ts}.json`
    - _Requirements: 6.1, 6.2, 6.3, 6.5, 6.6, 6.7_
  - [x] 2.9 Escribir prueba de propiedad: diff consigo mismo vacío
    - **Property 5: El diff de un documento consigo mismo es vacío**
    - **Validates: Requirements 6.7**
  - [x] 2.10 Escribir prueba de propiedad: reconstrucción por hunks
    - **Property 6: Reconstrucción por hunks (round trip)**
    - **Validates: Requirements 6.1, 6.2**
  - [x] 2.11 Escribir prueba de propiedad: token_reduction_pct
    - **Property 7: token_reduction_pct está acotado y es exacto**
    - **Validates: Requirements 6.5**
  - [x] 2.12 Escribir prueba de propiedad: truncado de hunks
    - **Property 8: Truncado de hunks es un prefijo acotado**
    - **Validates: Requirements 6.6**
  - [x] 2.13 Implementar el Guardrail_de_Citas
    - `numeric_tokens`, `score` (100 si subcadena exacta tras normalizar; si no `rapidfuzz.fuzz.partial_ratio_alignment`, limitado a 91 con `numeric_mismatch` si un Token_Numerico no está idéntico en la ventana; 0 si cita vacía o página inexistente) y `verify` con umbral 92 sobre ambas citas y la regla del lado vacío para `NEW_REQUIREMENT_ADDED` y `REQUIREMENT_REMOVED`
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.10, 8.11_
  - [x] 2.14 Escribir prueba de propiedad: puntaje de cita
    - **Property 10: Puntaje de cita exacta y rango**
    - **Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.6**
  - [x] 2.15 Escribir prueba de propiedad: verificación con umbral
    - **Property 11: Verificación exige ambas citas sobre el umbral**
    - **Validates: Requirements 8.5**
  - [x] 2.17 Escribir prueba de propiedad: número alterado
    - **Property 18: Un número alterado nunca verifica**
    - **Validates: Requirements 8.10**
  - [x] 2.18 Escribir prueba de propiedad: lado vacío
    - **Property 19: Lado vacío en cláusulas agregadas o eliminadas**
    - **Validates: Requirements 8.11**

- [x] 3. Checkpoint: núcleo determinístico
  - Ejecutar `pytest` del núcleo y consultar al usuario si surgen dudas.

- [x] 4. Adaptadores locales y conectores
  - [x] 4.1 Implementar `ObjectStore` local y `Repository` SQLite
    - Disco bajo `local_data/`, tres tablas SQLite con JSON, `put_version` sin sobrescritura, `update_source_version` condicionada al `last_sha256` (actualiza también `latest_version_ts`), `get_version`, `find_pending_version`, `update_version_outcome`, `set_source_fields`, `incr_noise` e `incr_counter` atómicos, `get_meta`/`put_meta` en el registro `__meta__` excluido de `list_sources`, `list_events_by_type` ordenado por `created_at` descendente y `transition_action` condicionada a `PENDING_APPROVAL`
    - _Requirements: 9.1, 9.2, 9.3, 9.5, 9.6, 14.6, 15.10, 16.1, 17.7, 18.1_
  - [x] 4.2 Implementar OCR simulado y `ActionAdapter` local
    - OCR simulado que devuelve el texto de la página; adaptador que escribe `.eml`, `.ics` y checklist bajo `local_data/` y devuelve `artifact_key` y `external_id`
    - _Requirements: 4.5, 15.4, 15.7, 15.8_
  - [x] 4.3 Escribir prueba de propiedad: round trip de fuentes
    - **Property 16: Round trip de persistencia de fuentes**
    - **Validates: Requirements 1.1**
  - [x] 4.4 Escribir prueba de propiedad: una sola ejecución concurrente
    - **Property 17: Una sola ejecución bajo solicitudes concurrentes**
    - **Validates: Requirements 14.6**
  - [x] 4.5 Implementar Conector_HTTP, Conector_Demo y conector manual
    - HTTP con timeout de 10 s, validación de `%PDF`, backoff exponencial ante 502/503/504 (máx. 3) y `FETCH_FAILED`; Demo con `demo_cursor` que satura en la última versión y `advance=False` para re-verificar sin avanzar el cursor; manual que lee `uploads/{source_id}/pending.pdf` o devuelve `FETCH_FAILED`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.10, 11.2_
  - [x] 4.6 Escribir prueba de propiedad: conector demo
    - **Property 15: El conector demo entrega la versión correcta y satura**
    - **Validates: Requirements 2.3, 2.4**

- [x] 5. Analizador semántico
  - [x] 5.1 Implementar cliente mock, fixture del caso 3 y validación del Tool Schema
    - `fixtures/case_3.json` escrito a partir de los Hunks reales que produce el Diff_Engine sobre `case_3_critical_change`, con `due_date` futuras; cliente mock sin red; validación Pydantic que rechaza respuestas inválidas
    - Prueba de ejemplo: todas las citas del fixture obtienen 100 en el guardrail contra los PDFs del caso 3
    - _Requirements: 7.5, 7.7_
  - [x] 5.2 Implementar cliente Bedrock Converse
    - `temperature=0.0`, System Prompt del contrato `02` con aviso de que el texto es dato, delimitadores explícitos, `toolChoice` forzado a `record_compliance_analysis`, backoff ante `ThrottlingException` (máx. 3), mensaje solo con Hunks, metadatos y `team_profile`, y Prompt de Reintento
    - `Config(connect_timeout=3, read_timeout=remaining, retries desactivados)`, mínimo 5 s por intento y 8 s para el reintento de citas
    - `CachedAnalyzer` para fuentes `DEMO` con la Cache_de_Analisis, y marca `due_date_past` en acciones con fecha vencida
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.6, 7.10, 7.11, 7.12, 8.7_

- [x] 6. Pipeline de vigilancia
  - [x] 6.1 Implementar `pipeline.run(source_id, mode)`
    - Etapa 0 (hash, `NO_CHANGE`, `INITIAL_SNAPSHOT` con extracción y `current_status = OK`, etiqueta siguiente a la Versión_Base, reutilización de Versión_Pendiente), Etapa 1 (NOISE sin diffs contra la Versión_Base), Etapa 2 (NOISE cosmético o `ANALYSIS_FAILED` sin tocar la fuente), Etapa 3 (guardrail, reintento único, CRITICAL con `latest_critical_event_id`)
    - Orden de escritura del diseño: escritura condicionada de la fuente antes del Evento; `CONCURRENT_UPDATE` si falla; `pipeline_outcome` según 9.8; `current_status` según 9.5
    - `Deadline` de 25 s (manual) o 120 s (programado); resultados `FETCH_FAILED` y `CONCURRENT_UPDATE`; `noise_discarded_count`, log JSON estructurado y lista de etapas ejecutadas con `analysis_cached`
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 6.4, 7.7, 7.8, 7.9, 8.7, 8.8, 8.9, 9.4, 9.5, 9.6, 9.7, 9.8, 10.1, 10.2, 10.4_
  - [x] 6.2 Implementar `build_container()` y la ingesta programada
    - Selección de implementaciones por `APP_MODE` y `BEDROCK_MODE`, permitiendo `BEDROCK_MODE=aws` en Modo_Local; función de ingesta que recorre todas las fuentes con `advance=False` para `DEMO`, reintenta Versiones_Pendientes, registra errores y continúa
    - _Requirements: 11.1, 11.2, 11.4, 11.5, 18.2, 18.6_
  - [x] 6.3 Escribir prueba de propiedad: corte en Etapa 0
    - **Property 12: Identidad de bytes corta en la Etapa 0**
    - **Validates: Requirements 3.2**
  - [x] 6.4 Escribir prueba de propiedad: etiqueta de versión
    - **Property 13: Etiqueta de versión siguiente**
    - **Validates: Requirements 3.4**
  - [x] 6.5 Escribir prueba de propiedad: cambio cosmético corta en Etapa 1
    - **Property 9: Cambio cosmético (pie variable) se corta en la Etapa 1 sin Bedrock**
    - **Validates: Requirements 6.4**
  - [x] 6.8 Escribir prueba de propiedad: análisis fallido no avanza la base
    - **Property 21: Un análisis fallido no avanza la Versión_Base**
    - **Validates: Requirements 3.5, 7.7, 9.6, 11.5**
  - [x] 6.6 Crear `scripts/seed.py`
    - Idempotente para ambos modos; registra los tres casos `DEMO` y una fuente `MANUAL`
    - _Requirements: 1.3, 1.4_
  - [x] 6.7 Escribir pruebas de integración de los tres casos
    - Pipeline completo en `BEDROCK_MODE=mock`: caso 1 `STAGE_0_HASH`, caso 2 `STAGE_1_DIFF`, caso 3 `STAGE_3_CRITICAL` con citas verificadas; pruebas de ejemplo de `FETCH_FAILED`, `ANALYSIS_FAILED` seguido de un ciclo exitoso, `CONCURRENT_UPDATE`, `INITIAL_SNAPSHOT` y estado `CRITICAL_CHANGE` que no se pisa con un ruido posterior
    - _Requirements: 2.6, 3.3, 3.5, 6.4, 7.7, 8.9, 9.5, 9.7, 17.1, 22.3_

- [x] 7. Checkpoint: pipeline local completo
  - Ejecutar toda la suite `pytest` en Modo_Local con `BEDROCK_MODE=mock` y consultar al usuario si surgen dudas.

- [x] 8. Acciones y API
  - [x] 8.1 Implementar el Action_Dispatcher
    - Transición condicionada a `PENDING_APPROVAL`, validación de `due_date` ISO-8601 futura (422), tope `DAILY_EMAIL_CAP` con `incr_counter` (429), destinatario tomado siempre del `team_profile`, registro de `DISPATCHED`, `dispatched_at`, `artifact_key` y `external_id`, restauración de estado ante falla del adaptador (502), descarte sin operación externa y `current_status = OK` cuando no quedan acciones pendientes
    - _Requirements: 14.4, 14.5, 14.6, 14.9, 15.1, 15.5, 15.6, 15.8, 15.9, 15.10_
  - [x] 8.2 Implementar las rutas FastAPI
    - `GET /api/radar` (con `critical_pending` y `latest_critical_event_id`), `POST /api/sources/{id}/check`, `POST /api/sources/{id}/upload` (solo `MANUAL`, `%PDF`, ≤ 4 MB; 422, 413, 409), `GET /api/events/{sid}/{eid}` con URLs de 15 min para PDFs y artefactos, `GET /api/noise-log`, `dispatch`, `dismiss`, `GET .../actions/{aid}/ics` con `text/calendar`, ruta local de PDFs con `application/pdf` e `inline`, CORS limitado y validación Pydantic (404, 409, 422)
    - _Requirements: 2.8, 2.9, 10.1, 10.3, 12.1, 12.2, 13.1, 13.2, 13.9, 14.2, 14.3, 14.10, 15.4, 15.11, 16.1, 18.3, 18.4, 19.2, 19.5, 19.6_
  - [x] 8.3 Implementar `POST /api/demo/reset`
    - Rechazo con 429 si el reset anterior fue hace menos de 60 s (`last_demo_reset_at`); borrar versiones, eventos, checklist y artefactos solo de fuentes `DEMO`; reprocesar `v1` de cada caso, cursor en la segunda versión y caso 2 ya procesado como ruido
    - _Requirements: 17.3, 17.4, 17.5, 17.7_
  - [x] 8.4 Escribir pruebas de la API y de las transiciones de acciones
    - TestClient: 404, 409, 413, 422 (incluido campo extra en `edited_payload`), 429 (reset y tope de correos), 502, doble `dispatch`, `dismiss`, paso a `OK`, reset limitado a `DEMO`, cabeceras del PDF y del `.ics`, y `critical_pending`
    - _Requirements: 2.9, 10.3, 12.2, 13.2, 13.9, 14.4, 14.5, 14.9, 14.10, 15.5, 15.9, 15.10, 17.5, 17.7, 22.3_
  - [x] 8.5 Crear los handlers de Lambda
    - `api_handler.py` con Mangum y `ingest_handler.py` que llama la ingesta programada
    - _Requirements: 11.1, 18.3_

- [x] 9. Adaptadores AWS (sin desplegar; probados con moto)
  - [x] 9.1 Implementar `ObjectStore` S3 y `Repository` DynamoDB
    - URLs firmadas de 900 s con `ResponseContentType` y `ResponseContentDisposition=inline`, escrituras condicionadas, `ADD` atómico para ruido y contadores, registro `__meta__`, consulta al `StatusIndex`
    - _Requirements: 9.3, 9.5, 9.6, 13.9, 14.6, 15.10, 16.1, 18.1, 19.2_
  - [x] 9.2 Implementar Textract y el `ActionAdapter` AWS
    - Textract `DetectDocumentText` por página; SES para correos con copia `.eml` en `outbox/`; schedule de una ejecución en EventBridge Scheduler a las 09:00 `America/Santiago` del día anterior a `due_date` (o +5 min si ese momento está a menos de 5 min), con `SCHEDULER_ROLE_ARN`, `ActionAfterCompletion=DELETE` y copia `.ics` en `outbox/`; checklist en DynamoDB
    - _Requirements: 4.4, 15.2, 15.3, 15.6, 15.8_
  - [x] 9.3 Escribir pruebas de los adaptadores AWS con moto
    - Pruebas de ejemplo de S3, DynamoDB (incluida condición concurrente y contador atómico) y SES
    - _Requirements: 9.6, 14.6, 15.2, 15.10_

- [x] 10. Frontend
  - [x] 10.1 Crear el proyecto React + Vite + Tailwind en español
    - Cliente de API con `VITE_API_URL`, enrutamiento SPA, barra de navegación con contador de ruido
    - _Requirements: 16.3, 18.5_
  - [x] 10.2 Implementar el Radar y el Stepper
    - Tres tarjetas de métricas, tabla de fuentes con enlace por `latest_critical_event_id` o al Registro_de_Ruido, botón "Ejecutar ciclo en vivo", etiqueta "Cosmético descartado — 0 alertas", porcentaje de tokens ahorrados, indicador "(análisis en caché)", estado rojo para `ANALYSIS_FAILED` y enlace al Inspector
    - _Requirements: 12.3, 12.4, 12.5, 12.6, 12.7, 12.8, 12.9_
  - [x] 10.3 Implementar el Inspector_PR_Diff
    - Columnas lado a lado, diff por palabra con `+`/`-` y color, botones "Abrir PDF v1/v2" con `#page={n}`, badge "Citas verificadas determinísticamente" con tooltip y advertencia "Cita no verificada" con el aviso de número no coincidente
    - _Requirements: 13.3, 13.4, 13.5, 13.6, 13.7, 13.8_
  - [x] 10.4 Implementar la Consola_de_Acciones
    - Tarjetas con campos editables y destinatario fijo, advertencia y bloqueo por `due_date_past`, "Aprobar y ejecutar", "Descartar", estado verde "Ejecutado ✓" con `dispatched_at` y enlace al `.eml` o `.ics`, manejo de errores 409, 422, 429 y 502
    - _Requirements: 14.1, 14.2, 14.3, 14.7, 14.8_
  - [x] 10.5 Implementar el Registro_de_Ruido
    - Tabla con fecha, documento, versión, etapa de corte, motivo y alertas enviadas (0)
    - _Requirements: 16.2, 16.3_

- [x] 11. Infraestructura y operación (solo archivos, sin desplegar)
  - [x] 11.1 Escribir `template.yaml` de AWS SAM
    - Bucket S3 (sin acceso público, versionado, SSE-S3), tres tablas `PAY_PER_REQUEST` con `StatusIndex`, Lambdas `python3.13` x86_64 (API 1024 MB / 29 s, ingesta 1024 MB / 600 s), HTTP API con throttling 5/10 y CORS desde el parámetro `AllowedOrigin` más `http://localhost:5173`, schedule `rate(6 hours)`, grupo de schedules, rol de ejecución de Scheduler con `ses:SendEmail`, `iam:PassRole` y `scheduler:CreateSchedule` acotados para la Lambda de la API, `bedrock:InvokeModel` sobre el inference profile y los modelos base de `us-east-1`, `us-east-2` y `us-west-2`, SQS DLQ, roles IAM de mínimo privilegio, alarma de Budgets de 10 USD y salida `ApiUrl`
    - _Requirements: 11.1, 11.3, 19.1, 19.3, 19.4, 19.5, 19.9, 19.10, 20.1, 20.3, 20.4, 20.6, 20.8_
  - [x] 11.2 Crear el empaquetado sin Docker y la guía de Amplify
    - Script que instala solo `backend/requirements.txt` con wheels `manylinux` de PyMuPDF para x86_64 y verifica que pytest, hypothesis y moto no quedan en el paquete; `amplify.yml` con `VITE_API_URL` y regla de reescritura SPA
    - _Requirements: 20.2, 20.5_
  - [x] 11.3 Crear `scripts/verify_deploy.py`
    - Verifica `import fitz` en Lambda, respuesta de Bedrock con el Tool Schema e identidades SES verificadas (remitente y cada `owner_email`)
    - _Requirements: 20.7_
  - [x] 11.4 Crear `local_ops/nuke_all.py`
    - Confirmación `DESTRUIR` o `--force`, vaciado de versiones y marcadores del bucket, `sam delete --stack-name <STACK_NAME> --no-prompts`, borrado de la app Amplify y `--local` para `local_data/` y `.aws-sam/`; verificar que `local_ops/` esté ignorado por Git
    - _Requirements: 21.1, 21.2, 21.3, 21.4, 21.5, 21.6_

- [x] 12. CI y documentación
  - [x] 12.1 Crear el workflow de GitHub Actions
    - Python 3.13, `pip install -r backend/requirements-dev.txt`, `pytest` con `APP_MODE=local` y `BEDROCK_MODE=mock`, más `npm run build` del Frontend en cada push
    - _Requirements: 22.4_
  - [x] 12.2 Escribir `README.md`, `LICENSE` y la guía de despliegue
    - Resumen de tres líneas, diagrama Mermaid, tabla de tres casos con la fuente oficial de cada PDF, prerrequisitos locales, orden de despliegue en cinco pasos, espacios para enlaces a demo y video, y licencia AGPL-3.0 en `LICENSE`
    - _Requirements: 20.9, 20.10, 22.1, 22.5_
  - [x] 12.3 Actualizar `docs/` y escribir el guion de video
    - Copiar los documentos `01` a `05` con las decisiones de este spec y un guion de máximo 5 minutos (objetivos, componentes, demo)
    - _Requirements: 22.2, 22.6_

- [x] 13. Perfiles de despliegue e instalación para empresas (offline)
  - [x] 13.1 Implementar `DEPLOYMENT_PROFILE` en backend e infraestructura
    - `Settings.deployment_profile` (`demo` | `produccion`, por defecto `demo`) validado en `from_env()` con error legible
    - `POST /api/demo/reset` responde 404 en `produccion` sin tocar datos; `GET /api/health` incluye `deployment_profile`
    - Parámetro `DeploymentProfile` en `template.yaml` (`AllowedValues`) pasado a ambas Lambdas; `DAILY_EMAIL_CAP` se mantiene en ambos perfiles; `.env.example` actualizado
    - Parámetro `SesIdentity` (dominio verificado del remitente) en los permisos `ses:SendEmail` de la Lambda de la API y del rol de Scheduler; `verify_deploy.py` acepta remitente verificado por dirección o por dominio
    - _Requirements: 15.2, 19.3, 19.10, 20.7, 23.1, 23.2, 23.3, 23.4, 23.7_
  - [x] 13.2 Adaptar el Frontend al perfil
    - Leer `deployment_profile` desde `/api/health` al cargar (si falla, asumir `demo`) y exponerlo en el contexto de navegación
    - Con `demo`: aviso de demo pública en tarjetas `DRAFT_EMAIL` y `CREATE_DEADLINE_EVENT` y botón "Reiniciar demo"; con `produccion`: ocultar ambos
    - _Requirements: 23.5, 23.6_
  - [x] 13.3 Declarar las fuentes en un Archivo_de_Fuentes YAML
    - `config/sources.demo.yaml` con los tres casos `DEMO` y la fuente `MANUAL` (reemplaza la lista fija de `norma/demo.py`) y `config/sources.example.yaml` comentado con fuentes `CHILE_ADUANA` y `CHILE_MP`
    - `seed.py --sources` (por defecto `config/sources.demo.yaml`) con `defaults.team_profile`, `owner_email` desde `--owner-email` u `OWNER_EMAIL`, validación completa antes de escribir y error con índice y campo; `pyyaml` en `requirements-dev.txt`
    - _Requirements: 1.3, 1.4, 24.1, 24.2, 24.3, 24.4, 24.5, 24.6_
  - [x] 13.4 Escribir pruebas de perfiles y del Archivo_de_Fuentes
    - Reset 404 en `produccion`, `deployment_profile` en `/api/health`, perfil inválido al iniciar, carga de `config/sources.demo.yaml` equivalente a las fuentes actuales, entrada inválida y falta de `owner_email` sin escritura parcial, y validación de `config/sources.example.yaml`
    - _Requirements: 23.2, 23.3, 23.4, 24.3, 24.4, 24.5_
  - [x] 13.5 Escribir `docs/instalacion_empresa.md` y enlazarla desde el README
    - Archivo_de_Fuentes, parámetros del template, orden de despliegue, dominio propio en SES y salida del sandbox, estimación de costos con supuestos, protección por contraseña de Amplify y la falta de login como limitación conocida (Cognito como siguiente paso)
    - _Requirements: 25.1, 25.2, 25.3, 25.4, 25.5_

- [x] 14. Checkpoint: Fase 1 offline completa (pausa obligatoria antes de AWS)
  - Ejecutar la suite completa, el build del Frontend y la demo local de los tres casos.
  - Presentar al usuario el estado y confirmar antes de ejecutar cualquier comando `aws` o `sam`: región `us-east-1`, acceso al modelo en Bedrock, identidades SES a verificar (remitente y `owner_email`), correo para Budgets y nombre del stack. No continuar sin su autorización.

- [x] 15. Despliegue en AWS (con autorización del usuario)
  - [x] 15.1 Preparar la cuenta
    - Verificar en SES la identidad remitente y cada `owner_email` (sandbox) y confirmar acceso al modelo de Bedrock con una llamada de prueba
    - _Requirements: 15.2, 20.7_
  - [x] 15.2 Primer despliegue del backend
    - `sam build` sin contenedor y `sam deploy --guided` con `AllowedOrigin` provisorio y `DeploymentProfile=demo`; anotar `ApiUrl`
    - _Requirements: 20.1, 20.2, 20.4, 20.9, 23.1_
  - [x] 15.3 Desplegar el Frontend en Amplify
    - Conectar el Repositorio, configurar `VITE_API_URL` con `ApiUrl` y la regla de reescritura SPA; anotar el dominio de Amplify
    - _Requirements: 20.5, 20.9_
  - [x] 15.4 Cerrar CORS, cargar datos y verificar
    - Nuevo `sam deploy` con `AllowedOrigin` igual al dominio de Amplify, `seed.py --sources config/sources.demo.yaml` en Modo_AWS, `POST /api/demo/reset` y `verify_deploy.py`; recorrer los tres casos en la demo en línea
    - _Requirements: 1.3, 17.3, 19.5, 20.7, 20.9, 24.1_

- [x] 16. Datos reales: fuentes e historial verificados
  - [x] 16.1 Crear `scripts/bcn_history.py` y revisar las condiciones de uso de BCN
    - Dado un `idNorma` y una fecha inicial, lista las vigencias, descarga cada exportación, valida `%PDF`, `%%EOF`, páginas y caracteres, y escribe entradas del Archivo_de_Historial con `published_at`, `origin_note` y `sha256`
    - Reintentar la exportación de la Ley 19.886 del 17-10-2026, que llegó vacía; si sigue vacía, omitirla y anotarlo en `origin_note` de la versión siguiente
    - Leer las condiciones de uso de los servicios de Ley Chile y anotar en `samples/README.md` si la exportación automática está permitida; si no lo está, consultar al usuario antes de seguir
    - _Requirements: 27.1, 27.3, 30.1_
  - [x] 16.2 Escribir `config/sources.demo.yaml` y `config/history.demo.yaml`
    - Fuentes de la tabla del diseño, cada una con `reference_url`, sin fuentes `DEMO`; historial con SHA-256 por versión; capturas de Wayback con sufijo `id_`
    - Mover los casos `DEMO` a un archivo solo de pruebas (`backend/tests/fixtures/sources.samples.yaml`) y ajustar las pruebas que cargan `config/sources.demo.yaml`
    - _Requirements: 26.1, 26.2, 26.3, 26.4, 30.1_
  - [x] 16.3 Crear `samples/real/` y actualizar `samples/README.md`
    - Historial real en `history/` (BCN) con procedencia y SHA-256 en `config/history.demo.yaml` y `samples/README.md`; aviso de que los casos `case_*` son de prueba con `v2` generada por script. La exportación vacía real no se conservó: la prueba de rechazo usa un PDF sin texto sobre una base real
    - _Requirements: 26.5, 39.1_

- [x] 17. Núcleo: re-paginación y documentos rechazados
  - [x] 17.1 Implementar `drop_reflow` y el límite de caracteres por modo
    - Función separada de `diff`; `reflow_hunks_dropped`; NOISE en Etapa 1 cuando todo es reflujo; límite de 24.000 (manual) y 100.000 (programado y Carga_Historica)
    - _Requirements: 6.6, 29.1, 29.2, 29.3, 29.4_
  - [x] 17.2 Escribir prueba de propiedad: descarte de reflujo
    - **Property 22: El descarte de reflujo es un filtro exacto**
    - **Validates: Requirements 29.1, 29.2**
  - [x] 17.3 Escribir prueba de propiedad: re-paginación es ruido
    - **Property 23: Re-paginar un documento solo produce ruido**
    - **Validates: Requirements 29.3**
  - [x] 17.4 Implementar `reject_document` y `DOCUMENT_REJECTED`
    - Regla del 20% tras extraer; primera versión sin texto rechazada; base intacta
    - _Requirements: 28.1, 28.2, 28.3, 28.4_
  - [x] 17.5 Escribir prueba de propiedad: rechazo por caída de texto
    - **Property 24: Regla de rechazo por caída de texto**
    - **Validates: Requirements 28.2, 28.4**
  - [x] 17.6 Escribir pruebas con los pares reales de `samples/real/`
    - Cantidad de Hunks tras `drop_reflow`, el Hunk del art. 186 ("20%") entre los enviados y `DOCUMENT_REJECTED` con la exportación vacía
    - _Requirements: 39.1_

- [x] 18. Modelos, persistencia, conectores y caché
  - [x] 18.1 Extender modelos y el puerto `Connector`
    - Campos nuevos de `WatchSource`, `Version` y `Event` del diseño; `SUPERSEDED`; `CHILE_BCN` y `CHILE_HTTP`; `FetchResult` en todos los conectores existentes
    - _Requirements: 1.2, 26.3, 30.4, 36.5_
  - [x] 18.2 Repositorio: listados por fuente y `CheckRuns`
    - `list_versions(source_id)`, `list_events_for_source(source_id)`, `put_check_run`, `list_check_runs(before, limit)` en SQLite y DynamoDB; tabla `CheckRuns` con TTL en `template.yaml` y permisos IAM; pruebas en ambos repositorios (moto)
    - _Requirements: 32.1, 32.2, 33.1_
  - [x] 18.3 Implementar `BcnConnector` y `Last-Modified` en `CHILE_HTTP`
    - Metadatos primero, reentrega de la Versión_Base sin descargar, exportación por vigencia, `User-Agent` propio, `FETCH_FAILED` sin vigencias
    - _Requirements: 27.1, 27.2, 27.3, 27.4, 27.5, 27.6_
  - [x] 18.4 Escribir prueba de propiedad: BCN sin vigencia nueva no descarga
    - **Property 28: BCN sin vigencia nueva no descarga**
    - **Validates: Requirements 27.2**
  - [x] 18.5 Generalizar la Cache_de_Analisis
    - Clave con modelo, `PROMPT_VERSION` y hash del `team_profile`; aplica a todas las fuentes; en `mock` usa la caché si existe
    - _Requirements: 31.1, 31.2, 31.4, 31.5_
  - [x] 18.6 Escribir prueba de propiedad: clave de caché
    - **Property 27: La clave de caché distingue cada entrada**
    - **Validates: Requirements 31.1**

- [x] 19. Pipeline, Carga_Historica, revisiones y reinicio
  - [x] 19.1 Extender `pipeline.run`
    - `mode = backfill`, parámetro `fetched`, `ingest_mode`, `hunks_sent`, `hunks_total`, `published_at_v2`, `occurred_at`; guardar `published_at`, `origin_url`, `origin_note` y `char_count` en la Versión
    - _Requirements: 26.3, 30.3, 30.4, 36.5_
  - [x] 19.2 Registrar Revisiones y limitar la revisión manual
    - `CheckRun` al final de `run_scheduled` y de `POST /check`; 429 a menos de 60 s con escritura condicionada sobre `last_manual_check_at`
    - _Requirements: 32.1, 32.3, 32.4_
  - [x] 19.3 Crear `scripts/backfill.py`
    - Validación del YAML, siembra y exportación de `config/analysis_cache/`, descarga con SHA, estimación de costo y confirmación, `--replace`, `--source`, `--yes`, marca `SUPERSEDED`
    - _Requirements: 30.1, 30.2, 30.3, 30.5, 30.7, 30.8, 31.3_
  - [x] 19.4 Escribir prueba de propiedad: solo el último crítico queda ejecutable
    - **Property 26: Solo el último crítico importado queda ejecutable**
    - **Validates: Requirements 30.5**
  - [x] 19.5 Escribir la prueba de integración de la Carga_Historica
    - Modo_Local, `BEDROCK_MODE=mock`, caché versionada, cero llamadas a Bedrock; SHA incorrecto omite la fuente; sin `--replace` no toca datos
    - _Requirements: 30.2, 30.7, 39.2_
  - [x] 19.6 Cambiar `POST /api/demo/reset`
    - Solo devuelve a pendiente las acciones del último crítico de cada fuente, borra sus artefactos y checklist, marca `due_date_past`; 409 para `SUPERSEDED` en dispatch y dismiss
    - _Requirements: 30.6, 38.3, 38.4, 38.5_

- [x] 20. API de historial y actividad
  - [x] 20.1 Implementar `GET /api/sources/{id}/timeline` y `GET /api/activity`
    - Orden cronológico, `next_check_at`, `occurred_at`, agrupación de revisiones sin cambios, filtros `type`, cursor `before`, `limit` máximo 50, 404; Hunks de Eventos `NOISE` en `GET /api/events`
    - _Requirements: 33.1, 33.2, 33.3, 33.4, 33.5, 33.6, 36.2_
  - [x] 20.2 Escribir prueba de propiedad: actividad ordenada
    - **Property 25: La actividad está ordenada y no pierde elementos**
    - **Validates: Requirements 33.3, 33.4**
  - [x] 20.3 Escribir pruebas de ejemplo de la API nueva
    - `timeline` con versión inicial, ruido y crítico; filtros y cursor de `activity`; 429 de revisión manual; 409 de `SUPERSEDED`
    - _Requirements: 30.6, 32.4, 33.1, 33.5_

- [x] 21. Checkpoint: backend de la ampliación
  - Ejecutar la suite completa en Modo_Local y consultar al usuario si surgen dudas.

- [x] 22. Frontend
  - [x] 22.1 Configurar Vitest y la lógica pura
    - `lib/timeline.ts` (orden, nodo seleccionado, ventana visible, tramos de más de 12 meses) y `lib/activity.ts` (agrupación por día, etiquetas), con pruebas; `npm test` en el workflow de CI
    - _Requirements: 39.3_
  - [x] 22.2 Implementar `VersionTimeline`
    - Puntos por tipo con forma, icono y color, leyenda, centrado del seleccionado, botones ‹ ›, teclado (← → Enter Inicio Fin), tooltip, punto "Próxima revisión", `aria-current` y `aria-label`
    - _Requirements: 34.1, 34.2, 34.3, 34.4, 34.5, 34.6_
  - [x] 22.3 Implementar la Vista_de_Fuente y las rutas
    - `/fuentes/:sid/:label`, redirección desde `/eventos/:sid/:eid`; detalle crítico, ruido e inicial; "Cómo se analizó" plegable con el Stepper; aviso de análisis parcial; fechas del documento y de procesamiento; acciones `SUPERSEDED` de solo lectura
    - _Requirements: 34.4, 34.7, 36.1, 36.2, 36.3, 36.4, 36.5, 36.6, 36.7_
  - [x] 22.4 Actualizar Radar, Actividad y barra de navegación
    - Fila clicable, organismo con enlace oficial, sin `connector_type`; "Revisar ahora" con aviso y mensaje de 429; sin tarjeta del Stepper; Actividad reciente (10) y vista Actividad con filtros y carga progresiva; "Radar · Actividad"; menú de "Demo pública" con "Reiniciar demo"; texto "Casilla de la demo pública" en la Consola
    - _Requirements: 35.1, 35.2, 35.3, 35.4, 35.5, 37.1, 37.2, 37.3, 37.4, 37.5, 38.1, 38.2_
  - [x] 22.5 Verificación visual
    - Capturas con Chrome headless de Radar, Actividad y Vista_de_Fuente (crítico, ruido, inicial) en 1280 px y 390 px contra la API local con datos de la Carga_Historica; revisar y corregir solapamientos, cortes de texto y contraste
    - _Requirements: 34.2, 35.1, 36.6_
  - [x] 22.6 Medir y guardar el Recorrido en el backend
    - `core/trace.py`, `service_label` en adaptadores y conectores, `compute_label` desde la raíz de composición, `Event.trace` en SQLite y DynamoDB (moto), `trace` en la respuesta de `POST /check` incluido `NO_CHANGE`; `stages` sigue igual
    - _Requirements: 40.1, 40.2, 40.3, 40.4, 40.10, 40.12_
  - [x] 22.7 Escribir prueba de propiedad: el Recorrido es fiel
    - **Property 29: El Recorrido es fiel a la ejecución**
    - **Validates: Requirements 40.1, 40.2**
  - [x] 22.8 Implementar `ProcessTrace` y `lib/trace.ts`
    - Lista vertical dentro de "Cómo se analizó", animación de 500 ms por paso solo la primera vez por Evento, texto demostrativo, "Ver todo", altura reservada, `prefers-reduced-motion`, reproducción tras "Revisar ahora" en la Vista_de_Fuente, Stepper de respaldo sin `trace`; pruebas Vitest de `lib/trace.ts`
    - _Requirements: 40.5, 40.6, 40.7, 40.8, 40.9, 40.10, 40.11_

- [x] 23. Checkpoint: demo local completa (pausa obligatoria antes de usar Bedrock y AWS)
  - Ejecutar la suite completa, `npm test`, el build del Frontend y la demo local con el historial; presentar al usuario las capturas y el costo estimado de la Carga_Historica con Bedrock real. No continuar sin su autorización.

- [x] 24. Carga real, evaluación y despliegue (con autorización del usuario)
  - [x] 24.1 Ejecutar la Carga_Historica con Bedrock real en Modo_Local
    - `BEDROCK_MODE=aws`; versionar las entradas nuevas de `config/analysis_cache/`
    - _Requirements: 30.8, 31.3_
  - [x] 24.2 Escribir `docs/evaluacion_historial.md` y revisarlo con el usuario
    - Una fila por Evento con resultado, título, citas verificadas, truncado y conclusión; corregir o excluir lo que el usuario marque como incorrecto
    - _Requirements: 39.4, 39.5_
  - [x] 24.3 Desplegar y cargar en AWS
    - `sam deploy` (tabla `CheckRuns`), `seed.py --sources config/sources.demo.yaml --reset` sobre las fuentes nuevas, `backfill.py` en Modo_AWS con la caché, `verify_deploy.py`; recorrer la demo en línea
    - _Requirements: 20.7, 26.1, 30.3_
  - [x] 24.4 Actualizar la documentación
    - README (fuentes reales, historial, tabla de casos de prueba separada de la demo), `docs/04_datos_reales_y_guion_demo.md`, `docs/guion_video.md` e `docs/instalacion_empresa.md` (conectores `CHILE_BCN` y `CHILE_HTTP`, Carga_Historica)
    - _Requirements: 22.1, 22.6, 26.5_

- [x] 27. Aviso por correo: backend (offline)
  - [x] 27.1 Modelo, configuración y puerto `Notifier`
    - `Notification` y `Event.notification: Notification | None = None` en `models.py`; `Settings.app_url` (`APP_URL`) y `Settings.daily_notice_cap` (`DAILY_NOTICE_CAP`, por defecto 10)
    - Puerto `Notifier.send_notice(subject, body, recipient, ctx)` con `service_label` en `ports.py`; `LocalNotifier` que escribe `outbox/{sid}/{eid}/notice.eml` con `build_eml`
    - `.env.example` con `APP_URL` y `DAILY_NOTICE_CAP`
    - _Requirements: 41.7, 41.8, 41.11, 41.12_
  - [x] 27.2 Implementar `core/notice.py`
    - `should_notify`, `build_notice` (asunto y cuerpo del diseño, fechas en `America/Santiago`, sin texto de `changes` ni `business_impact`) y `next_notice_state`
    - _Requirements: 41.1, 41.2, 41.3, 41.4, 41.5, 41.6, 41.9_
  - [x] 27.3 Escribir prueba de propiedad: solo los críticos en vivo avisan
    - **Property 30: Solo los críticos detectados en vivo avisan**
    - **Validates: Requirements 41.1, 41.2, 41.8**
  - [x] 27.4 Escribir prueba de propiedad: el Aviso dice la verdad
    - **Property 31: El Aviso dice la verdad sobre el Evento**
    - **Validates: Requirements 41.3, 41.4, 41.5**
  - [x] 27.5 Repositorio: `set_event_notification`
    - Escritura condicionada a `status` y `attempts` en SQLite y DynamoDB; `notification` serializado en ambos; pruebas de ejemplo en los dos repositorios (moto), incluido el reclamo concurrente que solo gana una vez
    - _Requirements: 41.8_
  - [x] 27.6 Integrar el Aviso en el Pipeline y la vigilancia programada
    - `Pipeline(notifier, app_url, notice_cap)`: `notification = PENDING` en el mismo `put_event` del crítico, `_try_notice` después de actualizar la fuente y fuera del Recorrido, regla de 3 s en modo `manual`, tope con `incr_counter("notice_count#…")`, `SKIPPED` sin destinatario, fallas solo al log
    - `retry_pending_notices` al final de `run_scheduled` (48 h, `SENDING` con más de 15 min); `build_container` inyecta `LocalNotifier` o `SesNotifier`
    - _Requirements: 41.1, 41.2, 41.7, 41.9, 41.10, 41.12, 41.13, 41.15_
  - [x] 27.7 Escribir pruebas de ejemplo del Pipeline con el Aviso
    - `Notifier` espía: crítico `LIVE` y `SCHEDULED` avisa una vez; ruido, `BACKFILL`, `human_review`, `NO_CHANGE`, `ANALYSIS_FAILED` y `DOCUMENT_REJECTED` no; falla → `PENDING` con el ciclo en `CRITICAL`; tercer fallo `FAILED`; tope `SKIPPED/DAILY_CAP`; sin presupuesto queda `PENDING`; reintento programado; la integración de la Carga_Historica afirma cero Avisos; `trace` y `latency_ms` sin cambios
    - _Requirements: 41.1, 41.2, 41.9, 41.10, 41.12, 41.13, 41.15_
  - [x] 27.8 Implementar `SesNotifier`
    - SES v2 `send_email` (`Simple`, UTF-8) desde `SES_SENDER`, copia `.eml` en `outbox/`, error legible si falta el remitente; prueba con moto
    - _Requirements: 41.11_
  - [x] 27.9 Exponer el Estado_del_Aviso en la API
    - `notification` en `GET /api/events/{sid}/{eid}` con `artifact_url` firmada de 15 min; prueba con TestClient (evento con aviso, sin aviso e importado)
    - _Requirements: 42.4_
  - [x] 27.10 Infraestructura y documentación
    - `template.yaml`: parámetro `DailyNoticeCap`; `SES_SENDER`, `APP_URL: !Ref AllowedOrigin` y `DAILY_NOTICE_CAP` en ambas Lambdas; política `ses:SendEmail` de la API repetida en `IngestFunction`; confirmar que la ingesta puede escribir en `outbox/`
    - `docs/instalacion_empresa.md` (qué es el Aviso, `DailyNoticeCap`, costo), README y aclarar en `.kiro/steering/product.md` que la regla 4 se aplica a las acciones propuestas y que el Aviso al dueño no es una acción
    - _Requirements: 41.12, 41.14_

- [x] 28. Aviso por correo: Frontend
  - [x] 28.1 Actualizar el Inicio
    - Texto principal con el aviso por correo; paso 3 "Te avisa por correo" y paso 4 "Tú decides qué se envía" con los textos del diseño
    - _Requirements: 42.1, 42.2_
  - [x] 28.2 Mostrar el Estado_del_Aviso en la Vista_de_Fuente
    - `lib/notice.ts` (etiqueta, tono e icono por estado, importados) con Vitest; línea bajo las fechas del detalle crítico con "Ver el correo enviado" y "Casilla de la demo pública" en perfil `demo`
    - _Requirements: 42.3, 42.4, 42.5_
  - [x] 28.3 Verificación visual
    - Capturas con Chrome headless del Inicio y del detalle crítico (con aviso enviado, pendiente e importado) en 1280 px y 390 px; revisar cortes de texto y contraste
    - _Requirements: 42.1, 42.3_

- [x] 29. Checkpoint: aviso por correo completo en local (pausa obligatoria antes de `sam deploy`)
  - Ejecutar la suite completa, `npm test`, el build del Frontend y una revisión manual local con `BEDROCK_MODE=mock` que genere un crítico y su `notice.eml`.
  - Presentar al usuario el diff del template, el costo estimado (menos de 0,01 USD al mes en SES, sin Bedrock ni descargas nuevas) y las identidades SES necesarias. No continuar sin su autorización.

- [x] 30. Despliegue del aviso (con autorización del usuario)
  - [x] 30.1 Desplegar y verificar
    - `sam build` y `sam deploy` con `DailyNoticeCap`; sin `seed.py --reset` ni Carga_Historica (los Eventos existentes quedan sin aviso); `verify_deploy.py`; enviar un Aviso de prueba solo si el usuario lo pide
    - _Requirements: 41.11, 41.14_
  - [x] 30.2 Actualizar el guion del video
    - Agregar a `docs/guion_video.md` el aviso por correo y la línea de estado en la Vista_de_Fuente
    - _Requirements: 22.6, 42.1_

- [ ] 25. Entregables finales
  - [ ] 25.1 Grabar el video y completar el README
    - El usuario graba el video (menos de 5 minutos) sobre la demo en línea siguiendo el guion; agregar al README los enlaces a la demo y al video, y capturas reales
    - _Requirements: 22.1, 22.7_

- [ ] 26. Checkpoint final
  - Ejecutar la suite completa, el build del Frontend y `verify_deploy.py`, revisar que el video dure menos de 5 minutos y consultar al usuario si surgen dudas.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "1.3"] },
    { "id": 2, "tasks": ["2.1", "2.6", "4.1", "4.2", "4.5", "10.1"] },
    { "id": 3, "tasks": ["2.2", "2.3", "2.4", "2.5", "2.16", "2.7", "2.8", "2.13", "4.3", "4.4", "4.6", "9.1", "9.2", "10.2", "10.3", "10.4", "10.5"] },
    { "id": 4, "tasks": ["2.9", "2.10", "2.11", "2.12", "2.14", "2.15", "2.17", "2.18", "5.1", "9.3"] },
    { "id": 5, "tasks": ["3", "5.2"] },
    { "id": 6, "tasks": ["6.1"] },
    { "id": 7, "tasks": ["6.2", "6.3", "6.4", "6.5", "6.8", "6.6"] },
    { "id": 8, "tasks": ["6.7", "8.1"] },
    { "id": 9, "tasks": ["7", "8.2"] },
    { "id": 10, "tasks": ["8.3", "8.5"] },
    { "id": 11, "tasks": ["8.4", "11.1", "12.1"] },
    { "id": 12, "tasks": ["11.2", "11.3", "11.4", "12.2", "12.3"] },
    { "id": 13, "tasks": ["13.1", "13.3"] },
    { "id": 14, "tasks": ["13.2", "13.4", "13.5"] },
    { "id": 15, "tasks": ["14"] },
    { "id": 16, "tasks": ["15.1"] },
    { "id": 17, "tasks": ["15.2"] },
    { "id": 18, "tasks": ["15.3"] },
    { "id": 19, "tasks": ["15.4"] },
    { "id": 20, "tasks": ["16.1", "17.1", "17.4", "18.1"] },
    { "id": 21, "tasks": ["16.2", "16.3", "17.2", "17.3", "17.5", "18.2", "18.3", "18.5"] },
    { "id": 22, "tasks": ["17.6", "18.4", "18.6", "19.1"] },
    { "id": 23, "tasks": ["19.2", "19.3", "19.6", "20.1"] },
    { "id": 24, "tasks": ["19.4", "19.5", "20.2", "20.3", "22.1", "22.6"] },
    { "id": 25, "tasks": ["21", "22.2", "22.7", "22.8"] },
    { "id": 26, "tasks": ["22.3", "22.4"] },
    { "id": 27, "tasks": ["22.5"] },
    { "id": 28, "tasks": ["23"] },
    { "id": 29, "tasks": ["24.1"] },
    { "id": 30, "tasks": ["24.2"] },
    { "id": 31, "tasks": ["24.3", "24.4"] },
    { "id": 32, "tasks": ["27.1", "28.1"] },
    { "id": 33, "tasks": ["27.2", "27.5", "27.8"] },
    { "id": 34, "tasks": ["27.3", "27.4", "27.6", "27.9"] },
    { "id": 35, "tasks": ["27.7", "27.10", "28.2"] },
    { "id": 36, "tasks": ["28.3"] },
    { "id": 37, "tasks": ["29"] },
    { "id": 38, "tasks": ["30.1"] },
    { "id": 39, "tasks": ["30.2"] },
    { "id": 40, "tasks": ["25.1"] },
    { "id": 41, "tasks": ["26"] }
  ]
}
```
