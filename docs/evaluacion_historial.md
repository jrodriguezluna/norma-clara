# Evaluación de la Carga_Historica (15 Eventos importados)

**Estado: resultados finales de la corrida con el guardrail nuevo y el reanálisis de 2 pares. La revisión de la usuaria quedó completa el 14-12-2026.** La conclusión de cada Evento es del asistente y la usuaria la confirmó. Las decisiones de la usuaria están en la última columna de la tabla y en la sección "Decisiones de la usuaria" (Requirement 39.4 y 39.5).

## Qué se evaluó y cómo

- **Qué:** los 15 Eventos que la Carga_Historica dejó en `local_data/state.db` (tabla `compliance_events`): 11 críticos y 4 ruido (2 cosméticos y 2 reclasificados por revisión humana), de 4 Fuentes (`ordenanza-aduanas`, `ley-compras-publicas`, `ley-pago-30-dias`, `codigo-trabajo-dt`).
- **Modelo:** Claude Sonnet 4.6 en Bedrock (`us.anthropic.claude-sonnet-4-6`, según el nombre de cada archivo de `config/analysis_cache/`). Son 15 archivos de caché, uno por Evento. 13 Eventos quedaron guardados con `analysis_cached = true` (se leyeron de la caché) y 2 con `false` (los 2 pares reanalizados, que llamaron a Bedrock).
- **Fecha de procesamiento:** 14-12-2026 (campo `created_at` de cada Evento y de cada Versión). Es la fecha en que Norma Clara los importó. **No es la fecha de vigencia.** La vigencia de cada Evento es la fecha de publicación de la Versión nueva (`published_at_v2`) y es la que aparece en la columna "Vigencia".
- **Origen de los Eventos:** todos son `ingest_mode = BACKFILL`, es decir, importados del historial. Ninguno fue detectado en vivo.
- **Método (hecho por el asistente, no por una persona):**
  1. Se leyó cada Evento y sus Hunks reales (`removed_text` y `added_text` en `local_data/s3/diffs/`).
  2. Se comparó el título y el `business_impact` con el texto de los Hunks.
  3. Para cada cita sin verificar, se buscó el texto de la cita en el Hunk y en todas las páginas del PDF (`local_data/s3/parsed/`) para identificar la causa.
  4. Esta versión del documento se escribió solo con lecturas de `local_data/state.db`, `local_data/s3/diffs/`, `config/analysis_cache/` y `local_data/cache_backup/`. El asistente no llamó a Bedrock ni modificó datos.
- **Límites:** el asistente no es abogado ni revisó los PDF originales fuera de los textos extraídos. Cuando una conclusión depende de interpretar la ley, se dice. Para las Fuentes `codigo-trabajo-dt` la "vigencia" es la fecha de la edición actualizada de la Dirección del Trabajo (`origin_note`), no la fecha de entrada en vigor de una norma.

## Tabla de Eventos (resultado final)

Datos leídos de `local_data/state.db` el 14-12-2026, después de la corrida con `--replace --reanalyze` y el Guardrail_de_Citas nuevo. Una fila por Evento, ordenada por Fuente y vigencia. "Citas" = cambios con cita verificada / total de cambios del Evento. "Truncado" = `hunks_truncated` (Hunks enviados / Hunks totales). Los títulos van completos, tal como están guardados, con su largo.

La conclusión es del asistente (no es una persona ni un abogado); la columna "Decisión de la usuaria" solo tiene lo que la usuaria decidió. Escala: **Correcto** (resultado y título salen de los Hunks), **Correcto con reservas** (cambio real y título respaldado, con citas sin verificar o frases del impacto que el texto no respalda), **Revisar** (cambio real, pero dudo de que sea crítico), **Impreciso** (el impacto contiene algo que el diff contradice). Ningún Evento quedó como "Incorrecto".

