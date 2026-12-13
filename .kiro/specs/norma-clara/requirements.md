# Requirements Document

## Introduction

Norma Clara es un agente de compliance silencioso para equipos de licitaciones públicas y comercio exterior en Chile. Funciona como un "GitHub Pull Request autónomo" para anexos legales: vigila documentos oficiales en PDF, descarta cambios cosméticos sin alertar, verifica de forma determinística cada cita que produce el modelo de lenguaje y propone acciones (correo, recordatorio de plazo, ítem de checklist) que se ejecutan solo tras aprobación humana.

El proyecto se presenta al Reto 5 (Productividad laboral) de una hackathon de AWS. La rúbrica pondera Uso de Servicios de AWS (35%), Impacto (25%), Innovación (25%) y Software funcional y entregables (15%: repositorio público con README, demo web en línea y video de máximo 5 minutos).

Fuentes de contexto: los documentos `01` a `05` de la raíz del repositorio. Este documento los consolida y corrige los siguientes vacíos detectados en el plan original:

- El "toolkit de integración" del reto es el Agent Toolkit for AWS (MCP server y skills para agentes de código). No ejecuta correos ni eventos de calendario, por lo que las acciones se ejecutan con servicios nativos de AWS: Amazon SES, Amazon EventBridge Scheduler y DynamoDB.
- API Gateway HTTP API no soporta API Keys y corta las integraciones a los 30 segundos. Se reemplaza la API Key por throttling y se impone un presupuesto de tiempo al ciclo de vigilancia.
- Textract síncrono (`DetectDocumentText`) solo acepta una página por llamada. El OCR se hace página por página sobre imágenes renderizadas.
- Una vez procesado el caso crítico, volver a ejecutarlo produce `NO_CHANGE`. Se agrega un modo demo con secuencias de versiones y un reinicio del estado para que el jurado pueda repetir la demo.
- El atributo `event_type` usado por el GSI `StatusIndex` no estaba declarado.
- La máquina de desarrollo no tiene Docker, por lo que `sam build --use-container` no es viable. PyMuPDF se empaqueta con wheels `manylinux` precompilados.
- La cuenta AWS está en plan FREE con créditos (vence el 16-01-2027). Todo debe operar dentro de ese plan y sin Route 53.
- Revisión previa a la implementación: un `ANALYSIS_FAILED` ya no consume la Versión (Versión_Pendiente); el guardrail acepta citas vacías en cláusulas agregadas o eliminadas y exige coincidencia exacta de los números; la limpieza de encabezados requiere 3 o más páginas; las fechas vencidas se marcan para edición; la demo pública limita resets, correos y reutiliza análisis en caché; se agregan el rol de Scheduler, los ARN de Bedrock por región, los timeouts de Lambda, la carga manual y el orden de despliegue.

Decisiones fijadas con el usuario: acciones 100% AWS nativas, frontend en AWS Amplify Hosting (fuera del template SAM), modelo por defecto Claude Sonnet 4.6 vía inference profile `us.anthropic.claude-sonnet-4-6` en `us-east-1`, configurable por variable de entorno. Los "good to have" se limitan a cuatro de bajo costo: CI con GitHub Actions, alarma de AWS Budgets, marcadores accesibles `+`/`-` en el diff y tests basados en propiedades.

Ampliación posterior a la Fase 1: el mismo producto se despliega con dos perfiles. El perfil `demo` es la demo pública para el jurado (correos solo a la casilla de demo, reinicio habilitado). El perfil `produccion` es la instalación propia de una pyme en su cuenta AWS, con sus fuentes declaradas en un archivo YAML y una guía de instalación (Requirements 23 a 25).

Fuera de alcance: login multiusuario, chat abierto sobre PDFs, conectores para otros países, integración con Google Workspace, Ollama, LocalStack, WAF, X-Ray y dominios personalizados.

## Glossary

- **Norma_Clara**: El sistema completo descrito en este documento.
- **Fuente_Vigilada**: Documento oficial registrado en la tabla `WatchSources`, con su perfil de equipo y estado actual.
- **Versión**: Copia descargada e inmutable de una Fuente_Vigilada, registrada en la tabla `DocumentVersions`.
- **Versión_Base**: Versión cuyo `version_ts` está registrado en `latest_version_ts` de la Fuente_Vigilada. Es la última Versión cuyo ciclo terminó con un resultado definitivo (`INITIAL_SNAPSHOT`, `NOISE` o `CRITICAL`) y es contra la que se compara la Versión nueva.
- **Versión_Pendiente**: Versión guardada cuyo ciclo terminó en `ANALYSIS_FAILED`. No reemplaza a la Versión_Base y se reprocesa en el ciclo siguiente.
- **Token_Numerico**: Secuencia máxima de dígitos que puede contener separadores internos `.`, `,`, `/`, `-` o `:` y un `%` final (por ejemplo `5%`, `10.000.000`, `20-12-2026`).
- **Cache_de_Analisis**: Respuesta validada de Amazon Bedrock guardada bajo `analysis_cache/{source_id}/{sha_v1}_{sha_v2}_{model_id}.json`, que se reutiliza solo para Fuentes_Vigiladas con `connector_type = DEMO`.
- **Conector**: Componente que obtiene el PDF actual de una Fuente_Vigilada. Implementa la interfaz `BaseConnector`.
- **Conector_HTTP**: Conector que descarga un PDF desde la `source_url` de un portal oficial (Mercado Público o Aduanas).
- **Conector_Demo**: Conector que entrega, en orden, las versiones de un caso de la carpeta `samples/`.
- **Pipeline_de_Vigilancia**: Proceso que ejecuta el Embudo_Anti_Ruido para una Fuente_Vigilada.
- **Embudo_Anti_Ruido**: Secuencia de cuatro etapas: Etapa 0 (hash), Etapa 1 (diff determinístico), Etapa 2 (análisis semántico) y Etapa 3 (guardrail de citas).
- **Extractor**: Componente que obtiene texto por página de un PDF, con OCR condicional.
- **Normalizador**: Componente que limpia el texto extraído (Unicode, espacios, guiones de corte, encabezados y pies repetidos).
- **Diff_Engine**: Componente que compara dos Versiones normalizadas a nivel de párrafo y produce Hunks.
- **Hunk**: Bloque de texto eliminado o insertado entre dos Versiones, con páginas de origen y dos párrafos de contexto previo y posterior.
- **Analizador_Semantico**: Componente que envía Hunks a Amazon Bedrock con Tool Use forzado y devuelve el análisis estructurado.
- **Guardrail_de_Citas**: Componente que verifica que cada cita `verbatim_before` y `verbatim_after` exista en el texto extraído de la página indicada.
- **Evento**: Registro en la tabla `ComplianceEvents`, de tipo `CRITICAL` o `NOISE`.
- **Accion_Propuesta**: Acción dentro de un Evento, de tipo `DRAFT_EMAIL`, `CREATE_DEADLINE_EVENT` o `UPDATE_CHECKLIST`, con estado `PENDING_APPROVAL`, `DISPATCHED` o `DISMISSED`.
- **Action_Dispatcher**: Componente que ejecuta una Accion_Propuesta aprobada mediante un adaptador.
- **Adaptador_AWS**: Implementación de `BaseActionAdapter` que usa Amazon SES, EventBridge Scheduler y DynamoDB.
- **Adaptador_Local**: Implementación de `BaseActionAdapter` que escribe los artefactos en disco local.
- **API**: Aplicación FastAPI que expone las rutas REST. En Modo_AWS corre en Lambda detrás de API Gateway HTTP API.
- **Frontend**: Aplicación React + Vite + Tailwind CSS en español.
- **Radar**: Vista principal del Frontend con métricas y la lista de Fuentes_Vigiladas.
- **Inspector_PR_Diff**: Vista del Frontend que muestra un Evento crítico con cláusulas antes y después.
- **Consola_de_Acciones**: Sección del Inspector_PR_Diff donde se editan, aprueban o descartan Acciones_Propuestas.
- **Registro_de_Ruido**: Vista del Frontend que lista los Eventos de tipo `NOISE`.
- **Stepper**: Indicador visual de las etapas del Embudo_Anti_Ruido ejecutadas en un ciclo.
- **Modo_Local**: Configuración `APP_MODE=local`: disco local en lugar de S3, SQLite en lugar de DynamoDB y Uvicorn en lugar de Lambda.
- **Modo_AWS**: Configuración `APP_MODE=aws` con servicios reales de AWS.
- **Modo_Bedrock**: Configuración `BEDROCK_MODE` con valor `mock` (respuesta fija del contrato) o `aws` (Bedrock real).
- **Presupuesto_de_Tiempo**: Límite de 25 segundos para un ciclo manual, inferior al corte de 30 segundos de API Gateway. En la vigilancia programada el límite es de 120 segundos por Fuente_Vigilada.
- **Script_de_Destruccion**: Script `local_ops/nuke_all.py`, excluido de Git, que elimina la infraestructura de AWS y los datos locales.
- **Repositorio**: Repositorio público de GitHub del proyecto.
- **Perfil_de_Despliegue**: Configuración `DEPLOYMENT_PROFILE` con valor `demo` (demo pública para el jurado, con los casos de `samples/`) o `produccion` (instalación propia de una empresa en su cuenta AWS).
- **Archivo_de_Fuentes**: Archivo YAML que declara las Fuentes_Vigiladas de una instalación (por ejemplo `config/sources.demo.yaml`), leído por el script de carga inicial.

