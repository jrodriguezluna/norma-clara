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

1. Abrir la demo en línea y confirmar que el Radar muestra las 7 fuentes.
2. Si hace falta, usar "Reiniciar demo" en el menú de la etiqueta "Demo pública": deja otra vez por aprobar las acciones del último cambio crítico de cada documento. No borra el historial. Esperar un minuto (límite de reinicios).
3. Abrir los eventos que se van a mostrar y comprobar sus fechas (ver tabla).
4. Revisar si algún cambio crítico ya fue detectado en vivo (sin la etiqueta "Historial importado") y tiene "Aviso enviado por correo". Si lo hay, abrir "Ver el correo enviado" para mostrarlo en el tramo del aviso. Si no lo hay, ese tramo usa el texto de la sección "Cómo funciona" del Inicio y la línea "Sin aviso" de un evento importado.

## Guion

| Tiempo | Pantalla | Qué decir |
| :-- | :-- | :-- |
| 0:00 – 0:25 | Radar o portada con el problema | Las leyes y normas cambian en los sitios del Estado sin aviso. Una pyme se entera cuando ya tiene la consecuencia encima: un plazo de reclamo, una multa, una notificación que ahora llega solo por correo. Revisar esos PDFs a mano no se puede, y cada re-subida cosmética es una falsa alarma. |
| 0:25 – 0:55 | Radar: las 7 fuentes | Norma Clara vigila documentos oficiales: la Ordenanza de Aduanas y dos leyes de compras y pagos desde la Biblioteca del Congreso, el Código del Trabajo de la Dirección del Trabajo, bases de ChileCompra y un anexo de Aduanas. Descarta el ruido y, cuando un cambio obliga a actuar, te avisa por correo. En la app explica qué cambió, desde cuándo y qué hacer, como un Pull Request para normas. |
| 0:55 – 1:25 | Diagrama de arquitectura del README | EventBridge Scheduler revisa cada 6 horas. Una Lambda compara el SHA-256, extrae el texto con PyMuPDF y aísla los párrafos que cambiaron. Bedrock (Claude Sonnet 4.6) solo recibe esos bloques. Un guardrail en Python verifica cada cita contra el PDF. Si el cambio es crítico, SES envía el aviso al responsable de la fuente. S3 guarda versiones inmutables, DynamoDB el historial, SES y EventBridge ejecutan las acciones aprobadas y el frontend vive en Amplify. |
| 1:25 – 1:50 | Radar → Ordenanza de Aduanas → Línea de tiempo ("Historia de…") | Estas son las versiones reales de la Ordenanza, desde julio de 2023. Cada nodo muestra su fecha de vigencia y su resultado. Todo esto es **historial importado**, y lo marca la etiqueta: lo procesamos el 14 de diciembre de 2026 con los PDFs que la BCN publicó en su momento. No lo detectamos en vivo. |
| 1:50 – 2:45 | Evento crítico de la Ordenanza, vigencia 01-11-2026 | El cambio de contrabando de tabaco: la incautación de vehículos pasa de "podrá solicitar" a "deberá solicitar", y se agrega un plazo de 15 días hábiles para el remate. Bajo las fechas dice "Sin aviso: evento importado del historial": lo importado no manda correo. Aquí está el antes y el después, con la página exacta. Cada cita dice "Cita verificada en el PDF" porque el guardrail la encontró literal en el documento (4 de 4). Lo que explica el modelo es una ayuda; lo que vale es la cita. Abrir "Cómo se analizó" y mostrar que solo se enviaron los bloques cambiados. |
| 2:45 – 3:05 | Aviso por correo: un crítico detectado en vivo con "Aviso enviado por correo" y "Ver el correo enviado"; si no hay, el paso 3 de "Cómo funciona" en el Inicio | Cuando la vigilancia detecta en vivo un cambio que obliga a actuar, Norma Clara manda un correo al responsable de esa fuente: qué cambió, desde cuándo rige, cuándo lo procesó y el enlace para revisarlo. No hay que entrar a revisar. El correo es solo un aviso: no ejecuta nada y dice cuántas acciones esperan aprobación. Si el análisis fue parcial o una cita no verificó, también lo dice. |
| 3:05 – 3:20 | Código del Trabajo, edición 01-10-2026 | Ruido descartado: la edición solo cambió el mes, el editor y el ISBN. No toca ningún artículo, no genera alerta y queda registrado con su motivo. |
| 3:20 – 3:50 | Ley 19.886, vigencia 05-02-2026 | Aquí el modelo había marcado el cambio como crítico. Una persona lo revisó y lo reclasificó como ruido: es una remisión a un artículo que ya existía. Se ve la etiqueta "Reclasificado como ruido en revisión humana", quién y cuándo, y el análisis original del modelo, marcado como tal. La decisión es humana y no se presenta como del modelo, y un evento reclasificado no envía aviso. |
| 3:50 – 4:20 | Consola de acciones del último crítico | El agente propone un correo, un recordatorio de plazo y un ítem de checklist. A diferencia del aviso, estas acciones actúan por ti y quedan **por aprobar**: nada sale sin una persona. Si la fecha del documento ya pasó, la app lo avisa y pide corregirla. Aprobar una acción real (por ejemplo el correo) y mostrar que llega a la casilla fija de la demo. |
| 4:20 – 4:30 | README, sección de resultados | De 15 eventos importados, 11 críticos y 4 ruido (2 por decisión humana). 58 de 61 citas verificadas; las 3 restantes quedan marcadas como no verificadas. Costo de Bedrock de toda la carga: entre 1,7 y 1,9 USD. Está documentado con sus límites. |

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