| # | Fuente | Par (vigencia v1 → v2) | Resultado y etapa | Sev. | Título (`summary_title`) | Citas | Truncado | Conclusión | Justificación | Decisión de la usuaria |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | codigo-trabajo-dt | 01-09-2026 → 01-10-2026 | NOISE (etapa 2, cosmético) | NONE | Cambios de portada y créditos editoriales sin impacto normativo ni obligacional (79 car.) | n/a (sin cambios) | No (2/2) | Correcto | Los 2 Hunks son mes de edición, editor, ISBN y nota de homenaje; no tocan artículos. | Conclusión confirmada (14-12-2026) |
| 2 | codigo-trabajo-dt | 01-10-2026 → 07-10-2026 | CRITICAL (etapa 3) | MEDIUM | Actualización de edición del Código del Trabajo, corrección ortográfica en nota de teletrabajo y nueva resolución que modifica nómina de empresas sin derecho a huelga (166 car.) | 3/3 | No (3/3) | Revisar | El cambio es real y las 3 citas verificaron, pero es una nota editorial; que obligue a actuar a un empleador pyme es dudoso (nota 2). | Mantener (14-12-2026). Conclusión confirmada (14-12-2026) |
| 3 | codigo-trabajo-dt | 07-10-2026 → 02-11-2026 | NOISE (etapa 2, cosmético) | NONE | Actualización editorial sin cambios normativos: nueva fecha de edición, ISBN y rotación de comité editorial (107 car.) | n/a (sin cambios) | No (4/4) | Correcto | Los 4 Hunks son mes, nombres del comité, ISBN y fecha de corte; ningún artículo cambia. | Conclusión confirmada (14-12-2026) |
| 4 | ley-compras-publicas | 12-12-2024 → 11-07-2025 | NOISE (revisión humana; etapa 3 original: CRITICAL) | NONE | Nueva versión vigente desde 11-JUL-2025 (Ley 21755) y nueva regla de feriados/permisos para jueces del TCP (106 car.) | 2/2 (análisis original) | No (2/2) | Impreciso como crítico (corregido por la revisión humana) | El único cambio de contenido es una regla interna del Tribunal de Contratación Pública (nota 4). El Evento conserva el análisis original y las 2 citas verificaron. | Reclasificado como ruido (revisión humana). Conclusión confirmada (14-12-2026) |
| 5 | ley-compras-publicas | 11-07-2025 → 05-02-2026 | NOISE (revisión humana; etapa 3 original: CRITICAL) | NONE | Art. 4° Ley 19.886: inhabilidad por condenas laborales ahora remite expresamente al Art. 35 septies — nueva obligación de verificación cruzada (142 car.) | 2/2 (análisis original) | No (2/2) | Impreciso como crítico (corregido por la revisión humana) | El cambio es una remisión de una frase a un artículo que ya existía en la versión anterior (nota 5). El título original ("nueva obligación") se conserva tal como lo dijo el modelo. | Reclasificado como ruido (revisión humana). Conclusión confirmada (14-12-2026) |
| 6 | ley-compras-publicas | 05-02-2026 → 01-11-2026 | CRITICAL (etapa 3) | MEDIUM | Ley 21850 amplía exclusiones aplicables a concesiones de obra pública: se agrega art. 35 ter como norma inaplicable (Ley 19.886 v4) (131 car.) | 2/2 | No (2/2) | Correcto con reservas | El cambio es real (se agrega "35 ter" a la lista). El impacto agrega una conjetura sobre reclamos (nota 6). Con el guardrail nuevo, las 2 citas verifican. | Conclusión confirmada (14-12-2026) |
| 7 | ley-pago-30-dias | 17-05-2019 → 12-12-2019 | CRITICAL (etapa 3) | HIGH | Eliminación del régimen transitorio de 60 días para pago a proveedores: plazo máximo pasa directamente a 30 días desde dic-2019 (127 car.) | 2/2 | No (2/2) | Correcto con reservas | El Hunk elimina el régimen de 60 días; "desde dic-2019" no sale del diff (nota 7). | Conclusión confirmada (14-12-2026) |
| 8 | ley-pago-30-dias | 12-12-2019 → 21-01-2020 | CRITICAL (etapa 3) | MEDIUM | Versión actualizada a Ley 21.203 (21-ENE-2020): nueva excepción silvoagropecuaria/pesca/minería en guías de despacho electrónicas (129 car.) | 2/2 | No (2/2) | Revisar | El título es exacto, pero la excepción es opcional y no toca el plazo de pago (nota 8). | Mantener (14-12-2026). Conclusión confirmada (14-12-2026) |
| 9 | ordenanza-aduanas | 07-07-2023 → 23-11-2023 | CRITICAL (etapa 3) | HIGH | Ley 21632 (vigente desde 23-NOV-2023): nuevos delitos, multas mínimas duplicadas y restricciones ampliadas a convenios extintivos de acción penal (145 car.) | 11/11 | No (5/5) | Impreciso: el error del impacto persiste tras el reanálisis | El título está respaldado por los Hunks. El impacto sigue diciendo "de 3 a 8" causales y el diff dice de 1 a 8 (Reanálisis A). Las 11 citas verifican. | Reanalizado: no corrigió "de 3 a 8"; 11/11 citas verificadas. Evento se mantiene; error aceptado como limitación conocida (14-12-2026). Conclusión confirmada (14-12-2026) |
| 10 | ordenanza-aduanas | 23-11-2023 → 24-10-2024 | CRITICAL (etapa 3) | HIGH | Multa mínima por no comparecencia sube de 10% a 20% del máximo legal + nueva restricción de doble reclamo en Art. 186 (117 car.) | 3/3 | No (2/2) | Correcto | Art. 186 pasa de 10% a 20% y el inciso nuevo aparece en el Hunk; las 3 citas verifican. | Conclusión confirmada (14-12-2026) |
| 11 | ordenanza-aduanas | 24-10-2024 → 01-11-2024 | CRITICAL (etapa 3) | HIGH | Ley 21713 v4 (01-NOV-2024): plazos de reposición duplicados, nuevas multas 25% valor aduanero, valoración modificable 18 meses y casación habilitada (148 car.) | 15/18 | No (16/16) | Correcto con reservas | Cada afirmación del título está en los Hunks (nota 11). 3 citas siguen sin verificar (ver Limitaciones). | Conclusión confirmada (14-12-2026) |
| 12 | ordenanza-aduanas | 01-11-2024 → 01-01-2025 | CRITICAL (etapa 3) | HIGH | Nueva versión vigente desde 01-ENE-2025: notificaciones aduaneras migran a correo electrónico obligatorio y expediente judicial pasa a ser 100% electrónico (155 car.) | 5/5 | No (5/5) | Correcto con reservas | HIGH es defendible, pero el impacto agrega una consecuencia que el texto no dice (nota 12). | Conclusión confirmada (14-12-2026) |
| 13 | ordenanza-aduanas | 01-01-2025 → 11-07-2025 | CRITICAL (etapa 3) | MEDIUM | Ley 21755 (11-JUL-2025): plazos del recurso de resguardo pasan a días hábiles y referencia de notificaciones cambia a art. 92 bis (129 car.) | 3/3 | No (3/3) | Correcto con reservas | Título respaldado. Una etiqueta dice "Art. 5 inc. final" (nota 13). Las 3 citas verifican con el guardrail nuevo. | Conclusión confirmada (14-12-2026) |
| 14 | ordenanza-aduanas | 11-07-2025 → 17-09-2025 | CRITICAL (etapa 3) | HIGH | Ley 21761 amplía sanciones por falsedad en exportaciones: nuevo delito para usuarios de certificaciones falsas y funcionarios públicos cómplices (144 car.) | 4/4 | No (2/2) | Correcto | Art. 169 (uso malicioso, "origen") y Art. 169 bis (empleado público) están en los Hunks; las 4 citas verifican. | Conclusión confirmada (14-12-2026) |
| 15 | ordenanza-aduanas | 17-09-2025 → 01-11-2026 | CRITICAL (etapa 3) | HIGH | Ley 21850 endurece contrabando de tabaco: incautación de vehículos pasa de facultativa a obligatoria y se agrega pena máxima automática; nuevo Art. 178 bis fija plazo de 15 días hábiles para remate judicial (206 car.) | 4/4 | No (2/2) | Correcto con reservas | El título ya sale completo. El Art. 178 bis ahora se rotula NEW_REQUIREMENT_ADDED y las 4 citas verifican. El impacto aún tiene afirmaciones que el texto no dice (Reanálisis B). | Reanalizado: título completo y 178 bis corregido; 4/4 citas verificadas. Conclusión confirmada (14-12-2026) |