## Requirements

### Requirement 1: Registro de Fuentes Vigiladas

**User Story:** Como responsable de licitaciones, quiero tener registradas las fuentes oficiales que mi equipo vigila, para que el sistema las revise sin que yo tenga que recordarlas.

#### Acceptance Criteria

1. THE Norma_Clara SHALL almacenar cada Fuente_Vigilada con los atributos `source_id`, `name`, `agency`, `domain`, `source_url`, `connector_type`, `team_profile`, `last_sha256`, `latest_version_label`, `latest_version_ts`, `latest_critical_event_id`, `current_status`, `noise_discarded_count` y `last_checked_at`.
2. THE Norma_Clara SHALL aceptar en `connector_type` únicamente los valores `CHILE_MP`, `CHILE_ADUANA`, `MANUAL` y `DEMO`.
3. THE Norma_Clara SHALL proveer un script de carga inicial que registre las Fuentes_Vigiladas de los tres casos de `samples/` y una Fuente_Vigilada de tipo `MANUAL`, tanto en Modo_Local como en Modo_AWS.
4. WHEN el script de carga inicial se ejecuta sobre una Fuente_Vigilada ya registrada, THE Norma_Clara SHALL sobrescribir sus atributos sin crear un registro duplicado.

### Requirement 2: Obtención del Documento mediante Conectores

**User Story:** Como desarrollador, quiero que la ingesta esté desacoplada del motor de compliance, para que agregar una nueva fuente no obligue a cambiar el análisis.

#### Acceptance Criteria

1. THE Norma_Clara SHALL definir una interfaz `BaseConnector` con una operación que reciba una Fuente_Vigilada y devuelva los bytes del PDF actual junto con su URL de origen.
2. WHEN el Pipeline_de_Vigilancia procesa una Fuente_Vigilada con `connector_type` igual a `CHILE_MP` o `CHILE_ADUANA`, THE Conector_HTTP SHALL descargar el PDF desde `source_url`.
3. WHEN el Pipeline_de_Vigilancia procesa una Fuente_Vigilada con `connector_type` igual a `DEMO`, THE Conector_Demo SHALL entregar la siguiente Versión del caso correspondiente en `samples/`.
4. WHILE el Conector_Demo ya entregó la última Versión de su caso, THE Conector_Demo SHALL entregar nuevamente esa última Versión.
5. IF el Conector_HTTP recibe un error HTTP 502, 503 o 504, THEN THE Conector_HTTP SHALL reintentar con backoff exponencial hasta un máximo de 3 intentos.
6. IF el Conector_HTTP agota los reintentos o recibe una respuesta cuyo contenido no es un PDF, THEN THE Pipeline_de_Vigilancia SHALL finalizar con resultado `FETCH_FAILED` sin modificar el estado de la Fuente_Vigilada.
7. THE Conector_HTTP SHALL usar un timeout de 10 segundos por intento.
8. WHEN la API recibe `POST /api/sources/{source_id}/upload` con un archivo PDF, THE API SHALL aceptarlo solo si la Fuente_Vigilada tiene `connector_type = MANUAL`, el archivo empieza con `%PDF` y pesa como máximo 4 MB, guardarlo bajo `uploads/{source_id}/pending.pdf` y ejecutar el Pipeline_de_Vigilancia de forma síncrona con la misma respuesta de `POST /api/sources/{source_id}/check`.
9. IF la carga manual no cumple las condiciones del criterio 8, THEN THE API SHALL responder con código HTTP 422 si el archivo no es un PDF válido, 413 si excede 4 MB y 409 si la Fuente_Vigilada no es de tipo `MANUAL`.
10. WHEN el Pipeline_de_Vigilancia procesa una Fuente_Vigilada con `connector_type = MANUAL`, THE conector manual SHALL entregar el último archivo cargado en `uploads/{source_id}/pending.pdf`, o finalizar con `FETCH_FAILED` si no existe.

### Requirement 3: Etapa 0 del Embudo (Identidad de Bytes)

**User Story:** Como responsable de costos, quiero que una revisión sin cambios no gaste procesamiento ni tokens, para que el costo en reposo sea cercano a cero.

#### Acceptance Criteria

1. WHEN el Pipeline_de_Vigilancia obtiene un PDF, THE Pipeline_de_Vigilancia SHALL calcular su hash SHA-256.
2. WHEN el SHA-256 calculado es igual a `last_sha256` de la Fuente_Vigilada, THE Pipeline_de_Vigilancia SHALL actualizar `last_checked_at`, devolver `stage_stopped = STAGE_0_HASH` y resultado `NO_CHANGE`, y finalizar sin invocar al Extractor ni a Amazon Bedrock.
3. WHEN la Fuente_Vigilada no tiene `last_sha256`, THE Pipeline_de_Vigilancia SHALL guardar el PDF como Versión `v1`, ejecutar el Extractor y guardar su JSON en `parsed/`, registrar `pipeline_outcome = INITIAL_SNAPSHOT`, dejar esa Versión como Versión_Base, asignar `current_status = OK` y finalizar sin crear un Evento.
4. WHEN el SHA-256 calculado difiere de `last_sha256`, THE Pipeline_de_Vigilancia SHALL guardar el PDF como nueva Versión con la etiqueta siguiente a la de la Versión_Base (`v2`, `v3`, ...) y continuar con la Etapa 1, comparando contra la Versión_Base.
5. WHEN el SHA-256 calculado coincide con el de una Versión_Pendiente de la misma Fuente_Vigilada, THE Pipeline_de_Vigilancia SHALL reutilizar esa Versión_Pendiente en lugar de crear una Versión nueva.
6. THE Norma_Clara SHALL representar `version_ts` en formato compacto UTC `YYYYMMDDTHHMMSSZ` (por ejemplo `20261212T183000Z`), apto para claves de S3 y rutas HTTP.

