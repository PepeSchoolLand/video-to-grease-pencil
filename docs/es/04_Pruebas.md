# 04 · Pruebas y diagnóstico

## Ejecutar la base

Desde la raíz del paquete, en PowerShell, usa Python 3.11 o posterior para el lanzador. También sirve el Python incluido con una versión compatible de Blender. Ajusta las rutas a los ejecutables locales.

```powershell
python tests/run.py "C:\Blender\4.5\blender.exe" "C:\Blender\5.3\blender.exe"
```

El lanzador acepta uno o varios ejecutables. Genera un perfil temporal por proceso y usa inicio de fábrica, sin interfaz y sin instalación persistente. El script interior importa `src/video_to_grease_pencil`, registra la extensión y llama a operadores Blender. Ejecutar mediante run.py. No cargar check.py sobre una escena de trabajo. La extensión requiere poder iniciar procesos y escribir en temporales. Las pruebas no necesitan descargar nada.

El lanzador devuelve un error si falla alguna ejecución. Las líneas CHECK, CASE y PASS permiten comparar con docs/es/08 y tests/baseline.json. Cada CASE incluye capas y número de claves, cantidad de materiales y una firma de atributos concretos en el orden obtenido. La comparación automática interna exige igualdad entre serie y paralelo en el clip combinado, en Plus y en Split. Comparar además las salidas con la base al modificar código. Las firmas pueden variar con el decodificador y el sistema. Investigar antes de aceptar una nueva base.

## Qué se ha automatizado

- Imagen normal, dos PNG separados, dos vídeos separados, vídeo de tinta, vídeo de pintura, secuencia de dos imágenes y vídeo conjunto Plus en serie y con dos procesos solicitados.
- Split en serie, con dos procesos y con Live Preview, con la misma firma en los tres. También en una imagen, en un vídeo de solo tinta y en uno sin líneas. Un caso numérico comprueba que un hueco de color entre dos líneas queda en la pintura.
- Comprobación de objeto GP nuevo en la escena existente, capas esperadas con claves, atributos finitos y parámetros del diálogo. Dos casos numéricos de limpieza de bordes.
- Cada clip sintético dura seis muestras a 24 fps y mide 384 × 216. Las dos primeras poses se repiten. El círculo avanza y el rectángulo azul permanece fijo. Hay un detalle pequeño, un interior blanco, líneas finas paralelas y un cruce.

## Pruebas manuales antes de publicar

| Prueba | Preparación | Criterio |
|---|---|---|
| Instalación limpia y actualización | Instalar ZIP y repetir sobre versión anterior, cerrar y abrir | Una entrada, versión correcta, iconos, preferencias legibles, desactivar y reactivar sin duplicados |
| Draw Mode | GP activo, entrada por arrastre, menú y VSE | Sale de Draw Mode, crea objeto nuevo, conserva original y escena |
| Arrastre | Uno, dos, orden inverso, duraciones dispares | Menú único, opciones correctas, Swap funcional, rechazo explicativo si no coinciden |
| VSE | Strip recortado y desplazado, también imagen y secuencia | Coinciden comienzo y fin, no queda exposición fuera del strip, no se duplica audio |
| Cámara y sonido | Con y sin cámara, vídeo con sonido, rango parcial | Referencia opcional alineada, sin plano adicional. Audio opcional sincronizado |
| Progreso | Vídeo largo, Live Preview activo e inactivo | Primer dibujo, estado de bloques, número de muestras y resultado final coherentes |
| Cancelación | Antes y después de recibir cuadros, conservar o descartar | Parcial sin audio si corresponde. Sin procesos huérfanos ni datos provisionales al descartar |
| Materiales | Cambiar relleno, repetir conversión, variar Reuse Existing Materials | Solo cambian usuarios del material. Verificar color por punto antes de diagnosticar recoloración |
| Tiempo | 24→25, 30→24, secuencia con alfa, saltos y pequeñas variaciones | Duración y cambios sutiles conservados, comparar Auto, Exact Only y Off |

## Comparar sin engañarse

Renderizar el original y la conversión con el mismo encuadre, FPS y tamaño. Para comparativas de producción usar Solid, iluminación plana, color Material, fondo blanco, transparencia desactivada, vista Standard y overlays ocultos. Desactivar la referencia de cámara y ocultar otras conversiones. No comparar el naranja de selección. Para pases revisar por separado tinta, rellenos, composición original, composición convertida y conversión conjunta. Comparar el mismo instante, a escala 1:1, con barrido y reproducción. No ocultar huecos intencionados del pase de color.

Casos que conviene cubrir con material propio o con permiso para usarlo:

- Líneas finas muy juntas y cruces. Conservar gris y separación. Comparar High y Balanced por separado. Medir primer dibujo, total y memoria en serie y con 2, 4 y 6 procesos.
- Rayado denso y huecos estrechos. Revisar grosor y blancos.
- Formas pequeñas de color. Revisar contaminación blanca y detalles intencionales.
- Pase de línea con color residual. Inspeccionar primero el RGB del original.
- Recoloración. Cambiar un material en varios fotogramas y examinar puntos oscuros junto a la línea.

## Cuando algo falla

Si hay puntos o demasiada cobertura, inspeccionar marco gris, barras negras, fondo, alfa y color del original antes de tocar umbrales. Si falta animación, comprobar escena, visibilidad, intervalo, Holds y selección del editor. Si solo falla con Live Preview, revisar orden NPZ, identidad del objeto y estado de Object Mode. Si no arranca, comprobar instalación completa, permiso de temporales y ejecución del proceso auxiliar. Registrar versión, ruta de entrada, ajustes, frame, FPS, modo, error y mínimo ejemplo anónimo.