## Notas por Evento

Las cifras de citas dentro de las notas 2 a 15 son de la primera corrida (guardrail anterior, 37 de 60). Las cifras vigentes están en la tabla. Las notas 9 y 15 se complementan con los reanálisis A y B, más abajo.

Los extractos son del texto de los Hunks (`removed_text` → `added_text`), abreviados.

### Nota 2. codigo-trabajo-dt, vigencia 07-10-2026 (¿realmente crítico?)

- Hunk 1: "Edición actualizada al 1 de octubre de 2026" → "…al 7 de octubre de 2026". Hunk 2: se agrega la preposición "a" en "sujeto a limitación de jornada". Ambos son cosméticos.
- Hunk 3 (pág. 218), único con contenido normativo: se agrega al final de una nota a la Resolución exenta N° 1.059 la frase "Fue modificada por la resolución exenta N° 1250, 07.10.2026 del Ministerio del Trabajo y Previsión Social".
- El diff solo muestra que existe una resolución que modifica la nómina de empresas sin derecho a huelga (Art. 362). **No muestra el contenido de la nómina nueva.**
- El `business_impact` dice que la empresa "podría enfrentar una huelga ilegal" si quedó incluida o excluida. Eso es una hipótesis del modelo, no sale del texto. Solo afectaría a empresas que están en esa nómina.
- Las 3 citas verificaron. El cambio es real. Lo dudoso es la criticidad y el tono del impacto.
- La vigencia "07-10-2026" es la fecha de la edición (captura de Wayback del 08-10-2026, según `origin_note`).

### Nota 4. ley-compras-publicas, vigencia 11-07-2025

- Hunk 2 (pág. 25): al final del Art. 22 septies se agrega "…el uso del feriado, cometidos, comisiones de servicio y de permisos por parte de los jueces y las juezas titulares del tribunal, serán autorizadas por el Presidente del tribunal…".
- Es una regla de administración interna del Tribunal de Contratación Pública. No impone ningún plazo ni requisito a un proveedor.
- El impacto dice que podría "extender los tiempos de fallo". Es una conjetura; el texto no lo dice.
- El resto del Evento es el cambio de encabezado (Ley 21634 → Ley 21755), que es un cambio de versión, no una obligación.

