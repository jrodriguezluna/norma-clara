# 04. Datos Reales, Guion de Demo y Defensa ante el Jurado

> **Actualización (spec `.kiro/specs/norma-clara`)**: la demo pública vigila **7 fuentes oficiales reales** (`config/sources.demo.yaml`) y muestra su **historial real** (`config/history.demo.yaml`), analizado con la Carga_Historica. Los casos de `samples/` (resoluciones de Aduanas) son solo de prueba automática y no se cargan en la demo. El guion del video de menos de 5 minutos está en `docs/guion_video.md`. La evaluación del historial está en `docs/evaluacion_historial.md`.

## 1. Estrategia de Datos Reales (Cero PDFs Inventados)

La demo corre sobre **documentos oficiales reales de Chile y versiones realmente publicadas**. No se fabrican versiones ni se editan PDFs, y cada versión muestra su fecha real de vigencia o publicación, distinta de la fecha en que Norma Clara la procesó.

### Fuentes de la demo (7)

| Fuente | Organismo | Conector | Historial |
| :-- | :-- | :-- | :-- |
| Ordenanza de Aduanas (DFL 30), `idNorma` 238919 | Hacienda · BCN Ley Chile | `CHILE_BCN` | 8 versiones (07-07-2023 a 01-11-2026) |
| Ley 19.886 de Compras Públicas, `idNorma` 213004 | Hacienda · BCN Ley Chile | `CHILE_BCN` | 4 versiones (12-12-2024 a 01-11-2026) |
| Ley 21.131 de Pago a 30 Días, `idNorma` 1127890 | Economía · BCN Ley Chile | `CHILE_BCN` | 3 versiones (17-05-2019 a 21-01-2020) |
| Código del Trabajo (edición DT) | Dirección del Trabajo | `CHILE_HTTP` | 4 ediciones (01-09, 01-10, 07-10 y 02-11-2026) |
| Bases Tipo "Ciencia de Datos" | ChileCompra | `CHILE_HTTP` | Ninguno: solo registra revisiones sin cambios |
| Apéndice X del Compendio, anexos 1 a 3 | Servicio Nacional de Aduanas | `CHILE_ADUANA` | Ninguno: solo registra revisiones sin cambios |
| Carga manual de PDF | Cualquier organismo | `MANUAL` | Ninguno |

### Procedencia del historial

Cada versión declara en `config/history.demo.yaml` su organismo, URL de origen (`origin_url`), forma de obtención (`origin_note`), fecha real (`published_at`) y SHA-256. La Carga_Historica verifica el SHA-256 y, si no coincide, no carga esa fuente.

- **BCN Ley Chile** (exportación PDF por fecha de vigencia, descargada el 13-12-2026, guardada en `history/` porque sus bytes cambian cada día). La Ley 19.886 parte el 12-12-2024 porque la reforma de la Ley 21.634 cambió más de 200.000 caracteres. Una exportación vacía de BCN (1 página, 0 caracteres) ya ocurrió con la vigencia 17-10-2026 de la Ley 19.886; esa fecha no figura en el historial.
- **Dirección del Trabajo** (capturas de Wayback Machine con sufijo `id_`). La fecha de cada versión es la de la edición, no la de la captura. Se excluyeron las ediciones de junio y julio de 2026 porque cambian el formato de todo el documento.
- La interfaz marca todo esto como **Historial importado**. Nada de esto se presenta como detectado en vivo.

### Casos de prueba (no forman parte de la demo)

La carpeta `samples/` conserva tres casos para las pruebas automáticas. Sus documentos base son oficiales (Servicio Nacional de Aduanas), pero la `v2` de los casos 2 y 3 es una **variante generada por script** (`make_cosmetic_variant.py`, `make_critical_variant.py` y `replacements.json`), no una versión publicada.

