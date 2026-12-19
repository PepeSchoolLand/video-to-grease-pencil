"""Launch a clean, temporary Blender profile for each executable."""
import os, subprocess, sys, tempfile
from pathlib import Path
if len(sys.argv)<2:
    raise SystemExit('Usage: python tests/run.py BLENDER [BLENDER ...]')
failed=[]
for exe in sys.argv[1:]:
    with tempfile.TemporaryDirectory(prefix='psl_check_') as tmp:
        env=os.environ.copy()
        for key in ('CONFIG','EXTENSIONS','SCRIPTS'):
            p=Path(tmp)/key
            p.mkdir()
            env['BLENDER_USER_'+key]=str(p)
        script=Path(__file__).resolve().with_name('check.py')
        args=[exe,'--background','--factory-startup','--disable-autoexec','--offline-mode','-t','3','--python-exit-code','1','-P',str(script)]
        result=subprocess.run(args,env=env,cwd=tmp)
        if result.returncode:
            failed.append(exe)
if failed:
    raise SystemExit('Failed: '+str(failed))