### Nota 5. ley-compras-publicas, vigencia 05-02-2026

- Hunk 2 (pág. 5): en el Art. 4° inciso 2° se agrega al final "…, de conformidad con lo establecido en el artículo 35 septies." Es el único cambio de contenido.
- **Afirmación que el diff desmiente:** el impacto dice que el Art. 35 septies fue "introducido por Ley 21806, vigente desde 05-FEB-2026". El texto extraído de la versión anterior (11-07-2025) ya contiene el encabezado "Artículo 35 septies.- Sin perjuicio de las causales de inhabilidad para formar parte del Registro de Proveedores…". El artículo ya existía.
- El impacto también dice que la inhabilidad "ya no opera como regla autónoma". Es una interpretación jurídica del modelo; el diff solo muestra la remisión.
- Las 2 citas verificaron. Un cambio de una frase que remite a un artículo existente no deja claro qué debe hacer un proveedor distinto de revisar su declaración jurada.

### Nota 6. ley-compras-publicas, vigencia 01-11-2026 (Ley 21850)

- Cambio real: Art. 3 bis N°3, "los artículos 35 bis y 35 sexies" → "los artículos 35 bis, 35 ter y 35 sexies". "35 ter" aparece 2 veces en la versión anterior y 3 en la nueva.
- Cita sin verificar: el modelo citó la página 2, que es donde empieza el Hunk. El texto exacto está en la página 4 (puntaje 47,5 y 47,3 en la página citada, 100 en la página 4). **La cita es literal; el error es de página.**
- El impacto agrega que el proveedor "podría presentar reclamos… basadas en una norma que la ley declara inaplicable… inadmisibilidad". Es una conjetura del modelo.
- **Ley 21850 y el PDF propio:** el encabezado de esta Versión dice "Ultima Modificación: 17-OCT-2026 Ley 21850 Url Corta: https://bcn.cl/ryk15t". El de la Ordenanza tiene otra URL corta (`bcn.cl/WDxfcw`). Cada título describe cambios que están en los Hunks de su propio PDF (aquí, la lista del Art. 3 bis; en la Ordenanza, los Arts. 178 y 178 bis). No hay mezcla entre ambos PDFs. Lo que no se puede probar con los Hunks es que *cada uno de esos cambios* venga de la Ley 21850. Eso se infiere del encabezado.

### Nota 7. ley-pago-30-dias, vigencia 12-12-2019

- Hunk 2 (pág. 3), Artículo primero: desaparece "Las modificaciones introducidas en el inciso primero del artículo 2º de la ley Nº 19.983 entrarán en vigencia en el mes veinticinco… y durante los veinticuatro primeros meses el plazo máximo de pago será de sesenta días corridos".
- La Versión nueva dice que la ley "entrará en vigencia a partir del cuarto mes de publicada" y el Art. 2º sustituido fija "treinta días corridos". El título dice que el plazo "pasa directamente a 30 días **desde dic-2019**". El diff muestra que el texto transitorio se eliminó en la versión vigente desde 12-12-2019, pero **no dice desde qué fecha rige el plazo de 30 días**. Esa conclusión es una lectura jurídica del modelo.
- Las 2 citas verificaron.

### Nota 8. ley-pago-30-dias, vigencia 21-01-2020

- Hunk 2 (pág. 3), modificación del Art. 54 del D.L. 825: se agrega "En el caso del sector silvoagropecuario, de la pesca artesanal, y de la pequeña minería y pirquineros, las guías de despacho se podrán emitir, a elección del contribuyente, como documento electrónico o en papel."
- El título lo describe bien. Pero es una opción nueva, no una obligación, y la norma es tributaria (guías de despacho), no del plazo de pago.
- El impacto dice que un comprador que rechace guías en papel "puede retrasar el inicio del plazo de pago". Es una conjetura del modelo.
- Las 2 citas verificaron.

### Nota 9. ordenanza-aduanas, vigencia 23-11-2023

Los títulos están respaldados por los Hunks:

- "Multas mínimas duplicadas": Art. 178 numerales 1, 2 y 3, "multa de **una** a cinco veces el valor de la mercancía" → "multa de **dos** a cinco veces". El mínimo pasa de 1x a 2x. Los umbrales también cambian (10 → 20 UTM y 25 → 125 UTM).
- "Nuevos delitos": el Art. 168 bis es nuevo (dinero en efectivo o instrumentos al portador sobre 10.000 dólares sin informar).
- "Restricciones ampliadas a convenios extintivos": el Art. 189 pasa de una causal (mercancía con tributación especial sobre 25 UTM) a una lista numerada de 8.