| Caso | Entrada | Resultado esperado en las pruebas |
| :-- | :-- | :-- |
| `case_1_no_change` | Res. Exenta 98-2026-00393; `v2` es copia byte a byte | La Etapa 0 (`SHA-256`) termina en `NO_CHANGE`, 0 tokens |
| `case_2_cosmetic_noise` | Res. Exenta 98-2026-01844; `v2` con otra fecha de impresión en el pie | `NOISE` en la Etapa 1, 0 alertas |
| `case_3_critical_change` | Res. Exenta 98-2026-00599; `v2` con plazo, cuotas y postulación modificados | `CRITICAL` en la Etapa 3, 3 citas verificadas (100/100) |

---

## 2. Qué Demuestra la Demo en Línea

| Qué se ve | Dónde | Qué demuestra al jurado |
| :--- | :--- | :--- |
| **Sin cambios** | Fuentes sin historial (Bases Tipo, Apéndice X) y revisiones del Radar | La Etapa 0 (`SHA-256`) termina en milisegundos con 0 tokens: costo cercano a cero en reposo. |
| **Ruido descartado** | Código del Trabajo (ediciones 01-10 y 02-11-2026) | Cambios de portada, editor e ISBN sin impacto: 0 alertas, con el motivo registrado. Es el problema de la fatiga de alertas. |
| **Evento crítico con citas verificadas** | Ordenanza de Aduanas, Ley 21.131 y Ley 19.886 (11 críticos en total) | El embudo aísla las cláusulas, Bedrock clasifica el impacto y el guardrail verifica cada cita contra el PDF y la página. |
| **Reclasificación humana** | Ley 19.886, vigencias 11-07-2025 y 05-02-2026 | Dos eventos que el modelo marcó como críticos y una persona pasó a ruido, con su motivo y fecha. El análisis original del modelo se conserva, marcado como tal. |
| **Acción que requiere aprobación** | Último crítico de cada fuente con historial | El agente propone correo, recordatorio y checklist. No sale nada sin aprobación humana. Las acciones de críticos anteriores quedan reemplazadas. |

### Resultados de la Carga_Historica

15 eventos: **11 críticos y 4 ruido** (2 cosméticos y 2 reclasificados por una persona). **58 de 61 citas verificadas.** Costo aproximado de Bedrock: **1,7 a 1,9 USD**. Detalle por evento en [`evaluacion_historial.md`](evaluacion_historial.md).

### Limitaciones conocidas (se dicen, no se ocultan)

- 3 citas sin verificar en la Ordenanza, vigencia 01-11-2024 (Art. 128 bis, Arts. 176 m), p) y q), y Art. 202 bis). La interfaz las marca como no verificadas.
- Un error del modelo que se mantiene: la Ordenanza, vigencia 23-11-2023, dice "de 3 a 8" causales en el impacto y el texto oficial dice de 1 a 8. Se reanalizó y no se corrigió. No se edita el texto del modelo.
- 11 de 15 títulos superan los 120 caracteres que pide el prompt (hasta 206). Se guardan completos.
- Los impactos del modelo incluyen conjeturas que el texto no respalda. Las citas, no el impacto, son lo verificado.

### Guardrail con página contigua

El modelo suele citar la página donde empieza un cambio largo, y el texto sigue en la siguiente. El guardrail evalúa la página citada, la siguiente y ambas unidas (Req. 8.12), con el mismo umbral de 92 y números idénticos. No mira dos páginas más allá. Con ello, las citas verificadas pasaron de 37 a 56 de 60 en la primera revisión.

---

## 3. Plan Anti-Fallos para la Demo en Vivo (Regla de Murphy)

1. **Todo el historial ya está cargado.** La demo no depende de que un portal estatal responda ni de la latencia de Bedrock: los eventos, citas y acciones están guardados. Una revisión en vivo con "Revisar ahora" tiene un límite de una por minuto y debe terminar en "sin cambios".
2. **Reiniciar la demo** (menú de la etiqueta "Demo pública") deja otra vez por aprobar las acciones del último crítico de cada documento. No borra el historial. Hacerlo un minuto antes de grabar.
3. **Video de respaldo:** grabar el recorrido completo por si se cae internet en el auditorio. Grabarlo sobre la demo en línea.
4. **Correos:** en la demo llegan a una casilla fija; verificar la identidad en SES (sandbox) antes de aprobar un correo.

---

## 4. Guion Cronometrado (Resumen)

