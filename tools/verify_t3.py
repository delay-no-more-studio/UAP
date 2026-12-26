"""Test the installed, self-contained asset including an independent Append."""
from pathlib import Path
import re
import bpy
from mathutils import Vector

file = Path(bpy.data.filepath)
scene = bpy.context.scene
assert scene.get('uap_t3_review') and bpy.data.scenes.get('UAP Source')
assert scene.render.fps == 24 and (scene.frame_start, scene.frame_end) == (0, 720)
assert not bpy.data.libraries
assert not [image.name for image in bpy.data.images if image.filepath and not image.packed_file]
assert not any(re.match('UAP_(PCA|GPU)_(Line|Socket|Rig|Feed|Connect|Ready|Spindle)', x.name)
               for container in (bpy.data.objects, bpy.data.actions) for x in container)
assert all(not t.use_module for t in bpy.data.texts)
objects = scene.objects
kit_name = 'UAP T3 - Bridge'
kit = bpy.data.collections[kit_name]
assert kit.asset_data and set(kit.all_objects) == set(objects)
assert [o.name for o in objects if o.parent is None] == ['UAP_Root']
assert scene.unit_settings.scale_length == 1
assert 'uap_services' not in objects['UAP_Root']
assert len(objects['UAP_HoodRig'].animation_data.nla_tracks) == 6
assert objects['UAP_Underfloor_Grilles'].parent

def extent(name, axis=0):
    item = objects[name]
    values = [(item.matrix_world @ v.co)[axis] for v in item.data.vertices]
    return min(values), max(values)


scene.frame_set(0)
panel = 'UAP_BoardingDoor_{}_parked_front_panels'
fixed = next(obj.name for obj in objects if '__photo11_parked_front_panels' in obj.name)
console = 'UAP_T3_Console_DualHMI_CCTV_Joystick'
for rear, front in [(console, panel.format('Inner')),
                    ('UAP_T3_DoorGuard_Inner', panel.format('Outer')),
                    ('UAP_T3_DoorGuard_Outer', fixed)]:
    gap = extent(front)[0] - extent(rear)[1]
    assert gap > .004, (rear, front, 'insufficient track clearance', gap)
    print('T3_TRACK_CLEARANCE_MM', rear, round(1000*gap, 2))
for leaf in ('Inner', 'Outer'):
    assert objects['UAP_T3_DoorGuard_' + leaf].parent == objects['UAP_BoardingDoor_' + leaf]


def seal_vertices():
    part = objects['UAP_HoodFrontSeal'].evaluated_get(bpy.context.evaluated_depsgraph_get())
    return [part.matrix_world @ v.co for v in part.data.vertices]


closed = {leaf: objects['UAP_BoardingDoor_'+leaf].matrix_world.translation.copy()
          for leaf in ('Inner','Outer')}
rest = seal_vertices()
for frame in range(0,721,6):
    scene.frame_set(frame)
    distance = max((p-q).length for p,q in zip(seal_vertices(),rest))
    if frame <= 24 or frame >= 696:
        assert distance < .0001, (frame,distance)
    if 216 <= frame <= 504:
        assert distance > .35, (frame,distance)
    for leaf, travel in [('Outer',1.36),('Inner',.80)]:
        pos = objects['UAP_BoardingDoor_'+leaf].matrix_world.translation
        displacement = (pos-closed[leaf]).length
        if frame <= 240 or frame >= 480:
            assert displacement < .0001
        if 300 <= frame <= 420:
            assert abs(displacement-travel)<.0001
        assert displacement <= travel+.0001
print('T3_MOTION_OK 121 samples',flush=True)
count = len(objects)
bpy.ops.wm.read_factory_settings(use_empty=True)
with bpy.data.libraries.load(str(file),link=False) as (catalog, load):
    load.collections = [kit_name]
scene = bpy.context.scene
scene.collection.children.link(load.collections[0])
scene.frame_set(0)
objects = scene.objects
assert len(objects)==count
# Blender can retain an unused library record after Append. No dependency
# of the actual assembly may refer to an external library.
assert not [block.name for block in bpy.data.user_map() if block.library]

assert not any(i.filepath and not i.packed_file for i in bpy.data.images)
assert not any(o.name.startswith(('Gallery_J19','T3_Ground')) for o in objects)
contact = objects['UAP_Contact']
root = objects['UAP_Root']
origin = contact.matrix_world.translation.copy()
initial = seal_vertices()
delta = Vector((4,-13,2))
root.location += delta
bpy.context.view_layer.update()
assert (contact.matrix_world.translation-origin-delta).length < .0001
assert max((a-b-delta).length for a,b in zip(seal_vertices(),initial)) < .0001
scene.frame_set(360)
assert max((a-b-delta).length for a,b in zip(seal_vertices(),initial)) > .35
print('T3_APPEND_OK',count,'objects',len(bpy.data.images),'images')
