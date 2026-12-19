"""Package the reviewed extension files without installing or overwriting anything."""
from pathlib import Path
import ast, tomllib, zipfile
base=Path(__file__).resolve().parents[1]
src=base/'src'/'psl_autodraw'
files='__init__.py drawing.py media.py precision.py probe.py stream.py tracing.py worker.py README.md blender_manifest.toml icons/logo.png'.split()
meta=tomllib.loads((src/'blender_manifest.toml').read_text('utf8'))
v=meta['version']
assert meta['id']=='psl_autodraw' and meta['name']=='Pepe-School-Land Video to Grease Pencil'
assert len(v.split('.'))==3 and all(i.isdigit() for i in v.split('.'))
assert {f.name for f in src.glob('*.py')}=={f for f in files if f.endswith('.py')}
for item in files:
    if item.endswith('.py'):
        compile((src/item).read_bytes(),item,'exec')
tree=ast.parse((src/'__init__.py').read_text('utf-8-sig'))
assert any(isinstance(n,ast.Assign) and getattr(n.targets[0],'id',None)=='VERSION' and ast.literal_eval(n.value)==v for n in tree.body)
name='Pepe-School-Land_Video_to_Grease_Pencil_'+v.replace('.','_')+'.zip'
doc=(src/'README.md').read_text('utf8')
assert v in doc.splitlines()[0] and name in doc
target=base/'dist'/name
target.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
    for item in files:
        z.writestr(item,(src/item).read_bytes())
with zipfile.ZipFile(target) as z:
    assert z.testzip() is None
print(target)