**Citas (2/10):** de los 9 lados sin verificar, 7 corresponden a página equivocada (el modelo citó la primera página del Hunk, el texto está en la siguiente) y 2 corresponden a citas que cruzan el salto de página (Art. 168 bis y Art. 178 numeral 1). En los 9 casos el texto citado aparece literal en el Hunk. No hay citas inventadas ni parafraseadas.

**Inconsistencias dentro del propio Evento:**

- El `business_impact` dice "El Art. 189 amplía de **3** a 8 las causales"; el diff y el correo propuesto dicen de 1 a 8. El diff respalda "1 a 8".
- El impacto dice que Aduanas responde al Ministerio Público en 30 días "antes de que éste actúe de oficio". El texto dice que el Servicio debe presentar denuncia o querella, o manifestar fundadamente su decisión en contrario, en 30 días corridos (el Ministerio Público puede reducirlo a 5 días hábiles). "Antes de que éste actúe de oficio" no aparece en el Hunk.

### Nota 11. ordenanza-aduanas, vigencia 01-11-2024

Cada afirmación del título aparece en los Hunks:

- Reposición: "plazo… será de quince días" → "treinta días"; "cincuenta días" → "noventa días"; "no interrumpirá el plazo" → "suspenderá el plazo".
- "25% valor aduanero": Art. 176 letras p) y q), "multa de hasta el 25% del valor aduanero".
- "18 meses": Art. 92 ter, "no podrá exceder los dieciocho meses desde la fecha de legalización".
- "Casación": Art. 129 D, "sólo podrá interponerse el recurso de apelación" → "los recursos de apelación y casación en la forma".

**Citas (6/18):** 12 cambios sin verificar, con 19 lados fallidos: 12 por página equivocada y 7 por cruce de página. Los 19 aparecen literales en el Hunk. Es el Evento con más cambios (18) y con el título más recargado (el impacto lista 8 consecuencias y el título nombra 4).

**Un detalle del impacto:** dice que hay que declarar "en la DIN" que el valor está sujeto a revisión. El texto dice "al momento de la legalización de la importación". "DIN" no aparece en el Hunk.

### Nota 12. ordenanza-aduanas, vigencia 01-01-2025 (¿severidad HIGH?)

- Respaldado: Art. 25 bis nuevo ("Toda notificación que deba realizar el Servicio Nacional de Aduanas se practicará por correo electrónico…"), obligación de declarar un correo en la primera presentación, Art. 127 de carta certificada a correo electrónico, y proceso judicial "en soporte electrónico". Las 5 citas verificaron.
- **HIGH es defendible:** afecta a cualquier importador o agente que actúe ante Aduanas, y las notificaciones por correo se entienden válidas aunque el interesado no las reciba, salvo caso fortuito o fuerza mayor (texto del Hunk).
- **Reserva:** el impacto dice que podría haber "inadmisibilidad de reclamos por omisión de designación de correo". El Hunk dice otra cosa: si se omite la designación, "el Tribunal dispondrá que ella se realice en un plazo de cinco días, bajo apercibimiento…" de notificar por el medio general. La inadmisibilidad no aparece. El impacto también habla de "ejecutoriedad… sin posibilidad de defensa", que es una conjetura.
- La categoría de riesgo es `PLAZOS`, pero el contenido es sobre notificaciones. Es un detalle de clasificación.

### Nota 13. ordenanza-aduanas, vigencia 11-07-2025

- Respaldado: "Los plazos a que se refiere el inciso segundo serán de días hábiles. Se entiende que son inhábiles los días sábado, domingo y festivos." El inciso segundo es el del recurso de resguardo (décimo día y quinto día), que está en el mismo Hunk. También "92 ter" → "92 bis" en la referencia supletoria de notificaciones.
- La cita sin verificar (Art. 25 bis inc. 5) tiene el texto completo en el Hunk, pero cruza el salto entre las páginas 8 y 9. El otro lado de esa cita está en la página 9.
- El cambio rotula el artículo como "Art. 5 inc. final". El texto de los derechos de las personas aparece como "Artículo 8 bis" en el Evento del 01-11-2024. Es probable que "Art. 5" sea el número de página, no del artículo. Es un error de etiqueta, no de contenido.

### Nota 15. ordenanza-aduanas, vigencia 01-11-2026 (Ley 21850)