El guion completo, con lo que se dice en cada tramo, está en [`guion_video.md`](guion_video.md). Es de **menos de 5 minutos (objetivo 4:30)** y sigue este orden:

| Tiempo | Qué mostrar |
| :--- | :--- |
| 0:00 – 1:00 | El problema y el Radar con las 7 fuentes |
| 1:00 – 1:30 | Arquitectura |
| 1:30 – 2:00 | Línea de tiempo de la Ordenanza, con la etiqueta "Historial importado" |
| 2:00 – 3:00 | Evento crítico con citas verificadas y "Cómo se analizó" |
| 3:00 – 3:50 | Ruido descartado y reclasificación humana visible |
| 3:50 – 4:20 | Acción por aprobar (aprobada solo por una persona) |
| 4:20 – 4:30 | Resultados y limitaciones del README |

---

## 5. Defensa ante las 5 Preguntas Trampa del Jurado

1. **"¿Por qué no subo los dos PDFs a ChatGPT o Claude y pregunto qué cambió?"**
   * *Respuesta:* Primero, nadie sabe *cuándo* hubo un cambio silencioso para ir a subir los archivos. Segundo, enviar cientos de páginas a un chat genera omisiones y errores sin validación determinística. Tercero, un chat no filtra el ruido cosmético ni deja acciones trazables que una persona aprueba.
2. **"¿Esto funciona en cualquier país de Latinoamérica o solo en Chile?"**
   * *Respuesta honesta:* Empezamos con Chile porque sus portales oficiales publican PDFs auditables. La ingesta está desacoplada del motor de compliance con una interfaz `BaseConnector` (hoy `CHILE_BCN`, `CHILE_HTTP`, `CHILE_ADUANA`, `CHILE_MP` y `MANUAL`), y la subida manual sirve de respaldo para cualquier otra fuente. No hay conectores de otros países.
3. **"¿Cómo garantizan que Bedrock no invente un cambio?"**
   * *Respuesta:* Bedrock solo evalúa los bloques que `difflib` detectó en Python. Luego un guardrail exige que cada cita exista en el texto extraído de la versión anterior y de la nueva, en la página citada o la siguiente (puntaje ≥ 92, números idénticos). Si no calza, la cita se marca como no verificada. En el historial real, 58 de 61 citas verificaron y las 3 restantes se muestran como no verificadas. Además, el impacto que escribe el modelo puede incluir conjeturas: lo verificado son las citas.
4. **"¿Qué pasa si un organismo sube un PDF escaneado?"**
   * *Respuesta:* El extractor mide la densidad de texto con PyMuPDF. Si promedia menos de 100 caracteres por página, usa Amazon Textract (hasta 15 páginas) y registra `ocr_used = true`. Un PDF vacío o truncado se rechaza en lugar de reportarse como una derogación.
5. **"¿Cuánto cuesta operar esto?"**
   * *Respuesta:* En reposo, casi nada: una Lambda de milisegundos con `SHA-256`, y las fuentes BCN consultan primero los metadatos y descargan solo con una vigencia nueva. Por cambio, depende del tamaño: unos 0,04 USD para un cambio pequeño y entre 0,15 y 0,20 USD para uno grande en una ley extensa (estimación con supuestos en `instalacion_empresa.md`). Importar el historial completo de la demo, 15 eventos, costó cerca de 1,7 a 1,9 USD, y la caché versionada evita repetir ese gasto.

---

## 6. Checklist de Ejecución

1. [x] **Datos reales primero:** fuentes oficiales reales, historial con SHA-256 y procedencia, y casos de prueba separados.
2. [x] **Motor local en Python:** extractor, diff, analizador y guardrail con pruebas (`pytest`).
3. [x] **Infraestructura AWS (SAM):** S3 con versionado, 4 tablas de DynamoDB, Lambdas, API Gateway y EventBridge definidos en `template.yaml`.
4. [x] **Frontend:** Radar, Línea de tiempo, detalle con Legal PR Diff y Consola de acciones.
5. [ ] **Despliegue, demo en línea y video:** pendientes (tareas 24.3 y 25.1). Los enlaces finales los confirman esas tareas.