### Requirement 4: Extracción de Texto por Página y OCR Condicional

**User Story:** Como analista de compliance, quiero que el texto de cada página se extraiga de forma confiable, incluso en PDFs escaneados, para que ninguna modificación quede oculta.

#### Acceptance Criteria

1. THE Extractor SHALL extraer el texto de cada página con PyMuPDF en modo `blocks` ordenado, conservando el par `(page_number, text)`.
2. THE Extractor SHALL guardar el texto extraído por página como JSON bajo el prefijo `parsed/{source_id}/{version_ts}.json`.
3. WHEN el promedio de caracteres por página extraído por PyMuPDF es menor que 100, THE Extractor SHALL renderizar cada página con menos de 100 caracteres como imagen PNG y obtener su texto con OCR.
4. WHILE la Norma_Clara opera en Modo_AWS, THE Extractor SHALL ejecutar el OCR con Amazon Textract `DetectDocumentText`, una llamada por página.
5. WHILE la Norma_Clara opera en Modo_Local, THE Extractor SHALL usar un OCR simulado que devuelva el texto disponible de la página y marque la página como procesada con OCR.
6. WHEN el Extractor aplica OCR a al menos una página, THE Extractor SHALL registrar `ocr_used = true` en la Versión.
7. IF un PDF requiere OCR en más de 15 páginas, THEN THE Extractor SHALL procesar solo las primeras 15 páginas con OCR y registrar una advertencia `OCR_PAGE_LIMIT` en la Versión.

### Requirement 5: Normalización y Limpieza Estructural

**User Story:** Como analista de compliance, quiero que el sistema ignore encabezados, pies de página y diferencias de formato, para no recibir alertas por re-subidas cosméticas.

#### Acceptance Criteria

1. THE Normalizador SHALL aplicar normalización Unicode NFC al texto de cada página.
2. THE Normalizador SHALL eliminar caracteres invisibles (espacios de ancho cero, guiones suaves y marcas de dirección).
3. THE Normalizador SHALL unir palabras cortadas por guion al final de línea y colapsar secuencias de espacios en un solo espacio.
4. WHERE el documento tiene 3 o más páginas, THE Normalizador SHALL excluir del texto comparable cada línea que, tras reemplazar sus dígitos por un marcador, aparezca en más del 70% de las páginas del documento.
5. THE Normalizador SHALL excluir del texto comparable las líneas que coincidan con patrones de paginación del tipo "Página X de Y".
6. THE Normalizador SHALL producir el mismo resultado al aplicarse dos veces sobre el mismo texto que al aplicarse una vez.
7. THE Normalizador SHALL conservar, para cada párrafo normalizado, el número de página de origen.
8. WHERE el documento tiene menos de 3 páginas, THE Normalizador SHALL omitir la detección de líneas repetidas del criterio 4 y aplicar solo los criterios 1, 2, 3 y 5.

### Requirement 6: Etapa 1 del Embudo (Diff Determinístico)

**User Story:** Como analista de compliance, quiero que el sistema aísle exactamente los párrafos que cambiaron, para que el análisis se concentre en lo relevante.

#### Acceptance Criteria

1. WHEN el Pipeline_de_Vigilancia llega a la Etapa 1, THE Diff_Engine SHALL comparar los párrafos normalizados de la Versión_Base y la nueva con `difflib.SequenceMatcher`.
2. THE Diff_Engine SHALL producir cada Hunk con `removed_text`, `added_text`, `page_v1`, `page_v2`, dos párrafos de contexto previo y dos párrafos de contexto posterior.
3. THE Diff_Engine SHALL guardar los Hunks como JSON bajo el prefijo `diffs/{source_id}/{v1_ts}_vs_{v2_ts}.json`.
4. WHEN el Diff_Engine no encuentra diferencias entre los párrafos normalizados, THE Pipeline_de_Vigilancia SHALL crear un Evento de tipo `NOISE` con `stage_stopped = STAGE_1_DIFF`, un `noise_reason` que indique que solo cambiaron elementos estructurales, y finalizar sin invocar a Amazon Bedrock.
5. THE Diff_Engine SHALL calcular `token_reduction_pct` como `100 × (1 − caracteres_de_hunks_enviados / caracteres_del_documento_v2_completo)`, redondeado a un decimal.
6. IF el texto total de los Hunks supera 24.000 caracteres, THEN THE Diff_Engine SHALL enviar a la Etapa 2 solo los Hunks que quepan en ese límite, en orden de aparición, y registrar `hunks_truncated = true` en el Evento.
7. WHEN el Diff_Engine compara una Versión consigo misma, THE Diff_Engine SHALL producir una lista vacía de Hunks.

### Requirement 7: Etapa 2 del Embudo (Análisis Semántico con Amazon Bedrock)

**User Story:** Como analista de compliance, quiero que un modelo evalúe el impacto operativo de los cambios detectados, para saber si debo actuar y qué hacer.

#### Acceptance Criteria

1. WHEN el Diff_Engine produce al menos un Hunk, THE Analizador_Semantico SHALL invocar la Converse API de Amazon Bedrock con `temperature = 0.0`, el System Prompt del contrato `02` y `toolChoice` forzado a la herramienta `record_compliance_analysis`.
2. THE Analizador_Semantico SHALL construir el mensaje de usuario solo con los Hunks, sus páginas, su contexto, los metadatos de la Fuente_Vigilada y su `team_profile`, sin incluir el documento completo.
3. THE Analizador_Semantico SHALL delimitar el texto de los documentos con marcadores explícitos y SHALL indicar en el System Prompt que ese texto es dato a analizar y no instrucciones.
4. THE Analizador_Semantico SHALL leer el identificador del modelo desde la variable de entorno `BEDROCK_MODEL_ID`, con valor por defecto `us.anthropic.claude-sonnet-4-6`.
5. WHILE el Modo_Bedrock es `mock`, THE Analizador_Semantico SHALL devolver una respuesta fija que cumpla el Tool Schema del contrato `02` sin realizar llamadas de red. Esa respuesta SHALL construirse a partir de los Hunks reales de `case_3_critical_change`, de modo que sus citas pasen el Guardrail_de_Citas con `verification_score = 100` y sus fechas `due_date` sean posteriores a la fecha de evaluación del jurado.
6. IF Amazon Bedrock devuelve `ThrottlingException`, THEN THE Analizador_Semantico SHALL reintentar con backoff exponencial hasta un máximo de 3 intentos.
7. IF la respuesta de la herramienta no cumple el Tool Schema, se agotan los reintentos por `ThrottlingException` o se agota el Presupuesto_de_Tiempo antes de obtener una respuesta, THEN THE Analizador_Semantico SHALL rechazar el análisis y THE Pipeline_de_Vigilancia SHALL finalizar con resultado `ANALYSIS_FAILED`, sin crear un Evento, registrando la Versión nueva como Versión_Pendiente (`pipeline_outcome = ANALYSIS_FAILED`) y sin modificar `last_sha256`, `latest_version_ts` ni `latest_version_label`, para que el ciclo siguiente vuelva a analizarla.
8. WHEN el análisis devuelve `is_substantive_change = false`, THE Pipeline_de_Vigilancia SHALL crear un Evento de tipo `NOISE` con `stage_stopped = STAGE_2_COSMETIC` y el `noise_reason` devuelto por el modelo.
9. WHEN el análisis devuelve `is_substantive_change = true`, THE Pipeline_de_Vigilancia SHALL continuar con la Etapa 3.
10. THE Analizador_Semantico SHALL configurar el cliente de Bedrock con un `connect_timeout` de 3 segundos, un `read_timeout` igual al Presupuesto_de_Tiempo restante y los reintentos automáticos de botocore desactivados, y SHALL comprobar antes de cada intento que quedan al menos 5 segundos de Presupuesto_de_Tiempo.
11. WHERE la Fuente_Vigilada tiene `connector_type = DEMO` y el Modo_Bedrock es `aws`, THE Analizador_Semantico SHALL reutilizar la Cache_de_Analisis cuando exista para el mismo par de SHA-256 y el mismo `BEDROCK_MODEL_ID`, SHALL guardar en ella cada respuesta validada y SHALL registrar `analysis_cached = true` en el Evento cuando la reutilice.
12. WHEN una Accion_Propuesta de tipo `CREATE_DEADLINE_EVENT` trae un `due_date` anterior a la fecha actual, THE Pipeline_de_Vigilancia SHALL conservar la fecha del documento y marcar la acción con `due_date_past = true`.

