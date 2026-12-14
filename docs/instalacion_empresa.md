# Instalar Norma Clara en tu empresa

Esta guía despliega Norma Clara en la cuenta AWS de tu empresa con el perfil `produccion`. Todo queda en tu cuenta: los PDFs, el historial y los análisis nunca pasan por terceros. Cada empresa tiene su propia instalación; no hay una plataforma compartida.

Diferencias con la demo pública (perfil `demo`):

| | Perfil `demo` | Perfil `produccion` |
| :-- | :-- | :-- |
| Fuentes | 6 fuentes oficiales reales con historial importado (`config/sources.demo.yaml` y `config/history.demo.yaml`) | Las que declares en tu archivo de fuentes |
| Botón y endpoint "Reiniciar demo" | Solo en local; en la demo pública de AWS el botón no se muestra y `POST /api/demo/reset` responde 403 | Desactivados (`POST /api/demo/reset` responde 404) |
| Aviso "Demo pública" en la consola de acciones | Visible | Oculto |
| Tope diario de correos (`DailyEmailCap`) | 20 | El que configures |
| Tope diario de Avisos por correo (`DailyNoticeCap`) | 10 | El que configures |

## 1. Prerrequisitos

- Una cuenta AWS con acceso a la región `us-east-1`.
- En tu equipo: Python 3.13, AWS SAM CLI, AWS CLI v2 configurada con tu cuenta y Node 22 (solo si vas a compilar el frontend localmente).
- Acceso al modelo en Amazon Bedrock: en la consola de Bedrock, sección *Model access*, habilita Claude Sonnet 4.6. El perfil de inferencia que usa la app es `us.anthropic.claude-sonnet-4-6`.
- Un dominio propio para enviar correos (por ejemplo `tuempresa.cl`). No necesitas Route 53: basta con poder editar los registros DNS en tu registrador.

## 2. Correo: dominio propio en Amazon SES

Las acciones de correo y recordatorio, y el Aviso por correo de cambios críticos, se envían con Amazon SES desde tu dominio.

1. **Verifica un subdominio para el proyecto** (recomendado, por ejemplo `normaclara.tuempresa.cl`). Así su reputación de envío queda separada del correo corporativo.
   - En la consola de SES: *Identities → Create identity → Domain*, escribe el subdominio y deja activado *Easy DKIM* (RSA 2048).
   - SES entrega 3 registros CNAME. Agrégalos en tu registrador. En muchos registradores el campo *Host* va sin el dominio raíz: `xxxx._domainkey.normaclara`.
   - Agrega un registro TXT de DMARC para el subdominio: host `_dmarc.normaclara`, valor `v=DMARC1; p=none;`.
   - La verificación tarda desde minutos hasta algunas horas. Al quedar verificado, cualquier dirección del subdominio (por ejemplo `alertas@normaclara.tuempresa.cl`) puede enviar.
2. **Sal del sandbox de SES.** Una cuenta nueva solo puede enviar a direcciones verificadas. Para avisar a cualquier persona de tu equipo, en SES abre *Account dashboard → Request production access* y describe el uso: correos transaccionales internos al equipo de cumplimiento, con bajo volumen y sin listas de marketing. AWS revisa la solicitud manualmente.
   - Mientras sigas en sandbox, verifica también cada dirección destinataria (*Create identity → Email address*).

## 3. Declara tus fuentes

Copia la plantilla y edítala:

```bash
cp config/sources.example.yaml config/sources.miempresa.yaml
```

Cada fuente necesita `source_id`, `name`, `agency`, `domain` (`ADUANA`, `LICITACION` o `LABORAL`), `connector_type` y `source_url`. Se recomienda agregar `reference_url`, la página oficial que el usuario puede abrir:

