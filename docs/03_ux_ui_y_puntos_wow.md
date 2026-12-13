# 03. Especificación UX/UI "Legal PR Diff" y Puntos WOW

> **Actualización (spec `.kiro/specs/norma-clara`)**: el nombre del producto es **Norma Clara**. Tras "Aprobar y ejecutar" la tarjeta enlaza al artefacto real (`.eml` del correo enviado por SES o `.ics` del recordatorio en EventBridge Scheduler). El diff por palabra antepone `+`/`-` además del color. Si una acción trae una fecha ya vencida, la consola pide editarla antes de aprobar. El Stepper muestra "(análisis en caché)" y el estado rojo "Análisis pendiente, se reintentará en el próximo ciclo".


## 1. Filosofía Visual: Precisión B2B, Cero "Slop de IA"

En la categoría de **Productividad laboral**, la mayoría de proyectos se ven iguales: chatbots con degradados morados, íconos de estrellas brillantes y muros de texto sin fuente. Para diferenciarte al primer segundo, tu interfaz debe sentirse como **software real de auditoría e ingeniería** (inspirado en **GitHub Pull Requests** + **Linear**).

### Sistema de Diseño (Tailwind CSS)
* **Paleta base (Modo claro profesional o Dark Mode sobrio, elegir UNO y mantenerlo impecable):**
  * Fondo principal: `#F8FAFC` (`slate-50`) | Superficies/Tarjetas: `#FFFFFF` con borde `1px solid #E2E8F0` (`slate-200`).
  * Texto primario: `#0F172A` (`slate-900`) | Texto secundario: `#475569` (`slate-600`).
* **Paleta semántica forense (solo para estados y diffs):**
  * Eliminado / `v1` (Antes): Fondo `#FEF2F2` (`red-50`), resaltado de palabra `#FECACA` (`red-200`), texto `#991B1B` (`red-800`).
  * Insertado / `v2` (Después): Fondo `#F0FDF4` (`green-50`), resaltado de palabra `#BBF7D0` (`green-200`), texto `#166534` (`green-800`).
  * Crítico: `#DC2626` (`red-600`) | Ruido descartado: `#64748B` (`slate-500`) | Cita verificada: `#059669` (`emerald-600`).
* **Tipografía:**
  * Interfaz general: `Inter` o `Plus Jakarta Sans`.
  * Datos forenses (hashes `SHA-256`, números de página, referencias de cláusulas, `%` de tokens ahorrados): `JetBrains Mono` o `Fira Code`.

---

## 2. Las 3 Vistas Exactas (Wireframes y Comportamiento)

### Vista 1: Radar de Vigilancia (Home)
Es el punto de entrada. Comunica en 3 segundos que el agente trabaja de forma autónoma y filtra ruido.

```text
+-----------------------------------------------------------------------------------+
| [Logo] Compliance Sentinel   |  [Radar]  [Registro de Ruido (14)]                 |
+-----------------------------------------------------------------------------------+
| +----------------------+  +-------------------------+  +------------------------+ |
| | DOCUMENTOS VIGILADOS |  | RUIDO DESCARTADO (0 SPAM)|  | CAMBIOS CRÍTICOS       | |
| |          4           |  |           14            |  |           1            | |
| +----------------------+  +-------------------------+  +------------------------+ |
|                                                                                   |
| Fuentes Oficiales Monitoreadas                    [ > Ejecutar ciclo en vivo ]    |
| +-------------------------------------------------------------------------------+ |
| | Documento / Organismo       | Versión | Última rev. | Estado          | Acción| |
| |-----------------------------|---------|-------------|-----------------|-------| |
| | Bases Lic. 4412-LQ26 (MP)   | v2      | Hace 2 min  | [CRÍTICO]       | Ver ->| |
| | Res. Exenta 1842 (Aduanas)  | v1.1    | Hace 15 min | [Ruido filtrado]| Log ->| |
| | Compendio Cap. III (Aduanas)| v1      | Hace 1 hora | [Sin cambios]   | OK    | |
| +-------------------------------------------------------------------------------+ |
+-----------------------------------------------------------------------------------+
```

* **Micro-interacción estrella (Demo en vivo):** Al presionar **`Ejecutar ciclo en vivo`**, aparece un *stepper* horizontal minimalista en tiempo real que muestra el embudo ejecutándose:
  `[1. SHA-256 ✓]` → `[2. Diff Estructural ✓]` → `[3. Bedrock Semántico (89% menos tokens) ✓]` → `[4. Guardrail Citas ✓]`
  Si el documento es ruido cosmético, el *stepper* se detiene en el paso 2 o 3 con etiqueta gris `Cosmético descartado — 0 alertas`.

---

### Vista 2: Inspector "Legal PR Diff" (Pantalla Estrella)
Al hacer clic en `Ver ->` sobre un cambio crítico, se abre el inspector forense.