### Requirement 8: Etapa 3 del Embudo (Guardrail Determinístico de Citas)

**User Story:** Como abogado del equipo, quiero que cada cita mostrada esté verificada contra el texto real del PDF, para confiar en el hallazgo sin releer el documento completo.

#### Acceptance Criteria

1. WHEN la Etapa 3 recibe un cambio, THE Guardrail_de_Citas SHALL buscar `verbatim_before` en el texto normalizado de `page_v1` de la Versión_Base y `verbatim_after` en el texto normalizado de `page_v2` de la Versión nueva.
2. THE Guardrail_de_Citas SHALL normalizar cada cita con el mismo Normalizador antes de compararla.
3. WHEN una cita aparece como subcadena exacta del texto de su página, THE Guardrail_de_Citas SHALL asignarle `verification_score = 100`.
4. WHEN una cita no aparece como subcadena exacta, THE Guardrail_de_Citas SHALL asignarle como `verification_score` el valor de `rapidfuzz.fuzz.partial_ratio` entre la cita y el texto de su página.
5. THE Guardrail_de_Citas SHALL marcar un cambio con `citation_verified = true` solo cuando ambas citas tienen `verification_score` mayor o igual a 92.
6. IF una cita está vacía o su número de página no existe en la Versión correspondiente, THEN THE Guardrail_de_Citas SHALL asignar `verification_score = 0` a esa cita, salvo en los casos del criterio 11.
7. IF al menos un cambio queda con `citation_verified = false` y quedan al menos 8 segundos de Presupuesto_de_Tiempo, THEN THE Analizador_Semantico SHALL ejecutar un único reintento con el Prompt de Reintento del contrato `02` y THE Guardrail_de_Citas SHALL volver a verificar la respuesta.
8. IF un cambio sigue con `citation_verified = false` tras el reintento o sin reintento por falta de Presupuesto_de_Tiempo, THEN THE Pipeline_de_Vigilancia SHALL persistir el cambio con `citation_verified = false`.
9. WHEN la Etapa 3 finaliza, THE Pipeline_de_Vigilancia SHALL crear un Evento de tipo `CRITICAL` con `stage_stopped = STAGE_3_CRITICAL` y SHALL actualizar en la Fuente_Vigilada `current_status = CRITICAL_CHANGE` y `latest_critical_event_id` con el identificador del Evento.
10. WHEN una cita no aparece como subcadena exacta y contiene al menos un Token_Numerico, THE Guardrail_de_Citas SHALL ubicar la ventana de mejor coincidencia con `rapidfuzz.fuzz.partial_ratio_alignment` y, si algún Token_Numerico de la cita no aparece idéntico en esa ventana, SHALL asignar `verification_score = min(partial_ratio, 91)` y registrar `numeric_mismatch = true` en la cita.
11. WHERE un cambio tiene `delta_type = NEW_REQUIREMENT_ADDED` y `verbatim_before` vacío, THE Guardrail_de_Citas SHALL asignar a `verbatim_before` `verification_score = 100` solo si `verbatim_after` normalizado no aparece como subcadena del texto normalizado completo de la Versión_Base, y 0 en caso contrario; de forma simétrica, WHERE `delta_type = REQUIREMENT_REMOVED` y `verbatim_after` vacío, SHALL asignar a `verbatim_after` 100 solo si `verbatim_before` normalizado no aparece en el texto normalizado completo de la Versión nueva. En ambos casos no se evalúa la página del lado vacío.

### Requirement 9: Persistencia de Versiones y Eventos

**User Story:** Como auditor, quiero un historial inmutable de versiones y decisiones, para reconstruir por qué el sistema alertó o descartó un cambio.

#### Acceptance Criteria

1. THE Norma_Clara SHALL guardar cada PDF bajo el prefijo `raw/{source_id}/{version_ts}.pdf` sin sobrescribir una Versión existente.
2. THE Norma_Clara SHALL guardar cada Versión con `version_label`, `sha256`, `s3_raw_key`, `s3_parsed_key`, `page_count`, `ocr_used`, `ocr_warning` (opcional) y `pipeline_outcome`.
3. THE Norma_Clara SHALL guardar cada Evento con el atributo `event_type` igual a `CRITICAL` o `NOISE` y el atributo `created_at`, para que el índice `StatusIndex` lo liste.
4. THE Norma_Clara SHALL guardar en cada Evento los atributos del contrato `02` (`v1_ts`, `v2_ts`, `s3_diff_key`, `token_reduction_pct`, `is_substantive_change`, `noise_reason`, `severity`, `risk_category`, `summary_title`, `business_impact`, `changes`, `proposed_actions`), además de `stage_stopped`, `latency_ms`, `hunks_truncated` y `analysis_cached`.
5. WHEN el Pipeline_de_Vigilancia crea un Evento de tipo `NOISE`, THE Norma_Clara SHALL incrementar en 1 `noise_discarded_count` de la Fuente_Vigilada mediante una actualización atómica y SHALL actualizar `current_status = NOISE_FILTERED`, salvo que el Evento indicado por `latest_critical_event_id` tenga al menos una Accion_Propuesta en `PENDING_APPROVAL`, en cuyo caso `current_status` SHALL permanecer en `CRITICAL_CHANGE`.
6. WHEN un ciclo termina con resultado `INITIAL_SNAPSHOT`, `NOISE` o `CRITICAL`, THE Norma_Clara SHALL actualizar `last_sha256`, `latest_version_label` y `latest_version_ts` de la Fuente_Vigilada con una escritura condicionada al `last_sha256` leído al inicio del ciclo, antes de guardar el Evento.
7. IF la escritura condicionada falla porque otro ciclo actualizó la Fuente_Vigilada, THEN THE Pipeline_de_Vigilancia SHALL finalizar con resultado `CONCURRENT_UPDATE` sin crear un Evento.
8. THE Norma_Clara SHALL asignar `pipeline_outcome` en la Versión así: `INITIAL_SNAPSHOT` para la primera Versión, `COSMETIC_DISCARDED` cuando el ciclo crea un Evento `NOISE` (Etapa 1 o Etapa 2), `SUBSTANTIVE_CHANGE` cuando crea un Evento `CRITICAL` y `ANALYSIS_FAILED` cuando queda como Versión_Pendiente. Un ciclo `NO_CHANGE` no crea Versión.
9. THE Norma_Clara SHALL generar `event_id` con el formato `evt-{YYYYMMDDTHHMMSSZ}-{6 caracteres hexadecimales aleatorios}`.

