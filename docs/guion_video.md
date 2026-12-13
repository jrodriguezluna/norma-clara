# Guion del video (máximo 5 minutos)

Duración objetivo: **4:30**, para dejar margen bajo el límite de 5:00 que descalifica. Grabar sobre la demo desplegada en AWS (Amplify + API Gateway), no sobre la local. Antes de grabar: ejecutar "Reiniciar demo" en el Radar y esperar un minuto (límite de reinicios).

| Tiempo | Pantalla | Qué decir |
| :-- | :-- | :-- |
| 0:00 – 0:30 | Radar vacío de alertas o portada con el problema | Un equipo de comercio exterior o licitaciones pierde una oportunidad, o queda con una carga retenida, por una línea que cambió en la página 12 de una resolución de 53 páginas. Hoy esos PDFs se revisan a mano y cada re-subida cosmética genera una falsa alarma. |
| 0:30 – 1:00 | Radar: tres tarjetas y tabla de fuentes | Norma Clara funciona como un Pull Request de GitHub para normas. Vigila documentos oficiales del Servicio Nacional de Aduanas, descarta el ruido y convierte los cambios reales en acciones que el equipo aprueba. |
| 1:00 – 1:40 | Diagrama de arquitectura del README | Componentes: EventBridge Scheduler revisa cada 6 horas; Lambda calcula SHA-256, extrae texto con PyMuPDF (Textract solo si el PDF es escaneado) y compara párrafos; Bedrock (Claude Sonnet 4.6, Tool Use forzado) recibe solo los bloques modificados; un guardrail en Python verifica cada cita; S3 guarda versiones inmutables y DynamoDB el historial; SES y EventBridge Scheduler ejecutan las acciones; el frontend vive en Amplify. |
| 1:40 – 2:00 | Caso 1: "Ejecutar ciclo en vivo" | Sin cambios: el hash es idéntico y el ciclo termina en milisegundos, sin extraer texto ni gastar tokens. |
| 2:00 – 2:30 | Registro de Ruido | Caso 2: Aduanas volvió a subir la resolución con otra fecha de impresión en el pie. El embudo la descartó en la etapa de diff: cero alertas, y queda auditado con el motivo. |
| 2:30 – 3:30 | Caso 3: ciclo en vivo → Stepper → Legal PR Diff | Ahora un cambio silencioso real en la resolución de sustancias controladas: el plazo para subsanar baja de 5 a 2 días hábiles, la cuota de importadores históricos baja del 80% al 70% y la postulación 2027 cierra el 15 de marzo. Solo se enviaron los bloques cambiados: 97% menos tokens. Cada cita está verificada contra el PDF; el botón abre el PDF oficial en la página exacta. Si el modelo alterara un número, la cita se marca como no verificada. |
| 3:30 – 4:15 | Consola de acciones → "Aprobar y ejecutar" → bandeja de correo | El agente propone tres acciones. Edito el asunto, apruebo el correo y llega por SES al responsable; el recordatorio queda programado en EventBridge Scheduler el día anterior al plazo y se descarga como `.ics`; el ítem entra al checklist. Nada se ejecuta sin aprobación humana. |
| 4:15 – 4:30 | README / cierre | Todo es serverless y cuesta casi cero en reposo. Repositorio público con pruebas basadas en propiedades y despliegue con SAM. |

## Lista de verificación antes de publicar

- [ ] Duración final menor a 5:00 (medir el archivo exportado).
- [ ] No aparecen credenciales, ARN de cuenta ni correos personales en pantalla.
- [ ] El correo real de SES y el `.ics` se ven en pantalla.
- [ ] Enlace del video agregado al `README.md`.
