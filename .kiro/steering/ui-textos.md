---
inclusion: fileMatch
fileMatchPattern: "frontend/src/**"
---

# Interfaz y textos

## Estilo visual

- Sobrio, tipo GitHub Pull Request + Linear. Fondo claro, bordes `slate`, sin degradados ni chats.
- Colores con significado fijo: rojo = crítico, gris = ruido o sin cambios, ámbar = pendiente o advertencia, verde = ejecutado o verificado.
- El color nunca es la única señal: acompañar con icono, forma o texto (`+`/`-` en diffs, "!" en críticos).
- Lo propio de la demo pública se muestra solo en la etiqueta "Demo pública" de la barra superior y en el destinatario fijo de las acciones. El resto de la interfaz es igual a la de una instalación real.

## Textos

- Español de Chile, tuteo ("Revisa", "Sube"). Frases cortas y en lenguaje de trabajo, no técnico.
- Usar los términos de `product.md`: fuente, versión, revisión, evento, acción propuesta.
- No mostrar jerga interna en la interfaz principal: nada de "ciclo", "hunk", "pipeline", "stage", "tokens" ni nombres de etapas en inglés. Los detalles técnicos van en una sección plegable "Cómo se analizó".
- Fechas: `13-12-2026` en tablas y `13 dic 2026` en líneas de tiempo. Horas en `America/Santiago`.
- Siempre distinguir "vigente desde" o "publicada el" (fecha del documento) de "procesada el" (fecha de Norma Clara).

## Accesibilidad

- Todo elemento clicable es un `button` o un `a`, con foco visible y navegable por teclado.
- Las líneas de tiempo usan `aria-current` en el elemento seleccionado y `aria-label` con versión, fecha y resultado.
- Contraste mínimo AA en texto.
