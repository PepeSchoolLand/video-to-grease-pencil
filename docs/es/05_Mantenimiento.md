# 05 · Mantenimiento y publicación

## Flujo recomendado

1. Crea una rama de trabajo y ejecuta las pruebas de docs/es/04 antes de modificar nada.
2. Reproduce el fallo y añade una muestra pequeña. Identifica el operador y sus valores efectivos. Aísla primero si el cambio ocurre al decodificar, trazar, transferir o escribir.
3. Cambia una responsabilidad cada vez. Al mover módulos revisa la carga relativa del coordinador, los procesos de trazado y la ejecución normal del complemento. Un refactor que solo se registra en la interfaz todavía puede fallar en vídeo.
4. Si el encargo incluye una publicación, actualiza en la copia de trabajo `blender_manifest.toml`, `VERSION` en `__init__.py` y la cabecera y nombre del ZIP en `docs/manual.md`. Mantén el ID, la versión mínima y la licencia declarada GPL-3.0-or-later. Conserva créditos y marca. El siguiente parche previsto es 0.5.20. Las notas de cada versión en GitHub empiezan siempre con un enlace al manual.
5. Ejecuta las pruebas en la copia. Desde la raíz usa `python tools/build.py`. El script exige Python 3.11 o superior, escribe en dist y evita sobrescribir otro archivo. Comprueba los .py, el nombre, las versiones y los once archivos originales. Si añades un módulo, actualiza la lista del empaquetador.
6. Instala el ZIP generado en un perfil de prueba. Verifica los recorridos manuales de docs/es/04. Anota cambios, problemas conocidos, builds y tiempos. Conserva el ZIP anterior.
7. Si hace falta volver atrás, guarda el proyecto con otro nombre, conserva los presets y reinstala el ZIP original desde disco. Reinicia Blender y comprueba la versión cargada. Volver de versión no revierte trazos ya generados.

## Cómo investigar antes de optimizar

- Velocidad. Medir tiempo hasta primer frame, tiempo total y memoria antes y después con la misma máquina, vídeos y ajustes. Separar el coste de lectura de paleta del tiempo de trazado. No prometer que seis procesos serán más rápidos.
- Calidad. Comparar tanto render como geometría. Una imagen similar puede esconder cientos de materiales, una exposición equivocada o trazos no editables. Evitar convertir rellenos en nubes de puntos.
- Mantenibilidad. Antes de dividir __init__.py, fijar un contrato para operador, valores de Scene, instantánea de trabajo y resultado. Antes de separar tracing.py, establecer pruebas por ruta. Evitar parámetros nuevos si el ajuste puede resolverse dentro de un preset existente.
- Documentación. Sincronizar la guía incluida con los nombres actuales y revisar los separadores de menú en docs/manual.md.

## Límites conocidos

Las pruebas se realizaron en Windows. Los scripts de mantenimiento son independientes del perfil personal. No se garantiza compatibilidad con cualquier códec, sistema operativo o versión posterior. El VSE lee el origen y el recorte de strips superiores. No hornea efectos, transformaciones, recortes de imagen ni transiciones. Evitar retiming y metas. Para transferir la apariencia final, exportar primero un vídeo de la edición.

No modificar el código para introducir nombres de usuario, letras de unidad o directorios de despliegue. La copia de un ZIP no recarga una extensión en ejecución.
