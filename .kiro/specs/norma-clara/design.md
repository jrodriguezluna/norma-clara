# Design Document

## Overview

Norma Clara es un agente de compliance que vigila documentos oficiales en PDF, descarta cambios cosméticos, verifica cada cita de forma determinística y propone acciones ejecutables bajo aprobación humana. Este documento traduce los 22 requisitos en una arquitectura concreta.

El sistema tiene un principio rector: **el núcleo de compliance es Python puro y determinístico, y todo lo que toca una nube o un disco está detrás de una interfaz con dos implementaciones (local y AWS)**. Así, el Extractor, el Normalizador, el Diff_Engine y el Guardrail_de_Citas se desarrollan y prueban sin AWS, y pasar a la nube solo cambia adaptadores y variables de entorno.

### Decisiones clave

| # | Decisión | Motivo | Requisitos |
| :-- | :-- | :-- | :-- |
| D1 | Núcleo determinístico aislado de I/O tras interfaces (`ObjectStore`, `Repository`, `OcrProvider`, `BaseActionAdapter`). | Paridad local/AWS sin cambios de código en el núcleo; pruebas rápidas. | 18.1, 18.2 |
| D2 | Una sola app FastAPI servida por Uvicorn en local y por Lambda vía adaptador ASGI (Mangum). | Mismo contrato REST en ambos modos. | 18.3, 10, 12, 13, 14, 16 |
| D3 | Acciones 100% AWS nativas: SES (correo), EventBridge Scheduler + `.ics` (plazo), DynamoDB (checklist). | El Agent Toolkit for AWS no envía correos; evita OAuth; suma en "Uso de AWS". | 15 |
| D4 | Bedrock Converse con Tool Use forzado; modelo configurable, por defecto `us.anthropic.claude-sonnet-4-6`. | Salida JSON estricta; probado disponible en la cuenta. | 7 |
| D5 | Presupuesto de tiempo de 25 s para el ciclo manual, por debajo del corte de 30 s de API Gateway HTTP API. | La HTTP API corta integraciones a los 30 s. | 10.2, 8.7 |
| D6 | Frontend en Amplify Hosting, fuera del template SAM. | Ciclos de vida distintos; CI/CD por push; dominio y HTTPS sin Route 53; tope de gasto duro. | 20.5 |
| D7 | PyMuPDF empaquetado con wheels `manylinux` precompilados para `x86_64`; runtime `python3.13`. | La máquina no tiene Docker, así que `sam build --use-container` no aplica. Las funciones usan `BuildMethod: makefile` (Makefile generado por `package_lambda.py`) porque el builder `python_pip` de SAM excluye los `*.so`. | 20.2, 20.3 |
| D8 | Escrituras condicionadas en DynamoDB para fuentes y acciones. | Evita eventos duplicados y doble ejecución de una acción. | 9.6, 9.7, 14.6 |
| D9 | Modo demo con conector de secuencia + `POST /api/demo/reset`. | Una vez procesado el caso crítico, repetir da NO_CHANGE; el jurado debe poder repetir. | 17 |
| D10 | La fuente apunta a una Versión_Base (`latest_version_ts`) y solo avanza cuando el ciclo termina en `INITIAL_SNAPSHOT`, `NOISE` o `CRITICAL`. Un `ANALYSIS_FAILED` deja una Versión_Pendiente que se reutiliza. | Un fallo de Bedrock no debe hacer que el cambio se pierda tras el siguiente `NO_CHANGE`. | 3.4, 3.5, 7.7, 9.6, 9.8, 11.5 |
| D11 | El guardrail exige Tokens_Numericos idénticos en la ventana difusa y acepta el lado vacío de cláusulas agregadas o eliminadas solo si el otro lado no existe en el documento opuesto. | `partial_ratio ≥ 92` acepta "10%" donde el PDF dice "5%"; las altas y bajas de cláusulas siempre fallaban con cita vacía. | 8.6, 8.10, 8.11 |
| D12 | Protección de costos en la demo pública: Cache_de_Analisis para fuentes `DEMO`, reset limitado a 1 por minuto, tope diario de correos y destinatario no editable. | La alarma de Budgets solo notifica; los endpoints son públicos. | 7.11, 14.10, 15.10, 17.7 |
| D13 | Rol de ejecución propio para EventBridge Scheduler (`ses:SendEmail`) con `iam:PassRole` acotado; schedules con `ActionAfterCompletion = DELETE`. | Scheduler necesita un rol para invocar SES; evita acumular schedules. | 15.3, 19.10 |
| D14 | Presupuesto de tiempo impuesto en el cliente: `read_timeout` = presupuesto restante, sin reintentos de botocore, mínimo 5 s por intento y 8 s para el reintento de citas. Lambda API 29 s, Lambda ingesta 600 s. | Con Sonnet, 3 reintentos + reintento de citas no caben en 25 s si no se controlan. | 7.10, 8.7, 20.8 |
| D15 | Un solo producto con `DEPLOYMENT_PROFILE` (`demo` \| `produccion`): mismo código y mismo template; el perfil solo habilita el reinicio de la demo y el aviso de la Consola. Despliegue single-tenant en la cuenta AWS de cada empresa. | Los documentos de la empresa no salen de su cuenta y no se necesita login ni facturación multi-cliente; la demo pública sigue protegida (sandbox de SES, tope de correos, destinatario fijo). | 23 |
| D16 | Fuentes declaradas en un Archivo_de_Fuentes YAML que `seed.py` valida completo con `WatchSource` antes de escribir. No se agrega un formulario web para crear fuentes. | Sin autenticación, un endpoint público que crea fuentes permitiría abuso; un archivo versionable basta para una instalación propia. | 24 |
| D17 | Recorrido medido en el Pipeline y guardado en el Evento; la animación del Frontend solo reproduce esos datos, con una pausa fija declarada como demostrativa. El nombre del servicio sale del adaptador inyectado (`service_label`). | Los jurados ven qué hace cada servicio sin inventar tiempos ni servicios: en Modo_Local la lista dice "SQLite" o "Disco local" y en Modo_AWS "Amazon DynamoDB" o "Amazon S3". | 40 |

## Architecture

```mermaid
flowchart TD
    subgraph Cliente
        FE[Frontend React/Vite en Amplify]
    end
    subgraph AWS_API[API]
        APIGW[API Gateway HTTP API] --> APIL[Lambda API - FastAPI/Mangum]
    end
    subgraph Programado
        EB[EventBridge Scheduler rate 6h] --> ING[Lambda Ingest]
        EB -.fallo.-> DLQ[(SQS DLQ)]
    end
    FE -->|REST| APIGW
    APIL --> CORE[Núcleo de Compliance]
    ING --> CORE
    CORE --> OS[(ObjectStore: S3 / disco)]
    CORE --> REPO[(Repository: DynamoDB / SQLite)]
    CORE --> OCR[OcrProvider: Textract / stub]
    CORE --> BDR[Analizador: Bedrock Converse / mock]
    APIL --> DISP[Action Dispatcher]
    DISP --> ADAPT[Adaptador: SES + Scheduler / archivos locales]
```

El ciclo de vigilancia (ingesta manual o programada) comparte el mismo `pipeline.run(source_id)`. La API y la Lambda de ingesta son dos entradas al mismo núcleo.

```mermaid
flowchart LR
    A[Conector: bytes PDF] --> S0{Etapa 0: SHA-256}
    S0 -->|igual| NC[NO_CHANGE STAGE_0]
    S0 -->|primera vez| SNAP[INITIAL_SNAPSHOT]
    S0 -->|distinto| EX[Extractor + Normalizador]
    EX --> S1{Etapa 1: Diff}
    S1 -->|sin diffs| N1[NOISE STAGE_1]
    S1 -->|hunks| S2{Etapa 2: Bedrock}
    S2 -->|no sustantivo| N2[NOISE STAGE_2]
    S2 -->|error o sin presupuesto| AF[ANALYSIS_FAILED: Versión_Pendiente, fuente intacta]
    S2 -->|sustantivo| S3[Etapa 3: Guardrail citas]
    S3 --> CRIT[CRITICAL STAGE_3]
```

### Estructura del repositorio

