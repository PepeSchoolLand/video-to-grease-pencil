# Instructions for coding assistants

Read `README.md` and `docs/es/01` to `05` (Spanish) before changing code. Check every conclusion against the functions in `src/video_to_grease_pencil`.

- Write the interface, messages, comments and bundled documentation in English. Keep the visible brand **Pepe-School-Land** and, for compatibility, the extension ID `psl_autodraw` in the manifest, `psl.*` and `Scene.psl_auto`.
- The engine must stay local, with no AI services, network access, OpenCV or extra binaries. Target Blender 4.5 LTS, 5.0, 5.1, 5.2 and 5.3.
- Preserve the three routes: ink, combined color and separate passes. Reproduce a fault with the real operator before changing a shared algorithm.
- Refactors must keep layers, timing, materials and appearance equivalent. For visual changes, state where a difference is accepted.
- Keep changes small. Do not replace `tests/baseline.json` without explaining why the results changed.
- Run `python tests/run.py BLENDER [BLENDER ...]` before and after a change. Report which Blender versions were tested and what was only checked by eye.
- Never commit third-party footage, user data or local paths.
