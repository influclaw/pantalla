# Contenido del escaparate

Sube el contenido de este ZIP a la raíz del repositorio de GitHub. Después, indica la URL y la rama en Ajustes → Repositorio.

- `playlist.json` incluye el bucle que está guardado en el escaparate, incluida la pantalla de redes al final.
- Pon las fotos en `imagenes/` y los vídeos en `videos/`. Cada archivo aparece en la biblioteca de la Raspberry tras sincronizar.
- Puedes asignar un identificador fijo y editar los datos de un archivo añadiendo una entrada a `items`. Por ejemplo, `{"file":"videos/navidad.mp4","id":"navidad","title":"Navidad"}`. En el bloque correspondiente usa `"source":"video"`, `"pick":"fijos"` y `"element_ids":["repo-navidad"]`.
- Los bloques guardados que usan piezas de la tienda, Instagram y anuncios locales conservan sus referencias. Para que esas piezas aparezcan en una Raspberry nueva, instala el paquete del escaparate con sus archivos locales.

Guarda tus cambios en la rama configurada. La Raspberry comprueba GitHub cada cinco minutos y conserva la última versión válida si no puede actualizarse.