```text
norma-clara/
├── template.yaml                 # SAM: S3, 3 tablas, API, Lambdas, Scheduler, SQS, IAM, Budgets
├── samples.yaml                  # (opcional) parámetros de ejemplo
├── .env.example
├── LICENSE                       # AGPL-3.0
├── .gitignore
├── README.md
├── docs/                         # 01..05 actualizados + guion de video + instalacion_empresa.md
├── config/                       # sources.demo.yaml y sources.example.yaml (Archivo_de_Fuentes)
├── backend/
│   ├── requirements.txt          # solo ejecución (se empaqueta en Lambda)
│   ├── requirements-dev.txt      # -r requirements.txt + pytest, hypothesis, moto
│   ├── norma/
│   │   ├── config.py             # lee APP_MODE, BEDROCK_MODE, BEDROCK_MODEL_ID, ...
│   │   ├── models.py             # Pydantic: WatchSource, Version, Event, Action...
│   │   ├── ports.py              # interfaces: ObjectStore, Repository, OcrProvider, ActionAdapter, Connector
│   │   ├── core/
│   │   │   ├── extractor.py
│   │   │   ├── normalizer.py
│   │   │   ├── diff_engine.py
│   │   │   ├── citation_guardrail.py
│   │   │   └── pipeline.py
│   │   ├── analysis/
│   │   │   ├── bedrock_client.py  # modo aws
│   │   │   └── mock_client.py     # modo mock
│   │   ├── connectors/
│   │   │   ├── http_connector.py
│   │   │   ├── demo_connector.py
│   │   │   └── manual.py
│   │   ├── adapters/
│   │   │   ├── local/            # disco, sqlite, ocr stub, archivos .eml/.ics
│   │   │   └── aws/              # s3, dynamo, textract, ses+scheduler
│   │   ├── actions/dispatcher.py
│   │   └── api/app.py            # FastAPI + rutas
│   ├── handlers/
│   │   ├── api_handler.py        # Mangum(app)
│   │   └── ingest_handler.py
│   ├── scripts/
│   │   ├── seed.py
│   │   ├── make_cosmetic_variant.py
│   │   ├── make_critical_variant.py   # aplica replacements.json sobre v1 del caso 3
│   │   └── verify_deploy.py
│   └── tests/
├── frontend/                     # React + Vite + Tailwind (es)
│   └── src/{pages,components,api}
├── samples/{case_1_no_change,case_2_cosmetic_noise,case_3_critical_change}/
├── .github/workflows/ci.yml
└── local_ops/                    # nuke_all.py (ignorado por Git)
```

## Components and Interfaces

### Puertos (`ports.py`)

```python
class ObjectStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def presigned_url(self, key: str, expires_s: int = 900) -> str: ...

class Repository(Protocol):
    def get_source(self, source_id: str) -> WatchSource | None: ...
    def put_source(self, s: WatchSource) -> None: ...
    def list_sources(self) -> list[WatchSource]: ...
    def update_source_version(self, source_id: str, expected_sha: str|None,
                              new_sha: str, label: str, version_ts: str,
                              status: str | None) -> bool:  # condicional a expected_sha
        ...
    def set_source_fields(self, source_id: str, patch: dict) -> None: ...  # status, latest_critical_event_id, last_checked_at
    def incr_noise(self, source_id: str) -> None: ...        # ADD +1 atómico
    def put_version(self, v: Version) -> None: ...           # no sobrescribe
    def update_version_outcome(self, source_id: str, version_ts: str, outcome: str) -> None: ...
    def get_version(self, source_id: str, version_ts: str) -> Version | None: ...   # Versión_Base
    def find_pending_version(self, source_id: str, sha256: str) -> Version | None: ...  # ANALYSIS_FAILED
    def incr_counter(self, key: str) -> int: ...             # ADD +1 atómico; tope diario de correos
    def get_meta(self, key: str) -> str | None: ...          # p. ej. last_demo_reset_at
    def put_meta(self, key: str, value: str) -> None: ...
    def put_event(self, e: Event) -> None: ...
    def get_event(self, source_id: str, event_id: str) -> Event | None: ...
    def list_events_by_type(self, event_type: str) -> list[Event]: ...   # StatusIndex
    def transition_action(self, source_id: str, event_id: str, action_id: str,
                          to_status: str, patch: dict) -> bool:          # condicional PENDING_APPROVAL
        ...

class OcrProvider(Protocol):
    def ocr_page(self, png_bytes: bytes) -> str: ...

class Connector(Protocol):
    def fetch(self, source: WatchSource, advance: bool = True) -> tuple[bytes, str]: ...
    # (pdf, origin_url). advance=False: el Conector_Demo re-entrega la versión actual (ciclo programado)

class ActionAdapter(Protocol):
    # Cada operación devuelve {"external_id": str, "artifact_key": str | None}
    def draft_email(self, subject, body, recipient, ctx) -> dict: ...       # SES + copia .eml en outbox/
    def create_deadline_event(self, title, due_date, description, recipient, ctx) -> dict: ...  # Scheduler + .ics
    def update_checklist(self, source_id, item_label, priority, source_url) -> dict: ...
```

`config.build_container()` selecciona implementaciones según `APP_MODE` y `BEDROCK_MODE`, y las inyecta en el pipeline y la API. El núcleo nunca importa `boto3`.

### Núcleo de compliance

- **Extractor** (`extractor.py`): `extract(pdf: bytes) -> list[Page]` con PyMuPDF `get_text("blocks", sort=True)`. Decide OCR con `pages_needing_ocr(char_counts) -> list[int]` (función pura): si el promedio < 100, las páginas con < 100 caracteres van a OCR, truncado a 15 con advertencia `OCR_PAGE_LIMIT`.
- **Normalizador** (`normalizer.py`): `normalize_page(text) -> str` (NFC, invisibles, guiones, espacios) y `comparable_paragraphs(pages) -> list[Para]` que elimina líneas repetidas (>70% tras enmascarar dígitos, solo si el documento tiene 3 o más páginas) y patrones "Página X de Y", conservando la página de origen.
- **Diff_Engine** (`diff_engine.py`): `diff(prev: list[Para], curr: list[Para]) -> list[Hunk]` con `SequenceMatcher`, contexto de 2 párrafos, truncado a 24.000 caracteres, y `token_reduction_pct`.
- **Guardrail_de_Citas** (`citation_guardrail.py`):
  - `numeric_tokens(text) -> list[str]` con la expresión `\d+(?:[.,/:-]\d+)*%?`.
  - `score(quote, page_text, next_page_text=None) -> QuoteScore(score, numeric_mismatch, page_offset)`: se evalúan tres ventanas (página citada, página siguiente y ambas concatenadas) y gana el mejor puntaje; a igual puntaje, el que no tiene discrepancia numérica y la ventana más cercana a la página citada. `page_offset = 1` solo si la cita se encontró en la página siguiente (el cambio guarda `verified_page_v1/v2 = página + 1`). En cada ventana, 100 si es subcadena exacta tras normalizar; si no, `partial_ratio_alignment` da el puntaje y la ventana, y si algún token numérico de la cita no está idéntico en la ventana, el puntaje se limita a 91 con `numeric_mismatch=True`. 0 si la cita está vacía o la página citada no existe. Nunca se mira `página + 2`.
  - `verify(change, v1_pages, v2_pages, v1_full, v2_full) -> bool` con umbral 92 y la regla del lado vacío: con `NEW_REQUIREMENT_ADDED` y `verbatim_before` vacío, el lado vacío vale 100 si `verbatim_after` no está en el texto completo de la Versión_Base (simétrico para `REQUIREMENT_REMOVED`).
- **Pipeline** (`pipeline.py`): orquesta las 4 etapas, aplica el Presupuesto_de_Tiempo (`Deadline` con `remaining()`; 25 s manual, 120 s programado), emite el log JSON y persiste con escrituras condicionadas. Orden de escritura:
  1. Leer la fuente (`expected_sha = last_sha256`), obtener bytes y calcular SHA-256. Si es igual, actualizar `last_checked_at` y devolver `NO_CHANGE`.
  2. Reutilizar la Versión_Pendiente con el mismo SHA o crear una Versión nueva (`raw/` + `parsed/`), con etiqueta siguiente a la de la Versión_Base.
  3. Diff contra la Versión_Base y, si hay Hunks, Etapa 2 y Etapa 3.
  4. Si el análisis falla: `update_version_outcome(ANALYSIS_FAILED)` y devolver `ANALYSIS_FAILED`, sin tocar la fuente.
  5. Si el resultado es definitivo: `update_source_version(expected_sha, ...)`; si falla, `CONCURRENT_UPDATE`. Luego `put_event`, `update_version_outcome`, `incr_noise` o `latest_critical_event_id`, y `current_status` según 9.5.

### Analizador semántico

`bedrock_client.py` llama `converse()` con `temperature=0.0`, System Prompt del contrato `02`, `toolChoice` forzado a `record_compliance_analysis`, backoff ante `ThrottlingException` (máx. 3), y un único reintento con el Prompt de Reintento si una cita no verifica y quedan al menos 8 s. El cliente boto3 se crea por llamada con `Config(connect_timeout=3, read_timeout=deadline.remaining(), retries={"max_attempts": 1, "mode": "standard"})`; no se inicia un intento si quedan menos de 5 s. Para fuentes `DEMO`, una envoltura `CachedAnalyzer` consulta y escribe la Cache_de_Analisis en el ObjectStore antes de llamar a Bedrock. Tras validar la respuesta, las acciones `CREATE_DEADLINE_EVENT` con `due_date` pasada reciben `due_date_past=true`. El texto de los documentos va entre marcadores con la indicación de que es dato, no instrucciones. `mock_client.py` devuelve la respuesta fija `backend/norma/analysis/fixtures/case_3.json`, escrita a partir de los Hunks reales de `case_3_critical_change` y con fechas futuras; una prueba verifica que sus citas obtienen 100 en el guardrail. La respuesta se valida contra el esquema Pydantic; si no cumple, resultado `ANALYSIS_FAILED`.

### API (rutas)

