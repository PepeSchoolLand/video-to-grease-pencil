# 03 · Del píxel a la curva

## Cómo elegir dónde intervenir

| Síntoma | Ruta que comprobar primero |
|---|---|
| Cuerdas de violín pegadas en línea sobre blanco | trace, fine_mask, precision_ink, split_ridges, resolve_crossings |
| Extremos pálidos sobre color | sample_frame, clean_ink_edges, stream y atributos de opacidad |
| Color que invade rayado o huecos blancos en una película conjunta | painted_frame, split_flat_ink, sealed_paint, measured_ink |
| Un pendiente desaparece en el pase de color | precision.accumulate, palette, classify, trace y fit |
| Cambiar el material no cambia el trazo | tint por punto, fill_color por curva, slot asignado y modo de materiales |
| Solo falla al reproducir | índices, Holds, caché, orden de entrega y claves finales del strip |

## Entrada y salida

`media.read_pixels` carga sin reutilizar la imagen de Blender, limita el lado mayor sin ampliar, lee RGBA por bloques y revierte Y para obtener filas de arriba abajo. Trata las imágenes flotantes con la transferencia a sRGB. Devuelve RGB H×W×3 y alfa H×W normalizados. La lectura limita a 64 megapíxeles. En los algoritmos que esperan enteros hay que convertir explícitamente al rango 0–255.

`trace_frame` devuelve un resultado de cinco elementos (papel, líneas, paleta de tinta, rellenos, paleta de rellenos) y una nota. `sample_frame` reduce la salida a líneas, rellenos y nota. Normaliza algunos errores de dibujo vacío. `generate` llama directamente a trace_frame, detalle importante al comparar imagen y vídeo.

Una marca contiene `p` con coordenadas Nx2, `width` y `color`. Puede llevar tint Nx3, alpha N y banderas. `drawing.put_frame` sitúa los puntos en XZ con centro en el medio píxel, unidad 10 / max(ancho, alto) y radio equivalente a media anchura escalada con mínimo 0,0001. El escritor transforma colores a lineal. `put_frame_mixed` distingue curvas cerradas, opacidad de relleno, huecos, color por curva y por punto. No perder cierres ni confundir una forma cerrada de tinta con un material de pintura.

## Tinta y contornos

La ruta convencional prepara papel, marco y bandas. `trace` intenta aislar haces, calcula señal, máscara y pintura. Con tinta fina y separación habilitadas sobre papel suficientemente claro, intenta `precision_ink`. Si no procede, se apoya en `thin`, `chains`, `split_color`, estimación de grosor y refinamiento. La dirección, color, anchura y continuidad local ayudan en los cruces. Una intersección negra no prueba por sí sola que exista una mancha de pintura.

Auto empieza con el umbral configurado y puede reintentar con 0,30, 0,40, 0,52, 0,65, 0,78 y 0,90 cuando corresponde por densidad. Puede terminar en Outlines. Ink explícito no comparte todos esos reintentos. EDGE fuerza contornos. PLUS y FLAT tienen despachos previos cuando no se pide EDGE. Conservar los prefijos de errores que identifican _EMPTY y _DENSE o cambiar sus consumidores al mismo tiempo.

**Clean White Edges** actúa en la ruta de líneas de sample_frame si se solicita. Necesita papel claro, color por punto, al menos cinco muestras y contraste de grosor y luminosidad. Evita bucles y trazos con alfa ya asignado. Busca vecinos estables más gruesos a poca distancia sobre el propio trazo. Si ambos lados discrepan, se abstiene. La corrección puede modificar color y opacidad. No sustituir por negro global ni borrar las variaciones intencionadas. El control de regresión incluye una punta neutra y otra de color.

## Vídeo conjunto

`FLAT` llama a `flat_frame`. `PLUS` llama a `painted_frame`. En Plus se compone la transparencia sobre blanco, se estiman etiquetas y color con `split_flat_ink`, y `sealed_paint` reconstruye pintura en torno a las marcas oscuras. El borde dominante puede aportar una base de color para evitar costuras. Se genera una señal monocroma de tinta que vuelve a trace con ajustes específicos. Los rayados densos tienen tratamiento alternativo. Comprobar la reconstrucción bajo el rayado y la anchura de las líneas por separado.

Distinguir relleno negro y línea negra es una estimación geométrica y cromática. En una imagen aplanada no existe una etiqueta de autor que resuelva todas las ambigüedades. Un área oscura estrecha, una sombra y varios trazos contiguos pueden generar los mismos píxeles. Siempre que existan pases limpios, probarlos antes de cambiar el método general.

## Pase aislado de color

1. `validate_pair` exige dos archivos distintos y del mismo tipo. Las imágenes deben medir lo mismo y al menos 4 píxeles por dimensión. Los vídeos deben coincidir en dimensiones, número de fotogramas y FPS con tolerancia 0,001. El orden estimado en la previsualización se puede invertir.
2. `PSL_OT_pass_settings.execute` configura INK y LINES para la tinta. `pass_file` y `fill_only` controlan la pintura. Esta última usa `precision.py` incluso si la interfaz dice Fills Only. No equiparar con el valor FILLS del selector general de color.
3. `accumulate` reúne interiores planos del rango en un histograma de 256³ enteros de 64 bits, unos 128 MiB de capacidad. Selecciona candidatos cuyo canal verde es menor de 249 y compara cuatro vecinos con tolerancia 5 por canal. Verificar amarillos, cian y verdes muy luminosos si falta pigmento. El criterio es un riesgo a probar, no un fallo demostrado en todos esos tonos.
4. `palette` agrupa vecinos alrededor del máximo más frecuente dentro de un radio RGB de 16. Para cuando el máximo restante es menor de ocho muestras. `prepare` prepara la tabla, `classify` asigna etiquetas y `trace` sigue anillos. `fit` ajusta contornos. `marks` emite polígonos de mayor a menor área. El orden permite superponer detalles y zonas de papel.
5. Las formas pequeñas pueden perderse antes de la vectorización, durante la asignación o al simplificar. Revisar máscara, paleta, anillos y render por separado. La prueba correcta del color aislado se compara con su pase original, incluidos los blancos. Después se compone con la tinta para detectar desajustes de registro.
