"""Render the J19 source and T3 from matching cameras relative to the doorway."""
import bpy,sys
from mathutils import Vector,Matrix
from pathlib import Path
from math import radians
folder=Path(sys.argv[sys.argv.index('--')+1]).resolve()
folder.mkdir(exist_ok=True,parents=True)
final=bpy.context.scene
for before in [True,False]:
    s=bpy.data.scenes['UAP Source'] if before else final
    bpy.context.window.scene=s
    s.frame_set(0)
    bpy.context.view_layer.update()
    for o in s.objects:
        if o.type in {'LIGHT','CAMERA'} or o.name.startswith(('Gallery_J19','T3_Ground','V05_Aerial_')):
            o.hide_render=True
    rot=Matrix.Rotation(radians(12.92 if before else 0),3,'Z')
    anchor=Vector((-88.54,401.62,4.60) if before else (21.39,0,5.65))
    def xyz(p):return anchor+rot@Vector(p)
    def point(o,target):
        o.rotation_euler=(xyz(target)-o.location).to_track_quat('-Z','Y').to_euler()
    s.render.engine='CYCLES'
    s.cycles.samples=20
    s.cycles.use_denoising=True
    s.cycles.max_bounces=9
    s.cycles.transparent_max_bounces=18
    s.world=bpy.data.worlds.new('Blue sky')
    s.world.use_nodes=True
    sky=s.world.node_tree.nodes.get('Background')
    sky.inputs[0].default_value=(.62,.77,1,1)
    sky.inputs[1].default_value=.57
    s.render.resolution_percentage=100
    s.render.image_settings.file_format='JPEG'
    s.render.image_settings.quality=96
    s.render.use_stamp=False
    s.render.film_transparent=False
    s.view_settings.view_transform='AgX'
    s.view_settings.look='AgX - Medium High Contrast'
    bpy.ops.mesh.primitive_plane_add(size=800,location=(anchor.x,anchor.y,-.01))
    ground=bpy.context.object
    material=bpy.data.materials.new('Concrete')
    material.diffuse_color=(.115,.16,.216,1)
    ground.data.materials.append(material)
    bpy.ops.object.light_add(type='SUN',location=xyz((11,-13,16)))
    sun=bpy.context.object
    sun.data.energy=3.2
    sun.data.color=(1,.89,.77)
    sun.data.angle=.12
    point(sun,(0,0,0))
    for pos,power,size in [((-6,9,12),2000,10),((6,-3,5),510,5)]:
        bpy.ops.object.light_add(type='AREA',location=xyz(pos))
        light=bpy.context.object
        light.data.energy=power
        light.data.size=size
        point(light,(-2,0,1))
    bpy.ops.object.camera_add()
    cam=s.camera=bpy.context.object
    shots=[('01-source' if before else '02-t3',0,(7.05,-6.5,2.82),(-.03,0,1.05),46)]
    if not before:
        shots += [('03-boarding',360,(7.05,-6.5,2.82),(-.03,0,1.05),46),('00-overview',360,(9.5,-32,8.4),(-9.2,0,-1.22),51)]
    for name,frame,eye,target,lens in shots:
        s.frame_set(frame)
        cam.location=xyz(eye)
        point(cam,target)
        cam.data.lens=lens
        s.render.resolution_x,s.render.resolution_y=1920,1080
        s.render.filepath=str(folder/(name+'.jpg'))
        bpy.ops.render.render(write_still=True)
