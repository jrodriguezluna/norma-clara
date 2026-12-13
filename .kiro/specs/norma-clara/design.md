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
  - `score(quote, page_text) -> QuoteScore(score, numeric_mismatch)`: 100 si es subcadena exacta tras normalizar; si no, `partial_ratio_alignment` da el puntaje y la ventana, y si algún token numérico de la cita no está idéntico en la ventana, el puntaje se limita a 91 con `numeric_mismatch=True`. 0 si la cita está vacía o la página no existe.
  - `verify(change, v1_pages, v2_pages) -> bool` con umbral 92 y la regla del lado vacío: con `NEW_REQUIREMENT_ADDED` y `verbatim_before` vacío, el lado vacío vale 100 si `verbatim_after` no está en el texto completo de la Versión_Base (simétrico para `REQUIREMENT_REMOVED`).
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
Para todo texto de página `p` y toda subcadena no vacía `q` de `p`, `score(q, p) == 100`. Para toda cita `q` y página `p`, `0 <= score(q, p) <= 100`. Si `q` es vacía o la página no existe, `score == 0` (la excepción del lado vacío se aplica en `verify`, no en `score`).
**Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.6**

### Property 11: Verificación exige ambas citas sobre el umbral
Para todo cambio, `citation_verified` es verdadero si y solo si el puntaje de `verbatim_before` y el de `verbatim_after` son ambos mayores o iguales a 92.
**Validates: Requirements 8.5**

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