`GET /api/radar`, `POST /api/sources/{id}/check`, `POST /api/sources/{id}/upload` (multipart, solo `MANUAL`, ≤ 4 MB por el límite de 6 MB de payload de Lambda tras base64), `GET /api/events/{sid}/{eid}` (incluye URLs firmadas de los PDFs y de cada `artifact_key`), `GET /api/noise-log`, `POST .../actions/{aid}/dispatch`, `POST .../actions/{aid}/dismiss`, `GET .../actions/{aid}/ics`, `POST /api/demo/reset`. Validación con Pydantic (422, `edited_payload` con `extra="forbid"` y largos máximos), 404 para recursos inexistentes, 409 para acciones fuera de `PENDING_APPROVAL` o carga en fuente no `MANUAL`, 413 para archivos grandes, 429 para reset antes de 60 s o tope diario de correos, 502 si el adaptador falla. En local, `GET /api/local-files/{key}` sirve los PDFs con `Content-Type: application/pdf` e `inline`, cumpliendo el mismo contrato que las URLs firmadas.

### Frontend

Tres vistas (Radar, Inspector_PR_Diff, Consola_de_Acciones + Registro_de_Ruido) en React + Vite + Tailwind, en español, estética GitHub PR + Linear. El enlace de cada fila del Radar usa `latest_critical_event_id`. La Consola muestra el destinatario como texto fijo, bloquea "Aprobar y ejecutar" si `due_date_past` y no se editó la fecha, y tras ejecutar enlaza al `.eml` o `.ics` como artefacto visible para el jurado. El diff a nivel de palabra usa la librería `diff` y antepone `+`/`-` además del color. Lee `VITE_API_URL`. Al cargar, el Frontend consulta `GET /api/health` y guarda `deployment_profile` en el contexto de navegación: con `demo` muestra el botón "Reiniciar demo" y el aviso de demo pública en las tarjetas de correo y recordatorio; con `produccion` oculta ambos. Si `/api/health` falla, asume `demo` (la opción más conservadora para una URL pública).

### Perfiles de despliegue e instalación propia

- `Settings.deployment_profile` se lee de `DEPLOYMENT_PROFILE` y se valida en `Settings.from_env()`: un valor distinto de `demo` o `produccion` lanza `ValueError` con los valores permitidos, de modo que la Lambda falla al iniciar en lugar de quedar con un perfil ambiguo.
- `template.yaml` agrega el parámetro `DeploymentProfile` (`AllowedValues: [demo, produccion]`, por defecto `demo`) y lo pasa a ambas Lambdas como `DEPLOYMENT_PROFILE`.
- `POST /api/demo/reset` responde 404 con perfil `produccion`, antes de leer o borrar datos. `GET /api/health` agrega `deployment_profile`.
- El tope `DAILY_EMAIL_CAP` no depende del perfil: una instalación propia lo sube con el parámetro `DailyEmailCap`.
- Archivo_de_Fuentes: `config/sources.demo.yaml` (los tres casos `DEMO` y la fuente `MANUAL`, que hoy están en `norma/demo.py`) y `config/sources.example.yaml` (plantilla comentada con fuentes `CHILE_ADUANA` y `CHILE_MP`). Formato: `defaults.team_profile` opcional más una lista `sources`, cada una con los campos descriptivos de `WatchSource`.
- `seed.py --sources <archivo> [--owner-email] [--reset]` carga el YAML con `yaml.safe_load`, combina `defaults.team_profile` con el `team_profile` de cada entrada, completa `owner_email` desde `--owner-email` u `OWNER_EMAIL`, valida todas las entradas con `WatchSource.model_validate` y solo entonces llama a `upsert_sources`. Un error informa el índice de la entrada y el campo según el `ValidationError` de Pydantic. `pyyaml` va en `requirements-dev.txt`, porque `seed.py` se ejecuta desde la máquina del operador y no dentro de Lambda.
- Identidad SES del remitente: el remitente puede verificarse como dominio (recomendado, p. ej. `normaclara.soleluna.me`) o como dirección. El template agrega el parámetro `SesIdentity` (por defecto vacío = usar `SesSender`); los permisos `ses:SendEmail` de la Lambda de la API y del rol de Scheduler apuntan a `identity/${SesIdentity}` además de `identity/${OwnerEmail}`. `verify_deploy.py` considera verificado al remitente si lo está su dirección o su dominio.
- `docs/instalacion_empresa.md` documenta la instalación con `DeploymentProfile=produccion` (Requirement 25), incluida la limitación de no tener login.

## Data Models

Las tres tablas y sus atributos siguen el contrato `02`. Correcciones de este diseño:

- `ComplianceEvents` incluye explícitamente `event_type` (`CRITICAL` | `NOISE`), `stage_stopped`, `latency_ms`, `hunks_truncated` y `analysis_cached`. El GSI `StatusIndex` usa `event_type` (PK) y `created_at` (SK). `event_id` = `evt-{YYYYMMDDTHHMMSSZ}-{6 hex}`.
  - Cada cita de `changes` agrega `numeric_mismatch` (bool), y cada cambio guarda `score_before` y `score_after` además de `verification_score` (el mínimo de ambos).
  - Cada `proposed_actions[]` agrega `due_date_past` (bool), `artifact_key` y `external_id`. `external_url` deja de persistirse: la API la genera al leer el Evento.
- `WatchSources` agrega `latest_version_ts` (puntero a la Versión_Base), `latest_critical_event_id`, `checklist` (lista de ítems) y `demo_cursor` (entero). `current_status` toma `OK` tras `INITIAL_SNAPSHOT` y cuando el Evento crítico ya no tiene acciones pendientes.
- `DocumentVersions` agrega `ocr_warning` opcional (`OCR_PAGE_LIMIT`). `version_ts` usa el formato `YYYYMMDDTHHMMSSZ`. `pipeline_outcome` ∈ `INITIAL_SNAPSHOT` | `COSMETIC_DISCARDED` | `SUBSTANTIVE_CHANGE` | `ANALYSIS_FAILED`.
- Contadores y metadatos (tope diario de correos `email_count#{YYYY-MM-DD}`, `last_demo_reset_at`) viven en `WatchSources` con `source_id` reservado `__meta__`, excluido de `list_sources`. Así no se agrega una cuarta tabla.
- Prefijos nuevos del ObjectStore: `uploads/{source_id}/pending.pdf`, `outbox/{source_id}/{event_id}/{action_id}.eml|.ics` y `analysis_cache/{source_id}/{sha_v1}_{sha_v2}_{model_id}.json`.

En Modo_Local, SQLite usa tres tablas equivalentes con los mismos campos serializados en JSON; `list_events_by_type` filtra por columna `event_type` ordenando por `created_at`.

## Error Handling

| Situación | Resultado | Requisito |
| :-- | :-- | :-- |
| Fetch no-PDF o reintentos agotados | `FETCH_FAILED`, estado de fuente intacto | 2.6 |
| Bedrock throttling | backoff máx. 3; luego `ANALYSIS_FAILED` | 7.6, 7.7 |
| Respuesta fuera de esquema o presupuesto agotado | `ANALYSIS_FAILED`, sin evento; Versión_Pendiente; fuente intacta y se reintenta en el siguiente ciclo | 7.7, 7.10, 11.5 |
| Cita con número distinto al PDF | puntaje ≤ 91, `numeric_mismatch=true`, cita no verificada | 8.10 |
| Cita no verificada tras reintento | se persiste con `citation_verified=false` | 8.8 |
| Escritura condicional de fuente falla | `CONCURRENT_UPDATE`, sin evento | 9.7 |
| Acción fuera de `PENDING_APPROVAL` | HTTP 409 | 14.5 |
| `due_date` inválida o pasada | HTTP 422, acción queda `PENDING_APPROVAL`; la UI ya la marcó con `due_date_past` | 15.5, 14.8 |
| Recordatorio a menos de 5 min | schedule a 5 min desde la aprobación | 15.3 |
| Tope diario de correos alcanzado | HTTP 429, acción queda `PENDING_APPROVAL` | 15.10 |
| Reset antes de 60 s | HTTP 429 sin cambios | 17.7 |
| Carga manual inválida | 422 no-PDF, 413 > 4 MB, 409 fuente no `MANUAL` | 2.9 |
| Adaptador falla | HTTP 502, estado restaurado | 15.9 |
| Fuente procesada falla en ciclo programado | log y continúa con la siguiente | 11.4 |
| Lambda programada falla tras reintentos | evento a SQS DLQ | 11.3 |
| `DEPLOYMENT_PROFILE` inválido | error al iniciar con los valores permitidos | 23.2 |
| Reset con perfil `produccion` | HTTP 404 sin cambios | 23.3 |
| Entrada inválida o sin `owner_email` en el Archivo_de_Fuentes | `seed.py` termina con error (índice y campo) sin registrar ninguna fuente | 24.4, 24.5 |

## Testing Strategy

