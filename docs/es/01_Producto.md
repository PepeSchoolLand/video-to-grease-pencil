# 01 · Producto y decisiones de diseño

## Qué optimizamos

El caso principal es una animación digital 2D exportada desde otra aplicación. El papel suele ser blanco y las líneas visibles. Importan la fidelidad al original, la facilidad de corregirlo y el tiempo hasta el primer dibujo. El metraje real con textura e iluminación compleja, los escaneos difíciles y la interpolación de poses quedan fuera del objetivo principal. No hay reconocimiento semántico de pelo, ropa o piel. La agrupación responde a color, cobertura y geometría.

## Entradas y resultado

| Acción | Ruta | Comportamiento que hay que conservar |
|---|---|---|
| File → Import | Image, Video o Image Sequence | El botón corresponde al tipo. La barra lateral del selector muestra los ajustes. Una imagen numerada puede descubrir su secuencia. |
| Arrastrar un vídeo al visor | Una entrada de la escuela y luego tres opciones | Lines Only, Fills Only o Lines & Fills. El panel se prepara para la opción elegida. |
| Arrastrar dos vídeos | Separate Passes | Validar la pareja, mostrar miniaturas, permitir Swap y combinar ambos en un único objeto. |
| Arrastrar imágenes | Imagen, secuencia o pareja según selección | Se puede elegir el segundo pase de imagen desde otra carpeta. No confundir dos fotogramas consecutivos con dos pases. |
| Video Editor | Botón derecho o panel N | Lee el medio de origen del strip activo. Mantiene el montaje y el sonido existentes. |

No hay un panel de importación permanente en la N del visor 3D. Si un GP activo está en Draw Mode, se pasa a Object Mode antes de importar. El resultado se añade a la escena 3D actual. La escena de decodificación del proceso auxiliar es temporal. No sustituir el dibujo que el animador haya retocado.

## Ajustes que suelen confundirse

| Contexto | Ajuste real y razón |
|---|---|
| Escena nueva o restablecida | Auto y High Detail. Fine Line activado. Auto puede modificar la estrategia en fotogramas densos. |
| Vídeo arrastrado, Lines & Fills | `PSL_OT_drop_media.invoke` aplica High Detail, INK, SPLIT, peso 1,00 y límite 40. Probar exactamente esta combinación para reproducir el gesto. |
| Diálogo de pases | `PSL_OT_pass_settings.execute` usa grosor 1,02 y Clean White Edges activo por defecto. El 2 % sustituye al aumento anterior del 10 %. Evitar multiplicarlo de nuevo en el escritor. |
| Pases separados | En el diálogo, por defecto Simple y Palette, hasta 40 colores planos. El operador puede procesar solo un pase. |
| Video Editor | Conversión del original recortado al rango. La previsualización del VSE sigue mostrando la edición original. Mirar el resultado en el visor 3D. |
| Referencia | Use as Camera Background activo por defecto, opacidad 0,45. Requiere cámara compatible. Se omite si falta. Sin plano flotante ni botón Compare. |
| Ajuste a cámara | Fit Drawing to Camera es una propiedad del operador, no de la escena. Se activa al soltar en vista de cámara y queda desactivada en otras vistas, en File > Import y en el Video Editor. El botón Fit to Camera ajusta dibujos existentes. |
| Audio | Include Audio es opcional, desactivado por defecto en el código 0.5.12. La referencia y el audio toman el vídeo de línea, o el de color en Fills Only. |

## Decisiones que protegen el flujo del animador

1. **Separar el problema de la tinta del de la pintura.** La línea sobre blanco ya daba buenos resultados. Conservarla evita que una mejora para planos con color degrade un test de lápiz. El modo Flat Colors conserva otra referencia frente a Plus.
2. **Conservar la intención del artista.** Para un pase aislado, un hueco blanco puede ser deliberado. No dilatar todo el color para taparlo. En el original conjunto sí hay que reconstruir zonas que quedan bajo la tinta. Al exportar el pase de líneas, convertir los rellenos oclusores en blanco opaco evita revelar contornos ocultos.
3. **Facilitar edición y recoloración.** En Simple, Lines queda sobre Fills cuando existen ambas. Los detalles cerrados que pertenecen a la tinta pueden ir en Lines. Fills puede quedar bloqueada en el conjunto. El pase solo de rellenos debe poder editarse. La alternativa de una sola capa y los modos avanzados siguen disponibles.
4. **Controlar materiales.** El prefijo vigente es `Ref_`. Palette limita las ranuras y aproxima colores que desbordan la paleta. En el flujo general los límites iniciales son cuatro tintas y ocho rellenos. Flat Colors y Precision tienen controles adicionales. Compact concentra materiales con color por punto o curva. Individual conserva una asignación más granular. Reutilizar materiales existentes está desactivado por defecto para no cambiar otros dibujos al recolorear.
5. **No ocultar el coste.** La previsualización progresiva y la barra de estado permiten distinguir análisis, primer dibujo y bloques. Una paleta común puede exigir una lectura previa. La opción de previsualizar un fotograma genera un dibujo aparte.

## Identidad y compatibilidad

Conservar la tetera oficial de `icons/logo.png`, el nombre con guiones, el número de versión y los datos del manifiesto. El manual incluido en el ZIP contiene referencias históricas como “Color Fills” y “Fill #”. Para el flujo Simple actual comprobar Lines, Fills y los materiales Ref_ en el código. Los nombres de archivo antiguos y el identificador interno no son instrucciones para cambiar la marca.
