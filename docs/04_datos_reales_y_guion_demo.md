# 04. Datos Reales, Guion de Demo y Defensa ante el Jurado

> **Actualización (spec `.kiro/specs/norma-clara`)**: los casos usan resoluciones oficiales del Servicio Nacional de Aduanas (ver `samples/README.md`). La variante cosmética se genera con `backend/scripts/make_cosmetic_variant.py` y la crítica con `backend/scripts/make_critical_variant.py` + `replacements.json`. `POST /api/demo/reset` deja la demo repetible: v1 procesado en cada caso, caso 2 ya filtrado como ruido y el caso 3 listo para dispararse en vivo. El guion del video de 5 minutos está en `docs/guion_video.md`.


## 1. Estrategia de Datos Reales (Cero PDFs Inventados)

El error que más credibilidad resta en una hackathon es hacer la demo con dos archivos de Word creados a mano. Tu demo debe correr sobre **documentos oficiales reales de Chile** donde existan modificaciones verificables entre `v1` y `v2`.

### Fuentes Oficiales Recomendadas (Sin CAPTCHAs)
1. **Opción A — Licitaciones Públicas (Mercado Público / ChileCompra):**
   * Busca licitaciones públicas recientes de rubros técnicos (TI, equipamiento, insumos médicos o infraestructura) que incluyan **Bases Administrativas Originales (`v1`)** y una **Resolución Modificatoria de Bases o Aclaración oficial (`v2`)** donde cambien plazos de cierre, porcentajes de boleta de garantía, multas por atraso o requisitos técnicos.
2. **Opción B — Comercio Exterior (Servicio Nacional de Aduanas de Chile):**
   * Utiliza **Resoluciones Exentas** o actualizaciones del *Compendio de Normas Aduaneras* publicadas en PDF directo, donde se modifiquen exigencias documentales, plazos de tramitación o procedimientos de importación.

### Estructura de la Carpeta `samples/` en GitHub (Reproducibilidad Total)
Guarda los documentos reales en el repositorio para que cualquier juez pueda probar el sistema en local o en AWS sin depender de si un portal gubernamental está lento el día de la evaluación:

```text
samples/
├── case_1_no_change/
│   ├── v1_official.pdf            # Documento oficial real
│   └── v2_official_identical.pdf  # Copia exacta (mismo SHA-256)
├── case_2_cosmetic_noise/
│   ├── v1_official.pdf            # Documento oficial real
│   └── v2_cosmetic_reupload.pdf   # Mismo documento con cambio de pie de página / fecha de impresión
└── case_3_critical_change/
    ├── v1_bases_originales.pdf    # Bases o resolución original real
    └── v2_bases_modificadas.pdf   # Versión oficial modificada (cambio real de plazo/garantía/requisito)
```

---

## 2. Los 3 Casos Obligatorios en la Demo

| Caso | Entrada | Comportamiento Esperado en Vivo | Qué Demuestra al Jurado |
| :--- | :--- | :--- | :--- |
| **1. Sin cambios** | `case_1_no_change` | Etapa 0 (`SHA-256`) detiene el pipeline en $< 500\text{ ms}$. **$0$ tokens** enviados a Bedrock. | Eficiencia real y costo cercano a cero en reposo. |
| **2. Ruido cosmético** | `case_2_cosmetic_noise` | Etapas 1 y 2 detectan cambio de bytes pero clasifican como `COSMETIC`. Se registra en **Registro de Ruido Descartado**. **$0$ alertas** al equipo. | Resuelve el problema #1 de los monitores en producción: la fatiga de alertas. |
| **3. Cambio silencioso crítico** | `case_3_critical_change` | Etapa 1 aísla la cláusula → Bedrock clasifica impacto ($>85\%$ menos tokens) → Guardrail verifica citas (`100/100`) → UI muestra **Legal PR Diff** → Agente ejecuta acción real vía toolkit tras 1 clic. | Valor de negocio completo, cero alucinaciones y ejecución agéntica real (Reto 5). |

---

## 3. Plan Anti-Fallos para la Demo en Vivo (Regla de Murphy)

En una presentación de 3 minutos no puedes arriesgarte a que el portal estatal tarde 20 segundos en responder o que el Wi-Fi falle:

1. **Pre-carga de evidencia:** Ten `case_1` y `case_2` ya registrados en el Radar y en el *Registro de Ruido Descartado* antes de subir al escenario, y ejecuta en vivo el disparo de `case_3` (o usa un botón de modo demo que lee el PDF oficial desde S3 en lugar de depender de la latencia del portal externo).
2. **Video de respaldo (Backup):** Graba una captura de pantalla limpia de 90 segundos ejecutando el flujo completo (incluyendo la creación real del borrador/evento en el toolkit externo) por si se cae internet en el auditorio.
3. **Verificación de credenciales:** Prueba las credenciales del toolkit de integración 30 minutos antes de presentar (los tokens OAuth suelen expirar si no tienen *refresh token* configurado).

---

## 4. Guion Cronometrado de Demo (3 Minutos / 180 Segundos)