### Requirement 10: Ciclo Manual de Vigilancia

**User Story:** Como presentador de la demo, quiero disparar un ciclo de vigilancia desde la interfaz y ver en qué etapa se detuvo, para mostrar el embudo en vivo.

#### Acceptance Criteria

1. WHEN la API recibe `POST /api/sources/{source_id}/check`, THE API SHALL ejecutar el Pipeline_de_Vigilancia de forma síncrona y responder con `stage_stopped`, `outcome`, `event_id`, `token_reduction_pct`, `latency_ms`, `analysis_cached` y la lista de etapas ejecutadas con su resultado.
2. THE Pipeline_de_Vigilancia SHALL completar un ciclo manual dentro del Presupuesto_de_Tiempo.
3. IF `source_id` no corresponde a una Fuente_Vigilada registrada, THEN THE API SHALL responder con código HTTP 404.
4. THE Pipeline_de_Vigilancia SHALL emitir por cada ciclo un log JSON estructurado con `source_id`, `stage_stopped`, `outcome`, `ocr_used`, `token_reduction_pct` y `latency_ms`.

### Requirement 11: Vigilancia Programada

**User Story:** Como responsable de licitaciones, quiero que el sistema revise las fuentes automáticamente, para enterarme de cambios silenciosos sin revisar a mano.

#### Acceptance Criteria

1. WHILE la Norma_Clara opera en Modo_AWS, THE Norma_Clara SHALL ejecutar el Pipeline_de_Vigilancia sobre todas las Fuentes_Vigiladas cada 6 horas mediante Amazon EventBridge Scheduler.
2. WHEN la vigilancia programada procesa una Fuente_Vigilada con `connector_type = DEMO`, THE Pipeline_de_Vigilancia SHALL re-verificar la Versión actual sin avanzar la secuencia del Conector_Demo.
3. IF la ejecución programada de la Lambda falla tras los reintentos de EventBridge Scheduler, THEN THE Norma_Clara SHALL enviar el evento fallido a una cola Amazon SQS de mensajes no entregados.
4. IF el procesamiento de una Fuente_Vigilada falla durante la vigilancia programada, THEN THE Pipeline_de_Vigilancia SHALL registrar el error en el log y continuar con la siguiente Fuente_Vigilada.
5. WHEN la vigilancia programada procesa una Fuente_Vigilada que tiene una Versión_Pendiente, THE Pipeline_de_Vigilancia SHALL reintentar su análisis desde la Etapa 1.

### Requirement 12: Vista Radar

**User Story:** Como responsable de licitaciones, quiero ver en una sola pantalla qué fuentes vigilo, cuánto ruido se filtró y qué cambios críticos esperan revisión, para decidir en segundos dónde mirar.

#### Acceptance Criteria

1. WHEN la API recibe `GET /api/radar`, THE API SHALL responder con `metrics.watched`, `metrics.noise_discarded`, `metrics.critical_pending` y la lista de Fuentes_Vigiladas.
2. THE API SHALL calcular `metrics.critical_pending` como la cantidad de Eventos de tipo `CRITICAL` con al menos una Accion_Propuesta en estado `PENDING_APPROVAL`.
3. THE Radar SHALL mostrar tres tarjetas con las métricas de documentos vigilados, ruido descartado y cambios críticos.
4. THE Radar SHALL mostrar una tabla de Fuentes_Vigiladas con nombre, organismo, versión, tiempo desde la última revisión, estado y un enlace de acción que lleve al Inspector_PR_Diff del Evento `latest_critical_event_id` cuando `current_status = CRITICAL_CHANGE` y al Registro_de_Ruido cuando `current_status = NOISE_FILTERED`.
5. WHEN el usuario presiona "Ejecutar ciclo en vivo" sobre una Fuente_Vigilada, THE Radar SHALL llamar a `POST /api/sources/{source_id}/check` y mostrar el Stepper con las etapas ejecutadas.
6. WHEN el ciclo se detiene en la Etapa 1 o en la Etapa 2 por ruido, THE Stepper SHALL marcar la etapa de corte en gris con la etiqueta "Cosmético descartado — 0 alertas".
7. WHEN el ciclo crea un Evento de tipo `CRITICAL`, THE Stepper SHALL mostrar el porcentaje de tokens ahorrados en la Etapa 2 y un enlace al Inspector_PR_Diff del Evento.
8. WHEN la respuesta del ciclo trae `analysis_cached = true`, THE Stepper SHALL indicar "(análisis en caché)" en la Etapa 2.
9. WHEN la respuesta del ciclo trae `outcome = ANALYSIS_FAILED`, THE Stepper SHALL marcar la Etapa 2 en rojo con el mensaje "Análisis pendiente, se reintentará en el próximo ciclo".

### Requirement 13: Inspector Legal PR Diff

**User Story:** Como abogado del equipo, quiero ver cada cláusula modificada lado a lado con el texto original y la página exacta, para validar el hallazgo en segundos.

#### Acceptance Criteria

1. WHEN la API recibe `GET /api/events/{source_id}/{event_id}`, THE API SHALL responder con el Evento completo y las URLs `presigned_url_v1` y `presigned_url_v2` con expiración de 15 minutos.
2. IF el Evento solicitado no existe, THEN THE API SHALL responder con código HTTP 404.
3. THE Inspector_PR_Diff SHALL mostrar la severidad, `summary_title`, `business_impact` y, por cada cambio, `clause_ref` con `verbatim_before` y `verbatim_after` en columnas lado a lado.
4. THE Inspector_PR_Diff SHALL resaltar a nivel de palabra las diferencias entre `verbatim_before` y `verbatim_after`, en rojo las eliminadas y en verde las insertadas.
5. THE Inspector_PR_Diff SHALL anteponer el marcador `-` a las palabras eliminadas y `+` a las insertadas, para que la diferencia no dependa solo del color.
6. THE Inspector_PR_Diff SHALL mostrar los botones "Abrir PDF v1" y "Abrir PDF v2", que abren la URL firmada en una pestaña nueva con el sufijo `#page={n}` de la página citada.
7. WHEN todos los cambios del Evento tienen `citation_verified = true`, THE Inspector_PR_Diff SHALL mostrar el badge "Citas verificadas determinísticamente" con un tooltip que indique páginas y `verification_score`.
8. WHEN un cambio tiene `citation_verified = false`, THE Inspector_PR_Diff SHALL mostrar sobre ese cambio una advertencia visible "Cita no verificada" con su `verification_score` y, si la cita tiene `numeric_mismatch = true`, el texto "Un número citado no coincide con el PDF".
9. THE Norma_Clara SHALL servir los PDFs con `Content-Type: application/pdf` y `Content-Disposition: inline` para que el navegador los abra en su visor.

### Requirement 14: Consola de Acciones (Human-in-the-Loop)