- Respaldado: Art. 178, "el Ministerio Público **podrá** solicitar… la incautación de los vehículos" → "**deberá** solicitar". Frase nueva "se aplicará el maximum de la pena… aumentada en un grado… decreto ley N° 828, de 1974… tabaco". Art. 178 bis nuevo, "llamado a remate… en el plazo máximo de 15 días hábiles contados desde la recepción de la orden judicial de remate".
- **El título mide exactamente 200 caracteres y termina en "remate jud"**, es decir, está cortado en mitad de palabra (probable tope de largo).
- **Cita sin verificar (3/4):** es el Art. 178 bis. El modelo la rotuló `DEADLINE_SHORTENED` con la cita "antes" vacía. El guardrail solo trata un lado vacío como válido cuando el tipo es `NEW_REQUIREMENT_ADDED` o `REQUIREMENT_REMOVED`. Por eso ese lado quedó en 0,0. El otro lado cita la página 58; el texto está en la página 59. El texto es real.
- **Alcance exagerado en el impacto:** dice que cualquier vehículo "DEBE ser incautado… sin posibilidad de oposición". El texto obliga al Ministerio Público a *solicitar* la incautación, y solo "en caso de mercancía afecta a tributación especial o adicional". "Sin posibilidad de oposición" y "cobertura de seguros de flota" no aparecen en el Hunk.
- **Ley 21850 en cada PDF:** ver la nota 6. El encabezado de este PDF dice "Ultima Modificación: 17-OCT-2026 Ley 21850 Url Corta: https://bcn.cl/WDxfcw". Los cambios del título están en los Hunks de este PDF.

### Eventos sin nota propia

Los Eventos 1, 3, 10 y 14 no tienen nota porque no encontré nada que corregir. En el 10 (24-10-2024) la cita "antes" del inciso nuevo del Art. 186 es "INCISO ELIMINADO.", que sí está en la Versión anterior; el título lo presenta como una "nueva restricción". Es coherente con el texto, pero la usuaria puede querer saber que el inciso estaba derogado y se restablece con contenido nuevo.

## Reanálisis con Bedrock (ejecutados por la usuaria)

Comando: `backfill.py --replace --yes --reanalyze ordenanza-aduanas:2023-11-23 --reanalyze ordenanza-aduanas:2026-11-01`. Antes = copia en `local_data/cache_backup/config/` (idéntica a la de `local/`). Después = `config/analysis_cache/ordenanza-aduanas/`. No se corrigió ningún texto del modelo. Los Hunks son los de `local_data/s3/diffs/` de cada par.

### Reanálisis A. ordenanza-aduanas, vigencia 23-11-2023 ("de 3 a 8 causales")

| Campo | Antes | Después |
|---|---|---|
| Severidad | HIGH | HIGH |
| Título | 145 caracteres | idéntico |
| Cambios | 10 | 11 (el Art. 178 Nº 1, 2 y 3 se separó en "Nº 1" y "Nº 2 y Nº 3") |
| "de 3 a 8" en `business_impact` | Sí | **Sí. No se corrigió.** |
| Art. 189, `delta_type` del plazo de 30 días | DEADLINE_SHORTENED | DEADLINE_SHORTENED |
| Citas verificadas | 2/10 con el guardrail anterior (primera corrida) | 11/11 con el guardrail nuevo |
| Acciones propuestas | correo, plazo, checklist | correo, checklist, plazo con fecha 23-10-2024 |

- **Contra los Hunks:** el Hunk 5 (Art. 189) tenía una causal (contrabando de mercancía con tributación especial sobre 25 UTM) y ahora tiene una lista numerada de 8. El diff respalda "de 1 a 8". El mismo Evento lo dice así en el rótulo del cambio ("de 1 a 8 causales") y en el correo propuesto ("Se agregan 7 nuevas causales"), pero el `business_impact` sigue diciendo "de 3 a 8". El Evento queda con dos cifras distintas.
- **Corregido:** la frase "antes de que éste actúe de oficio" ya no aparece en el impacto. El texto nuevo del Hunk sí dice que, ante la negativa o el silencio de Aduanas, el Ministerio Público podrá iniciar de oficio la investigación, y el correo nuevo lo reporta así.
- **Errores o puntos nuevos:**
  - El impacto empieza con "El equipo opera bajo una versión derogada (v1, Ley 21582…)". Las fechas salen del encabezado (v1 termina el 22-11-2023), pero que el equipo opere con esa versión es un supuesto del modelo.
  - El plazo de 30 días del Art. 189 es del Servicio de Aduanas para presentar denuncia o querella tras la comunicación del Ministerio Público. Se sigue rotulando DEADLINE_SHORTENED aunque es un plazo nuevo, no uno acortado.
  - La acción "VENCIMIENTO" usa la fecha 23-10-2024 (fin de vigencia del encabezado). Es una fecha pasada, y la acción está SUPERSEDED.
  - La acción de checklist del Art. 178 Nº 1 pide "incluir el contrabando de efectivo (art. 168 bis) en la lista de reincidencias agravadas". No verifiqué esa frase contra los Hunks.

### Reanálisis B. ordenanza-aduanas, vigencia 01-11-2026 (título y Art. 178 bis)

| Campo | Antes | Después |
|---|---|---|
| Severidad | HIGH | HIGH |
| Título | 205 caracteres, termina en "remate judicial" ("pena máxima aumentada") | 206 caracteres, termina en "remate judicial" ("pena máxima automática") |
| Cambios | 4 | 4 |
| Art. 178 bis, `delta_type` | DEADLINE_SHORTENED | **NEW_REQUIREMENT_ADDED** (corregido) |
| Citas verificadas | 3/4 con el guardrail anterior | 4/4 (el Art. 178 bis verifica en la página 59) |

