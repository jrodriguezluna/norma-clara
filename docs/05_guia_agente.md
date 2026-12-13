# 05. Guía Maestra para el Agente de Código (`AGENTS.md`)

> **Actualización (spec `.kiro/specs/norma-clara`)**: los cuatro cabos sueltos quedaron resueltos así: (1) toolkit → acciones con SES + EventBridge Scheduler + DynamoDB; (2) PyMuPDF validado con PDFs reales de Aduanas usando `get_text("blocks", sort=True)`; (3) nombre **Norma Clara**; (4) sin Docker: PyMuPDF se empaqueta con wheels `manylinux` (`backend/scripts/package_lambda.py`), no con `sam build --use-container`. El modo `ollama` quedó fuera de alcance.


> **Instrucción directa para el agente:** Lee este archivo junto con `01_arquitectura_aws.md`, `02_contratos_datos_y_prompts.md`, `03_ux_ui_y_puntos_wow.md` y `04_datos_reales_y_guion_demo.md` antes de escribir código. Tu objetivo en esta fase es **construir y dejar funcionando el 100% del flujo en modo offline (`APP_MODE=local`)** y esperar confirmación del usuario antes de conectar o desplegar cualquier servicio en AWS.

---

## 1. Reglas de Ejecución y Pausa antes de AWS

1. **Fase 1 (Ahora — 100% Offline):** Construye todo el núcleo Python, los adaptadores locales, la API FastAPI, el frontend Vite y los tests en `pytest`. **No ejecutes comandos de `aws`, `sam deploy` ni pidas credenciales de AWS todavía.**
2. **Validación antes de avanzar:** Al terminar la Fase 1, avisa al usuario que todo corre en local y presenta el checklist de los 4 cabos sueltos (Sección 2) para confirmar si ya están resueltos antes de pasar a AWS.
3. **Arquitectura desacoplada (`APP_MODE=local` vs `APP_MODE=aws`):** El motor de compliance (`extractor.py`, `diff_engine.py`, `citation_guardrail.py`) y el frontend **nunca** deben cambiar de código al pasar a AWS; solo cambian los adaptadores.
4. **Prohibido usar LocalStack:** No configures Docker ni LocalStack para emular S3, DynamoDB o API Gateway. Usa disco local + SQLite + FastAPI.
5. **Cero alucinaciones y cero "slop de IA":** Toda cita pasa por el guardrail determinístico (`>= 92` en `rapidfuzz`). La UI es sobria tipo **GitHub Pull Request + Linear** (prohibido chats genéricos morados).

---

## 2. Los 4 Cabos Sueltos a Recordar y Validar con el Usuario

Antes de pasar a la fase de AWS, el agente debe verificar con el usuario estos 4 puntos críticos:

- [ ] **1. Identificar el "nuevo toolkit de integración" del Reto 5:** Confirmar qué herramienta exacta pide la hackathon (servidor MCP, SDK del evento, integraciones de Kiro o conectores OAuth con Google/Slack/GitHub). Verificar si requiere OAuth/tokens antes del último día.
- [ ] **2. Validar `PyMuPDF` con PDFs reales de Chile:** Probar la extracción en local con 2 o 3 PDFs oficiales reales (`v1` y `v2` de Mercado Público o Aduanas).
  - *Alerta técnica:* Muchos documentos legales tienen **dos columnas o tablas comparativas**. Si `page.get_text("text")` mezcla columnas y rompe el `diff`, cambiar a `page.get_text("blocks", sort=True)` o `page.find_tables()`.
- [ ] **3. Definir un nombre sobrio para el proyecto:** Evitar clichés de IA (*ComplianceAI*, *NormaGPT*). Usar un nombre corto, técnico y recordable para el repo, README e interfaz (ej. *Clausula*, *Vigia*, *Diffo*, *Trazalegal*, *SilencioZero*).
- [ ] **4. Empaquetado de binarios C de `PyMuPDF` (`fitz`) en AWS Lambda:** `PyMuPDF` usa binarios compilados en C. Nunca subir un ZIP armado desde el entorno local; al desplegar en AWS, compilar siempre con `sam build --use-container` (o una Lambda Layer compilada para `x86_64` / `arm64` en Amazon Linux).

---

## 3. Estrategia de Desarrollo 85% Offline (`APP_MODE=local`)

Implementar todos los servicios detrás de interfaces simples:

| Componente AWS | Equivalente 100% Offline | Implementación Exacta en Local |
| :--- | :--- | :--- |
| **Ingesta + Filtro 0 (`SHA-256`)** | Python puro leyendo `./samples/` | Lee PDFs locales reales simulando `v1`, `v1.1` (ruido) y `v2` (crítico). |
| **Filtro 1 (Diff) + Filtro 3 (Guardrail)** | Python puro (`PyMuPDF` + `difflib` + `rapidfuzz`) | **Idéntico a producción.** Se desarrolla y valida con `pytest`. |
| **Amazon S3 (Versioning)** | Carpeta local `./local_data/s3/` | Mismo contrato (`put_object`, `get_object`, URL local para abrir el PDF en el navegador). |
| **Amazon DynamoDB** | SQLite (`./local_data/state.db`) | Mismas 3 operaciones de repositorio (`WatchSources`, `DocumentVersions`, `ComplianceEvents`). |
| **Amazon Bedrock** | Dos modos offline: `mock` y `ollama` | **`mock`:** devuelve el JSON exacto del contrato en $0\text{ ms}$ para desarrollar UI y guardrail.<br>**`ollama`:** prueba clasificación semántica real offline con JSON estructurado. |
| **Amazon Textract (OCR)** | Detector de densidad + stub local | Detecta si una página tiene $< 100$ caracteres; en offline devuelve fallback o corre OCR local solo si hace falta. |
| **API Gateway + Lambdas** | Servidor **FastAPI** (`uvicorn`) | Expone exactamente las mismas rutas del contrato REST (`GET /api/radar`, `POST /api/sources/{id}/check`, etc.). |
| **S3 + CloudFront (Frontend)** | Vite dev server (`localhost:5173`) | Consume `VITE_API_URL=http://localhost:8000`. Al desplegar, solo cambia la variable de entorno. |

---

## 4. El 15% Obligatorio en AWS (24 a 36 Horas Antes de la Entrega)

Cuando el usuario autorice pasar a AWS, validar estas 3 cosas que no se pueden simular al 100% offline:

1. **Bedrock Converse API real y permisos de región:** Confirmar acceso habilitado al modelo (Claude Sonnet / Nova Pro) en la región elegida, permisos IAM sin errores y que el `Tool Schema` devuelva JSON limpio.
2. **Primer despliegue de `PyMuPDF` en Lambda:** Ejecutar `sam build --use-container && sam deploy` temprano para validar que `import fitz` no falla en Lambda.
3. **Acciones reales con el toolkit de integración:** Verificar de extremo a extremo que hacer clic en `Aprobar y ejecutar` crea un artefacto real y verificable fuera de la app (borrador de correo, evento en calendario o ticket).

---

## 5. Herramienta Local de Destrucción Total (SOLO en PC, NUNCA en GitHub)

Para poder eliminar toda la infraestructura de AWS (y evitar cobros residuales tras la hackathon) y limpiar datos locales con un solo clic o comando, el agente debe crear una carpeta privada **estrictamente ignorada por Git**.

### Regla Obligatoria en `.gitignore`
Agregar estas líneas desde el primer commit en `.gitignore`:
```gitignore
# Herramientas privadas de destrucción total y datos locales (NUNCA subir a GitHub)
local_ops/
local_data/
.env
.aws-sam/
```

### Qué debe crear el agente dentro de `local_ops/`
1. **`local_ops/nuke_all.py` (Script de destrucción total):**
   * **Paso 1 (Confirmación de seguridad):** Pide escribir `DESTRUIR` (o bandera `--force` si se dispara desde el botón local).
   * **Paso 2 (Vaciar S3 con Versioning):** Como el bucket S3 tiene **Versioning ON**, `sam delete` fallará si no se eliminan antes todas las versiones y *delete markers*. El script debe usar `boto3` para purgar todas las versiones de objetos del bucket del proyecto.
   * **Paso 3 (Eliminar Stack de AWS):** Ejecuta `sam delete --stack-name <STACK_NAME> --no-prompts` (elimina Lambdas, API Gateway, DynamoDB, EventBridge, roles IAM y S3).
   * **Paso 4 (Limpieza local opcional):** Borra `./local_data/` y `./.aws-sam/` dejando el proyecto limpio.
2. **Botón de "Destruir Todo" (Opcional, estrictamente local):**
   * Si se expone un botón rojo en la UI para ejecutar `nuke_all.py`, **solo puede renderizarse y existir cuando `VITE_ENABLE_LOCAL_NUKE=true` y `APP_MODE=local`** (nunca en el build de producción ni en el código público de AWS).
   * Alternativa más segura y limpia: una mini-interfaz local independiente en `local_ops/nuke_ui.py` (ej. un servidor mínimo en `localhost:9999` con un único botón rojo **"DESTRUIR TODO EN AWS Y LOCAL"**) que vive 100% dentro de `local_ops/` y jamás toca el repositorio de GitHub.

---

## 6. Lista Negra (Qué NO Debe Hacer el Agente)

* **NO** crear autenticación multi-tenant, registro de usuarios ni recuperación de contraseñas.
* **NO** agregar un chat abierto genérico ("Chatea con tu PDF").
* **NO** construir scrapers para 5 países distintos (un conector limpio para Chile + interfaz `BaseConnector` + subida manual).
* **NO** inventar PDFs en Word para la demo; usar documentos oficiales reales en `samples/`.
* **NO** enviar PDFs completos a Bedrock; enviar únicamente los *hunks* modificados + 2 párrafos de contexto.
* **NO** subir nunca `local_ops/`, `.env` ni credenciales a GitHub.