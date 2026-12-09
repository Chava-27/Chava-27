# Plantillas del perfil

Cada carpeta de aquí es un diseño completo del perfil. El generador arma el `README.md` de la raíz **siempre a partir de la plantilla elegida**, así que cambiar de diseño es cambiar una palabra.

| Plantilla | Cómo se ve |
|---|---|
| `ondas` (v1, etiqueta `plantilla-ondas-v1`) | Encabezado y pie de ondas en azul petróleo, insignias de cifras, tarjetas oscuras con ondas al pie y letra grande, separadores de ondas entrelazadas, rayo en el mapa de commits, serpiente azul con barra en degradado y contacto con íconos de línea. |

## Usar otra plantilla

En `proyectos.json`, cambia `"plantilla": "ondas"` por el nombre de la carpeta. Al subir el cambio, GitHub Actions regenera el README, las tarjetas y la serpiente con ese diseño. Para probar sin cambiar el archivo: `PLANTILLA=otra python .github/scripts/generar_perfil.py`.

## Crear una plantilla nueva

1. Copia una carpeta: `plantillas/ondas` → `plantillas/<nombre>`.
2. Cambia lo que quieras en sus dos archivos:
   - **`README.md`**: el esqueleto del perfil (encabezado, secciones, textos, insignias de tecnologías, contacto, pie). Las marcas `<!-- X:INICIO -->` / `<!-- X:FIN -->` las llena el generador; déjalas donde quieras que aparezca cada parte (`INSIGNIAS`, `ANIMADO`, `TALLER`, `PROYECTOS`). Las imágenes se citan como `assets/<tarjeta>-oscuro.svg` y `-claro.svg`; el generador les agrega la huella contra la caché.
   - **`tema.json`**: los colores y ajustes.
     - `temas.oscuro` / `temas.claro`: fondo, borde, tintas, título, marca, puntos, `degradado`, `ola` (ondas de las tarjetas) y `rampa` (5 pasos del mapa de calor, de poco a mucho).
     - `divisor`: las líneas de los separadores (amplitud, periodo, color —una clave del tema como `marca` u `ola.1`, o un `#hex`—, grosor, opacidad, duración en segundos).
     - `insignias`: colores de las insignias de cifras.
     - `texto_animado`: fuente, tamaño, color, ancho y máximo de letras por frase.
     - `serpiente`: color del cuerpo, los 5 colores de los cuadros y los colores de la barra en degradado, para cada modo.
     - `contacto`: el texto pequeño bajo los íconos de correo y GitHub.
3. Pon el nombre en `proyectos.json` y súbelo.

Nada fuera de `plantillas/` guarda colores: las tarjetas, la serpiente y la barra leen todo de aquí.

Para volver a una versión guardada de una plantilla: `git checkout plantilla-ondas-v1 -- plantillas/ondas`.
