# Guion del video (menos de 5 minutos)

Duración objetivo: **4:30**, para dejar margen bajo el límite de 5:00 que descalifica. El video se graba sobre la **demo en línea desplegada en AWS** (Amplify + API Gateway), no sobre la local.

- Demo en línea: _(pendiente: enlace final, lo completa la tarea 25.1; el dominio de Amplify es `https://main.d2qjbpaqafx8ss.amplifyapp.com`)_
- Video publicado: _(pendiente: enlace)_

## Reglas de honestidad al grabar

- Todo lo que se muestra viene de documentos oficiales reales y versiones realmente publicadas. No se edita ningún PDF.
- Lo importado del historial se dice como tal: lleva la etiqueta **Historial importado**. No se presenta como detectado en vivo. Si se hace una revisión en vivo, se dice que el resultado esperado es "sin cambios".
- Cada evento muestra dos fechas distintas: la **vigencia del documento** y la fecha en que Norma Clara lo **procesó** (14-12-2026). Hay que nombrarlas bien.
- La reclasificación a ruido es una decisión de una persona, no del modelo. El texto original del modelo se muestra marcado como tal.
- No se simulan aprobaciones. Si se aprueba una acción en cámara, la aprueba una persona de verdad; si no, el video termina mostrando la acción "por aprobar".
- Si se muestra una cita sin verificar, se dice. No se oculta.
- Los eventos del historial no enviaron aviso por correo, y la app lo dice ("Sin aviso: evento importado del historial"). No se muestra un correo de aviso como si lo hubiera enviado un evento importado. Si en la demo todavía no hay un crítico detectado en vivo, el aviso se explica sin mostrar un correo real.

## Antes de grabar

1. Abrir la demo en línea y confirmar que el Radar muestra las 6 fuentes.
2. Si hace falta, usar "Reiniciar demo" en el menú de la etiqueta "Demo pública": deja otra vez por aprobar las acciones del último cambio crítico de cada documento. No borra el historial. Esperar un minuto (límite de reinicios).
3. Abrir los eventos que se van a mostrar y comprobar sus fechas (ver tabla).
4. Revisar si algún cambio crítico detectado en vivo muestra «Aceptado por SES». Eso acredita aceptación, no entrega; la copia del correo no se expone en la demo pública. Si no hay un caso, explicar el aviso con «Cómo funciona» y el estado del historial.

## Cómo fluye el video
Hilo conductor: **seguimos un solo cambio real, desde que aparece hasta que una persona decide**. El video abre con ese cambio (la promesa y el "por qué ahora" salen de él), lo muestra en la app, y recién entonces el espectador se pregunta "¿cómo sabe que es crítico?". El diagrama contesta eso. Después se ve el filtro de ruido, una revisión en vivo, las acciones con aprobación humana y el cierre.

Antes de grabar, deja abiertas en pestañas separadas: (1) la pantalla de la intro, (2) Radar, (3) el diagrama (lámina de `docs/diseno/` o el README), (4) el README en la sección de resultados.

## Guion
Cubre los cuatro criterios de la rúbrica: Impacto (bloques 1 a 4), Innovación (5 y 10), Servicios de AWS, 35% (5) y Software funcional, 15% (6 a 9).