- `CHILE_BCN`: leyes y textos refundidos de la Biblioteca del Congreso Nacional (Ley Chile). `source_url` va en formato `bcn://{idNorma}` (por ejemplo `bcn://213004` para la Ley 19.886). El conector:
  1. consulta primero los **metadatos** de la norma para saber desde qué fecha rige su vigencia más reciente;
  2. **descarga el PDF solo si esa vigencia es nueva**. Si coincide con la versión base, reutiliza la copia guardada y la revisión termina sin cambios. Es necesario porque la exportación de BCN incluye la fecha de generación y sus bytes cambian cada día;
  3. se identifica con un **User-Agent propio** (`NormaClara/1.0`), con timeout de 10 s y hasta 3 intentos.
- `CHILE_HTTP`: cualquier PDF con URL estable (por ejemplo, el Código del Trabajo de la Dirección del Trabajo o unas Bases Tipo de ChileCompra). Descarga el PDF en cada revisión con las mismas reglas de timeout, reintentos y User-Agent. Si el servidor envía la cabecera `Last-Modified`, esa fecha se usa como fecha del documento; si no la envía, la versión queda sin fecha de publicación (Norma Clara no la inventa).
- `CHILE_ADUANA` o `CHILE_MP`: `source_url` es la URL directa del PDF oficial. Mismas reglas que `CHILE_HTTP`.
- `MANUAL`: el equipo sube el PDF desde el Radar ("Subir PDF", máximo 4 MB). Úsalo para portales sin URL estable.

Si una descarga falla o el archivo no es un PDF, la revisión termina en `FETCH_FAILED` sin tocar el estado de la fuente. Si la versión nueva trae menos del 20% del texto de la anterior, se rechaza como documento vacío o truncado.

> **Antes de aumentar la frecuencia o el número de normas de BCN**, una instalación propia debe pedir a la BCN la **API-KEY de los servicios web de Ley Chile**. La demo usa la exportación del sitio público y consulta solo los metadatos de 3 normas cada 6 horas. Esta solicitud sigue pendiente (ver `samples/README.md`). No hay en este repositorio información sobre el trámite ni sus plazos: consúltalos directamente con la BCN.

En `team_profile` describes el contexto del equipo, que el modelo usa para evaluar el impacto, y `owner_email`, que es quien recibe los correos y recordatorios. Lo que pongas en `defaults.team_profile` se aplica a todas las fuentes y cada fuente puede sobrescribirlo.

`seed.py` exige un `owner_email`: en el archivo, con `--owner-email` o con la variable `OWNER_EMAIL`. Si falta en alguna fuente, no registra ninguna.

El archivo se valida completo antes de escribir nada. Si una entrada tiene un error, `seed.py` indica la posición y el campo, y no registra ninguna fuente. Volver a cargar el archivo actualiza los datos descriptivos sin perder el historial de cada fuente.

`seed.py` nunca borra fuentes por sí solo. Si quitas una del archivo, sigue en la base hasta que corras `seed.py --sources <archivo> --prune`: muestra las fuentes que no figuran en el archivo con su número de versiones y eventos, pide escribir `s` (o usa `--yes`) y borra el registro, el checklist, las versiones, los eventos y los objetos `raw/`, `parsed/`, `diffs/`, `outbox/` y `uploads/` de cada una. Nunca borra una fuente del archivo ni `analysis_cache/`. Con el bucket versionado quedan marcadores de borrado y las versiones antiguas no se purgan. `--reset` es solo para fuentes `DEMO` de prueba y no debe usarse en una instalación real ni en la demo pública.

## 4. Despliegue

```bash
python3.13 -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt
.venv/bin/python backend/scripts/package_lambda.py   # paquete de Lambda sin Docker; repetir antes de cada sam build
```

