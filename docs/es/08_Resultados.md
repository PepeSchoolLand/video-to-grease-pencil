# 08 · Resultados de referencia

Ejecución en Windows sobre el código extraído de la extensión 0.5.12. Perfil temporal independiente, sin interfaz. El instalador original tiene la siguiente huella SHA-256.

`85d819dd9b96c5f55173c7ce585d29573f6960c535d9b00242ce67278e5f8a15`

## Matriz de pruebas

| Blender | Casos completados | Serie = paralelo en Plus | Casos con misma firma y recuentos que 5.3 |
|---|---|---|---|
| 4.5.0 | 8 / 8 | Sí | 8 / 8 |
| 5.0.1 | 8 / 8 | Sí | 8 / 8 |
| 5.1.1 | 8 / 8 | Sí | 8 / 8 |
| 5.2.2 LTS | 8 / 8 | Sí | 8 / 8 |
| 5.3.0 | 8 / 8 | Sí | 8 / 8 |

## Blender 5.3.0

| Caso | Claves Lines | Claves Fills | Materiales | Firma abreviada |
|---|---|---|---|---|
| still | 1 | 0 | 4 | `2b4cb6a8d6db6f` |
| pair_png | 1 | 1 | 8 | `4c0aa3c03980ab` |
| pair_video | 6 | 6 | 8 | `2c7f1a9596c3e1` |
| solo_ink | 5 | 0 | 4 | `8a6c50ea58adb0` |
| solo_paint | 0 | 6 | 4 | `1c0793db36782a` |
| sequence | 2 | 1 | 6 | `ba7528db839237` |
| mixed_serial | 5 | 5 | 4 | `3ffedab5c81b8b` |
| mixed_parallel | 5 | 5 | 4 | `3ffedab5c81b8b` |

## Interpretación

Los dos primeros fotogramas repetidos explican las cinco claves del clip conjunto de seis muestras. Los pases de color se procesaron en las seis muestras. No se debe deducir que una versión ha perdido un fotograma mirando solo el número de claves.

La firma incluye nombres de capas, número de fotograma y, si existen, position, radius, opacity y vertex_color redondeados a cinco decimales. El registro añade recuentos de materiales y claves. No compara todos los polígonos, límites de curvas, índices de material, colores de relleno, píxeles renderizados, memoria ni rendimiento. Estos resultados no certifican los menús, el audio, las cámaras, la cancelación, el streaming o todas las combinaciones posibles.

Las firmas completas se encuentran en tests/baseline.json.

## Cambio de base en 0.5.15

Las tablas anteriores son de la 0.5.12. En la 0.5.15 cambian las firmas de los casos de relleno (`pair_video`, `solo_paint`) porque los colores contiguos se solapan. El resto es idéntico, también el número de materiales y claves. `tests/baseline.json` recoge las ejecuciones en Blender 5.0.0, 5.1.1, 5.2.2 LTS y 5.3.0. La 4.5 no se ha ejecutado con esta versión y por eso no figura.

La nueva limpieza de líneas finas (Clean White Edges) también puede cambiar las firmas de los casos con pase de línea separado (`pair_png`, `pair_video` y `solo_ink`).

## Cambio en 0.5.20

Lines & Fills pasa de Plus a Split. Los casos anteriores, incluido Plus, conservan su firma. `tests/baseline.json` añade los casos `split_*` y las ejecuciones en Blender 4.5.0 y 5.0.1.

En seis clips de prueba, Split conservó los mismos dibujos distintos que Plus. La línea y el color salen más limpios cuando hay zonas oscuras y el resultado es parecido en dibujo limpio. En un boceto en grises ninguno de los dos separa bien. Un clip de 44 fotogramas a 2048 × 858 bajó de 73 a 47 segundos, pero los archivos .blend crecen entre un 30 y un 65 %, y en un caso se triplicaron.

## Cambio en 0.5.21

Las líneas abiertas llevan `fill_id` 0. Antes compartían la numeración de los rellenos y Blender las cerraba con un borde invisible del último punto al primero, que cortaba la herramienta Fill. Las firmas no cambian, porque no incluyen `fill_id`. `tests/check.py` comprueba ahora en todos los casos que solo las formas cerradas lo tengan mayor que 0.