| # | Tiempo | Pantalla y clics | Qué demostramos | Qué decir |
| :-- | :-- | :-- | :-- | :-- |
| 1 | 0:00 – 0:25 | Pantalla propia de la intro, **no el Inicio** (su hoja animada muestra otro caso, el del artículo 178). Sin clics. | Qué es Norma Clara y por qué hace falta, con un caso real que afecta a una pyme. | Desde enero de 2025, si el tribunal aduanero le notifica una sentencia a un importador, la notificación cuenta desde el mismo día en que envía el correo. Antes contaba desde el tercer día de la carta certificada. Ese cambio apareció en una nueva versión de la Ordenanza de Aduanas, sin aviso. Para esto hicimos Norma Clara: te avisa cuando una norma cambia y te explica qué hacer. |
| 2 | 0:25 – 0:40 | Menú **Radar** (`/radar`). Pasar el cursor por las filas sin abrirlas. Señalar "Demo pública". | Vigila documentos oficiales reales. | Norma Clara vigila normas de aduanas, compras públicas y trabajo, directo de los sitios oficiales, y compara cada versión nueva con la anterior. |
| 3 | 0:40 – 1:00 | Clic en **Ordenanza de Aduanas**. Bajar a "Historia de Ordenanza de Aduanas". Pasar el cursor por los nodos y detenerse en el de **01-01-2025** y en la etiqueta **Historial importado**. | Versiones reales con fecha de vigencia, y honestidad sobre el origen. | Estas son versiones reales de la Ordenanza de Aduanas desde 2023. Es historial importado, como dice la etiqueta: no lo detectamos en vivo. |
| 4 | 1:00 – 1:45 | Clic en el nodo **01-01-2025**. Tres tiempos: (a) en "Lo que cambió en el texto", el cambio de notificaciones (antes "al tercer día… carta certificada", después "el mismo día del envío… correo electrónico"); (b) su "Cita verificada en el PDF" y las dos fechas (vigencia y procesado); (c) su "Qué hacer". | Explica en lenguaje simple, se puede comprobar y dice qué hacer. | (a) Este es el cambio del ejemplo. Antes, la notificación se entendía hecha al tercer día de enviada la carta. Ahora, el mismo día en que el tribunal envía el correo. (b) La cita dice "verificada en el PDF": un verificador la buscó literal en el documento. Y hay dos fechas: cuándo entra en vigencia y cuándo lo procesamos. (c) Y esto es lo que hay que hacer: designar un correo ante el tribunal, revisarlo a diario y revisar las causas que estén en curso. **Gancho:** "Pero ¿cómo sabe que esto es crítico y no una re-subida cualquiera? Mira." |
| 5 | 1:45 – 2:25 | Cambiar a la pestaña del **diagrama**. Con el cursor, seguir **una sola ruta**: EventBridge → Lambda → S3 → PyMuPDF → Bedrock → guardrail. Al final, resaltar DynamoDB, SES y Amplify de una pasada, sin explicarlos uno por uno. | Cada servicio de AWS tiene un propósito, y el modelo entra al final. | Cada 6 horas, EventBridge despierta una Lambda. Descarga el PDF y compara su huella con la versión guardada en S3. Si es idéntica, termina ahí. Si cambió, aísla solo los párrafos distintos y recién ahí llama a Bedrock con Claude Sonnet 4.6, que ve esos párrafos y no el documento entero. Un guardrail en Python comprueba cada cita contra el PDF. El resultado queda en DynamoDB, SES avisa al responsable y la app corre en Amplify. |
| 6 | 2:25 – 2:40 | Volver a la app: **Radar** → **Código del Trabajo** → nodo **01-10-2026**. Mostrar el motivo del descarte. | El filtro descarta cambios cosméticos. | Esto es lo que el filtro descarta. El Código del Trabajo cambió de edición, pero solo en portada y créditos editoriales. Ningún artículo cambió, no hay alerta, y queda registrado con su motivo. |
| 7 | 2:40 – 3:00 | **Radar** → **Ley 19.886** → nodo **05-02-2026**. Mostrar "Reclasificado como ruido en revisión humana" y abrir **"Ver el análisis original del modelo"**. | La decisión humana queda separada de la del modelo. | Aquí el modelo había marcado un cambio como crítico. Lo revisamos nosotros: era solo una remisión a un artículo que ya existía, y lo dejamos como ruido. Esa decisión queda registrada con su motivo, aparte del análisis original del modelo. |
| 8 | 3:00 – 3:20 | **Radar** → fila **Bases Tipo "Ciencia de Datos"** → **Revisar ahora**. Esperar el resultado. | Una revisión en vivo funcionando. | Y esto sí es en vivo: reviso esta fuente ahora mismo. El resultado esperado es "sin cambios", que es como termina la mayoría de las revisiones. Si el documento no cambió, no se gasta ni una llamada al modelo. |
| 9 | 3:20 – 3:55 | **Radar** → **Ley 21.131 de Pago a 30 Días** → último evento (vigencia **21-01-2020**) → **Acciones propuestas**: dos borradores de correo y un ítem de checklist, "por aprobar". **No pulsar aprobar** salvo que lo haga una persona de verdad. | Control humano: nada sale sin aprobación. El aviso no es una acción. | En esta ley, la que obliga a pagarle a los proveedores pyme en 30 días, el agente propone dos correos y un ítem de checklist. Quedan esperando, y nada se envía sin que una persona lo apruebe. El aviso al responsable de la fuente es otra cosa: solo le dice que hay un cambio crítico que revisar. |
| 10 | 3:55 – 4:30 | Pestaña del **README**, sección de resultados. Dejar visible la URL de la demo al final. | Resultados medidos, diferencia con lo que existe y hacia dónde va. | Hoy la alternativa es revisar los sitios a mano o esperar a que alguien avise. `[CONFIRMAR: qué hace hoy una pyme y qué hacen las alertas existentes]` De 15 cambios importados, 11 fueron críticos y 4 ruido. Se verificaron 58 de 61 citas, y las otras 3 quedan marcadas como no verificadas. Procesar todo el historial en Bedrock costó entre 1,7 y 1,9 USD. A futuro, cada usuario podrá agregar sus propias fuentes. Norma Clara: los cambios silenciosos de la norma, explicados en simple. |