1. **Backend**, primero con un `AllowedOrigin` provisorio:
   ```bash
   sam build
   sam deploy --guided --stack-name norma-clara \
     --parameter-overrides DeploymentProfile=produccion \
       AllowedOrigin=https://main.example.amplifyapp.com \
       SesSender=alertas@normaclara.tuempresa.cl SesIdentity=normaclara.tuempresa.cl \
       OwnerEmail=compliance@tuempresa.cl BudgetEmail=finanzas@tuempresa.cl DailyEmailCap=100
   ```
   Anota la salida `ApiUrl`.

   | Parámetro | Para qué sirve |
   | :-- | :-- |
   | `DeploymentProfile` | `produccion` para tu instalación |
   | `SesSender` | Dirección remitente |
   | `SesIdentity` | Dominio verificado en SES del remitente (vacío si verificaste la dirección) |
   | `OwnerEmail` | Destinatario verificado en SES; obligatorio mientras sigas en sandbox |
   | `BudgetEmail` | Quién recibe la alarma de AWS Budgets (10 USD/mes) |
   | `AllowedOrigin` | Dominio del frontend en Amplify (CORS) |
   | `BedrockModelId` | Perfil de inferencia de Bedrock; por defecto `us.anthropic.claude-sonnet-4-6` |
   | `DailyEmailCap` | Tope diario de correos y recordatorios aprobados |
   | `DailyNoticeCap` | Tope diario de Avisos por correo de cambios críticos (por defecto 10). Es un contador aparte: los Avisos no consumen `DailyEmailCap` |

2. **Frontend en AWS Amplify Hosting**: conecta tu fork del repositorio y define `AMPLIFY_MONOREPO_APP_ROOT=frontend` y `VITE_API_URL=<ApiUrl>`. Agrega la regla de reescritura SPA descrita en `amplify.yml`.
3. **Cierra CORS**: ejecuta `sam deploy` otra vez con `AllowedOrigin=https://<rama>.<id>.amplifyapp.com`.
4. **Carga tus fuentes** con los nombres de tablas y bucket de las salidas del stack:
   ```bash
   cd backend
   APP_MODE=aws DEPLOYMENT_PROFILE=produccion BUCKET_NAME=<BucketName> \
   TABLE_SOURCES=<WatchSourcesTableName> TABLE_VERSIONS=<DocumentVersionsTableName> \
   TABLE_EVENTS=<ComplianceEventsTableName> \
   ../.venv/bin/python scripts/seed.py --sources ../config/sources.miempresa.yaml
   ```
5. **Verifica**: `../.venv/bin/python scripts/verify_deploy.py --stack-name norma-clara` comprueba PyMuPDF en Lambda, las lecturas del Radar en DynamoDB y las identidades SES. `--check-bedrock` prueba el modelo con las credenciales del operador; no comprueba el rol de Lambda y puede generar costo.

El primer ciclo de cada fuente guarda la versión base (`v1`) sin alertar. Desde ahí, la vigilancia corre sola cada 6 horas, y desde el Radar puedes ejecutar un ciclo manual.

### El Aviso por correo

Cuando la vigilancia (programada o manual) detecta un cambio crítico, Norma Clara envía un correo al `owner_email` de la fuente, sin que nadie tenga que entrar a la app. El correo dice qué fuente cambió, el título del cambio, la urgencia, la fecha del documento ("vigente desde" o "publicada el") y, por separado, cuándo lo procesó Norma Clara, cuántas acciones propuestas esperan aprobación y el enlace a la versión en la app (`APP_URL`, que por defecto es `AllowedOrigin`).

- Es solo un aviso para el dueño de la fuente. No ejecuta nada: los correos, recordatorios y checklist propuestos siguen esperando la aprobación de una persona en la app.
- No reenvía texto del modelo como cita. Si el análisis fue parcial o hay citas sin verificar, el correo lo dice.
- No avisan los cambios cosméticos, los eventos importados del historial ni los que una persona reclasificó como ruido.
- Si SES falla, se reintenta en las siguientes vigilancias programadas (hasta 3 intentos, durante 48 horas). Si se alcanza `DailyNoticeCap` o la fuente no tiene `owner_email`, el Aviso queda como no enviado y la app lo muestra.
- Una copia de cada Aviso queda en S3 (`outbox/{fuente}/{evento}/notice.eml`) y la app la enlaza como "Ver el correo enviado".
- Mientras SES esté en sandbox, el `owner_email` de cada fuente debe estar verificado.