- **Título:** se ve completo porque el Pipeline ya no lo recorta. El Evento guardado tiene el título de 206 caracteres, igual al de la caché.
- **Art. 178 bis:** el Hunk lo muestra como artículo nuevo. Ahora se rotula como requisito nuevo, y el lado "antes" vacío es válido para ese tipo.
- **Corregido:** ya no aparecen "sin posibilidad de oposición" ni "cobertura de seguros de flota".
- **Errores o puntos nuevos:**
  - El impacto dice que el vehículo "quedará retenido de pleno derecho durante toda la investigación". El Hunk dice que el Ministerio Público "deberá solicitar" la incautación, en caso de mercancía con tributación especial o adicional. "De pleno derecho" no aparece.
  - El impacto dice que el Art. 178 bis acelera "la pérdida definitiva del activo si no se actúa judicialmente a tiempo". El Hunk fija 15 días hábiles para que la Dirección de Crédito Prendario llame a remate desde la orden judicial. No dice que la empresa deba actuar en ese plazo.

## Resumen agregado

| Indicador | Valor |
|---|---|
| Eventos | 15: **11 CRITICAL** y **4 NOISE** |
| NOISE | 2 cosméticos (etapa 2, `codigo-trabajo-dt`) y 2 reclasificados por revisión humana (`ley-compras-publicas` 11-07-2025 y 05-02-2026) |
| Severidad de los CRITICAL | 7 HIGH y 4 MEDIUM |
| Eventos con truncado | 0 de 15 |
| Citas verificadas **antes** del guardrail nuevo | 37 de 60 (61,7 %), primera corrida |
| Citas verificadas **después** del guardrail nuevo | **58 de 61 (95,1 %)** con los datos actuales (el reanálisis A agregó un cambio) |
| Referencia con la caché antigua | 56 de 60 (93,3 %): efecto del guardrail solo, medido con `backend/scripts/reverify_citations.py` antes del reanálisis |
| Acciones PENDING_APPROVAL | 12: las 3 del último CRITICAL de cada una de las 4 Fuentes |
| Acciones SUPERSEDED | 21: todas de CRITICAL anteriores de `ley-pago-30-dias` y `ordenanza-aduanas` |
| Acciones de los 2 Eventos reclasificados | 0 (3 descartadas en cada uno, `discarded_actions`) |

### Costo aproximado de Bedrock

| Concepto | Cálculo | USD |
|---|---|---|
| Carga inicial | dato de la tarea 24.1 | 1,2 a 1,4 |
| Intentos previos | dato de la usuaria | 0,15 |
| Reanálisis, salida | 7.604 + 3.239 + 3.316 = 14.159 tokens × 15 USD por millón | 0,21 |
| Reanálisis, entrada | ≈ 31.450 tokens × 3 USD por millón (detalle abajo) | 0,09 |
| **Total aproximado** | | **≈ 1,7 a 1,9** |

Entrada del reanálisis, estimada con `build_user_prompt` sobre los Hunks de cada par y las constantes de `backend/norma/backfill.py` (3,5 caracteres por token y 2.000 tokens fijos de sistema y herramienta):

- Par 23-11-2023: 33.706 caracteres ≈ 9.630 tokens + 2.000 = 11.630.
- Par 01-11-2026: 21.438 caracteres ≈ 6.125 tokens + 2.000 = 8.125.
- Reintento: el log tiene 3 llamadas para 2 pares. El orden (7.604, 3.239, 3.316) calza con un reintento del par de 2026, porque un reintento del par de 2023 devolvería otra salida cercana a 7.600 tokens. Es una inferencia: el log no dice qué par se reintentó. Entrada del reintento ≈ 8.125 + 3.239 (respuesta previa) + unos 300 (mensaje de reintento) ≈ 11.700.
- Suma: 11.630 + 8.125 + 11.700 ≈ 31.450 tokens.
- Es una estimación. El log solo guardó los tokens de salida, no los de entrada reales.

## Limitaciones conocidas

1. **3 citas siguen sin verificar** (todas en `ordenanza-aduanas` 01-11-2024, 15/18):
   - Art. 128 bis (cambio de autoridad aprobatoria): puntajes 48,9 y 48,7, sin discrepancia numérica. El modelo citó las páginas 36 y 38. Según la evaluación previa, el texto está en la página 41, fuera de la página citada y de la siguiente.
   - Art. 176 letras m), p) y q): puntaje "antes" 100 y "después" 52,2, con discrepancia numérica en el lado "después".
   - Art. 202 bis: puntaje "antes" 100 y "después" 51,6, con discrepancia numérica en el lado "después".
   La interfaz las muestra como no verificadas. El guardrail no mira `página + 2`.
