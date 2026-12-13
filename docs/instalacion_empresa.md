# Instalar Norma Clara en tu empresa

Esta guía despliega Norma Clara en la cuenta AWS de tu empresa con el perfil `produccion`. Todo queda en tu cuenta: los PDFs, el historial y los análisis nunca pasan por terceros. Cada empresa tiene su propia instalación; no hay una plataforma compartida.

Diferencias con la demo pública (perfil `demo`):

| | Perfil `demo` | Perfil `produccion` |
| :-- | :-- | :-- |
| Fuentes | 3 casos de muestra de Aduanas | Las que declares en tu archivo de fuentes |
| Botón y endpoint "Reiniciar demo" | Activos | Desactivados (`POST /api/demo/reset` responde 404) |
| Aviso "Demo pública" en la consola de acciones | Visible | Oculto |
| Tope diario de correos (`DailyEmailCap`) | 20 | El que configures |

## 1. Prerrequisitos

- Una cuenta AWS con acceso a la región `us-east-1`.
- En tu equipo: Python 3.13, AWS SAM CLI, AWS CLI v2 configurada con tu cuenta y Node 22 (solo si vas a compilar el frontend localmente).
- Acceso al modelo en Amazon Bedrock: en la consola de Bedrock, sección *Model access*, habilita Claude Sonnet 4.6. El perfil de inferencia que usa la app es `us.anthropic.claude-sonnet-4-6`.
- Un dominio propio para enviar correos (por ejemplo `tuempresa.cl`). No necesitas Route 53: basta con poder editar los registros DNS en tu registrador.

## 2. Correo: dominio propio en Amazon SES

Las acciones de correo y recordatorio se envían con Amazon SES desde tu dominio.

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

Cada fuente necesita `source_id`, `name`, `agency`, `domain` (`LICITACION` o `ADUANA`), `connector_type` y `source_url`:

- `CHILE_ADUANA` o `CHILE_MP`: `source_url` es la URL directa del PDF oficial. Norma Clara lo descarga en cada ciclo, con timeout de 10 s y hasta 3 intentos.
- `MANUAL`: el equipo sube el PDF desde el Radar ("Subir PDF", máximo 4 MB). Úsalo para portales sin URL estable.

En `team_profile` describes el contexto del equipo, que el modelo usa para evaluar el impacto, y `owner_email`, que es quien recibe los correos y recordatorios. Lo que pongas en `defaults.team_profile` se aplica a todas las fuentes y cada fuente puede sobrescribirlo.

El archivo se valida completo antes de escribir nada. Si una entrada tiene un error, `seed.py` indica la posición y el campo, y no registra ninguna fuente. Volver a cargar el archivo actualiza los datos descriptivos sin perder el historial de cada fuente.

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
   | `DailyEmailCap` | Tope diario de correos y recordatorios |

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
5. **Verifica**: `../.venv/bin/python scripts/verify_deploy.py --stack-name norma-clara` comprueba PyMuPDF en Lambda, Bedrock y las identidades SES.

El primer ciclo de cada fuente guarda la versión base (`v1`) sin alertar. Desde ahí, la vigilancia corre sola cada 6 horas, y desde el Radar puedes ejecutar un ciclo manual.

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

Otros costos variables: Textract a ~1,50 USD por 1.000 páginas, solo para PDFs escaneados y con un máximo de 15 páginas por versión. SES cobra ~0,10 USD por 1.000 correos.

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
