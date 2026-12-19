"""Run via run.py only. Load the unpacked extension without installing it."""
import bpy as b, sys, hashlib, json
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[1]
src=root/'src'
sys.path.insert(0,str(src))
sys.dont_write_bytecode=True
import video_to_grease_pencil as ad
ad.register()
s=b.context.scene
s.render.fps=24
cfg=s.psl_auto
cfg.video_audio=False
cfg.camera_reference=False
inputs=root/'tests'/'fixtures'
def path(n):
    return str(inputs/n)
def draw(tag,op,expected):
    before=set(s.objects)
    assert op()=={'FINISHED'}
    created=[o for o in s.objects if o not in before and o.type=='GREASEPENCIL']
    assert len(created)==1 and len(b.data.scenes)==1
    ob=created[0]
    layers={l.name:len(l.frames) for l in ob.data.layers}
    assert all(layers.get(k,0)>0 for k in expected),layers
    h=hashlib.sha256()
    for layer in ob.data.layers:
        h.update(layer.name.encode())
        for frame in layer.frames:
            h.update(str(frame.frame_number).encode())
            dr=frame.drawing
            for key,field,n in [('position','vector',3),('radius','value',1),('opacity','value',1),('vertex_color','color',4)]:
                if key not in dr.attributes:continue
                data=dr.attributes[key].data
                arr=np.empty(len(data)*n,np.float32)
                data.foreach_get(field,arr)
                assert np.isfinite(arr).all()
                h.update(arr.round(5).tobytes())
    print('CASE',tag,json.dumps(layers),len(ob.data.materials),h.hexdigest(),flush=True)
    return h.digest()
print('CHECK',b.app.version_string,ad.VERSION,flush=True)
assert ad.current_level(cfg)=='High Detail'
pr=b.ops.psl.pass_settings.get_rna_type().properties
assert abs(pr['thickness'].default-1.02)<1e-5 and pr['clean_edges'].default
for tip,change in [([.5,.5,.5],True),([.6,.05,.1],False)]:
    t=np.array([tip]+[[0.,0.,0.]]*6)
    x=dict(p=np.column_stack((np.arange(7),np.zeros(7))),width=np.array([.6]+[1.8]*6),tint=t.copy())
    ad.tracing.clean_ink_edges([x],np.ones(3))
    assert bool(np.any(x['tint'][0]!=t[0]))==change
    assert np.array_equal(x['tint'][1:],t[1:])
draw('still',lambda:b.ops.psl.import_image(filepath=path('ink.png')),['Lines'])
def pair(ext):
    return b.ops.psl.pass_settings(first=path('ink.'+ext),second=path('paint.'+ext),output='BOTH')
draw('pair_png',lambda:pair('png'),['Lines','Fills'])
cfg.processing='SERIAL'
cfg.live_preview=False
draw('pair_video',lambda:pair('mp4'),['Lines','Fills'])
for mode,stem,layer in [('LINES','ink','Lines'),('FILLS','paint','Fills')]:
    draw('solo_'+stem,lambda:b.ops.psl.pass_settings(first=path(stem+'.mp4'),standalone=True,output=mode),[layer])
draw('sequence',lambda:b.ops.psl.import_sequence(directory=str(inputs),files=[{'name':'ink.png'},{'name':'mixed.png'}]),['Lines'])
cfg.color_mode='PLUS'
def combined():
    return b.ops.psl.import_video(filepath=path('mixed.mp4'))
a=draw('mixed_serial',combined,['Lines','Fills'])
cfg.processing='PARALLEL'
cfg.parallel_workers=2
z=draw('mixed_parallel',combined,['Lines','Fills'])
assert a==z,'Selected GP attributes differ between serial and parallel paths'
ad.unregister()
print('PASS',b.app.version_string,flush=True)