### Opcional: importar el historial (Carga_Historica)

Si quieres que una fuente aparezca desde el primer día con sus versiones anteriores ya analizadas, declara su historial en un archivo propio (parte de `config/history.demo.yaml`):

```yaml
sources:
  mi-fuente:                      # el source_id de tu archivo de fuentes
    - published_at: "2025-07-11"  # fecha real de vigencia o publicación
      file: history/mi-fuente/2025-07-11.pdf   # copia local, o bien:
      # url: "https://web.archive.org/web/AAAAMMDDHHMMSSid_/https://..."
      origin_url: "https://..."   # dónde se obtuvo
      origin_note: "BCN Ley Chile, versión vigente desde 11-07-2025"
      sha256: <SHA-256 del PDF>
```

- Declara solo versiones realmente publicadas, con su fecha real y su SHA-256. Antes de declarar una, comprueba que el PDF es válido y tiene texto (una exportación vacía de BCN ya ocurrió).
- Para Wayback Machine usa capturas con sufijo `id_` y descarta las truncadas.
- Una versión puede llevar `review: {decision: NOISE, reason: "...", reviewed_at: "AAAA-MM-DD"}` si una persona decide que el cambio no obliga a actuar. Queda como ruido por decisión humana, sin acciones propuestas, y conserva el análisis original del modelo marcado como tal.
- Los cambios muy grandes no caben en un análisis (por ejemplo, una reforma que cambia más de 200.000 caracteres). Empieza el historial después de ese punto.

Con las tablas y el bucket del paso 4 (y `TABLE_CHECK_RUNS`), ejecuta:

```bash
cd backend
APP_MODE=aws BEDROCK_MODE=aws BUCKET_NAME=<BucketName> TABLE_SOURCES=<WatchSourcesTableName> \
TABLE_VERSIONS=<DocumentVersionsTableName> TABLE_EVENTS=<ComplianceEventsTableName> \
TABLE_CHECK_RUNS=<CheckRunsTableName> \
../.venv/bin/python scripts/backfill.py --history ../config/history.miempresa.yaml
```

- El script verifica el SHA-256 de cada versión (si no coincide, omite esa fuente y lo informa), procesa las versiones por fecha de publicación y marca cada evento como **Historial importado**.
- Antes de empezar muestra cuántos pares necesitan Bedrock y el costo estimado, y pide confirmación (`--yes` la omite). Una fuente que ya tiene versiones se rechaza salvo que uses `--replace`, que la borra y la recarga.
- Cada análisis se guarda en la caché `config/analysis_cache/`, con clave por SHA-256 de ambas versiones, modelo, `PROMPT_VERSION` y el prompt enviado. Repetir la carga con la misma caché no llama a Bedrock. `--reanalyze mi-fuente:2025-07-11` fuerza un análisis nuevo del par que termina en esa fecha y exige `BEDROCK_MODE=aws`.
- Cada par tiene un presupuesto de 600 s.
- Al terminar, las acciones propuestas de los críticos importados quedan reemplazadas, salvo las del más reciente de cada fuente, que esperan la aprobación de una persona.

## 5. Costos estimados

