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
            if 'fill_id' in dr.attributes:
                # Only closed shapes belong to a fill. Open lines must not block the Fill tool.
                assert all((i.value>0)==c.value for i,c in zip(dr.attributes['fill_id'].data,dr.attributes['cyclic'].data)),tag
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
# Lines & Fills: split ink and paint, then trace both. Every route gives the same drawing.
mode=cfg.video_mode
cfg.video_mode='INK'
cfg.color_mode='SPLIT'
split=[draw('split_parallel',combined,['Lines','Fills'])]
assert b.context.view_layer.objects.active['Exact Repeats']==1
cfg.live_preview=True
split.append(draw('split_live',combined,['Lines','Fills']))
cfg.live_preview=False
cfg.processing='SERIAL'
split.append(draw('split_serial',combined,['Lines','Fills']))
assert len(set(split))==1,'Split differs between serial, parallel and live paths'
draw('split_image',lambda:b.ops.psl.import_image(filepath=path('mixed.png')),['Lines','Fills'])
draw('split_ink',lambda:b.ops.psl.import_video(filepath=path('ink.mp4')),['Lines'])
draw('split_paint',lambda:b.ops.psl.import_video(filepath=path('paint.mp4')),['Fills'])
cfg.video_mode=mode
cfg.processing='PARALLEL'
# Similar solid colors keep their own material in a still image too.
data=ad.gp_data().new('shades')
shades=[dict(p=np.zeros((5,2)),color=np.array(c)/255,paint=True) for c in ((81,111,128),(88,113,103))]
ad.limited_slots(data,[[],[],[]],shades,True,cfg)
assert cfg.color_mode=='SPLIT' and shades[0]['slot']!=shades[1]['slot']
ad.gp_data().remove(data)
# A narrow colored gap between two lines is paint. The lines stay in the ink.
from video_to_grease_pencil import separate as parts
page=np.full((120,160,3),255,np.uint8)
page[56:59,20:140]=page[63:66,20:140]=0
page[59:63,20:140]=(150,170,40)
ink,paint=parts.split(page,1.5,[0,0,0])
assert ink[59:63,30:130].max()<.1 and ink[57,30:130].min()>.9 and ink[64,30:130].min()>.9
assert abs(paint[59:63,30:130].astype(int)-(150,170,40)).max()<=2 and ink[:40].max()==0
# Small ink marks need a dark material, because Solid view ignores per-curve colors.
for cap in (1,8):
    cfg.max_fill_materials=cap
    cfg.color_mode='AUTO'
    data=ad.gp_data().new('marks')
    ring=np.zeros((5,2))
    wash=dict(p=ring,color=np.array([.8,.8,.8]),exact=True)
    marks=[dict(p=ring,color=np.array([.02,.02,.02]),exact=True,solid=True) for i in range(2)]
    ad.limited_slots(data,[[],[],[]],[wash]+marks,True,cfg)
    base=lambda m:tuple(data.materials[m['slot']].grease_pencil.fill_color)[:3]
    assert max(base(marks[0]))<.05 and marks[0]['slot']==marks[1]['slot'],base(marks[0])
    assert min(base(wash))>.9 and len(data.materials)==2
    ad.gp_data().remove(data)
cfg.property_unset('max_fill_materials')
# A pale hairline takes the page ink and becomes transparent. Real colors and wide gray lines stay.
def ink_line(color,width):
    color=np.array(color,float)
    return dict(p=np.column_stack((np.arange(len(color)),np.zeros(len(color)))),width=np.full(len(color),width),tint=color.copy(),color=np.median(color,axis=0))
