# Norma Clara

Norma Clara vigila documentos oficiales en PDF (leyes de la BCN, Código del Trabajo, bases de compras públicas, normas de Aduanas) y avisa por correo solo cuando cambia algo que obliga a actuar.
Descarta las re-subidas cosméticas sin alertar, muestra cada cambio como un Pull Request legal con citas verificadas contra el PDF y página exacta.
Propone correos, recordatorios de plazo e ítems de checklist que se ejecutan en AWS solo después de que una persona los aprueba.

- **Demo en línea:** _(pendiente: enlace final, lo confirma el despliegue; el dominio de Amplify es `https://main.d2qjbpaqafx8ss.amplifyapp.com`)_
- **Video (< 5 min):** _(pendiente: enlace al video)_
- **¿Lo quieres para tu empresa?** Se instala en tu propia cuenta AWS con el perfil `produccion`: [guía de instalación](docs/instalacion_empresa.md).
- Reto 5 (Productividad laboral) — hackathon de AWS.

## Arquitectura

```mermaid
flowchart TD
    subgraph Cliente
        FE[Frontend React + Vite<br/>AWS Amplify Hosting]
    end
    subgraph API
        APIGW[API Gateway HTTP API<br/>throttling 5 rps / ráfaga 10] --> APIL[Lambda API<br/>FastAPI + Mangum]
    end
    subgraph Programado
        EB[EventBridge Scheduler<br/>rate 6 h] --> ING[Lambda Ingesta]
        EB -. fallo .-> DLQ[(SQS DLQ)]
    end
    FE -->|REST| APIGW
    APIL --> CORE[Núcleo de compliance<br/>SHA-256 · PyMuPDF · difflib · guardrail]
    ING --> CORE
    CORE --> S3[(Amazon S3<br/>versionado, SSE-S3)]
    CORE --> DDB[(Amazon DynamoDB<br/>4 tablas + StatusIndex)]
    CORE -->|solo PDFs escaneados| TXT[Amazon Textract]
    CORE -->|solo hunks| BDR[Amazon Bedrock<br/>Claude Sonnet 4.6, Tool Use]
    APIL --> DISP[Action Dispatcher<br/>aprobación humana]
    DISP --> SES[Amazon SES<br/>correo]
    DISP --> SCH[EventBridge Scheduler<br/>recordatorio + .ics]
    DISP --> DDB
    BUD[AWS Budgets 10 USD] -.-> APIL
```

### Embudo anti-ruido

| Etapa | Qué hace | Costo |
| :-- | :-- | :-- |
| 0. SHA-256 | Si los bytes no cambiaron, termina en milisegundos (`NO_CHANGE`). | Sin extracción ni tokens |
| 1. Diff estructural | Extrae texto por página, quita encabezados/pies repetidos (> 70% de las páginas) y "Página X de Y", compara párrafos con `difflib`. Sin diferencias → `NOISE`. | Python puro |
| 2. Bedrock semántico | Envía solo los bloques cambiados con dos párrafos de contexto (Tool Use forzado, `temperature = 0`). Cambio no sustantivo → `NOISE`. | Típicamente > 90% menos tokens |
| 3. Guardrail de citas | Cada `verbatim_before` / `verbatim_after` debe existir en la página indicada (exacto o `partial_ratio ≥ 92`, con números idénticos). Un reintento si falla. | Python puro |

Si Bedrock falla o se acaba el presupuesto de tiempo (25 s por ciclo manual), la versión queda **pendiente** y se reanaliza en el próximo ciclo: un error nunca hace que se pierda un cambio.

## Fuentes reales de la demo

La demo pública vigila **6 fuentes** declaradas en [`config/sources.demo.yaml`](config/sources.demo.yaml). Todas son documentos oficiales reales; no hay PDFs inventados ni editados.

| Fuente | Organismo | Conector | Historial importado |
| :-- | :-- | :-- | :-- |
| Ordenanza de Aduanas (DFL 30), `idNorma` 238919 | Ministerio de Hacienda · BCN Ley Chile | `CHILE_BCN` | 8 versiones, del 07-07-2023 al 01-11-2026 |
| Ley 19.886 de Compras Públicas, `idNorma` 213004 | Ministerio de Hacienda · BCN Ley Chile | `CHILE_BCN` | 4 versiones, del 12-12-2024 al 01-11-2026 |
| Ley 21.131 de Pago a 30 Días, `idNorma` 1127890 | Ministerio de Economía · BCN Ley Chile | `CHILE_BCN` | 3 versiones, del 17-05-2019 al 21-01-2020 |
| Código del Trabajo (edición DT) | Dirección del Trabajo | `CHILE_HTTP` | 4 ediciones: 01-09, 01-10, 07-10 y 02-11-2026 |
| Bases Tipo "Ciencia de Datos" | Dirección ChileCompra | `CHILE_HTTP` | Ninguno: solo registra revisiones |
| Apéndice X del Compendio, anexos 1 a 3 | Servicio Nacional de Aduanas | `CHILE_ADUANA` | Ninguno: solo registra revisiones |