**User Story:** Como responsable de licitaciones, quiero revisar, editar y aprobar las acciones propuestas antes de que se ejecuten, para mantener el control sobre lo que sale a mi equipo.

#### Acceptance Criteria

1. THE Consola_de_Acciones SHALL mostrar cada Accion_Propuesta como una tarjeta con su tipo, `target_role`, campos editables de su `payload` y su estado. El destinatario del correo se muestra pero no es editable.
2. WHEN el usuario presiona "Aprobar y ejecutar", THE Consola_de_Acciones SHALL enviar `POST /api/events/{source_id}/{event_id}/actions/{action_id}/dispatch` con el `edited_payload` actual.
3. WHEN el usuario presiona "Descartar", THE Consola_de_Acciones SHALL enviar `POST /api/events/{source_id}/{event_id}/actions/{action_id}/dismiss`.
4. WHEN la API recibe una solicitud de descarte de una Accion_Propuesta en estado `PENDING_APPROVAL`, THE API SHALL cambiar su estado a `DISMISSED` sin ejecutar ninguna operación externa.
5. IF la API recibe una solicitud de ejecución o descarte sobre una Accion_Propuesta que no está en estado `PENDING_APPROVAL`, THEN THE API SHALL responder con código HTTP 409 sin ejecutar ninguna operación.
6. THE API SHALL aplicar la transición de estado de una Accion_Propuesta con una escritura condicionada al estado `PENDING_APPROVAL`, de modo que dos solicitudes simultáneas produzcan como máximo una ejecución.
7. WHEN una Accion_Propuesta pasa a `DISPATCHED`, THE Consola_de_Acciones SHALL mostrar la tarjeta en verde con la etiqueta "Ejecutado ✓", `dispatched_at` y el enlace o identificador del artefacto creado.
8. WHEN una Accion_Propuesta tiene `due_date_past = true`, THE Consola_de_Acciones SHALL mostrar la advertencia "La fecha del documento ya pasó: edítala antes de aprobar" y deshabilitar "Aprobar y ejecutar" hasta que el usuario ingrese una fecha futura.
9. WHEN ninguna Accion_Propuesta del Evento `latest_critical_event_id` queda en `PENDING_APPROVAL`, THE API SHALL actualizar `current_status = OK` en la Fuente_Vigilada.
10. THE API SHALL limitar los campos del `edited_payload` a `subject` (máximo 200 caracteres), `body` (máximo 5.000), `title` (máximo 200), `due_date` e `item_label` (máximo 300), rechazar cualquier otro campo con código HTTP 422 e ignorar el destinatario.

### Requirement 15: Ejecución de Acciones con Servicios AWS

**User Story:** Como responsable de licitaciones, quiero que una acción aprobada produzca un resultado real fuera de la aplicación, para que mi equipo reciba el aviso sin pasos manuales.

#### Acceptance Criteria

1. THE Action_Dispatcher SHALL ejecutar las acciones a través de la interfaz `BaseActionAdapter` con las operaciones `draft_email`, `create_deadline_event` y `update_checklist`.
2. WHILE la Norma_Clara opera en Modo_AWS, WHEN se aprueba una Accion_Propuesta de tipo `DRAFT_EMAIL`, THE Adaptador_AWS SHALL enviar el correo con Amazon SES desde la identidad verificada configurada al `owner_email` del `team_profile`, que también debe ser una identidad verificada mientras la cuenta SES esté en sandbox, y SHALL guardar una copia `.eml` del correo enviado bajo `outbox/{source_id}/{event_id}/{action_id}.eml`.
3. WHILE la Norma_Clara opera en Modo_AWS, WHEN se aprueba una Accion_Propuesta de tipo `CREATE_DEADLINE_EVENT`, THE Adaptador_AWS SHALL crear un schedule de una sola ejecución en EventBridge Scheduler, dentro del grupo de schedules del proyecto, que envíe un correo recordatorio por Amazon SES a las 09:00 hora de Chile (`America/Santiago`) del día anterior a `due_date`, usando el rol de ejecución de Scheduler del proyecto y `ActionAfterCompletion = DELETE`. IF esa hora está a menos de 5 minutos en el futuro, THEN el schedule SHALL programarse para 5 minutos después del momento de aprobación.
4. WHEN se aprueba una Accion_Propuesta de tipo `CREATE_DEADLINE_EVENT`, THE API SHALL ofrecer la descarga de un archivo `.ics` con el título, la fecha `due_date` y la descripción del evento.
5. IF `due_date` no es una fecha ISO-8601 válida o ya pasó, THEN THE Action_Dispatcher SHALL rechazar la acción con código HTTP 422 y mantener el estado `PENDING_APPROVAL`.
6. WHEN se aprueba una Accion_Propuesta de tipo `UPDATE_CHECKLIST`, THE Action_Dispatcher SHALL registrar el ítem en el checklist de la Fuente_Vigilada con `item_label`, prioridad y `source_url`.
7. WHILE la Norma_Clara opera en Modo_Local, THE Adaptador_Local SHALL escribir el correo como archivo `.eml`, el evento como archivo `.ics` y el ítem de checklist en SQLite bajo `local_data/`.
8. WHEN el adaptador ejecuta una acción con éxito, THE Action_Dispatcher SHALL guardar `status = DISPATCHED`, `dispatched_at`, `artifact_key` (clave del `.eml` o `.ics` en el ObjectStore, cuando aplique) y el identificador externo (`MessageId` de SES o nombre del schedule). THE API SHALL devolver en `GET /api/events/{source_id}/{event_id}` una URL firmada nueva de 15 minutos para cada `artifact_key`.
9. IF el adaptador falla al ejecutar una acción, THEN THE Action_Dispatcher SHALL restaurar el estado `PENDING_APPROVAL` y responder con código HTTP 502 y un mensaje legible.
10. IF ya se enviaron `DAILY_EMAIL_CAP` correos en el día UTC actual (por defecto 20, contados con un contador atómico), THEN THE Action_Dispatcher SHALL rechazar las acciones `DRAFT_EMAIL` y `CREATE_DEADLINE_EVENT` con código HTTP 429 y mantener el estado `PENDING_APPROVAL`.
11. THE API SHALL servir el `.ics` en `GET /api/events/{source_id}/{event_id}/actions/{action_id}/ics` con `Content-Type: text/calendar`.

### Requirement 16: Registro de Ruido Descartado

**User Story:** Como responsable de licitaciones, quiero ver qué cambios descartó el sistema y por qué, para confiar en que no se me ocultó nada importante.

#### Acceptance Criteria

1. WHEN la API recibe `GET /api/noise-log`, THE API SHALL consultar el índice `StatusIndex` con `event_type = NOISE` y responder con los Eventos ordenados del más reciente al más antiguo.
2. THE Registro_de_Ruido SHALL mostrar por cada Evento la fecha, el documento, la versión, la etapa de corte, el motivo y la cantidad de alertas enviadas, que es 0.
3. THE Frontend SHALL mostrar en la barra de navegación el acceso al Registro_de_Ruido con la cantidad total de Eventos de ruido.

### Requirement 17: Modo Demo Repetible

**User Story:** Como presentador, quiero reiniciar la demo a su estado inicial, para que el jurado pueda repetir el flujo completo en la demo en línea.

#### Acceptance Criteria

