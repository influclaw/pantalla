# Editor del escaparate

## Crear fotos, vídeos y anuncios

Abre Crear contenido y elige Foto, Vídeo o Anuncio de texto. Selecciona el archivo del ordenador si corresponde, rellena los datos y pulsa Guardar en Biblioteca. Los archivos se guardan automáticamente en `data/uploads`. Desde la confirmación puedes añadir la pieza al borrador del bucle. Guarda el bucle para que aparezca en la tele.

Los títulos se ajustan al espacio disponible. Las descripciones largas se desplazan lentamente y la pantalla puede ampliar la duración de la pieza para completar la lectura.

## Uso en Windows

Abre `arrancar.bat`. El panel está en http://127.0.0.1:8080/panel y la tele en http://127.0.0.1:8080/.

## Biblioteca

Busca y filtra por tipo o estado. Ordena por nombre, precio, tipo o duración. Marca varias piezas para activar, ocultar, cambiar duración o plantilla y crear un bloque fijo. Pulsa una fila para editar nombre, descripción, precio y enlace QR. Los textos editados se conservan al sincronizar la web. También puedes subir fotos y vídeos o crear anuncios de texto.

## Bucle

Cada bloque tiene su propia previsualización y un selector para recorrer las piezas que incluye. Para mostrar la última publicación descargada de Instagram, elige «Últimas publicaciones» y pon 1 en la cantidad.

La previsualización junto a los bloques reproduce la pantalla en formato 16:9. Pulsa una fila para verla, usa Anterior y Siguiente o pulsa Reproducir. Los cambios del borrador se reflejan automáticamente. En Instagram selecciona «Elegir publicaciones» para marcar piezas concretas, o «Al azar» y cantidad 1 para una publicación aleatoria. Los botones Editar abren el contenido dentro del bloque.

Para mostrar las tres redes añade un bloque de Anuncios, elige «Elegir publicaciones» y selecciona «Síguenos en nuestras redes». Sus enlaces y códigos QR usan las direcciones de Ajustes. También puedes usar la plantilla «Síguenos en redes» en un anuncio.

Para sustituir la marca coloca una imagen PNG transparente en `preview/media/logo.png` dentro del proyecto. Si falta, se muestra el texto Detalls by Mara. Recarga la pantalla después de sustituir el archivo.

Añade bloques y elige su origen, cantidad, duración y plantilla. Para elegir piezas concretas usa «Estos en concreto» o créalas desde una selección en Biblioteca. Arrastra los bloques o usa Subir y Bajar. «Previsualizar borrador» muestra el orden y la duración total sin cambiar la tele. Guarda el bucle para aplicarlo.

## Pantalla

Selecciona una plantilla existente o duplícala. Arrastra las cajas y cambia su tamaño desde la esquina inferior derecha. En los ajustes de cada caja puedes editar sus coordenadas, alineación y color, añadir texto libre y cambiar el orden de las capas. La vista previa muestra una pieza de la biblioteca con los cambios de la plantilla. Guarda la plantilla y selecciónala en una pieza o bloque.

## Repositorio de contenido

Crea un repositorio en GitHub con `playlist.json` en la raíz y las carpetas `imagenes/` y `videos/`. En Ajustes → Repositorio guarda su URL HTTPS y su rama. Se revisa al guardar, al arrancar y cada cinco minutos. Para un repositorio privado, Git debe tener acceso configurado localmente en la Raspberry.

Guarda tus archivos en las carpetas correspondientes. El panel los muestra en Archivos de GitHub y en Biblioteca. Para cambiar el orden de la tele desde casa, edita `program.loop` en `playlist.json`. Si omites `program`, se conserva el bucle configurado en el panel. Las piezas fijas requieren su identificador, que aparece junto al archivo en el panel. Puedes asignarlo de antemano con una entrada en `items`, como `{"file":"videos/navidad.mp4","id":"navidad","title":"Navidad"}`. En el bloque fijo usa `"element_ids":["repo-navidad"]`.

Los cambios publicados en GitHub se aplican tras una revisión correcta. Si la red falla se conserva la última programación importada. Para vídeos usa preferiblemente MP4. El repositorio de contenido lleva únicamente la programación y los archivos que quieres mostrar.

## Instalación en la Raspberry Pi

Conecta la Raspberry a internet desde el menú de red de Raspberry Pi OS con escritorio. La contraseña del WiFi se guarda en el sistema. Descomprime el paquete en una carpeta permanente y ejecuta `bash pi/instalar.sh` desde esa carpeta con el usuario de la tienda. El instalador habilita el servicio, el inicio automático de sesión y Chromium a pantalla completa. Reinicia la Raspberry para estrenar el arranque automático.

El paquete incluye la programación guardada, los vídeos y las fotos locales y el registro de consultas de Instagram. Puedes introducir la clave de RapidAPI cuando el instalador la solicite o copiar en privado el archivo `data/rapidapi_key.txt` antes de instalar. Git ignora ese archivo y la configuración local `data/config.json`. Si dejas la clave en blanco, el bucle sigue reproduciendo los archivos ya descargados.

La vista previa y la tele usan el mismo diseño 16:9. En pantallas con otras proporciones aparecen márgenes para conservar todo el contenido. Las fotos y los vídeos se ajustan a su espacio conservando sus proporciones.

## Redes sociales

La sincronización de vídeos de Instagram puede usar RapidAPI. Se guarda como máximo una consulta cada 24 horas, también al pulsar sincronizar. El registro local limita las consultas a 49 durante cualquier ventana de 31 días. Se importan vídeos de `detallsbymara` publicados en los últimos 30 días y se conservan los descargados. En Biblioteca filtra por Vídeos de Instagram. En Bucle elige Vídeos de Instagram y selección al azar para rotarlos. Ajustes muestra la próxima consulta y el presupuesto local estimado. El panel permite editar cada pieza y elegirla como pieza fija.

Para configurar una clave nueva, detén el servidor y ejecuta `python escaparate/preparar_rapid.py` desde la carpeta del proyecto. Introduce la clave cuando se solicite. La clave se guarda localmente en `data/rapidapi_key.txt`. Puedes pasar como argumento un JSON de respuesta ya obtenido para importar sus vídeos sin consultar RapidAPI. Conserva el archivo de estado `data/rapid_instagram_state.json` para mantener el límite al reiniciar.


La sincronización automática de Facebook queda desactivada. Su integración queda pendiente.

## Pruebas

Ejecuta `python -m unittest discover -s tests -v` desde la carpeta del proyecto.
