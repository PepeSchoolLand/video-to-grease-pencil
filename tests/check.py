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
# Camera fit. Every corner must stay in frame and the tighter side must touch it.
from mathutils import Vector, Euler
from bpy_extras.object_utils import world_to_camera_view
cam=b.data.objects.new('Fit Camera',b.data.cameras.new('Fit Camera'))
s.collection.objects.link(cam)
s.camera=cam
def edges(ob):
    b.context.view_layer.update()
    w,h=ob['Source Size']
    k=5/max(w,h)
    q=[world_to_camera_view(s,cam,ob.matrix_world@Vector((x*w*k,0,z*h*k))) for x,z in ((-1,-1),(1,-1),(1,1),(-1,1))]
    assert all(p.z>cam.data.clip_start*.99 for p in q),q
    # World to camera must keep left, right, top and bottom.
    assert q[1].x>q[0].x and q[2].y>q[1].y,q
    assert abs(q[0].y-q[1].y)<1e-4 and abs(q[1].x-q[2].x)<1e-4,q
    assert abs(q[0].x+q[1].x-1)<1e-4 and abs(q[1].y+q[2].y-1)<1e-4,q
    a,c=q[1].x-q[0].x,q[2].y-q[1].y
    assert abs(max(a,c)-1)<1e-4 and min(a,c)<=1.0001,(a,c)
    r=s.render
    ratio=a*r.resolution_x*r.pixel_aspect_x/(c*r.resolution_y*r.pixel_aspect_y)
    assert abs(ratio-w/h)<2e-3*w/h,(ratio,w/h)
def made(op):
    before=set(s.objects)
    assert op()=={'FINISHED'}
    return next(o for o in s.objects if o not in before)
r=s.render
setups=[((0,-12,0),(90,0,0),'PERSP',1920,1080,(0,0),1),((7,-7,5),(64,0,47),'PERSP',1080,1920,(0,0),1),
        ((-3,4,9),(20,15,-130),'PERSP',1000,1000,(.2,-.1),1),((5,5,2),(80,0,135),'ORTHO',1920,800,(0,0),1),
        ((0,0,0),(0,0,0),'PERSP',720,576,(0,0),1.4)]
cfg.processing='SERIAL'
for number,(loc,rot,kind,x,y,shift,aspect) in enumerate(setups):
    cam.location,cam.rotation_euler,cam.data.type=loc,Euler([a*3.141592653589793/180 for a in rot]),kind
    cam.scale=(2,2,2)
    r.resolution_x,r.resolution_y,r.pixel_aspect_x=x,y,aspect
    cam.data.shift_x,cam.data.shift_y=shift
    b.context.view_layer.update()
    ob=made(lambda:b.ops.psl.import_image(filepath=path('ink.png'),fit_camera=True))
    edges(ob)
    old=ob.matrix_world.copy()
    b.context.view_layer.objects.active=ob
    ob.select_set(True)
    assert b.ops.psl.fit_camera()=={'FINISHED'}
    edges(ob)
    if number<4:assert max(abs(old[i][j]-ob.matrix_world[i][j]) for i in range(3) for j in range(4))<1e-3
    print('FIT',number,flush=True)
cam.location,cam.rotation_euler=(7,-7,5),Euler((1.117,0,.82))
for live in (True,False):
    cfg.live_preview=live
    edges(made(lambda:b.ops.psl.import_video(filepath=path('mixed.mp4'),fit_camera=True)))
    edges(made(lambda:b.ops.psl.pass_settings(first=path('ink.mp4'),second=path('paint.mp4'),output='BOTH',fit_camera=True)))
edges(made(lambda:b.ops.psl.pass_settings(first=path('ink.png'),second=path('paint.png'),output='BOTH',fit_camera=True)))
# The button also lines up the source video behind the drawing.
cfg.camera_reference=True
ob=made(lambda:b.ops.psl.import_video(filepath=path('mixed.mp4')))
slot=ad.reference_slot(cam)
assert abs(slot.scale-1)>.01
b.context.view_layer.objects.active=ob
assert b.ops.psl.fit_camera()=={'FINISHED'}
edges(ob)
assert abs(slot.scale-1)<1e-3 and max(map(abs,slot.offset))<1e-3,(slot.scale,tuple(slot.offset))
cfg.camera_reference=False
# An animated camera is read at the start frame, and the playhead stays put.
cam.keyframe_insert('location',frame=1)
cam.location=(40,0,0)
cam.keyframe_insert('location',frame=50)
s.frame_set(50)
ob=made(lambda:b.ops.psl.import_video(filepath=path('mixed.mp4'),fit_camera=True))
s.frame_set(1)
edges(ob)
# Nothing moves unless asked, or without a camera.
for fit in (False,True):
    ob=made(lambda:b.ops.psl.import_image(filepath=path('ink.png'),fit_camera=fit))
    assert ob.matrix_world.is_identity and 'Fitted Camera' not in ob
    s.camera=None
print('FIT ok',flush=True)
ad.unregister()
print('PASS',b.app.version_string,flush=True)