- **Property-based** (Hypothesis, ≥ 100 iteraciones por prueba) para el núcleo determinístico: normalizador, diff, guardrail, conector demo, decisión de OCR, etiquetas de versión. Es el núcleo del valor y el que más se beneficia de invariantes, idempotencia y round trips.
- **Example/edge** para conectores (transporte HTTP falso), persistencia, API (TestClient) y transiciones de acciones.
- **Integration** con los 3 PDFs reales de `samples/` ejecutando el pipeline completo en `BEDROCK_MODE=mock`, afirmando `stage_stopped` y `outcome` de cada caso.
- **Smoke** post-despliegue: `import fitz` en Lambda, Bedrock devuelve el Tool Schema, identidades SES (remitente y `owner_email`) verificadas.
- **Fixture del mock**: prueba de ejemplo que pasa `fixtures/case_3.json` por el guardrail contra los PDFs de `case_3` y exige 100 en todas las citas y `due_date` futuras.
- Las interfaces estructurales (puertos) y la UI se cubren con pruebas de ejemplo y verificación manual, no con propiedades.
- **Perfiles y Archivo_de_Fuentes**: pruebas de ejemplo de reset con 404 en `produccion`, `deployment_profile` en `/api/health`, perfil inválido al iniciar, carga válida de `config/sources.demo.yaml` (mismas fuentes que hoy), entrada inválida y falta de `owner_email` sin escritura parcial. No se agregan propiedades nuevas: son reglas de configuración sin espacio de entrada amplio.

### Librería y configuración PBT

Python con **Hypothesis**. Cada propiedad corre con `@settings(max_examples=100)`. Los generadores producen documentos sintéticos como listas de párrafos con páginas, y variantes "cosméticas" inyectando pies de página con números variables.

## Correctness Properties

Cada propiedad es universal y se mapea 1:1 con una prueba en tasks.md.

### Property 1: Idempotencia de normalización
Para todo texto `t`: `normalize(normalize(t)) == normalize(t)`.
**Validates: Requirements 5.6**

### Property 2: Normalización produce NFC sin invisibles
Para todo texto `t`: `normalize(t)` está en forma NFC y no contiene ningún carácter del conjunto de invisibles (ancho cero, guion suave, marcas de dirección) ni secuencias de dos espacios.
**Validates: Requirements 5.1, 5.2, 5.3**

### Property 3: Cada párrafo comparable conserva una página válida
Para todo documento de `n` páginas, cada párrafo producido por `comparable_paragraphs` tiene un número de página entre 1 y `n`.
**Validates: Requirements 5.7**

### Property 4: Encabezados y pies repetidos no afectan el texto comparable
Para todo documento `d` de 3 o más páginas, si `d'` se obtiene de `d` agregando a cada página una misma línea de encabezado o pie (con número de página variable) o una línea "Página X de Y", entonces `comparable_paragraphs(d') == comparable_paragraphs(d)`.
**Validates: Requirements 5.4, 5.5**

### Property 5: El diff de un documento consigo mismo es vacío
Para todo documento `d`: `diff(d, d) == []`.
**Validates: Requirements 6.7**

### Property 6: Reconstrucción por hunks (round trip)
Para todo par de documentos `(a, b)`, aplicar los hunks de `diff(a, b)` sobre los párrafos de `a` reproduce los párrafos de `b`; `removed_text` proviene de `a` y `added_text` de `b`, con contexto de a lo más 2 párrafos por lado.
**Validates: Requirements 6.1, 6.2**

### Property 7: token_reduction_pct está acotado y es exacto
Para todo documento `v2` y conjunto de hunks enviados, `token_reduction_pct` es igual a `round(100*(1 - enviados/total), 1)` y pertenece al intervalo [0, 100].
**Validates: Requirements 6.5**

### Property 8: Truncado de hunks es un prefijo acotado
Para toda lista de hunks, los enviados a la Etapa 2 son un prefijo en orden de aparición cuya suma de caracteres no excede 24.000, y `hunks_truncated` es verdadero si y solo si se omitió al menos un hunk.
**Validates: Requirements 6.6**

### Property 9: Cambio cosmético (pie variable) se corta en la Etapa 1 sin Bedrock
Para todo documento `d`, el pipeline sobre `(d, d_con_pie_cambiado)` termina en `NOISE` con `stage_stopped = STAGE_1_DIFF` y no invoca al Analizador_Semantico (espía con cero llamadas).
**Validates: Requirements 6.4**

### Property 10: Puntaje de cita exacta y rango
Para todo texto de página `p` y toda subcadena no vacía `q` de `p`, `score(q, p) == 100`. Para toda cita `q` y página `p`, `0 <= score(q, p) <= 100`. Si `q` es vacía o la página no existe, `score == 0` (la excepción del lado vacío se aplica en `verify`, no en `score`). Con página contigua: toda subcadena de la página `p+1`, o que cruza el salto `p|p+1` (sufijo de `p` + prefijo de `p+1`), obtiene `score(q, p, p+1) == 100`; una cita que solo está en `p+2` o más lejos queda bajo 92 al citar `p`.
**Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.6, 8.12**

### Property 11: Verificación exige ambas citas sobre el umbral
Para todo cambio, `citation_verified` es verdadero si y solo si el puntaje de `verbatim_before` y el de `verbatim_after` son ambos mayores o iguales a 92. Con página contigua, un Token_Numerico alterado sigue sin verificar aunque el resto de la cita aparezca en la página siguiente (puntaje ≤ 91 y `numeric_mismatch`).
**Validates: Requirements 8.5, 8.10, 8.12**

### Property 12: Identidad de bytes corta en la Etapa 0
Para todo PDF ya procesado, re-ejecutar el pipeline con los mismos bytes produce `NO_CHANGE` con `stage_stopped = STAGE_0_HASH` sin invocar al Extractor ni al Analizador_Semantico (espías con cero llamadas).
**Validates: Requirements 3.2**

### Property 13: Etiqueta de versión siguiente
Para todo entero `N >= 1`, la etiqueta que sigue a `vN` es `v(N+1)`.
**Validates: Requirements 3.4**

### Property 14: Decisión de OCR
Para toda lista de conteos de caracteres por página: si el promedio es menor que 100, las páginas marcadas para OCR son exactamente las de conteo menor que 100 (a lo más las primeras 15, con advertencia si se truncó); si el promedio es 100 o más, no se marca ninguna. `ocr_used` es verdadero si y solo si se marcó al menos una página.
**Validates: Requirements 4.3, 4.6, 4.7**

### Property 15: El conector demo entrega la versión correcta y satura
Para una secuencia de `n` versiones y `k >= 1` llamadas consecutivas, la k-ésima llamada entrega la versión de índice `min(k, n)`.
**Validates: Requirements 2.3, 2.4**

### Property 16: Round trip de persistencia de fuentes
Para toda `WatchSource` válida, `get_source(put_source(s))` devuelve una fuente con los mismos atributos, en el repositorio local y en el de AWS (con DynamoDB simulado).
**Validates: Requirements 1.1**

### Property 17: Una sola ejecución bajo solicitudes concurrentes
Para toda acción en `PENDING_APPROVAL`, dos transiciones concurrentes vía `transition_action` producen exactamente un éxito y un rechazo; el estado final no es `PENDING_APPROVAL`.
**Validates: Requirements 14.6**

### Property 18: Un número alterado nunca verifica
Para toda página `p`, toda subcadena `q` de `p` que contenga un Token_Numerico y toda `q'` obtenida reemplazando ese token por otro número distinto que no aparezca en `p`, `score(q', p) <= 91` y `numeric_mismatch` es verdadero.
**Validates: Requirements 8.10**

### Property 19: Lado vacío en cláusulas agregadas o eliminadas
Para todo par de documentos `(a, b)` y toda cita `q` no vacía: un cambio `NEW_REQUIREMENT_ADDED` con `verbatim_before = ""` y `verbatim_after = q` tiene puntaje 100 en el lado vacío si y solo si `q` normalizada no es subcadena del texto completo normalizado de `a`. Lo simétrico vale para `REQUIREMENT_REMOVED` sobre `b`.
**Validates: Requirements 8.11**

### Property 20: Documentos cortos conservan todo su contenido
Para todo documento de 1 o 2 páginas sin líneas de paginación, la concatenación del texto de `comparable_paragraphs` es igual a la concatenación de `normalize_page` de sus páginas (salvo separadores).
**Validates: Requirements 5.8**

### Property 21: Un análisis fallido no avanza la Versión_Base
Para todo par de PDFs distintos `(v1, v2)` y un Analizador_Semantico que falla, el ciclo sobre `v2` devuelve `ANALYSIS_FAILED` y deja `last_sha256`, `latest_version_ts` y `latest_version_label` sin cambios; un segundo ciclo con un analizador que funciona sobre los mismos bytes no devuelve `NO_CHANGE`, reutiliza la misma Versión y termina en `NOISE` o `CRITICAL`.
**Validates: Requirements 3.5, 7.7, 9.6, 11.5**

Las propiedades usan `event_type`, `stage_stopped` y las interfaces descritas; no se derivan propiedades de criterios de UI, IaC, CORS, despliegue ni scripts, que se cubren con ejemplos, integración y verificación manual.

## Ampliación: fuentes reales, historial y línea de tiempo (Requirements 26 a 39)

### Hallazgos que motivan el diseño

Se probaron 21 pares de versiones reales con el núcleo actual (Ordenanza de Aduanas, Ley 19.886 y Ley 21.131 exportadas desde BCN; Código del Trabajo de la Dirección del Trabajo; condiciones de MicroCompra en Wayback Machine):