black,hair,yellow,wide=ink_line([[0,0,0]]*20,4.),ink_line([[.4]*3]*4+[[.8]*3]*3,1.),ink_line([[.8,.7,.1]]*6,1.),ink_line([[.6]*3]*6,5.)
ad.tracing.clean_ink_edges([black,hair,yellow,wide],np.ones(3))
assert hair['tint'].max()<1e-6 and np.allclose(hair['alpha'],[.6]*4+[.2]*3) and hair['color'].max()<1e-6
assert all('alpha' not in x for x in (black,yellow,wide)) and np.allclose(yellow['tint'],[.8,.7,.1]) and np.allclose(wide['tint'],.6)
# Touching colors overlap under the one painted later. Visible borders and white areas stay put,
# apart from the usual rounding of sharp corners.
from video_to_grease_pencil import precision
u=np.full((120,160,3),255,np.uint8)
u[20:100,20:100]=(40,60,90)
u[20:100,100:140]=(90,20,30)
u[50:70,40:60]=255
table=precision.prepare(np.array([[40,60,90],[90,20,30]]))
rings,_=precision.trace(u,table)
assert [k for _,k,_ in rings]==[1,2,0],[k for _,k,_ in rings]
big,small,white=[p for _,_,p in rings]
assert 100.2<big[:,0].max()<101.2 and abs(big[:,0].min()-19.5)<.5 and abs(big[:,1].max()-99.5)<.5
assert abs(small[:,0].min()-99.5)<.5 and abs(small[:,0].max()-139.5)<.5
assert abs(white[:,0].min()-39.5)<.5 and abs(white[:,0].max()-59.5)<.5
# Hairline paper gaps take the color around them. Thicker highlights and open paper stay.
spot=np.ones((40,60),np.uint8)
spot[:,30:]=2
spot[5,5]=spot[10,8:20]=0
spot[12:22,29:31]=0
spot[35,5:7]=3
spot[20:23,3:6]=3
spot[20:23,20:23]=4
spot[25:28,10:13]=spot[30:38,40:42]=spot[0:3,50]=0
done=precision.fill_specks(spot,np.array([[255,255,255],[0,14,26],[90,20,30],[200,40,40],[18,26,24]]))
assert (done[20:23,3:6]==3).all() and (done[20:23,20:23]==1).all()
assert (done[35,5:7]==1).all() and done[5,5]==1 and (done[10,8:20]==1).all() and set(np.unique(done[12:22,29:31]))=={1,2}
assert (done[25:28,10:13]==0).all() and (done[0:3,50]==0).all() and (done[30:38,40:42]==2).all()
ids=precision.components(np.array([[1,1,2],[2,1,2],[1,2,1]]))
assert len(np.unique(ids))==6 and ids[0,0]==ids[1,1] and ids[0,2]==ids[1,2]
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
# Each ink gets one material. Faint, crossed and antialiased lines stay with their own ink.
cfg.video_in,cfg.video_out,cfg.video_step=1,0,1
def separate(output,live,**change):
    before=set(s.objects)
    cfg.live_preview=live
    op=b.ops.psl.pass_settings
    if change:
        op=lambda **k:b.ops.psl.pass_settings(inks=[dict(name=change.get(n['name'],n['name']),keep=n['name']!='Red',color=n['color'],share=n['share'],ways=n['ways'],join=-1) for n in found],**k)
    assert op(first=path('inks.mp4'),standalone=True,output='LINES',separate=output)=={'FINISHED'}
    return [o for o in s.objects if o not in before]
import tempfile
info=ad.movie_info(path('inks.mp4'))
with tempfile.TemporaryDirectory() as tmp:
    found=ad.run_probe(Path(tmp),dict(paths=[path('inks.mp4')],spec=info,range=(1,info[3])),120)
for k in found:k.update(name=ad.pigment_name(k['color']),ways=json.dumps(k['ways']))
assert {k['name'] for k in found}=={'Blue','Black','Red'} and len(found)==3,found
for live in (True,False):
    ob,=separate('LAYERS',live)
    assert {l.name for l in ob.data.layers}=={'Blue','Black','Red'} and len(ob.data.materials)==3
    for layer in ob.data.layers:
        used=set()
        for f in layer.frames:
            index=f.drawing.attributes.get('material_index')
            if index:used|={x.value for x in index.data}
        assert [ob.data.materials[i].name.split('.')[0] for i in used]==[layer.name],(layer.name,used)
    parts=separate('OBJECTS',live,Blue='Hero',Black='Rival')
    assert {o.name.split('.')[0] for o in parts}=={'Hero','Rival'} and all(len(o.data.materials)==len(o.data.layers)==1 for o in parts)
    # The circle and the square are complete in their own drawing, also where they cross.
    for o in parts:
        q=np.concatenate([np.array([p.position for c in f.drawing.strokes for p in c.points]) for f in o.data.layers[0].frames if len(f.drawing.strokes)])
        assert np.ptp(q[:,0])>2 and np.ptp(q[:,2])>2,o.name
    both,=separate('LAYERS',live,Blue='Pair',Black='Pair')
    assert [l.name for l in both.data.layers]==['Pair'] and len(both.data.materials)==1
# Joined rows become one ink with the name and color of the chosen row.
class Row:
    def __init__(self,name,ways,join=-1):self.name,self.keep,self.color,self.ways,self.join=name,True,(0,0,1),json.dumps(ways),join
assert [(k['name'],k['ways']) for k in ad.joined_inks([Row('Red',[1]),Row('Blue',[2]),Row('Blue 2',[3],1)])]==[('Red',[1]),('Blue',[2,3])]
rows=[dict(name=n['name'],keep=True,color=n['color'],share=n['share'],ways=n['ways'],join=-1) for n in found]
rows[2]['join']=0
s.psl_auto.live_preview=False
before=set(s.objects)
assert b.ops.psl.pass_settings(first=path('inks.mp4'),standalone=True,output='LINES',separate='OBJECTS',inks=rows)=={'FINISHED'}
assert {o.name.split('.')[0] for o in s.objects if o not in before}=={rows[0]['name'],rows[1]['name']}
# A solid mark wider than any line keeps its own color. A gray backdrop still counts as paper.
page=np.full((80,80,3),.47)
page[20:60,20:60]=(.05,.05,.9)
near=ad.tracing.ink_density(page)
assert near[40,40,0]>.9 and near[40,40,2]<.2 and near[5,5].max()<.01
# A thick saturated line is ink, not a painted area.
yy,xx=np.mgrid[:200,:200]
page=np.ones((200,200,3),np.float32)
page[abs(np.hypot(xx-100,yy-100)-60)<3.6]=(1,.06,0)
class Lines:color_mode='LINES'
tone=np.mean(1-page,axis=2)
kept,paint,surface=ad.tracing.separate_paint(page,np.ones(3,np.float32),tone,Lines)
assert kept is tone and not paint and surface is None
print('INKS ok',flush=True)
ad.unregister()
print('PASS',b.app.version_string,flush=True)

