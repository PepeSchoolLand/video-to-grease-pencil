# 03 · Del píxel a la curva

## Cómo elegir dónde intervenir

| Síntoma | Ruta que comprobar primero |
|---|---|
| Cuerdas de violín pegadas en línea sobre blanco | trace, fine_mask, precision_ink, split_ridges, resolve_crossings |
| Un contorno se pierde junto a una zona oscura, o el color se mete en la línea | split_frame, separate.split |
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

Auto empieza con el umbral configurado y puede reintentar con 0,30, 0,40, 0,52, 0,65, 0,78 y 0,90 cuando corresponde por densidad. Puede terminar en Outlines. Ink explícito no comparte todos esos reintentos. EDGE fuerza contornos. SPLIT, PLUS y FLAT tienen despachos previos cuando no se pide EDGE. Conservar los prefijos de errores que identifican _EMPTY y _DENSE o cambiar sus consumidores al mismo tiempo.

**Clean White Edges** actúa en la ruta de líneas de sample_frame si se solicita. Necesita papel claro y color por punto. Desde 0.5.15 separa la tinta del papel: en puntos de menos de 2,4 píxeles de grosor calcula cuánto papel hay mezclado, asigna el color de la tinta y convierte esa parte en transparencia, así que sobre blanco se ve igual. La referencia es el cuarto más intenso del propio trazo, o la tinta más fuerte de la página con el mismo tono si el trazo es fino y pálido. No toca otros tonos, trazos anchos ni trazos con alfa ya asignado. El control de regresión incluye una punta neutra, otra de color, un pelo pálido completo y una línea ancha gris.

## Separar por color

Solo para dibujos de línea sobre papel claro. Una línea suave es tinta mezclada con papel, así que lo que identifica la tinta es la dirección en que se aleja del papel, no su color final.

1. `ink_density` estima el papel local con un cierre de unos doce píxeles y devuelve `1 - color / papel`.
2. `find_inks` agrupa esas direcciones en seis fotogramas repartidos por el vídeo. Una misma tinta puede tener varias direcciones (`ways`) si aparece sobre fondos distintos.
3. `split_inks` etiqueta cada punto, corta los trazos donde cambia la tinta y absorbe los tramos cortos. La intensidad pasa a opacidad. `settle_specks` devuelve las motas sueltas a la tinta que tocan.
4. `Book.assign_inks` crea un material por nombre, con trazo y relleno. Las tintas con el mismo nombre comparten capa y material. `split_objects` reparte las capas en objetos al terminar la conversión.

En los cruces solo se ve la tinta de encima, por lo que la de debajo puede quedar cortada. No distingue personajes dibujados con el mismo color.

## Vídeo conjunto

Desde 0.5.20, Lines & Fills usa `SPLIT` (Split Lines and Color), un algoritmo nuevo de separación de línea y color. Es mucho más robusto que Plus, sobre todo con zonas oscuras, aunque no es perfecto. `split_frame` separa primero cada fotograma con `separate.split` y luego trata las dos partes como pases aislados: la tinta sobre blanco vuelve a `trace_frame` en modo LINES con `clean_ink_edges`, y la pintura pasa por `precision.marks` con la paleta común.

1. `measure` calcula el medio grosor habitual y el color de la tinta. `settle` toma la mediana de hasta siete fotogramas para que la línea no parpadee. Si no hay líneas oscuras, `learn` devuelve None y el trabajo sigue en PLUS.
2. Es tinta lo oscuro y fino: desaparece al cerrar la imagen con un disco algo mayor que el trazo. Las zonas negras anchas quedan en la pintura y también dan su contorno a la tinta. Las bandas negras de un formato panorámico se excluyen.
3. El hueco de la tinta se rellena con el color libre más cercano. La opacidad de la tinta es lo que falta para volver al píxel original.
4. Un hueco de color estrecho entre dos líneas también parece fino y oscuro. Si ninguna cantidad de tinta sobre el color vecino explica su tono, se devuelve a la pintura.

Reconoce tinta negra o muy oscura. Un boceto en grises no se separa bien.

`FLAT` llama a `flat_frame`. `PLUS` llama a `painted_frame`. En Plus se compone la transparencia sobre blanco, se estiman etiquetas y color con `split_flat_ink`, y `sealed_paint` reconstruye pintura en torno a las marcas oscuras. El borde dominante puede aportar una base de color para evitar costuras. Se genera una señal monocroma de tinta que vuelve a trace con ajustes específicos. Los rayados densos tienen tratamiento alternativo. Comprobar la reconstrucción bajo el rayado y la anchura de las líneas por separado.

Distinguir relleno negro y línea negra es una estimación geométrica y cromática. En una imagen aplanada no existe una etiqueta de autor que resuelva todas las ambigüedades. Un área oscura estrecha, una sombra y varios trazos contiguos pueden generar los mismos píxeles. Siempre que existan pases limpios, probarlos antes de cambiar el método general.

## Pase aislado de color

1. `validate_pair` exige dos archivos distintos y del mismo tipo. Las imágenes deben medir lo mismo y al menos 4 píxeles por dimensión. Los vídeos deben coincidir en dimensiones, número de fotogramas y FPS con tolerancia 0,001. El orden estimado en la previsualización se puede invertir.
2. `PSL_OT_pass_settings.execute` configura INK y LINES para la tinta. `pass_file` y `fill_only` controlan la pintura. Esta última usa `precision.py` incluso si la interfaz dice Fills Only. No equiparar con el valor FILLS del selector general de color.
3. `accumulate` reúne interiores planos del rango en un histograma de 256³ enteros de 64 bits, unos 128 MiB de capacidad. Selecciona candidatos cuyo canal verde es menor de 249 y compara cuatro vecinos con tolerancia 5 por canal. Verificar amarillos, cian y verdes muy luminosos si falta pigmento. El criterio es un riesgo a probar, no un fallo demostrado en todos esos tonos.
4. `palette` agrupa vecinos alrededor del máximo más frecuente dentro de un radio RGB de 16. Para cuando el máximo restante es menor de ocho muestras. `prepare` prepara la tabla, `classify` asigna etiquetas y `trace` sigue anillos. `fit` ajusta contornos. `marks` emite polígonos de mayor a menor área. El orden permite superponer detalles y zonas de papel. Desde 0.5.15, `tuck` extiende cada contorno hasta 1,2 píxeles bajo las zonas que se pintan después, para cerrar rendijas. `components` numera las zonas y el orden de pintado decide dónde puede crecer. El papel abierto y los bordes visibles no se mueven, y en zonas estrechas el solape se limita para que los contornos no se crucen. Antes de trazar, `fill_specks` da el color vecino a las manchas de menos de 3 píxeles, al papel encerrado de hasta 24 píxeles y menos de 3 de grosor, y a las manchas de hasta 16 píxeles junto a un color casi igual (distancia RGB menor de 28). Los brillos más gruesos y el papel abierto no se tocan.
5. Las formas pequeñas pueden perderse antes de la vectorización, durante la asignación o al simplificar. Revisar máscara, paleta, anillos y render por separado. La prueba correcta del color aislado se compara con su pase original, incluidos los blancos. Después se compone con la tinta para detectar desajustes de registro.