| Medición | Resultado | Consecuencia |
| :-- | :-- | :-- |
| Hunks que son solo re-paginación | 50% a 92% de los Hunks en BCN (Ordenanza 2024-11 → 2025-01: 59 Hunks, 54 de reflujo) | El cambio real quedaba fuera del límite de 24.000 caracteres. Se descartan los Hunks_de_Reflujo (D18). |
| Tras descartar reflujo | 15 de 18 pares no vacíos caben completos en 100.000 caracteres; 12 caben en 24.000 | Límite de 100.000 en vigilancia programada y Carga_Historica (D19). |
| Exportación BCN vacía | Ley 19.886 vigencia 17-10-2026: 1 página, 0 caracteres | Sin protección, se habría reportado la eliminación de toda la ley. Se rechaza (D20). |
| Tiempo de extracción, 358 páginas | 3,3 s para dos versiones en local | Cabe en el ciclo manual de 25 s en Lambda. |
| Reforma completa (Ley 19.886 2023-12 → 2024-12) | 212.684 caracteres reales | No cabe ni con 100.000. La historia de esa ley parte en 2024-12-12. |
| Código del Trabajo (DT), notas al pie | Cada nota nueva renumera todas las llamadas: 448 Hunks entre nov y dic de 2026 | Se quitan las llamadas en superíndice (Req. 4.8). Quedan 68 Hunks por títulos con listas de notas y artículos re-cortados; ese par queda fuera del historial (ver tabla de fuentes). |
| Resultado final, 18 pares reales | 15 de 18 caben en 24.000 caracteres, 17 en 100.000 | El par nov → dic del Código del Trabajo es el único que se trunca. |

### Decisiones

| # | Decisión | Motivo | Requisitos |
| :-- | :-- | :-- | :-- |
| D17 | La demo pública vigila fuentes oficiales reales y carga su historial real con la Carga_Historica. `samples/` queda solo para pruebas. | Las versiones fabricadas no demuestran nada ante el jurado; las de BCN tienen fecha de vigencia oficial. | 26, 30 |
| D18 | El descarte de Hunks_de_Reflujo es una función aparte (`drop_reflow`) aplicada después de `diff`. | `diff` mantiene su propiedad de reconstrucción; el filtro tiene su propia propiedad. | 29 |
| D19 | Límite de Hunks por modo: 24.000 caracteres en manual (por los 25 s) y 100.000 en programado y Carga_Historica (120 s). | Con el límite único, 6 de 18 pares reales se truncaban. | 6.6 |
| D20 | Rechazo por caída de texto mayor al 80% respecto de la Versión_Base. | Una descarga vacía o truncada no debe leerse como derogación. Un umbral relativo no castiga documentos cortos. | 28 |
| D21 | Conector_BCN consulta primero los metadatos de vigencia y solo descarga si hay una vigencia nueva; si no, reentrega los bytes de la Versión_Base. | La exportación de BCN se genera en cada solicitud; evita descargar 75 páginas cada 6 horas y respeta al portal. | 27 |
| D22 | Las acciones de Eventos_Importados críticos que no son el último de su fuente pasan a `SUPERSEDED` (solo lectura). El último queda ejecutable. | No se simulan decisiones humanas pasadas, y el jurado puede probar la Consola sobre la versión vigente. Confirmado por el usuario. | 30.5, 36.7 |
| D23 | La Cache_de_Analisis aplica a todas las fuentes, con clave por SHA de ambas versiones, modelo, `PROMPT_VERSION` y hash del `team_profile`, y se versiona en `config/analysis_cache/` para la demo. | Con `temperature = 0` el mismo par produce el mismo análisis; la carga se puede repetir sin costo y CI puede probar la Carga_Historica sin Bedrock. | 31 |
| D24 | El reinicio de la demo ya no borra datos: solo devuelve a pendiente las acciones del último crítico de cada fuente. El botón vive en el menú de la etiqueta "Demo pública". Confirmado por el usuario. | Con historial real, borrar y recargar tomaría minutos (no cabe en 29 s) y costaría Bedrock. | 38 |
| D25 | Revisiones en una tabla nueva `CheckRuns` con TTL de 90 días. La actividad combina Eventos y Revisiones en la API, en memoria. | El volumen esperado es de cientos de elementos; un índice global adicional no se justifica. | 32, 33 |
| D26 | Línea de tiempo horizontal por fuente; actividad de todas las fuentes en lista vertical. | Ver "Interfaz". | 34, 35 |
| D27 | Ruta canónica `/fuentes/{source_id}/{version_label}`. `/eventos/{sid}/{eid}` redirige a ella. | Cada versión tiene un enlace compartible; los enlaces antiguos siguen funcionando. | 34.4 |

### Fuentes de la demo pública (confirmadas por el usuario)

| Fuente | Conector | Historial real | Qué muestra |
| :-- | :-- | :-- | :-- |
| Ordenanza de Aduanas (DFL 30, idNorma 238919) | `CHILE_BCN` | 8 vigencias, 07-07-2023 a 01-11-2026 | Críticos de aduanas: multa mínima de 10% a 20% (Ley 21.713), notificación electrónica, art. 8 bis |
| Ley 19.886 de Compras Públicas (idNorma 213004) | `CHILE_BCN` | Vigencias desde 12-12-2024 (4 o 5, según se recupere la del 17-10-2026) | Críticos de licitaciones de cambio puntual |
| Ley 21.131, pago a 30 días (idNorma 1127890) | `CHILE_BCN` | 3 vigencias, 2019-2020 | Cambios cortos que afectan a proveedores del Estado |
| Código del Trabajo, edición DT | `CHILE_HTTP` | 4 capturas de Wayback de la misma URL, 26-09-2026 a 13-11-2026 | Ruido real (portada, editor, ISBN) y una errata con nota nueva. Dominio `LABORAL`. La edición de diciembre (Dictamen 593/36) la detectará la primera vigilancia programada; su análisis será parcial (68 bloques) y se evalúa en `docs/evaluacion_historial.md` |
| Bases Tipo "Ciencia de Datos" (ChileCompra) | `CHILE_HTTP` | Sin versiones nuevas (mismo SHA desde 2023) | Revisiones sin cambios |
| Anexo 4.1 del Cap. III del Compendio (Aduana) | `CHILE_ADUANA` | Sin versiones nuevas | Revisiones sin cambios |
| Carga manual de PDF | `MANUAL` | — | Documentos de portales sin URL estable |

El Archivo_de_Historial definitivo se arma con `scripts/bcn_history.py` y descargas verificadas; cada entrada lleva SHA-256.

### Modelo de datos (cambios)

- `WatchSource`: `reference_url` (página oficial para el usuario), `last_manual_check_at`.
- `Version`: `published_at` (`YYYY-MM-DD`, opcional), `origin_url`, `origin_note`, `char_count`.
- `Event`: `ingest_mode` (`LIVE` | `SCHEDULED` | `BACKFILL`), `reflow_hunks_dropped`, `hunks_sent`, `hunks_total`, `published_at_v2` y `occurred_at` (desnormalizados para ordenar la actividad sin leer Versiones).
- `ActionStatus` agrega `SUPERSEDED`. `has_pending_actions` no cambia (solo cuenta `PENDING_APPROVAL`).
- Resultados de ciclo: se agrega `DOCUMENT_REJECTED`, que no crea Versión ni Evento.
- Tabla `CheckRuns` (DynamoDB y SQLite): PK `pk = "RUN"`, SK `{started_at}#{run_id}`, atributos `trigger`, `results` (lista de `{source_id, outcome, stage_stopped, event_id}`) y `expires_at` (TTL, 90 días). En SQLite, la limpieza por antigüedad ocurre al escribir.
- Cache_de_Analisis: `analysis_cache/{source_id}/{sha_v1}_{sha_v2}_{model_id}_{PROMPT_VERSION}_{prompt_hash16}.json`. En modo mock la cache es de solo lectura.

### Componentes

- **Conectores**: `Connector.fetch` devuelve `FetchResult(pdf, origin_url, published_at, origin_note)`. `BcnConnector(http, repo, store)`:
  1. `GET https://nuevo.leychile.cl/servicios/Navegar/get_norma_json?idNorma={id}` → `max(metadatos.vigencias[].desde)`.
  2. Si es igual a `published_at` de la Versión_Base, lee `raw/` de la Versión_Base.
  3. Si no, descarga `.../servicios/Consulta/Exportar?...&hddResultadoExportar={id}.{fecha}.0.0%23`.
  4. Envía `User-Agent: NormaClara/1.0 (+URL del repositorio)`.

  `CHILE_HTTP` reutiliza `HttpConnector` y lee `Last-Modified`.
- **Núcleo**:
  - `diff_engine.drop_reflow(hunks) -> (kept, dropped_count)`: quita los párrafos movidos (idénticos sin espacios en el lado opuesto de otro Hunk), descarta los grupos de Hunks vecinos cuyo texto conjunto es igual y los Hunks que quedan iguales sin espacios.
  - `extractor._page_text` quita las llamadas de nota al pie (superíndice solo con dígitos) leyendo `get_text("dict")` solo para los bloques que las tienen; el resto del texto queda byte a byte igual al modo `blocks` (verificado en los PDF de `samples/` y en 6 documentos reales).
  - `pipeline.reject_document(chars_new, chars_base) -> bool`, como función pura.