```text
+-----------------------------------------------------------------------------------+
| <- Volver al Radar   |   Bases Licitación 4412-LQ26 (v1 -> v2)                    |
| [CRÍTICO] Aumento de garantía de fiel cumplimiento del 5% al 10%                  |
| [✓ Citas verificadas determinísticamente (100%)]   [Abrir PDF v1]  [Abrir PDF v2] |
+-----------------------------------------------------------------------------------+
| IMPACTO OPERATIVO:                                                                |
| Si la oferta actual mantiene el 5% de garantía, quedará inadmisible en apertura.  |
+-----------------------------------------------------------------------------------+
| Numeral 8.2 - Garantía de Fiel Cumplimiento                                       |
| +--------------------------------------+ +--------------------------------------+ |
| | ANTES (v1 — Pág. 14)                 | | DESPUÉS (v2 — Pág. 14)               | |
| |--------------------------------------| |--------------------------------------| |
| | ...presentar boleta de garantía      | | ...presentar boleta de garantía      | |
| | equivalente al [5%] del monto total  | | equivalente al [10%] del monto total | |
| | del contrato.                        | | del contrato [dentro de 5 días       | |
| |                                      | | hábiles].                            | |
| +--------------------------------------+ +--------------------------------------+ |
|                                                                                   |
| ACCIONES PROPUESTAS POR EL AGENTE (Human-in-the-Loop)                             |
| [Tarjeta 1: Borrador de Correo]  [Tarjeta 2: Evento Plazo]  [Tarjeta 3: Checklist]|
+-----------------------------------------------------------------------------------+
```

* **Detalle crítico del Diff:** Usar una librería ligera de diff en frontend (como `diff` en npm) sobre `verbatim_before` y `verbatim_after` para resaltar **a nivel de palabra** exactamente qué cambió (ej. `5%` en rojo vs `10%` en verde).
* **Trazabilidad forense:** Los botones `Abrir PDF v1` y `Abrir PDF v2` abren las Pre-Signed URLs de S3 en una nueva pestaña (si es posible con `#page=14` al final de la URL para que el navegador salte directo a la página exacta).
* **Transparencia del Guardrail:** Al pasar el cursor sobre el badge `✓ Citas verificadas determinísticamente`, un tooltip muestra: `Verificado contra texto extraído de v1 (pág. 14) y v2 (pág. 14) — Score: 100/100`.

---

### Vista 3: Consola de Acciones del Agente + Pestaña de Ruido Descartado

#### A. Consola de Acciones (Integrada al pie de Vista 2 o en panel lateral)
Cada acción generada por Bedrock se muestra como una tarjeta editable:
* **Encabezado:** Tipo de acción (`Borrador de Correo`, `Evento en Calendario`, `Ítem de Checklist`) + Rol destino (`Finanzas / Tesorería`).
* **Cuerpo editable:** El usuario puede editar el asunto, el cuerpo del correo o la fecha antes de aprobar.
* **Botones:**
  * **`Aprobar y ejecutar`** (primario): llama a `POST .../dispatch`, muestra un spinner breve y cambia la tarjeta a estado verde **`Ejecutado ✓`** con un enlace directo real (`Ver en Gmail / Calendar / Tasks ↗`) devuelto por el toolkit de integración.
  * **`Descartar`** (secundario): marca la acción como `DISMISSED` sin ejecutar nada externo.

#### B. Pestaña "Registro de Ruido Descartado"
Accesible desde la barra superior. Muestra una tabla limpia de auditoría:
* Columnas: `Fecha`, `Documento`, `Versión`, `Etapa de corte` (`Etapa 1: Diff` o `Etapa 2: Semántico`), `Motivo` (ej. *"Solo cambió fecha de impresión en pie de página y formato de tabla"*), `Alertas enviadas` (`0`).
* **Por qué suma puntos:** Demuestra que resolviste el problema real que hace fracasar a los sistemas de monitoreo en producción: el exceso de falsas alarmas.

---

## 3. Los 5 Puntos WOW que Definen la Victoria

1. **El modelo mental inmediato ("GitHub PR para leyes"):** El jurado entiende tu producto en 5 segundos sin necesidad de explicaciones largas.
2. **Prueba anti-falsos positivos en vivo:** Mostrar primero que el sistema ignora un cambio cosmético real sin molestar al equipo, y luego mostrar cómo atrapa un cambio crítico en la página 14.
3. **Cero alucinaciones demostrables:** El badge de verificación determinística + enlace directo a `PDF v1#page=14` y `PDF v2#page=14` elimina la desconfianza típica hacia la IA en temas legales.
4. **Acción real fuera de tu aplicación:** Al hacer clic en `Aprobar y ejecutar`, abrir la herramienta conectada por el toolkit del Reto 5 y mostrar el borrador de correo, evento de calendario o ticket creado de verdad.
5. **Métrica de ingeniería visible:** Mostrar en la ejecución que el embudo redujo el envío a Bedrock en $>85\%$ de tokens (solo *hunks*) y que Textract solo se dispara en PDFs escaneados.

---

## 4. Alcance Estricto: Qué Construir vs. Qué Cortar

### Construir a nivel obsesivo (80% del esfuerzo)
* Extractor por página con `PyMuPDF` + limpiador de encabezados/pies repetitivos + diff por párrafos.
* Guardrail determinístico de verificación de citas (`citation_verified`).
* Vista **Legal PR Diff** lado a lado con resaltado a nivel de palabra y links a `#page=X`.
* Mínimo **2 acciones reales conectadas** mediante el toolkit de integración del Reto 5.
* Pestaña de **Registro de Ruido Descartado** con evidencia visible.

### Cortar sin piedad (no suman puntos en la hackathon)
* Sistema de login multi-tenant, recuperación de contraseñas y gestión de roles.
* Scrapers para 5 países distintos (un conector limpio para Chile + `BaseConnector` documentado es superior).
* Chatbot abierto genérico ("Pregúntale al PDF").
* Dashboards con gráficos de torta decorativos que no aportan a la decisión.