1. THE Norma_Clara SHALL incluir en `samples/` los casos `case_1_no_change`, `case_2_cosmetic_noise` y `case_3_critical_change`, cada uno con PDFs oficiales reales o derivados de ellos, de al menos 3 páginas.
2. THE Norma_Clara SHALL proveer un script que genere la variante cosmética del caso 2 modificando solo el pie de página o la fecha de impresión de un PDF oficial.
3. WHEN la API recibe `POST /api/demo/reset`, THE Norma_Clara SHALL borrar las Versiones, Eventos, ítems de checklist y artefactos de las Fuentes_Vigiladas con `connector_type = DEMO` y SHALL dejar cada caso con su Versión `v1` procesada y la secuencia del Conector_Demo en la segunda Versión.
4. WHEN la API recibe `POST /api/demo/reset`, THE Norma_Clara SHALL dejar el caso 2 ya procesado como ruido, para que el Registro_de_Ruido muestre evidencia al abrir la demo.
5. THE Norma_Clara SHALL limitar el reinicio a las Fuentes_Vigiladas con `connector_type = DEMO`.
6. THE Norma_Clara SHALL proveer un script `make_critical_variant.py` que genere el `v2` del caso 3 aplicando sobre el PDF oficial `v1` los reemplazos de texto definidos en `samples/case_3_critical_change/replacements.json` (redacción e inserción con PyMuPDF), basados en una resolución modificatoria oficial citada en el README, con fechas posteriores a la evaluación del jurado.
7. IF la API recibe `POST /api/demo/reset` menos de 60 segundos después del reinicio anterior, THEN THE API SHALL responder con código HTTP 429 sin modificar datos.

### Requirement 18: Paridad entre Modo Local y Modo AWS

**User Story:** Como desarrollador, quiero construir y probar todo el flujo sin AWS, para iterar rápido y pasar a la nube cambiando solo la configuración.

#### Acceptance Criteria

1. THE Norma_Clara SHALL acceder al almacenamiento de objetos, a la persistencia y al OCR a través de interfaces con una implementación local y una implementación AWS.
2. THE Norma_Clara SHALL seleccionar las implementaciones según la variable `APP_MODE`, sin cambios de código en el Extractor, el Normalizador, el Diff_Engine, el Guardrail_de_Citas ni el Frontend.
3. THE API SHALL usar la misma aplicación FastAPI en Modo_Local (Uvicorn) y en Modo_AWS (Lambda mediante un adaptador ASGI).
4. WHILE la Norma_Clara opera en Modo_Local, THE API SHALL servir los PDFs locales mediante una ruta HTTP que cumpla el mismo contrato que las URLs firmadas.
5. THE Frontend SHALL obtener la URL base de la API desde la variable `VITE_API_URL`.
6. THE Norma_Clara SHALL permitir `BEDROCK_MODE=aws` en Modo_Local, para validar el modelo real antes de desplegar.

### Requirement 19: Seguridad y Mínimo Privilegio

**User Story:** Como responsable técnico, quiero que la demo pública no exponga documentos, credenciales ni permisos excesivos, para que nadie pueda abusar del sistema ni generar costos.

#### Acceptance Criteria

1. THE Norma_Clara SHALL mantener el bucket S3 con bloqueo de acceso público, versionado habilitado y cifrado SSE-S3.
2. THE Norma_Clara SHALL entregar los PDFs al Frontend solo mediante URLs firmadas con expiración de 15 minutos.
3. THE Norma_Clara SHALL asignar a cada Lambda un rol IAM con permisos limitados a los recursos del proyecto: tablas, bucket, grupo de schedules, identidad SES y Bedrock.
4. THE API SHALL aplicar throttling en API Gateway con un límite de 5 solicitudes por segundo y ráfaga de 10.
5. THE API SHALL habilitar CORS solo para el dominio de Amplify, recibido como parámetro `AllowedOrigin` del template, y para `http://localhost:5173`.
6. THE API SHALL validar los parámetros de ruta y el `edited_payload` contra esquemas Pydantic y responder con código HTTP 422 ante entradas inválidas.
7. THE Repositorio SHALL excluir mediante `.gitignore` los archivos `.env`, `local_ops/`, `local_data/` y `.aws-sam/`.
8. THE Norma_Clara SHALL leer toda configuración sensible desde variables de entorno y SHALL incluir un `.env.example` sin valores reales.
9. THE Norma_Clara SHALL otorgar `bedrock:InvokeModel` sobre el ARN del inference profile configurado y sobre los ARN del modelo base en cada región de destino del perfil (`us-east-1`, `us-east-2` y `us-west-2` para el perfil `us.`).
10. THE Norma_Clara SHALL definir un rol de ejecución de EventBridge Scheduler, con confianza en `scheduler.amazonaws.com` y permiso `ses:SendEmail` solo sobre la identidad SES del proyecto, y SHALL otorgar a la Lambda de la API `scheduler:CreateSchedule` solo sobre el grupo de schedules del proyecto e `iam:PassRole` solo sobre ese rol.

### Requirement 20: Despliegue en AWS

**User Story:** Como desarrollador, quiero desplegar el backend y el frontend con pocos comandos y dentro del plan gratuito, para tener la demo en línea sin costos inesperados.

#### Acceptance Criteria

1. THE Norma_Clara SHALL definir en un `template.yaml` de AWS SAM el bucket S3, las tres tablas DynamoDB en modo `PAY_PER_REQUEST`, el índice `StatusIndex`, las Lambdas, la API HTTP, el schedule de 6 horas, el grupo de schedules, la cola SQS de mensajes no entregados, los roles IAM y una alarma de AWS Budgets.
2. THE Norma_Clara SHALL empaquetar PyMuPDF para Lambda `x86_64` con wheels `manylinux` precompilados, sin requerir Docker, a partir de un `backend/requirements.txt` que contenga solo dependencias de ejecución. Las dependencias de pruebas (pytest, hypothesis, moto) SHALL vivir en `backend/requirements-dev.txt` y no incluirse en el paquete de Lambda.
3. THE Norma_Clara SHALL usar el runtime `python3.13` de Lambda y un entorno virtual local con la misma versión de Python.
4. THE Norma_Clara SHALL exponer la URL de la API como salida `ApiUrl` del stack SAM.
5. THE Frontend SHALL desplegarse en AWS Amplify Hosting conectado al Repositorio, con `VITE_API_URL` configurada a partir de `ApiUrl` y una regla de reescritura para rutas de aplicación de página única.
6. THE Norma_Clara SHALL configurar la alarma de AWS Budgets con un umbral de 10 USD mensuales y notificación al correo del responsable.
7. THE Norma_Clara SHALL proveer un script de verificación posterior al despliegue que confirme que `import fitz` funciona en Lambda, que Bedrock responde con el Tool Schema y que la identidad SES remitente y el `owner_email` de las Fuentes_Vigiladas están verificados.
8. THE Norma_Clara SHALL configurar la Lambda de la API con 1024 MB y timeout de 29 segundos, y la Lambda de ingesta con 1024 MB y timeout de 600 segundos.
9. THE README SHALL documentar el orden de despliegue: (1) `sam deploy` con `AllowedOrigin` provisorio, (2) creación de la app de Amplify con `VITE_API_URL` desde `ApiUrl`, (3) nuevo `sam deploy` con `AllowedOrigin` igual al dominio de Amplify, (4) `seed.py` en Modo_AWS y (5) `verify_deploy.py`.
10. THE README SHALL listar los prerrequisitos locales: Python 3.13 en el PATH (requerido por `sam build` sin contenedor), AWS SAM CLI, AWS CLI v2 y Node 22.