2. **Títulos de más de 120 caracteres.** El prompt pide 120. 11 de los 15 Eventos lo superan, hasta 206 caracteres (`ordenanza-aduanas` 01-11-2026). El título se guarda completo.
3. **`pipeline_outcome = COSMETIC_DISCARDED` en la reclasificación humana.** Las 2 Versiones de `ley-compras-publicas` reclasificadas (11-07-2025 y 05-02-2026) tienen este valor, aunque no las descartó la etapa 2. Su `stage_stopped` sigue siendo `STAGE_3_CRITICAL` y su `human_review` indica que fue una decisión de una persona.
4. **El texto del modelo no se corrigió.** Los Eventos reclasificados conservan su título y su impacto originales (el del 05-02-2026 sigue titulado "nueva obligación de verificación cruzada"). Varios impactos tienen conjeturas que el diff no respalda (notas 2, 5, 6, 8, 9, 11, 12 y reanálisis A y B).
5. **Error "de 3 a 8" causales en `ordenanza-aduanas` 23-11-2023 (aceptado por la usuaria el 14-12-2026).** El `business_impact` del reanálisis A dice "de 3 a 8" causales del Art. 189. El detalle del cambio y la acción propuesta dicen correctamente "de 1 a 8", igual que el diff. El Evento se mantiene y el texto del modelo no se edita. Repetir el reanálisis cuesta del orden de 0,1 a 0,15 USD por par (estimación a partir de este reanálisis) y no hay garantía de que lo corrija.
6. **Vigencia en `codigo-trabajo-dt`:** es la fecha de la edición, no la de entrada en vigor de una norma.

## Decisiones de la usuaria (14-12-2026)

La usuaria revisó el borrador y decidió lo siguiente. La tabla final de arriba ya incorpora el resultado de la corrida con el guardrail nuevo y el reanálisis.

1. **Guardrail con página contigua (aprobado).** Las 33 citas fallidas eran literales del Hunk, pero el modelo citó la página donde empieza y el texto estaba en la siguiente (23 casos) o cruzaba el salto (10). El Guardrail_de_Citas ahora evalúa la página citada, la siguiente y ambas concatenadas (Req. 8.12). Se mantienen el umbral de 92, el tope de 91 con `numeric_mismatch`, el 0 con cita vacía o página inexistente y la regla del lado vacío. No mira `página + 2`.
   Efecto medido sobre los 60 cambios actuales (script de solo lectura `backend/scripts/reverify_citations.py`): **de 37 verificados (61,7 %) a 56 (93,3 %)**. Siguen sin verificar 4: Art. 128 bis (el modelo citó la página 38 y el texto está en la 41), Art. 176 letras m), p) y q) y Art. 202 bis (un número citado no coincide con el PDF) y Art. 178 bis (lado vacío con tipo `DEADLINE_SHORTENED`).
2. **Compras 2025-07-11 y 2026-02-05 pasan a ruido por decisión humana.** Se declara en `config/history.demo.yaml` (`review`). El Evento queda como ruido "reclasificado en revisión humana", con el motivo y la fecha de la revisión (14-12-2026), sin acciones propuestas y con el análisis original del modelo disponible, marcado como tal.
3. **Pago-30 2020-01-21: se mantiene como está.**
4. **Reanálisis con Bedrock de dos pares:** ordenanza-aduanas 2023-11-23 ("de 3 a 8 causales", el diff dice de 1 a 8) y 2026-11-01 (título cortado). Lo ejecuta la usuaria. Copia de los dos archivos de caché originales en `local_data/cache_backup/` (carpetas `config/` y `local/`).
   **Causa del título cortado:** el modelo devolvió 205 caracteres y el Pipeline guardaba `summary_title[:200]`, que cortó "remate judicial" a mitad de palabra. El prompt pide 120, pero el modelo lo ignora a menudo (títulos de hasta 205 en la caché). Se quitó el recorte: el título se guarda completo.
5. **Decisiones finales (14-12-2026):** `ordenanza-aduanas` 23-11-2023 se mantiene y el error "de 3 a 8" se acepta como limitación conocida. `codigo-trabajo-dt` 07-10-2026 se mantiene. La columna "Conclusión" queda confirmada tal como está.

## Pendientes de la usuaria: resueltos (14-12-2026)

La revisión de la usuaria quedó completa. Decisiones finales:

1. **`ordenanza-aduanas` 23-11-2023 ("de 3 a 8"):** aceptado como limitación conocida (Limitaciones, punto 5). El Evento se mantiene y el texto del modelo no se edita.
2. **`codigo-trabajo-dt` 07-10-2026:** se mantiene. `ley-pago-30-dias` 21-01-2020 ya estaba en "Mantener".
3. **Columna "Conclusión":** confirmada por la usuaria tal como está.