- **Pipeline**:
  - `run(source_id, mode, advance=True, fetched=None, review=None)` con `mode ∈ {manual, scheduled, backfill}`. `fetched` permite que la Carga_Historica entregue bytes y metadatos sin conector. `review` (`HumanReview`) reclasifica como `NOISE` el Evento crítico resultante: guarda `human_review`, conserva el análisis del modelo, vacía `proposed_actions` y no toca `latest_critical_event_id`. `summary_title` se guarda completo (antes se cortaba en 200 caracteres a mitad de palabra).
  - Orden nuevo tras la Etapa 0: extraer → regla de rechazo → `diff` → `drop_reflow` → truncado con el límite del modo → Etapa 2.
  - `ingest_mode` se deriva de `mode`.
- **Carga_Historica** (`scripts/backfill.py --history config/history.demo.yaml [--source ID] [--replace] [--yes] [--reanalyze SOURCE_ID:YYYY-MM-DD]`). La opción `--reanalyze` pone el par en `CachedAnalyzer.bypass`: `lookup` devuelve `None`, el modelo se llama y la respuesta sobrescribe la entrada. Cada versión puede traer `review` (campo opcional del Archivo_de_Historial, validado antes de cargar):
  1. Valida el YAML completo.
  2. Siembra la Cache_de_Analisis desde `config/analysis_cache/` en el ObjectStore.
  3. Descarga cada Versión y verifica su SHA.
  4. Calcula cuántos pares no están en caché, muestra el costo estimado (≈ 0,06 USD por par) y pide confirmación.
  5. Ejecuta el pipeline en orden de `published_at`.
  6. Marca las acciones `SUPERSEDED`.
  7. Exporta las entradas nuevas de la caché a `config/analysis_cache/`.

  Corre desde la máquina del operador, en Modo_Local o Modo_AWS.
- **Revisiones**: `ingest.run_scheduled` y `POST /check` escriben un `CheckRun` al terminar. El límite de 60 s por fuente usa `last_manual_check_at` con escritura condicionada.
- **API**:
  - `GET /api/sources/{id}/timeline`.
  - `GET /api/activity?limit&before&type`: une `list_events_by_type` de `CRITICAL` y `NOISE` con `list_check_runs`, ordena por `occurred_at`, agrupa las corridas de solo `NO_CHANGE` y pagina por cursor `occurred_at#id`.
  - `GET /api/events/...` agrega, para Eventos `NOISE` con Hunks enviados, hasta 5 Hunks leídos de `diffs/`.
  - `next_check_at` se calcula desde la última Revision `SCHEDULED` más 6 horas.

### Interfaz

**Por qué horizontal para la fuente y vertical para la actividad.**
- **Línea de tiempo de una fuente**: una fuente tiene pocas versiones (3 a 10), y la lectura "antes → después" es de izquierda a derecha, igual que el diff lado a lado. La línea horizontal cabe arriba del detalle sin empujarlo hacia abajo.
- **Actividad**: mezcla todas las fuentes, crece sin límite y cada elemento lleva una frase de texto. En vertical cada frase tiene todo el ancho y se lee como un registro de cambios.

**Línea de tiempo** (`components/VersionTimeline.tsx`, lógica pura en `lib/timeline.ts`):

```text
 Historia de este documento                                           ‹  ›
   ●─────────○─────────●─────────(◉)─────────○ ─ ─ ─ ─ ◌
   v1        v2        v3         v4         v5          Próxima revisión
   07 jul    23 nov    24 oct     01 nov     01 ene      hoy 18:00
   2023      2023      2024       2024       2025
 ● Versión inicial   ○ Ruido   ● ! Crítico   ◌ Pendiente
```

- Espaciado ordinal (no proporcional al tiempo) para que las versiones cercanas no se encimen. Si hay más de 12 meses entre dos versiones, el tramo se dibuja punteado.
- La Versión seleccionada tiene el punto más grande, con anillo, y queda centrada. Si todas las versiones caben, el grupo completo se centra; si no, se desplaza con `scrollIntoView({inline: "center"})` y los botones ‹ ›.
- Teclado: ← → mueven el foco, Enter selecciona, Inicio/Fin van a la primera o la última versión. Al pasar el puntero o el foco, un tooltip muestra `summary_title` o `noise_reason`.
- Al seleccionar se actualiza la URL `/fuentes/{sid}/{label}` sin recargar.

**Vista_de_Fuente** (rutas `/fuentes/:sid` y `/fuentes/:sid/:label`, en `pages/Radar.tsx`). Siguiendo la lámina `docs/diseno/lamina.html`, la vista se muestra bajo el índice de fuentes del Radar, con la fila seleccionada marcada y la Actividad reciente al costado:
- Encabezado: la fila del índice trae nombre, organismo y enlace a la página oficial; el encabezado de la Linea_de_Tiempo trae "Revisar ahora" (o "Subir PDF").
- Línea de tiempo.
- Detalle de la versión seleccionada:
  - Crítico: Inspector y Consola actuales.
  - Ruido: motivo y hasta 5 Hunks.
  - Versión inicial: ficha del PDF.
- Plegable "Cómo se analizó" con el Recorrido (`components/ProcessTrace.tsx`) o, si el Evento no lo trae, las etapas derivadas de `stage_stopped`.
- El aviso de análisis parcial y las fechas "vigente desde" y "procesada el" van siempre visibles.

**Radar**:
- Se mantienen las tarjetas de métricas.
- La tabla deja de mostrar `connector_type`, toda la fila abre la Vista_de_Fuente y "Revisar ahora" es un botón secundario.
- Bajo la tabla, "Actividad reciente" con 10 elementos agrupados por día, "Historial importado" como etiqueta gris y el enlace "Ver toda la actividad".
- Desaparece la tarjeta del Stepper.

**Barra**: "Radar · Actividad" y, en perfil `demo`, la etiqueta "Demo pública" con un menú (explicación de una línea y "Reiniciar demo").

### Manejo de errores (agregados)

| Situación | Resultado | Requisito |
| :-- | :-- | :-- |
| Documento con menos del 20% del texto de la base | `DOCUMENT_REJECTED`, base intacta, Revision con motivo | 28 |
| Metadatos BCN no disponibles | `FETCH_FAILED` | 27.6 |
| SHA de una versión histórica no coincide | Se omite esa fuente completa y se informa | 30.2 |
| Fuente con datos y Carga_Historica sin `--replace` | El script termina sin cambios | 30.7 |
| Revisión manual a menos de 60 s de la anterior | HTTP 429, sin consultar el portal | 32.4 |
| Acción `SUPERSEDED` | HTTP 409 | 30.6 |

### Estrategia de pruebas (agregados)

- **Propiedades nuevas (Hypothesis, 100 ejemplos)**: 22 a 28, más abajo.
- **Documentos reales**: `samples/real/` con Ordenanza 23-11-2023 y 24-10-2024 (cambio conocido: "20%" en el art. 186) y la Ley 21.131 en sus tres vigencias, unos 0,8 MB en total. Pruebas de ejemplo:
  - el número de Hunks tras `drop_reflow`;
  - que el Hunk con el cambio conocido está entre los enviados;
  - que una exportación vacía real produce `DOCUMENT_REJECTED`.
- **Integración**: Carga_Historica en Modo_Local con `BEDROCK_MODE=mock` y la caché versionada. Se afirman los Eventos, `published_at`, `ingest_mode`, `SUPERSEDED` y que no hubo llamadas a Bedrock.
- **Conector BCN**: transporte HTTP falso para los casos vigencia sin cambios (no descarga), vigencia nueva, metadatos sin vigencias y exportación no PDF.
- **API**: `timeline` (orden, 404), `activity` (orden, agrupación, filtros, cursor) y 429 de revisión manual. Repositorio local y DynamoDB con moto para `CheckRuns` y los campos nuevos.
- **Frontend**: Vitest para `lib/timeline.ts` (orden, nodo seleccionado, ventana visible, tramos punteados) y `lib/activity.ts` (agrupación por día, etiquetas). Verificación visual con capturas de Chrome headless de Radar, Vista_de_Fuente (crítico, ruido, inicial) y Actividad, en anchos de 1280 px y 390 px.
- **Revisión humana**: `docs/evaluacion_historial.md`, con el usuario como revisor final de cada Evento importado.

### Propiedades de corrección (agregadas)

#### Property 22: El descarte de reflujo es un filtro exacto y no oculta cambios
Para todo par de documentos `(a, b)` y `H = diff(a, b)`, `drop_reflow(H)` devuelve Hunks de `H` en el mismo orden, cada uno con una subsecuencia de sus párrafos, ninguno de reflujo por sí solo, y `dropped_count = len(H) − len(kept)`. Si no hay párrafos movidos y `kept` es vacío, el texto de `a` y `b` es igual sin contar espacios.
**Validates: Requirements 29.1, 29.2, 29.5, 29.6**

#### Property 23: Re-paginar un documento solo produce ruido
Para todo documento `d` con párrafos distintos entre sí, si `d'` tiene el mismo texto pero con otros cortes de página y de párrafo, entonces `drop_reflow(diff(d, d'))` no deja Hunks.
**Validates: Requirements 29.3**

#### Property 24: Regla de rechazo por caída de texto
Para todo par de enteros `base > 0` y `new ≥ 0`, `reject_document(new, base)` es verdadero si y solo si `new < 0.2 × base`. Si es verdadero, el pipeline devuelve `DOCUMENT_REJECTED` y la fuente queda con los mismos `last_sha256`, `latest_version_ts` y `latest_version_label`.
**Validates: Requirements 28.2, 28.4**

