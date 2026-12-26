# 02 · Arquitectura y contratos internos

## Mapa de lectura

| Archivo | Responsabilidad | Dónde empezar |
|---|---|---|
| __init__.py | Registro, propiedades, UI, selección, imágenes, trabajo asíncrono y escena | register, PSL_Settings, MediaImport.execute, begin_job, video_tick |
| media.py | Carga de píxeles, metadatos, secuencias y adaptación VSE | read_pixels, movie_info, sequence_files, strip_key |
| probe.py | Muestreo de los dos vídeos para asignar pases y búsqueda de los colores de línea de un vídeo | probe, find_colors, request.json |
| worker.py | Coordinación, tiempos, decodificación, caché y proceso de trazado | convert, pipeline, serve, classify_hold |
| stream.py | Traducción entre marcas y arrays NPZ para transferencia | publish, unpack |
| tracing.py | Tinta, contornos, modos combinados y limpieza | trace_frame, sample_frame, trace, painted_frame |
| precision.py | Rellenos de un pase aislado con paleta común | accumulate, palette, prepare, marks |
| separate.py | Separación de tinta y pintura de un fotograma, solo con NumPy | learn, measure, split, nearest |
| drawing.py | Asignación de materiales y escritura GP | Book, put_frame, put_frame_mixed, arrange |

## De un operador a la escena

1. `register` añade las clases y `Scene.psl_auto`. Los presets de usuario se guardan en la ruta CONFIG de Blender, archivo `psl_grease_pencil_presets.json`. `video_settings` filtra el estado de interfaz. Los cambios de esquema deben conservar estilos guardados y valores de archivos antiguos.
2. `MediaImport.execute` resuelve el tipo. Para imagen normal, `generate` llama a `read_pixels` y `trace_frame` directamente. La imagen en pareja utiliza `still_passes`. En arrastre, `PSL_OT_drop_choices.invoke` despacha al menú o al diálogo de pases. En el VSE, `strip_input` entrega una descripción del origen y su rango. No asumir que todas las acciones pasan por el mismo operador.
3. En vídeo o secuencia, `begin_job` gestiona un único trabajo global `_job`. `launch_job` toma ajustes de la escena o valores ya preparados. `spawn_worker` escribe `input.json` en un directorio temporal `psl_video_*` y lanza otro Blender con el ejecutable actual en segundo plano. No mover ni renombrar scripts sueltos. El coordinador resuelve módulos por ruta.
4. `worker.convert` abre una escena de lectura, decodifica vídeos mediante el secuenciador y render temporal, o lee las imágenes directamente. Con pase de pintura hay un análisis previo para aprender la paleta. Con SPLIT, `separate.learn` mide antes el grosor de línea, el color de la tinta y la paleta en hasta 40 fotogramas repartidos por el rango, y lo guarda en `cfg.split` para todos los procesos. Después produce muestras ordenadas. `pipeline` distribuye el trazado y devuelve resultados ordenados aunque terminen en otro orden.
5. Con Live Preview, `start_live` prepara el objeto. `video_tick` y `pump` consumen entregas completas. Se verifica la identidad de escena y objeto mediante `session_uid` y que el objeto siga en Object Mode. El presupuesto de una llamada a pump ronda 45 ms. `finish_live` confirma el resultado, incluso el parcial cuando procede. Sin streaming, el coordinador escribe `drawing.blend` y `import_video` espera un solo objeto. Un fallo en una ruta no demuestra que la otra esté bien.
6. `finish_live` o `import_video` completan la selección, exposición y metadatos. Revisar también `attach_video_audio` y `add_reference` en cambios de duración. `before_open`, `shutdown_video`, `cleanup_live` y `dispose_job` evitan dejar referencias inválidas, procesos o datos provisionales después de cerrar.

## Protocolo en disco

| Datos | Significado y precaución |
|---|---|
| input.json, state.json | Configuración congelada, índice, número de muestras, fotograma, fase y tiempo según etapa. No asumir que el índice es el fotograma de Blender. |
| slotN/config.json, pixels.npz, 0.npz | Entrada y salida de un proceso de trazado reutilizable. Un slot no es un fotograma de la animación. |
| pending.npz → N.npz | Publicación por sustitución atómica. Cabecera JSON en meta, número de marcas de tinta en n. Primero líneas, luego rellenos. El receptor debe esperar el siguiente índice. |
| properties.json, done.json, error.json | Propiedades del objeto en vivo, resumen o error. Consultar también worker.log cuando exista. No copiar rutas privadas en informes públicos. |

`stream.publish` aplana longitudes, puntos, anchuras y colores. Los indicadores están ordenados como solid, exact, detail, presencia de tint, paint, hole y presencia de alpha. Los vectores opcionales se concatenan únicamente para las marcas que los tienen. Al separar por color, `inks` lleva el índice de tinta de cada marca. Mantener el orden y `allow_pickle=False`. Probar envío, recepción, escritura GP e importación sin streaming si se añade un atributo.

## Tiempo, memoria y determinismo

- Vídeo normal aproxima la posición con `start + round((f - first) × scene_rate / fps)` y la acota al fin. Hay deduplicación de posiciones de destino. Secuencias usan `start + (f - first) × exposure`. VSE usa sus índices de origen y posiciones `start + i × step`. Distinguir FPS real, fps_base y fotograma de inicio.
- Hold Drawings controla exposiciones. OFF produce cada muestra. EXACT compara RGB y en secuencias también alfa. AUTO permite pequeñas variaciones de compresión sobre página blanca en vídeo. La comparación usa la última clave, evitando perder movimiento acumulado. Con pintura separada no eliminar una muestra porque se repita la tinta. SPLIT compara el vídeo original, así que conserva las repeticiones.
- Frame Cache reutiliza resultados exactos en el trabajo actual. La caché ordenada se limita a doce entradas. No confundirla con omitir claves repetidas. La paleta y las claves se asignan en orden temporal.
- `worker_count` utiliza un proceso en Serial, muestra única o previsualización individual. El modo automático limita a cuatro y considera CPU, duración y memoria disponible en Windows. El paralelo explícito permite hasta seis. `cfg.parallel` controla líneas finas paralelas, mientras `processing` y `parallel_workers` controlan procesos.
- En streaming se traza el primer dibujo antes de lanzar el grupo de procesos. Una paleta compartida puede retrasar ese momento. Medir por separado decodificación, paleta, trazado, intercambio y escritura de geometría. No llamar a bpy desde hilos arbitrarios.

## Adaptación a Blender

`drawing.gp_data` elige la colección disponible. `media.strip_key` adapta propiedades de tiras antiguas y nuevas, por ejemplo left_handle y frame_final_start. `vse_scene` y `vse_active` resuelven el propietario. Revisar estos puntos antes de añadir bifurcaciones por número de versión. Las rutas de trabajo de una máquina no forman parte del contrato.