Precios de lista aproximados en `us-east-1`. Verifícalos en la [calculadora de precios de AWS](https://calculator.aws/) antes de decidir.

**En reposo**, con 20 fuentes revisadas cada 6 horas (unas 2.400 ejecuciones al mes) y PDFs digitales:

| Servicio | Uso mensual | Costo aproximado |
| :-- | :-- | :-- |
| Lambda (1024 MB, ~1 s por fuente sin cambios) | ~2.400 GB-s | 0 USD dentro de la capa gratuita; si no, ~0,04 USD |
| DynamoDB on-demand | Miles de lecturas y escrituras | < 0,01 USD |
| S3 (PDFs y JSON versionados) | Decenas de MB | < 0,05 USD |
| API Gateway HTTP API | Uso del equipo | ~1 USD por millón de solicitudes |
| EventBridge Scheduler, AWS Budgets | Pocas invocaciones, 1 presupuesto | 0 USD |
| Amplify Hosting | Sitio estático pequeño | Centavos |

Total en reposo: **menos de 1 USD al mes**.

**Por cambio crítico analizado**, con Claude Sonnet 4.6 mediante el perfil `us.` a unos 3,30 USD por millón de tokens de entrada y 16,50 USD por millón de salida ([fuente](https://custom.typingmind.com/tools/estimate-llm-usage-costs/amazon-bedrock/us-anthropic-claude-sonnet-4-6); revisa el precio oficial en la consola de Bedrock):

- Supuestos: ~4.000 tokens de entrada (instrucciones, esquema y 3 bloques cambiados con contexto) y ~1.500 de salida.
- Resultado: **unos 0,04 USD por análisis**, y hasta ~0,09 USD si hace falta el reintento de citas.
- Los cambios cosméticos que se cortan en la Etapa 1 no llaman a Bedrock.

**Por cambio grande en una ley o norma extensa** (como las de BCN), el análisis cuesta más:

- Supuestos: ~12.000 tokens de entrada y ~8.000 de salida, con los precios de arriba.
- Resultado: **unos 0,15 a 0,20 USD por análisis**, y hasta el doble con el reintento de citas.
- Referencia real: importar el historial de la demo (15 eventos de 4 fuentes, con 2 reanálisis) costó **cerca de 1,7 a 1,9 USD**, es decir, unos 0,11 a 0,13 USD por evento en promedio. Es una estimación: el registro solo guardó los tokens de salida. Detalle en [`evaluacion_historial.md`](evaluacion_historial.md).
- Las fuentes `CHILE_BCN` no suman costo en reposo: la consulta de metadatos es una solicitud HTTP corta, y el PDF se descarga solo con una vigencia nueva.

Otros costos variables: Textract a ~1,50 USD por 1.000 páginas, solo para PDFs escaneados y con un máximo de 15 páginas por versión. SES cobra ~0,10 USD por 1.000 correos.

**Aviso por correo**: uno por cambio crítico detectado, con el tope de `DailyNoticeCap` al día. Con 20 fuentes y cambios cada varios meses son pocas decenas de correos al mes: menos de 0,01 USD en SES. No agrega llamadas a Bedrock ni descargas de portales; suma una escritura en DynamoDB por Aviso y una lectura del índice de eventos críticos en cada vigilancia programada para los reintentos.

## 6. Limitación conocida: no hay login

La API no autentica usuarios. Cualquier persona que conozca la URL del frontend o de la API puede ver los eventos y aprobar o descartar acciones. Mientras tanto:

- **Protege el frontend con contraseña** desde la consola de Amplify: *Hosting → Access control → Manage access*, con usuario y contraseña para la rama.
- No compartas la `ApiUrl`. El throttling (5 solicitudes por segundo) y el tope diario de correos limitan el abuso, pero no lo reemplazan.
- El destinatario de los correos nunca se toma de la interfaz: siempre es el `owner_email` del archivo de fuentes.

El siguiente paso del producto es agregar **Amazon Cognito**: login para el frontend y un autorizador JWT en API Gateway HTTP API.

## 7. Eliminar la instalación

1. Vacía el bucket del stack. Tiene versionado, así que hay que borrar también las versiones antiguas.
2. Ejecuta `sam delete --stack-name norma-clara`.
3. Elimina la app de Amplify.
4. Borra los registros DNS del subdominio de SES.
