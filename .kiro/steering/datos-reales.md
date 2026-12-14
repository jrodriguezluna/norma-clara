---
inclusion: fileMatch
fileMatchPattern: ["config/**", "samples/**", "history/**", "backend/scripts/**", "backend/norma/connectors/**"]
---

# Documentos y versiones reales

- Cada fuente y cada versión histórica declara: organismo, URL oficial, forma de obtención (descarga directa, exportación BCN por fecha de vigencia o captura de Wayback Machine), fecha real de publicación o vigencia y SHA-256 del PDF.
- La carga histórica verifica el SHA-256 de cada PDF descargado contra el declarado. Si no coincide, no carga esa fuente y lo informa.
- Antes de declarar una versión, comprobar que el PDF es válido y tiene texto: cabecera `%PDF`, `%%EOF` al final, número de páginas y caracteres extraídos. Una exportación vacía de BCN (1 página, 0 caracteres) ya ocurrió con la Ley 19.886 del 17-10-2026.
- Para Wayback Machine, usar el sufijo `id_` y descartar capturas truncadas. Un `digest` distinto no prueba que haya una versión distinta: comparar el SHA real.
- No modificar PDFs oficiales. Los scripts `make_*_variant.py` y la carpeta `samples/case_*` son solo para pruebas automáticas y no se cargan en la demo pública.
- Registrar la procedencia en `samples/README.md` o en el Archivo_de_Historial, nunca solo en un commit.