#### Property 25: La actividad está ordenada y no pierde elementos
Para todo conjunto de Eventos y Revisiones, `GET /api/activity` sin límite devuelve elementos ordenados por `occurred_at` descendente, sin duplicados. La suma de Eventos más Revisiones contadas en los grupos es igual al total de entrada.
**Validates: Requirements 33.3, 33.4**

#### Property 26: Solo el último crítico importado queda ejecutable
Para toda secuencia de Eventos_Importados de una fuente con `k ≥ 1` críticos, después de la Carga_Historica solo el crítico de mayor `published_at_v2` tiene acciones en `PENDING_APPROVAL`, y los demás tienen todas sus acciones previamente pendientes en `SUPERSEDED`.
**Validates: Requirements 30.5**

#### Property 27: La clave de caché distingue cada entrada
Para dos tuplas `(source_id, sha_v1, sha_v2, model_id, prompt_version, prompt_hash)`, `cache_key` es igual si y solo si las tuplas son iguales. `prompt_hash` no depende de `owner_email` y sí del resto del `team_profile` y de los Hunks enviados.
**Validates: Requirements 31.1**

#### Property 28: BCN sin vigencia nueva no descarga
Para toda fuente `CHILE_BCN` cuya Versión_Base tiene `published_at = f` y metadatos cuya vigencia máxima es `f`, `fetch` no solicita la exportación (espía con cero llamadas) y entrega bytes idénticos a los de la Versión_Base.
**Validates: Requirements 27.2**

## Ampliación: Recorrido del Proceso (Requirement 40)

### Backend
- `core/trace.py` (puro): `TRACE_STEPS = ("fetch", "hash", "extract", "store", "diff", "semantic", "guardrail", "save")`, en el orden real de ejecución, y `Trace`, que recibe un reloj inyectable (`time.perf_counter` por defecto) y ofrece `with trace.step("extract", service) as s:` para medir y `s.set(status, detail)`. `as_list()` devuelve los 8 pasos; los no ejecutados quedan `skipped` con `ms = None`.
- Cada adaptador declara `service_label: str` (S3 "Amazon S3", local "Disco local", DynamoDB "Amazon DynamoDB", SQLite "SQLite", Textract "Amazon Textract", OCR local "OCR simulado"). `Connector` declara el portal ("Ley Chile (BCN)", "Mercado Público", "Aduanas"). `HttpConnector.label_for(source)` devuelve el dominio del portal. El analizador informa "Amazon Bedrock" o "Modelo simulado", y el Pipeline usa "Caché de análisis" cuando el resultado vino de la caché. `FetchResult.reused` marca la reentrega BCN sin descarga.
- El entorno de cómputo (`compute_label`) se decide en la raíz de composición (`AWS_LAMBDA_FUNCTION_NAME` presente → "AWS Lambda"; en cualquier otro caso, incluida la Carga_Historica desde la máquina del operador, "Equipo local") y se pasa al `Pipeline`. El núcleo no lee variables de entorno.
- `Pipeline.run` reemplaza `_Stages` por `Trace`; `stages` del `CycleResult` se sigue derivando para no romper el Stepper actual. `CycleResult.trace` y `Event.trace: list[TraceStep] | None`. El reloj del Recorrido es el del Presupuesto_de_Tiempo (inyectable con `Pipeline(clock=...)`), así la suma de pasos no supera `latency_ms`. El paso `save` mide la escritura condicionada de la fuente; el Evento se guarda después con el Recorrido cerrado y `latency_ms` se toma tras esa escritura.
- `TraceStep`: `step`, `status`, `service`, `ms: int | None`, `detail: str | None`. En DynamoDB se guarda como lista de mapas (enteros, sin `float`). Unos 600 bytes por Evento.
- Costo: cero llamadas nuevas a Bedrock, a portales o a AWS; solo se agrega un atributo a escrituras que ya existen.

### Frontend
- `lib/trace.ts` (puro, con Vitest): etiquetas en lenguaje de usuario por paso, total, y `revealSchedule(n, reducedMotion)` que devuelve los instantes de revelado (0, 500, 1000, … o todos en 0).
- `components/ProcessTrace.tsx` reemplaza al Stepper dentro de "Cómo se analizó" cuando hay `trace`. Lista vertical: icono de estado, nombre del paso, servicio en una etiqueta gris y `ms` alineados a la derecha en `Mono`. Todas las filas se renderizan desde el inicio con `opacity-0` y pasan a visibles según el calendario, así la altura no cambia. "Ver todo" va a la derecha del texto demostrativo y desaparece al terminar.
- Los Eventos ya animados se guardan en `sessionStorage` para no repetir la animación.
```text
 Cómo se analizó                                                    ▾
 Animación con fines demostrativos: el proceso real es mucho     Ver todo
 más rápido. Los tiempos que ves son los reales de cada paso.
  ✓ Obtener el documento      Ley Chile (BCN) · AWS Lambda    412 ms
  ✓ Comparar la huella        AWS Lambda                        3 ms
  ✓ Guardar la versión        Amazon S3                        58 ms
  ✓ Extraer el texto          PyMuPDF · AWS Lambda            190 ms
  ✓ Comparar párrafos         AWS Lambda                       21 ms
  ✓ Analizar el cambio        Amazon Bedrock                 6 840 ms
  ✓ Verificar las citas       AWS Lambda                        9 ms
  ✓ Registrar el evento       Amazon DynamoDB                  34 ms
  Total 7 567 ms · 82% menos tokens
```
(Los valores del dibujo son ilustrativos del formato; la vista muestra solo los medidos.)

#### Property 29: El Recorrido es fiel a la ejecución
Para toda ejecución del Pipeline con conectores, analizador y reloj falsos, `trace` tiene los 8 pasos en el orden de `TRACE_STEPS`; un paso tiene `ms` si y solo si no es `skipped` (salvo `fetch` cuando la Carga_Historica entrega el PDF); todo `ms ≥ 0`; la suma de `ms` es ≤ `latency_ms`; y ningún paso entre el paso de corte y `save` tiene `ms`.
**Validates: Requirements 40.1, 40.2**

## Ampliación: Aviso por correo (Requirements 41 y 42)

### Decisiones

| # | Decisión | Motivo | Requisitos |
| :-- | :-- | :-- | :-- |
| D28 | El Aviso es un correo de sistema, separado de las Acciones_Propuestas: texto determinístico, destinatario fijo (`owner_email`) y sin aprobación previa. | La regla 4 de `product.md` protege lo que actúa en nombre del usuario (correos a terceros, recordatorios, checklist). El Aviso solo le dice al dueño que hay algo que revisar, y sin él la app depende de que alguien entre a mirar. | 41.1, 41.5, 41.6 |
| D29 | El Pipeline envía el Aviso justo después de guardar el Evento crítico, a través de un puerto `Notifier`. La decisión y el texto son funciones puras en `core/notice.py`. | Las tres entradas que crean Eventos en vivo (`POST /check`, `POST /upload`, vigilancia programada) pasan por `Pipeline.run`; ponerlo en cada una arriesga olvidar una. El núcleo sigue sin `boto3`. | 41.1, 41.6, 41.11 |
| D30 | Estado del Aviso dentro del Evento (`notification`) con reclamo condicionado `PENDING` → `SENDING`. Sin tabla nueva. | Evita dos correos por el mismo Evento (dos Lambdas, reintento de Scheduler) con el mismo patrón que `transition_action`. | 41.8, 41.9 |
| D31 | Tope propio `DAILY_NOTICE_CAP` (10 por día) con el contador `notice_count#{YYYY-MM-DD}` en `__meta__`. | Un Aviso no debe bloquear las aprobaciones del día, y la demo pública queda protegida igual. | 41.12 |
| D32 | Los Eventos_Importados nunca avisan y su `notification` queda `None`. No se migran datos. | Regla 3 de `product.md`: lo importado no se presenta como detectado en vivo. Por eso no hay que recargar el historial ni la Cache_de_Analisis. | 41.2, 42.3 |

### Componentes

- **`core/notice.py`** (puro):
  - `should_notify(event) -> bool`: `event_type == "CRITICAL"`, `ingest_mode in {"LIVE", "SCHEDULED"}` y `human_review is None`.
  - `build_notice(event, source, app_url) -> Notice(subject, body)`. Asunto: `Norma Clara: cambio crítico en {source.name}`. Cuerpo en texto plano, en este orden: `summary_title`; organismo y severidad en lenguaje de usuario; "Vigente desde {dd-mm-aaaa}" (o "Publicada el", según la procedencia; se omite la línea si no hay `published_at_v2`) y "Procesada el {dd-mm-aaaa HH:MM} (hora de Chile)"; el aviso de análisis parcial si `hunks_truncated`; "Hay citas que no se pudieron verificar" si algún cambio tiene `citation_verified = false`; "{n} acciones propuestas esperan tu aprobación"; el enlace `{app_url}/fuentes/{source_id}/{v2_label}` (sin `app_url`, "Entra a Norma Clara para revisarlo"); y el cierre "Este correo es solo un aviso: no ejecuta ninguna acción." No incluye `business_impact` ni texto de `changes`, para no reenviar texto del modelo fuera del Guardrail_de_Citas.
  - `next_notice_state(current, outcome, now) -> Notification`: transiciones `PENDING → SENDING → SENT`, `SENDING → PENDING (attempts+1)` y `→ FAILED` al tercer fallo.