| Tiempo | Qué Mostrar en Pantalla | Qué Decir (Sin Relleno) |
| :--- | :--- | :--- |
| **0:00 – 0:25** | Diapositiva limpia con el problema (o directamente el Radar). | *"Una licitación se pierde o una carga queda retenida en puerto por una sola línea cambiada silenciosamente en la página 14 de un anexo de 70 páginas. Hoy los equipos revisan esos PDFs a mano."* |
| **0:25 – 0:45** | Vista 1: **Radar de Vigilancia**. | *"Construimos un 'GitHub Pull Request' autónomo para normativas y licitaciones sobre AWS. Vigila fuentes oficiales, filtra ruido cosmético y convierte cambios legales en acciones listas para aprobar."* |
| **0:45 – 1:10** | Pestaña **Registro de Ruido Descartado**. | *"Primero, cero spam: cuando un organismo resube un PDF cambiando solo un pie de página o un formato, nuestro embudo lo descarta sin molestar al equipo y sin gastar alertas."* |
| **1:10 – 1:55** | Disparo en vivo de `case_3` → *Stepper* del embudo → Vista 2: **Legal PR Diff**. | *"Ahora vemos un cambio silencioso real. El embudo aísla solo la cláusula modificada, ahorrando más del 85% de tokens en Bedrock. Aquí tenemos el diff exacto Antes vs. Después, el número de página con link directo al PDF oficial y el badge de verificación determinística que garantiza cero alucinaciones."* |
| **1:55 – 2:35** | Vista 3: **Consola de Acciones** → Clic en **Aprobar y ejecutar** → Pestaña externa del toolkit. | *"Pero no nos quedamos en un dashboard pasivo. El agente ya redactó el correo de escalamiento y el evento de plazo límite. Con un clic lo aprobamos y, mediante el toolkit de integración, la acción queda ejecutada en la herramienta real del equipo."* |
| **2:35 – 3:00** | Diagrama de arquitectura AWS + cierre. | *"Todo corre 100% serverless en AWS: SHA-256 para costo cero sin cambios, Textract solo si el PDF es escaneado, Bedrock solo sobre hunks y verificación determinística en Python antes de tocar la pantalla."* |

---

## 5. Defensa ante las 5 Preguntas Trampa del Jurado

1. **"¿Por qué no simplemente subo los dos PDFs a ChatGPT o Claude y pregunto qué cambió?"**
   * *Respuesta:* Tres razones: primero, nadie sabe *cuándo* hubo un cambio silencioso para ir a subir los archivos manualmente; segundo, enviar 80 páginas enteras a un chat genera omisiones y alucinaciones sin validación determinística; tercero, un chat no filtra ruido cosmético ni ejecuta acciones trazables en el correo, calendario y checklist del equipo.
2. **"¿Esto funciona en cualquier país de Latinoamérica o solo en Chile?"**
   * *Respuesta honesta (sin humo):* Empezamos con Chile porque sus portales oficiales publican PDFs auditables sin CAPTCHAs agresivos. Como la realidad de scraping en LATAM varía mucho por país, desacoplamos la ingesta bajo una interfaz `BaseConnector` independiente del motor de compliance, e incluimos subida manual o reenvío por correo como respaldo universal para cualquier país.
3. **"¿Cómo garantizan que Bedrock no invente un cambio que no existe?"**
   * *Respuesta:* Bedrock nunca lee a ciegas buscando cambios: solo evalúa *hunks* previamente detectados por `difflib` en Python. Luego, un guardrail determinístico exige que `verbatim_before` y `verbatim_after` existan literalmente en los textos extraídos de `v1` y `v2` (con puntaje $\ge 92$). Si no empatan, la cita se marca explícitamente como no verificada.
4. **"¿Qué pasa si un organismo sube un PDF escaneado como imagen?"**
   * *Respuesta:* El extractor mide la densidad de texto con `PyMuPDF`. Si promedia menos de $100$ caracteres por página, activa automáticamente **Amazon Textract** como *fallback* OCR y registra `ocr_used = true` en DynamoDB. Así no pagamos OCR en PDFs digitales pero tampoco fallamos en documentos escaneados.
5. **"¿Cuánto cuesta operar esto en producción?"**
   * *Respuesta:* Cuando no hay cambios, el costo tiende a cero (una Lambda de milisegundos con `SHA-256`). Cuando hay cambios, al enviar únicamente los párrafos modificados a Bedrock en lugar de documentos completos, el análisis cuesta menos de $\$0.02\text{ USD}$ por evento.

---

## 6. Checklist de Ejecución (Orden Recomendado de Construcción)

1. [ ] **Datos reales primero:** Descargar los PDFs reales de Chile (`v1` y `v2`), crear la variante cosmética y poblar `samples/`.
2. [ ] **Motor local en Python:** Implementar `extractor.py`, `diff_engine.py`, `bedrock_client.py` y `citation_guardrail.py`, y verificar que pasen los tests unitarios (`pytest`) con los 3 casos.
3. [ ] **Infraestructura AWS (SAM):** Desplegar S3 (con versioning), las 3 tablas de DynamoDB, Lambdas, API Gateway y EventBridge mediante `template.yaml`.
4. [ ] **Integración Reto 5:** Conectar `action_dispatcher.py` al toolkit oficial del reto y verificar al menos **2 acciones reales** de extremo a extremo.
5. [ ] **Frontend "Legal PR Diff":** Construir las 3 vistas (Radar, Inspector PR Diff con resaltado por palabra y Consola de Acciones + Registro de Ruido).
6. [ ] **GitHub y Ensayo:** Actualizar `README.md` con el diagrama Mermaid y capturas reales, grabar el video de respaldo y ensayar el guion de 3 minutos con cronómetro.