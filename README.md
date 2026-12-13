# Norma Clara

Norma Clara vigila documentos oficiales en PDF (Aduanas, Mercado Público) y avisa solo cuando cambia algo que obliga a actuar.
Descarta las re-subidas cosméticas sin alertar, muestra cada cambio como un Pull Request legal con citas verificadas contra el PDF y página exacta.
Propone correos, recordatorios de plazo e ítems de checklist que se ejecutan en AWS solo después de que una persona los aprueba.

- **Demo en línea:** _(pendiente: dominio de AWS Amplify)_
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
    CORE --> DDB[(Amazon DynamoDB<br/>3 tablas + StatusIndex)]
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

## Casos de prueba

Documentos oficiales del Servicio Nacional de Aduanas (detalle y procedencia en [`samples/README.md`](samples/README.md)).

| Caso | Documento oficial | Resultado esperado |
| :-- | :-- | :-- |
| 1. Sin cambios | [Res. Exenta 98-2026-00393](https://www.aduana.cl/aduana/site/docs/20260108/20260108103441/resolucion_exenta_98_2026_00393_del_16_06_2026.pdf) (10 págs.) | `NO_CHANGE` en la Etapa 0 |
| 2. Ruido cosmético | [Res. Exenta 98-2026-01844](https://www.aduana.cl/aduana/site/docs/20260108/20260108103441/resolucion_exenta___flujo__98_2026_01844.pdf) (11 págs.) con otra fecha de impresión en el pie | `NOISE` en la Etapa 1, 0 alertas |
| 3. Cambio crítico | [Res. Exenta 98-2026-00599](https://www.aduana.cl/aduana/site/docs/20260108/20260108103441/res__599_2026.pdf) (53 págs.) con plazo de 5 → 2 días hábiles, cuotas 80/17 → 70/27 y postulación 2027 | `CRITICAL` en la Etapa 3, 3 citas verificadas (100/100), 97% menos tokens |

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

Las fuentes se declaran en [`config/sources.demo.yaml`](config/sources.demo.yaml); para otras fuentes usa `seed.py --sources <archivo>` (plantilla en [`config/sources.example.yaml`](config/sources.example.yaml)).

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
   OWNER_EMAIL=equipo@tu-dominio.cl ../.venv/bin/python scripts/seed.py --sources ../config/sources.demo.yaml --reset
   ```
5. **Verificación**: `../.venv/bin/python scripts/verify_deploy.py --stack-name norma-clara` comprueba `import fitz` en Lambda, la respuesta de Bedrock con el Tool Schema y las identidades SES.

Para eliminar todo después de la hackathon existe un script local de destrucción (`local_ops/nuke_all.py`), excluido del repositorio.

### Costos y protección de la demo pública

- En reposo solo corre la ingesta cada 6 horas (milisegundos por fuente sin cambios).
- Las fuentes demo reutilizan el análisis de Bedrock guardado en `analysis_cache/` (mismo par de SHA-256 y modelo).
- `POST /api/demo/reset` admite un reinicio por minuto; los correos tienen un tope diario (`DAILY_EMAIL_CAP`, 20 por defecto) y el destinatario no se puede editar desde la UI.
- Alarma de AWS Budgets a los 10 USD mensuales.

## Documentación

- [`docs/`](docs/): arquitectura, contratos de datos y prompts, UX, datos y guion, guía del agente (actualizados con las decisiones del spec).
- [`docs/guion_video.md`](docs/guion_video.md): guion del video de menos de 5 minutos.
- [`docs/instalacion_empresa.md`](docs/instalacion_empresa.md): instalación propia para una empresa (perfil `produccion`), costos estimados y limitaciones.
- [`.kiro/specs/norma-clara/`](.kiro/specs/norma-clara/): requisitos, diseño y plan de implementación.

## Licencia

[GNU AGPL-3.0](LICENSE), compatible con la licencia AGPL de PyMuPDF.