- **Puerto `Notifier`** (`ports.py`): `send_notice(subject, body, recipient, ctx) -> {"external_id", "artifact_key"}`, con `service_label`. `LocalNotifier` escribe `outbox/{sid}/{eid}/notice.eml` con `build_eml`. `SesNotifier` envía con SES v2 (`send_email`, contenido `Simple`, UTF-8) y guarda la misma copia `.eml`. Ambos reutilizan `actions/artifacts.py`.
- **Repositorio** (SQLite y DynamoDB): `set_event_notification(source_id, event_id, patch, expected_status, expected_attempts) -> bool`, condicionada al estado y a los intentos actuales. En DynamoDB es un `UpdateItem` con `ConditionExpression` sobre `notification.#s` y `notification.attempts`. El contador diario reutiliza `incr_counter`.
- **Pipeline**: `Pipeline(..., notifier=None, app_url="", notice_cap=10)`. Al crear un Evento crítico, si `should_notify`, el Evento se guarda con `notification = {status: PENDING, attempts: 0}` dentro del mismo `put_event` (sin escritura extra). Después de actualizar la fuente, `_try_notice(event, source, deadline)`:
  1. En modo `manual`, si `deadline.remaining() < 3`, no hace nada (queda `PENDING`).
  2. Reclama `PENDING → SENDING`; si la condición falla, otro proceso lo tomó y termina.
  3. Sin `owner_email`: `SKIPPED/NO_RECIPIENT`. Con `incr_counter("notice_count#…") > notice_cap`: `SKIPPED/DAILY_CAP`.
  4. Llama a `notifier.send_notice`; éxito → `SENT` con `sent_at`, `message_id` y `artifact_key`; excepción → `PENDING` o `FAILED` según `attempts`, con log JSON `notice_failed`.
  Ninguna falla del Aviso cambia `CycleResult`. El Aviso corre después de cerrar el Recorrido, así `trace` y `latency_ms` no cambian y la Property 29 sigue valiendo.
- **Vigilancia programada**: al final de `run_scheduled`, `retry_pending_notices(container, now)` recorre `list_events_by_type("CRITICAL")` filtrando en memoria los de `created_at` en las últimas 48 horas con `notification.status == PENDING`, o `SENDING` con `claimed_at` de más de 15 minutos, y llama al mismo `_try_notice`. Son pocos Eventos (decenas), así que no se justifica un índice.
- **Configuración**: `Settings.app_url` (`APP_URL`, sin `/` final) y `Settings.daily_notice_cap` (`DAILY_NOTICE_CAP`, por defecto 10). `build_container` crea `LocalNotifier` o `SesNotifier` según `APP_MODE`.
- **Template**: parámetro `DailyNoticeCap` (por defecto 10). En `Globals`/ambas funciones: `SES_SENDER`, `APP_URL: !Ref AllowedOrigin`, `DAILY_NOTICE_CAP`. La política `SesSend` actual de la Lambda de la API se repite en `IngestFunction` (mismas dos identidades). La Lambda de ingesta necesita además `s3:PutObject` en `outbox/*`, que ya tiene por el CRUD del bucket; se verifica al implementar.
- **API**: `GET /api/events/...` agrega `notification` con `artifact_url` firmada (15 min) si hay `artifact_key`. `.env.example` agrega `APP_URL` y `DAILY_NOTICE_CAP`.

### Modelo de datos (cambios)

- `Notification` (Pydantic): `status` (`PENDING` | `SENDING` | `SENT` | `FAILED` | `SKIPPED`), `attempts: int = 0`, `recipient: str | None`, `claimed_at`, `sent_at`, `message_id`, `artifact_key`, `reason` (`NO_RECIPIENT` | `DAILY_CAP` | texto corto del error).
- `Event.notification: Notification | None = None`. Los Eventos existentes y los importados quedan en `None`; no hay migración.
- ObjectStore: `outbox/{source_id}/{event_id}/notice.eml`. No choca con `{action_id}.eml` porque los `action_id` tienen otro formato.

### Interfaz

- **Inicio** (`pages/Home.tsx`):
  - Texto principal: "Descarta los cambios de forma y te avisa por correo cuando uno te obliga a actuar."
  - "Cómo funciona", paso 3, reemplaza "Explica lo que te obliga a actuar" por **"Te avisa por correo"**: "Si un cambio te obliga a actuar, te llega un correo con qué cambió, desde cuándo rige y el enlace para revisarlo. No tienes que entrar a revisar." La explicación con cita pasa al paso 4, que queda **"Tú decides qué se envía"**: "En la app ves la cita exacta del documento y las acciones propuestas: un correo, un recordatorio o un ítem de checklist. Nada sale hasta que una persona lo aprueba." Se mantienen cuatro pasos para no cambiar la grilla.
  - El primer paso ya dice "Cada 6 horas"; no cambia.
- **Vista_de_Fuente**, detalle crítico: una línea bajo las fechas "vigente desde / procesada el", con icono y texto según 42.3 (verde con ✓ para `SENT`, ámbar para `PENDING`/`SENDING`/`SKIPPED`, rojo con ! para `FAILED`, gris para importados) y el enlace "Ver el correo enviado". En perfil `demo` el destinatario se muestra como "Casilla de la demo pública".
- Lógica pura de etiquetas en `lib/notice.ts`, con Vitest.

### Manejo de errores (agregados)

| Situación | Resultado | Requisito |
| :-- | :-- | :-- |
| SES falla o `SES_SENDER` vacío | `PENDING` con `attempts + 1` (o `FAILED` al tercero); el ciclo termina igual en `CRITICAL` | 41.9 |
| Dos procesos intentan el mismo Aviso | Solo uno gana el reclamo condicionado; el otro no envía | 41.8 |
| Lambda muere durante el envío | `SENDING` con más de 15 min se reintenta en la siguiente vigilancia | 41.10 |
| Tope diario de Avisos | `SKIPPED/DAILY_CAP`, sin reintento | 41.12 |
| Fuente sin `owner_email` | `SKIPPED/NO_RECIPIENT` | 41.7 |
| Ciclo manual sin presupuesto | `PENDING`, lo envía la vigilancia siguiente | 41.13 |

Riesgo aceptado: si SES acepta el correo y la Lambda muere antes de escribir `SENT`, el reintento puede enviar un segundo Aviso. Es poco probable y menos grave que perder el Aviso.

### Costo

SES cobra 0,10 USD por cada 1.000 correos. Con 7 fuentes y cambios cada varios meses, se esperan menos de 10 Avisos al mes: menos de 0,01 USD. No agrega llamadas a Bedrock ni descargas de portales; agrega una escritura a DynamoDB por Aviso y una lectura del índice `StatusIndex` cada 6 horas para los reintentos. El despliegue requiere un `sam deploy` (nuevos parámetros y permisos), sin Carga_Historica ni análisis nuevos.

### Estrategia de pruebas (agregados)

- **Propiedades** (Hypothesis, 100 ejemplos): 30 y 31.
- **Ejemplo**: pipeline en Modo_Local con un `Notifier` espía: crítico `LIVE` y `SCHEDULED` envía uno; ruido, `BACKFILL`, `human_review` y `NO_CHANGE` no envían; falla del notificador deja `PENDING` y el ciclo en `CRITICAL`; tercer fallo `FAILED`; tope diario `SKIPPED`; sin presupuesto queda `PENDING`; `retry_pending_notices` envía el pendiente y respeta la ventana de 48 h y los 15 min de `SENDING`.
- **Repositorio**: `set_event_notification` condicionada en SQLite y DynamoDB (moto), incluido el reclamo concurrente.
- **AWS**: `SesNotifier` con moto (correo verificado, `.eml` en `outbox/`).
- **Carga_Historica**: la prueba de integración existente afirma además cero llamadas al `Notifier`.
- **Frontend**: Vitest de `lib/notice.ts`; verificación visual del Inicio y del detalle crítico en 1280 px y 390 px.

#### Property 30: Solo los críticos detectados en vivo avisan
Para todo Evento generado (tipo, `ingest_mode`, `human_review` y resultado del ciclo arbitrarios), `should_notify` es verdadero si y solo si `event_type = CRITICAL`, `ingest_mode ∈ {LIVE, SCHEDULED}` y no hay `human_review`; y el Pipeline llama al `Notifier` como máximo una vez por Evento aunque `_try_notice` se invoque varias veces.
**Validates: Requirements 41.1, 41.2, 41.8**

#### Property 31: El Aviso dice la verdad sobre el Evento
Para todo Evento crítico y Fuente_Vigilada válidos, `build_notice` produce un cuerpo que contiene el enlace a `/fuentes/{source_id}/{v2_label}` (si hay `app_url`), la Fecha_del_Documento si existe y la fecha de procesamiento como textos distintos, el aviso de análisis parcial si y solo si `hunks_truncated`, el aviso de citas no verificadas si y solo si algún cambio tiene `citation_verified = false`, y ningún `verbatim_before` ni `verbatim_after` no vacío de `changes`.
**Validates: Requirements 41.3, 41.4, 41.5**