**Total: 4:30.** Si al medir pasas de 4:45, recorta primero el bloque 7, después el 6.

## Pendientes antes de grabar
- **Bloque 8 (Revisar ahora):** hacer un ensayo antes de grabar. Si la fuente no tenía una versión base, la primera revisión crea la v1 en vez de decir "sin cambios". Hay un límite de 60 segundos entre revisiones. No usar las fuentes de la BCN: sus PDFs cambian de bytes cada día y podría crearse una versión nueva y llamar a Bedrock.
- **Bloque 10, alternativas:** completar o borrar la frase marcada con `[CONFIRMAR]`. No decir qué hacen otras herramientas sin haberlo verificado.
- **Bloque 5, ahorro:** si quieres una cifra de ahorro de tokens, `[INSERT METRIC: % de texto que llega a Bedrock frente al documento completo, medido en un evento real]`. El README dice "típicamente > 90%", pero no lo respalda una medición de los 15 eventos, y la cifra de 97% sale de un caso de prueba con una v2 generada por script. No usarlas en el video.
- **Bloque 9:** si apruebas una acción en cámara, confirma antes que no manda un correo real a un tercero.

## Cambios respecto a la versión anterior
- El video abre con un cambio real que afecta a una pyme importadora: desde el 01-01-2025, las notificaciones del tribunal aduanero se entienden hechas el mismo día del correo, y no al tercer día de la carta certificada. La cita está verificada en el PDF. Reemplaza al caso de contrabando de tabaco, que no le habla a una pyme.
- Las acciones propuestas se muestran en la Ley 21.131 (pago a 30 días a proveedores), porque solo el último evento de cada fuente tiene acciones por aprobar. Las del evento de 01-01-2025 aparecen como "Reemplazada por una versión posterior".
- El bloque 2 ya no lista las 6 fuentes.
- El bloque 4 se divide en tres tiempos y ahora dice en voz el "Qué hacer" real del evento.
- El bloque 5 pasó de 104 a unas 80 palabras y se quitaron las frases "casi siempre" y "se usa poco", que no tenían dato.
- El bloque 7 es más corto y ya no menciona que la app no tiene botón de reclasificación.
- Bloque nuevo (8): una revisión en vivo.
- Bloque 10: agrega la comparación con alternativas (pendiente de confirmar) y la visión a futuro.

## Frases que no hay que decir

- "Detectó en vivo" para algo del historial.
- "Verificó todas las citas": son 58 de 61.
- "Te avisó por correo" sobre un evento importado del historial: esos no envían aviso.
- "El correo hace el trámite" o "ejecuta la acción": el aviso solo informa.
- "Sin errores": el impacto de un evento de la Ordenanza (23-11-2023) dice "de 3 a 8" causales y el texto oficial dice de 1 a 8. Si se pregunta, se reconoce.

## Lista de verificación antes de publicar

- [ ] Duración final menor a 5:00 (medir el archivo exportado).
- [ ] Grabado sobre la demo en línea, no sobre la local.
- [ ] No aparecen credenciales, ARN de cuenta ni correos personales en pantalla.
- [ ] Se ve la etiqueta "Historial importado" y se distingue la fecha del documento de la fecha de procesamiento.
- [ ] La reclasificación humana se ve con su motivo y fecha.
- [ ] Si se muestra un correo de aviso, viene de un crítico detectado en vivo (sin "Historial importado"), y la casilla del destinatario no se ve en pantalla.
- [ ] Si se aprobó una acción, la aprobó una persona; si no, se ve "por aprobar".
- [ ] Enlace del video y de la demo agregados al `README.md` (tarea 25.1).