### Historial real y su procedencia

El historial está en [`config/history.demo.yaml`](config/history.demo.yaml). Cada versión declara su fecha real de vigencia o edición (`published_at`), su procedencia (`origin_url` y `origin_note`) y su SHA-256, que se verifica antes de cargar. Si no coincide, esa fuente completa no se carga.

- **BCN Ley Chile** (Ordenanza, Ley 19.886 y Ley 21.131): exportación PDF de cada fecha de vigencia, descargada el 13-12-2026 y guardada en `history/`, porque la exportación incluye la fecha de generación y sus bytes cambian cada día. La Ley 19.886 parte el 12-12-2024: la reforma de la Ley 21.634 (2023-2024) cambió más de 200.000 caracteres y no cabe en un análisis.
- **Dirección del Trabajo** (Código del Trabajo): capturas de Wayback Machine con sufijo `id_` (el PDF tal como estaba, sin banner). La fecha de cada versión es la de la edición que declara la Dirección del Trabajo, no la de la captura. Las ediciones de junio y julio de 2026 se excluyeron porque cambian el formato de todo el documento.
- Lo importado se marca en la interfaz como **Historial importado**. No se presenta como detectado en vivo, y cada evento distingue la fecha del documento de la fecha en que Norma Clara lo procesó (14-12-2026).

El detalle de cada descarga está en [`samples/README.md`](samples/README.md).

### Resultado de la evaluación del historial

La Carga_Historica produjo **15 eventos**: **11 críticos y 4 ruido**. Dos de los 4 son ruido cosmético (Código del Trabajo). Los otros 2 (Ley 19.886, 11-07-2025 y 05-02-2026) el modelo los había marcado como críticos y **una persona los reclasificó como ruido**, con su motivo y fecha visibles; el análisis original del modelo se conserva, marcado como tal, y no tienen acciones propuestas. **58 de 61 citas quedaron verificadas contra el PDF.** El costo aproximado de Bedrock fue de **1,7 a 1,9 USD** (estimado: el registro solo guardó los tokens de salida).

Revisión completa, evento por evento, en [`docs/evaluacion_historial.md`](docs/evaluacion_historial.md).

**Limitaciones conocidas** (la interfaz las muestra):

- **3 citas siguen sin verificar**, todas en la Ordenanza, versión 01-11-2024: el Art. 128 bis (el texto está dos páginas después de la citada) y los Arts. 176 letras m), p) y q) y 202 bis (un número citado no coincide con el PDF).
- **Un error del modelo que se mantiene**: en la Ordenanza, versión 23-11-2023, el impacto dice que el Art. 189 pasa "de 3 a 8" causales; el texto oficial dice de 1 a 8. Se reanalizó una vez y no se corrigió. El texto del modelo no se edita.
- **Títulos largos**: el modelo ignora a menudo el largo de 120 caracteres que pide el prompt. 11 de los 15 eventos lo superan (hasta 206). Se guardan completos.
- Varios impactos incluyen conjeturas que el texto no respalda; el documento de evaluación las lista.

### Citas y páginas contiguas

El guardrail evalúa cada cita contra la página citada, la siguiente y ambas unidas (Req. 8.12), porque el modelo suele citar la página donde empieza un cambio largo y el texto sigue en la otra. No mira dos páginas más allá. Con este cambio, las citas verificadas pasaron de 37 a 56 de 60 en la primera revisión. El umbral de 92 y la exigencia de números idénticos no cambiaron.

## Casos de prueba (no forman parte de la demo)

Estos casos sirven solo para las pruebas automáticas. **No se cargan en la demo pública.** La `v2` de los casos 2 y 3 es una **variante generada por script** a partir del PDF oficial; no es una versión publicada. Documentos base del Servicio Nacional de Aduanas (detalle y procedencia en [`samples/README.md`](samples/README.md)).

