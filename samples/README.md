# Casos de muestra

Todos los PDFs base son documentos oficiales del **Servicio Nacional de Aduanas de Chile**, descargados el 13-12-2026 desde la página [Resoluciones 2026](https://www.aduana.cl/resoluciones-2026/aduana/2026-01-08/103441.html). Las variantes se derivan de esos PDFs con scripts reproducibles; no hay documentos escritos a mano.

| Caso | Archivos | Fuente oficial | Qué se espera |
| :-- | :-- | :-- | :-- |
| `case_1_no_change` | `v1_official.pdf`, `v2_official_identical.pdf` (copia byte a byte) | [Resolución Exenta 98-2026-00393](https://www.aduana.cl/aduana/site/docs/20260108/20260108103441/resolucion_exenta_98_2026_00393_del_16_06_2026.pdf) (10 páginas) | `NO_CHANGE` en la Etapa 0 (mismo SHA-256) |
| `case_2_cosmetic_noise` | `v1_official.pdf`, `v2_cosmetic_reupload.pdf` | [Resolución Exenta 98-2026-01844](https://www.aduana.cl/aduana/site/docs/20260108/20260108103441/resolucion_exenta___flujo__98_2026_01844.pdf) (11 páginas) | `NOISE` en la Etapa 1: solo cambia el pie con la fecha de impresión |
| `case_3_critical_change` | `v1_official.pdf`, `v2_modified.pdf`, `replacements.json` | [Resolución Exenta 98-2026-00599](https://www.aduana.cl/aduana/site/docs/20260108/20260108103441/res__599_2026.pdf) (53 páginas, Apéndice X del Capítulo III del Compendio de Normas Aduaneras, sustancias controladas por el Protocolo de Montreal) | `CRITICAL` en la Etapa 3 con tres citas verificadas |

## Cómo se generan las variantes

```bash
.venv/bin/python backend/scripts/make_cosmetic_variant.py   # caso 2
.venv/bin/python backend/scripts/make_critical_variant.py   # caso 3
```

- **Caso 2**: `make_cosmetic_variant.py` agrega a cada página un pie "Documento impreso el 13-12-2026 09:41 desde www.aduana.cl - pág. N" y actualiza la fecha de modificación de los metadatos. El cuerpo no cambia.
- **Caso 3**: `make_critical_variant.py` aplica los reemplazos de `replacements.json` con redacción e inserción de PyMuPDF sobre el PDF oficial:
  - Numeral 2.5 (pág. 12): el plazo para subsanar la solicitud de inscripción baja de 5 a 2 días hábiles.
  - Numeral 3.1 (pág. 13): la distribución de volúmenes máximos pasa de 80% / 17% a 70% / 27%.
  - Numeral 3.3 (pág. 13): el período de postulación pasa de "1 de agosto - 30 de septiembre" a "1 de febrero - 15 de marzo de 2027".

  La Resolución 98-2026-00599 es en sí una resolución modificatoria del Compendio de Normas Aduaneras. La variante `v2` **simula** una modificación posterior del mismo tipo (plazos y porcentajes), con fechas posteriores a la evaluación del jurado; no corresponde a una resolución publicada. Para usar una modificatoria real, reemplaza `v2_modified.pdf` por el PDF oficial y actualiza `backend/norma/analysis/fixtures/case_3.json`.

`samples/` se incluye en el paquete de Lambda para que la demo en línea no dependa de la disponibilidad del portal de Aduanas.
