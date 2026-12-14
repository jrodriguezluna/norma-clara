---
inclusion: always
---

# Producto: Norma Clara

Norma Clara es un monitor de **cambios silenciosos** en normas chilenas. Las leyes, normas aduaneras, bases de compras públicas y reglas laborales cambian en los sitios del Estado sin que nadie avise, y la gente se entera cuando ya tiene la consecuencia encima o en medio de un trámite. Norma Clara vigila esos documentos oficiales en PDF, descarta los cambios cosméticos y explica en lenguaje simple qué cambió, desde cuándo y qué hay que hacer.

Usuarios: equipos de pymes (importadores, proveedores del Estado, empleadores) y personas que necesitan estar al día sin leer el Diario Oficial. No son abogados ni técnicos. Dominios actuales: `ADUANA`, `LICITACION`, `LABORAL`.

Visión a futuro (fuera del alcance actual): que el usuario agregue sus propias fuentes desde la interfaz y que se sumen más tipos de fuente (Diario Oficial, SII, municipios). Requiere autenticación, por eso hoy las fuentes se declaran en el Archivo_de_Fuentes.

## Conceptos (usar siempre estos nombres)

- **Fuente**: un documento oficial que la app vigila (una fila del Radar).
- **Versión**: cada copia distinta de una fuente (v1, v2, ...), con su fecha de publicación o vigencia.
- **Revisión**: una pasada de vigilancia sobre una fuente. La mayoría termina "sin cambios".
- **Evento**: el resultado de comparar una versión nueva con la anterior: *ruido* (cambio cosmético, sin alerta) o *crítico* (cambio que obliga a actuar).
- **Acción propuesta**: correo, recordatorio de plazo o ítem de checklist que propone el modelo. Solo se ejecuta si una persona la aprueba.

## Reglas de honestidad (no negociables)

1. La demo pública muestra solo documentos oficiales reales y versiones realmente publicadas. No se fabrican versiones ni se editan PDFs.
2. No se inventan fechas. Cada versión muestra su fecha real de publicación o vigencia, y cada evento distingue esa fecha de la fecha en que Norma Clara lo procesó.
3. Lo importado del historial se marca como tal. No se presenta como detectado en vivo.
4. Ninguna acción sale sin aprobación humana. No se simulan aprobaciones ni decisiones de personas. La regla se aplica a las acciones propuestas (correos a terceros, recordatorios, checklist). El Aviso por correo al `owner_email` de la fuente no es una acción: solo le avisa al dueño que hay un cambio crítico que revisar, con texto fijo y sin ejecutar nada.
5. Si el análisis fue parcial (bloques truncados) o una cita no verificó, la interfaz lo dice.

## Fuera de alcance

Login multiusuario, chat sobre PDFs, conectores de otros países, scrapers con navegador, Google Workspace.