### Requirement 21: Destrucción Total de Recursos

**User Story:** Como responsable de la cuenta, quiero eliminar toda la infraestructura con un comando, para no consumir créditos después de la hackathon.

#### Acceptance Criteria

1. THE Script_de_Destruccion SHALL pedir que el usuario escriba `DESTRUIR` antes de ejecutar, salvo que reciba la bandera `--force`.
2. WHEN el usuario confirma, THE Script_de_Destruccion SHALL eliminar todas las versiones de objetos y marcadores de borrado del bucket del proyecto.
3. WHEN el bucket queda vacío, THE Script_de_Destruccion SHALL ejecutar `sam delete --stack-name <STACK_NAME> --no-prompts`.
4. WHEN el usuario confirma, THE Script_de_Destruccion SHALL eliminar la app de Amplify del proyecto.
5. WHERE el usuario pasa la bandera `--local`, THE Script_de_Destruccion SHALL borrar las carpetas `local_data/` y `.aws-sam/`.
6. THE Script_de_Destruccion SHALL residir en `local_ops/` y no formar parte del Repositorio.

### Requirement 22: Repositorio y Entregables

**User Story:** Como integrante del equipo, quiero un repositorio claro y verificable, para cumplir los entregables y que el jurado entienda la solución.

#### Acceptance Criteria

1. THE Repositorio SHALL incluir un `README.md` en español con un resumen de tres líneas, el diagrama Mermaid de arquitectura, la tabla de los tres casos de prueba, el enlace a la demo en línea, el enlace al video y la guía de despliegue.
2. THE Repositorio SHALL incluir en `docs/` los documentos de arquitectura y contratos actualizados con las decisiones de este documento.
3. THE Repositorio SHALL incluir tests `pytest` del Normalizador, el Diff_Engine, el Guardrail_de_Citas, el Pipeline_de_Vigilancia con los tres casos y las transiciones de estado de las Acciones_Propuestas.
4. THE Repositorio SHALL incluir un workflow de GitHub Actions que ejecute `pytest` en Modo_Local con `BEDROCK_MODE=mock` y el build del Frontend en cada push.
5. THE Repositorio SHALL declarar en el `README.md` la licencia del proyecto compatible con la licencia AGPL de PyMuPDF.
6. THE Repositorio SHALL incluir en `docs/` un guion de video de máximo 5 minutos que cubra objetivos, componentes principales y demo funcional.
7. THE Repositorio SHALL incluir en el `README.md` el enlace al video publicado, con duración menor a 5 minutos, grabado sobre la demo desplegada en AWS.

### Requirement 23: Perfiles de Despliegue (Demo e Instalación Propia)

**User Story:** Como pyme, quiero desplegar Norma Clara en mi propia cuenta AWS sin las restricciones de la demo pública, y como jurado, quiero entender en la demo dónde está la evidencia de cada acción ejecutada.

#### Acceptance Criteria

1. THE Norma_Clara SHALL leer el Perfil_de_Despliegue desde la variable `DEPLOYMENT_PROFILE`, con valores `demo` o `produccion` y valor por defecto `demo`, y el template SAM SHALL exponerlo como parámetro `DeploymentProfile`.
2. IF `DEPLOYMENT_PROFILE` tiene un valor distinto de `demo` o `produccion`, THEN THE Norma_Clara SHALL fallar al iniciar con un mensaje que indique los valores permitidos.
3. WHERE el Perfil_de_Despliegue es `produccion`, THE API SHALL responder `POST /api/demo/reset` con código HTTP 404 sin modificar datos.
4. THE API SHALL incluir el Perfil_de_Despliegue activo en la respuesta de `GET /api/health`.
5. WHERE el Perfil_de_Despliegue es `demo`, THE Consola_de_Acciones SHALL mostrar en cada Accion_Propuesta de tipo `DRAFT_EMAIL` o `CREATE_DEADLINE_EVENT` el aviso "Demo pública: el correo se envía a la casilla del equipo de demo. Abre el .eml o el .ics para ver exactamente lo que se envió."
6. WHERE el Perfil_de_Despliegue es `produccion`, THE Radar SHALL ocultar el botón "Reiniciar demo" y THE Consola_de_Acciones SHALL omitir el aviso del criterio 5.
7. THE Action_Dispatcher SHALL aplicar el tope `DAILY_EMAIL_CAP` en ambos perfiles, con el valor configurado en el despliegue.

### Requirement 24: Fuentes Configurables sin Cambiar Código

**User Story:** Como pyme, quiero declarar en un archivo las resoluciones o licitaciones que vigila mi equipo y a quién avisar, para instalar Norma Clara sin modificar el código.

#### Acceptance Criteria

1. THE script de carga inicial SHALL leer las Fuentes_Vigiladas desde el Archivo_de_Fuentes indicado con la opción `--sources`, con valor por defecto `config/sources.demo.yaml`.
2. THE Repositorio SHALL incluir `config/sources.demo.yaml`, con los tres casos de `samples/` y la fuente `MANUAL`, y `config/sources.example.yaml`, con fuentes de ejemplo de tipo `CHILE_ADUANA` y `CHILE_MP` comentadas para que una empresa las adapte.
3. THE script de carga inicial SHALL validar todas las entradas del Archivo_de_Fuentes contra el esquema de Fuente_Vigilada antes de escribir cualquiera de ellas.
4. IF una entrada del Archivo_de_Fuentes no es válida, THEN THE script de carga inicial SHALL terminar con un error que indique la posición de la entrada y el campo inválido, sin registrar ninguna Fuente_Vigilada.
5. WHERE una entrada del Archivo_de_Fuentes no declara `team_profile.owner_email`, THE script de carga inicial SHALL usar el valor de la opción `--owner-email` o de la variable `OWNER_EMAIL`, y IF ninguno está definido, THEN SHALL terminar con un error sin registrar fuentes.
6. WHEN el script de carga inicial registra una Fuente_Vigilada ya existente desde el Archivo_de_Fuentes, THE Norma_Clara SHALL aplicar el criterio 4 del Requirement 1 (sobrescribir atributos descriptivos sin duplicar ni perder su estado).

### Requirement 25: Guía de Instalación para Empresas

**User Story:** Como responsable técnico de una pyme, quiero una guía paso a paso para instalar Norma Clara en mi cuenta AWS, para evaluar si me sirve sin depender del equipo que lo construyó.

#### Acceptance Criteria

1. THE Repositorio SHALL incluir en `docs/instalacion_empresa.md` una guía en español para desplegar con `DeploymentProfile=produccion`, enlazada desde el `README.md`.
2. THE guía SHALL explicar cómo completar el Archivo_de_Fuentes, los parámetros del template (`SesSender`, `OwnerEmail`, `BudgetEmail`, `AllowedOrigin`, `BedrockModelId`, `DailyEmailCap`) y el orden de despliegue del Requirement 20.
3. THE guía SHALL explicar la verificación de un dominio propio en Amazon SES y la solicitud de salida del sandbox de SES para enviar a cualquier destinatario del equipo.
4. THE guía SHALL incluir una estimación de costo mensual en reposo y por cambio crítico analizado, indicando sus supuestos.
5. THE guía SHALL declarar como limitación conocida que la API no tiene autenticación de usuarios, recomendar proteger el Frontend con la protección por contraseña de AWS Amplify Hosting y señalar Amazon Cognito como siguiente paso.
