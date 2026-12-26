"""Package the reviewed extension files without installing or overwriting anything."""
from pathlib import Path
import ast, re, tomllib, zipfile
base=Path(__file__).resolve().parents[1]
src=base/'src'/'video_to_grease_pencil'
files='__init__.py drawing.py media.py precision.py probe.py separate.py stream.py tracing.py worker.py README.md blender_manifest.toml icons/logo.png'.split()
meta=tomllib.loads((src/'blender_manifest.toml').read_text('utf8'))
v=meta['version']
assert meta['id']=='psl_autodraw' and meta['name']=='Pepe-School-Land Video to Grease Pencil'
assert re.fullmatch(r'\d+\.\d+\.\d+(-beta)?',v)
assert {f.name for f in src.glob('*.py')}=={f for f in files if f.endswith('.py')}
for item in files:
    if item.endswith('.py'):
        compile((src/item).read_bytes(),item,'exec')
tree=ast.parse((src/'__init__.py').read_text('utf-8-sig'))
assert any(isinstance(n,ast.Assign) and getattr(n.targets[0],'id',None)=='VERSION' and ast.literal_eval(n.value)==v for n in tree.body)
name='Pepe-School-Land_Video_to_Grease_Pencil_'+re.sub('[.-]','_',v)+'.zip'
# The manual lives in docs/. Its images stay online, so the installer remains small.
raw='https://raw.githubusercontent.com/PepeSchoolLand/video-to-grease-pencil/main/docs/images/'
doc=(base/'docs'/'manual.md').read_text('utf8').replace('](images/','](' + raw)
assert doc.splitlines()[0].endswith(' '+v.replace('-',' ')) and name in doc
target=base/'dist'/name
target.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
    for item in files:
        z.writestr(item,doc.encode('utf8') if item=='README.md' else (src/item).read_bytes())
with zipfile.ZipFile(target) as z:
    assert z.testzip() is None
print(target)