| Caso | Documento oficial | Resultado esperado |
| :-- | :-- | :-- |
| `case_1_no_change` | [Res. Exenta 98-2026-00393](https://www.aduana.cl/aduana/site/docs/20260108/20260108103441/resolucion_exenta_98_2026_00393_del_16_06_2026.pdf) (10 págs.); `v2` es copia byte a byte | `NO_CHANGE` en la Etapa 0 |
| `case_2_cosmetic_noise` | [Res. Exenta 98-2026-01844](https://www.aduana.cl/aduana/site/docs/20260108/20260108103441/resolucion_exenta___flujo__98_2026_01844.pdf) (11 págs.); `v2` generada por script con otra fecha de impresión en el pie | `NOISE` en la Etapa 1, 0 alertas |
| `case_3_critical_change` | [Res. Exenta 98-2026-00599](https://www.aduana.cl/aduana/site/docs/20260108/20260108103441/res__599_2026.pdf) (53 págs.); `v2` generada por script con plazo de 5 → 2 días hábiles, cuotas 80/17 → 70/27 y postulación 2027 | `CRITICAL` en la Etapa 3, 3 citas verificadas (100/100), 97% menos tokens |

## Ejecutar en local (sin AWS)

Prerrequisitos locales: **Python 3.13** en el `PATH` (también lo exige `sam build` sin contenedor), **AWS SAM CLI**, **AWS CLI v2** y **Node 22**. Docker no es necesario.

```bash
python3.13 -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt
cp .env.example .env                      # APP_MODE=local, BEDROCK_MODE=mock

# Pruebas (núcleo, propiedades con Hypothesis, API, adaptadores AWS con moto)
cd backend && ../.venv/bin/pytest && cd ..

# Datos de la demo y API en http://localhost:8000
cd backend
APP_MODE=local BEDROCK_MODE=mock ../.venv/bin/python scripts/seed.py --reset
APP_MODE=local BEDROCK_MODE=mock ../.venv/bin/uvicorn norma.api.app:create_app --factory --port 8000

# Frontend en http://localhost:5173 (otra terminal)
cd frontend && npm install && VITE_API_URL=http://localhost:8000 npm run dev
```

Las fuentes se declaran en [`config/sources.demo.yaml`](config/sources.demo.yaml); para otras fuentes usa `seed.py --sources <archivo>` (plantilla en [`config/sources.example.yaml`](config/sources.example.yaml)). `seed.py` exige un `owner_email` (en el archivo, con `--owner-email` o con la variable `OWNER_EMAIL`) y no escribe nada si falta.

`seed.py` hace upsert y nunca borra fuentes. Para quitar de la base las que ya no figuran en el archivo (por ejemplo los casos `demo-case-*` de pruebas), usa `--prune`: lista cada fuente con sus versiones y eventos, pide escribir `s` y borra el registro, el checklist, las versiones, los eventos y los objetos `raw/`, `parsed/`, `diffs/`, `outbox/` y `uploads/`. No toca `analysis_cache/` ni las fuentes del archivo (`--yes` omite la pregunta). En S3 versionado quedan marcadores de borrado y no se purgan las versiones antiguas. `--reset` solo aplica a fuentes `DEMO` de prueba y no debe usarse en la demo pública.

### Carga histórica (importar el historial real)

Primero registra las fuentes con `seed.py` y luego importa sus versiones. Con `BEDROCK_MODE=mock` usa la caché versionada de `config/analysis_cache/` y no llama a Bedrock:

```bash
cd backend
export OWNER_EMAIL=equipo@tu-dominio.cl      # lo exige seed.py
APP_MODE=local BEDROCK_MODE=mock ../.venv/bin/python scripts/seed.py
APP_MODE=local BEDROCK_MODE=mock ../.venv/bin/python scripts/backfill.py --replace --yes
```

Opciones de `backfill.py`:

| Opción | Qué hace |
| :-- | :-- |
| `--history <archivo>` | Archivo de historial (por defecto `config/history.demo.yaml`) |
| `--source <id>` | Limita a una fuente (repetible) |
| `--replace` | Borra y recarga una fuente que ya tiene versiones (sin esto, se niega) |
| `--yes` | No pide confirmación |
| `--cache-dir <carpeta>` | Carpeta de la caché (por defecto `config/analysis_cache`) |
| `--reanalyze ID:AAAA-MM-DD` | Rehace con Bedrock el par que termina en esa fecha (repetible). Solo con `BEDROCK_MODE=aws`; copia antes el archivo anterior a `local_data/cache_backup/` |

- **Caché de análisis:** cada respuesta validada de Bedrock se guarda en `config/analysis_cache/<fuente>/`. La clave incluye el SHA-256 de ambas versiones, el modelo (`BEDROCK_MODEL_ID`), `PROMPT_VERSION` y un hash del prompt enviado, que contiene los bloques cambiados y el `team_profile` sin `owner_email`. Si cualquiera cambia, el par se analiza de nuevo. Hoy hay 15 archivos, uno por evento.
- **Antes de empezar**, el script muestra cuántos pares necesitan Bedrock y su costo estimado, y pide confirmación.
- **Presupuesto de tiempo:** 600 s por par (`BACKFILL_BUDGET_S`), porque un par grande genera unos 8.000 tokens de salida y puede necesitar un reintento de citas.
- **Reclasificación humana:** una versión de `history.demo.yaml` con `review: {decision: NOISE, reason, reviewed_at}` queda como ruido por decisión de una persona, sin acciones propuestas. La decisión debe ser `NOISE`, el motivo no puede estar vacío y la fecha va como `AAAA-MM-DD`.
- Si el SHA-256 de una versión no coincide, esa fuente se omite y el script lo informa.

Para probar Bedrock real desde local: `BEDROCK_MODE=aws` con credenciales de AWS configuradas (el resto sigue en disco y SQLite).

Estructura: `backend/norma/core` (núcleo determinístico sin `boto3`), `backend/norma/adapters/{local,aws}` (disco/SQLite vs. S3/DynamoDB/Textract/SES/Scheduler), `backend/norma/api` (FastAPI), `frontend/` (React + Tailwind), `template.yaml` (SAM).

## Despliegue en AWS (demo pública)

Esta sección despliega la demo del jurado (`DeploymentProfile=demo`). Para instalarlo en una empresa, con sus propias fuentes y sin las restricciones de la demo, sigue [`docs/instalacion_empresa.md`](docs/instalacion_empresa.md).

Región `us-east-1`. Antes de empezar: acceso al modelo en Bedrock y, mientras SES esté en sandbox, la identidad remitente y cada `owner_email` verificadas en SES.

```bash
# 0. Paquete de Lambda sin Docker (wheels manylinux de PyMuPDF para x86_64)
.venv/bin/python backend/scripts/package_lambda.py
```
Repite este paso antes de cada `sam build`. El script deja en `.build/lambda/` un `Makefile` que `sam build` usa (`BuildMethod: makefile`) para copiar el paquete tal cual: el builder Python por defecto de SAM descarta los `*.so` y la Lambda fallaría con `Runtime.ImportModuleError`. Si faltan los binarios de `pydantic_core`, PyMuPDF o `rapidfuzz`, `sam build` se detiene con error.

1. **Backend con `AllowedOrigin` provisorio**
   ```bash
   sam build
   sam deploy --guided --stack-name norma-clara \
     --parameter-overrides DeploymentProfile=demo AllowedOrigin=https://main.example.amplifyapp.com \
       SesSender=alertas@normaclara.tu-dominio.cl SesIdentity=normaclara.tu-dominio.cl \
       OwnerEmail=equipo@tu-dominio.cl BudgetEmail=tu@correo.cl
   ```
   Anota la salida `ApiUrl`.
2. **Frontend en Amplify Hosting**: conecta este repositorio, usa `amplify.yml`, define `AMPLIFY_MONOREPO_APP_ROOT=frontend` y `VITE_API_URL=<ApiUrl>`, y agrega la regla de reescritura SPA indicada en `amplify.yml` (destino `/index.html`, tipo 200). Anota el dominio de Amplify.
3. **Cerrar CORS**: `sam deploy` de nuevo con `AllowedOrigin=https://<rama>.<id>.amplifyapp.com`.
4. **Datos**: con las tablas y el bucket del stack,
   ```bash
   cd backend
   APP_MODE=aws BUCKET_NAME=<BucketName> TABLE_SOURCES=<WatchSourcesTableName> \
   TABLE_VERSIONS=<DocumentVersionsTableName> TABLE_EVENTS=<ComplianceEventsTableName> \
   TABLE_CHECK_RUNS=<CheckRunsTableName> \
   OWNER_EMAIL=equipo@tu-dominio.cl ../.venv/bin/python scripts/seed.py --sources ../config/sources.demo.yaml
   ```
   Luego importa el historial con las mismas variables y `BEDROCK_MODE=aws`. Con la caché de `config/analysis_cache/` completa, los 15 pares se leen de la caché y no se llama a Bedrock; el script lo informa antes de pedir confirmación:
   ```bash
   APP_MODE=aws BEDROCK_MODE=aws BUCKET_NAME=<BucketName> TABLE_SOURCES=<WatchSourcesTableName> \
   TABLE_VERSIONS=<DocumentVersionsTableName> TABLE_EVENTS=<ComplianceEventsTableName> \
   TABLE_CHECK_RUNS=<CheckRunsTableName> \
   ../.venv/bin/python scripts/backfill.py --replace
   ```
5. **Verificación**: `../.venv/bin/python scripts/verify_deploy.py --stack-name norma-clara` comprueba PyMuPDF en Lambda, el Radar con DynamoDB y las identidades SES. `--check-bedrock` hace una llamada con las credenciales del operador y puede generar costo; no prueba el acceso del rol de Lambda. Para comprobar Lambda → Bedrock, usa una reproducción controlada en un entorno aislado y verifica `Converse` en X-Ray. Una revisión sin cambios no debe ejecutar `Converse`.

**Trazas**: ambas Lambda declaran trazado activo. API Gateway HTTP API no aporta un segmento nativo a X-Ray; correlaciona su log de acceso con el log `invocation` mediante `request_id` / `gateway_request_id`. Para incluir las etapas del pipeline y las operaciones AWS, pasa `AdotLayerArn` con el [ARN versionado de la capa OpenTelemetry](https://aws-otel.github.io/docs/getting-started/lambda#adot-lambda-layer-arns) compatible con Python 3.13 x86_64 en la región. Sin esa capa se conservan las trazas nativas muestreadas de Lambda, no los spans personalizados. Confirma la correlación con una ejecución real antes de grabar la demo.

Para eliminar todo después de la hackathon existe un script local de destrucción (`local_ops/nuke_all.py`), excluido del repositorio.

### Costos y protección de la demo pública

- En reposo solo corre la ingesta cada 6 horas (milisegundos por fuente sin cambios).
- El historial reutiliza el análisis de Bedrock guardado en `config/analysis_cache/` (mismo par de SHA-256, modelo, versión del prompt y mensaje). Importarlo de nuevo no gasta en Bedrock; la corrida original costó cerca de 1,7 a 1,9 USD.
- Las fuentes `CHILE_BCN` consultan primero los metadatos de vigencia y descargan el PDF solo cuando aparece una vigencia nueva. Las `CHILE_HTTP`, `CHILE_ADUANA` y `CHILE_MP` descargan el PDF en cada revisión (con timeout de 10 s) y la Etapa 0 lo descarta si los bytes no cambiaron.
- La demo pública en AWS es de solo lectura: no acepta revisiones manuales, cargas, reinicios ni aprobaciones desde Internet. El ciclo programado sigue activo. Prueba los controles en local o en un entorno aislado con acceso restringido. Los correos tienen un tope diario (`DAILY_EMAIL_CAP`, 20 por defecto) y el destinatario no se puede editar desde la UI.
- El Aviso por correo de cada cambio crítico detectado en vivo va al `owner_email` de la fuente, con su propio tope diario (`DAILY_NOTICE_CAP`, parámetro `DailyNoticeCap`, 10 por defecto). Los eventos importados del historial no avisan. Costo: menos de 0,01 USD al mes en SES, sin llamadas a Bedrock.
- Alarma de AWS Budgets a los 10 USD mensuales.

## Documentación

- [`docs/`](docs/): arquitectura, contratos de datos y prompts, UX, datos y guion, guía del agente (actualizados con las decisiones del spec).
- [`docs/evaluacion_historial.md`](docs/evaluacion_historial.md): revisión de los 15 eventos importados, citas verificadas, costo y limitaciones.
- [`samples/README.md`](samples/README.md): procedencia de los PDFs de prueba y del historial.
- [`docs/guion_video.md`](docs/guion_video.md): guion del video de menos de 5 minutos.
- [`docs/instalacion_empresa.md`](docs/instalacion_empresa.md): instalación propia para una empresa (perfil `produccion`), costos estimados y limitaciones.
- [`.kiro/specs/norma-clara/`](.kiro/specs/norma-clara/): requisitos, diseño y plan de implementación.

## Licencia

[GNU AGPL-3.0](LICENSE), compatible con la licencia AGPL de PyMuPDF.
