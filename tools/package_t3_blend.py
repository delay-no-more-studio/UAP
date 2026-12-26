"""Bundle the verified modelling source and an appendable, rigged T3 bridge."""
import hashlib
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector

prepared, destination = [Path(p).resolve() for p in sys.argv[sys.argv.index('--')+1:]]
source = Path(bpy.data.filepath).resolve()
project = Path(__file__).resolve().parents[1]
baseline = json.loads((project/'blender_release/model-baseline.json').read_text(encoding='utf8'))
version = json.loads((project/'package.json').read_text(encoding='utf8'))['version']
if hashlib.sha256(source.read_bytes()).hexdigest() != baseline['sha256']:
    raise RuntimeError('Unrecognized T3 source hash')
if destination.exists() or destination in (prepared,source):
    raise RuntimeError('Choose a new, separate output path')
original = bpy.context.scene
original.name = 'UAP Source'
original.use_fake_user = True
original['uap_source_sha256'] = baseline['sha256']
original['uap_t3_revision'] = version
original['uap_changes'] = 'Source geometry preserved. Separate T3 assembly with articulating canopy and textured grilles.'
with bpy.data.libraries.load(str(prepared), link=False) as (catalog, load):
    load.scenes = [catalog.scenes[0]]
scene = load.scenes[0]
scene.name = 'T3  |  Boarding bridge'
scene.use_fake_user = True
scene['uap_t3_review'] = True
bpy.context.window.scene = scene
bpy.context.view_layer.update()
scene.render.fps, scene.render.fps_base = 24, 1
scene.frame_start, scene.frame_end = 0, 30*24
scene.timeline_markers.clear()
obj = scene.objects
root = obj['UAP_Root']
if 'uap_services' in root or root['uap_hood_profile'] != 'sill_hinged_bellows_v7':
    raise RuntimeError('Generate a fresh T3 assembly before packaging')
root['uap_source'] = baseline['source']
fit = json.loads(root['uap_zgsz_chain_fit'])
for key in ('target_simobject', 'target_model_file'):
    if key in fit:
        fit[key] = Path(fit[key]).name
root['uap_zgsz_chain_fit'] = json.dumps(fit)
# A single Collection can be appended to an empty scene independently of
# the airport reference and the editable source, even without UAP installed.
kit = bpy.data.collections.new('UAP T3 - Bridge')
scene.collection.children.link(kit)
for child in list(scene.collection.children):
    if child != kit:
        kit.children.link(child)
        scene.collection.children.unlink(child)
for item in list(scene.collection.objects):
    kit.objects.link(item)
    scene.collection.objects.unlink(item)
kit.asset_mark()
kit.asset_data.description = 'T3 boarding bridge in metres. +X towards the aircraft. Place UAP_Root.'
kit.asset_data.author = 'Delay No More Studio'
for tag in ('UAP','MSFS','Jetway','T3'):
    kit.asset_data.tags.new(tag)
bpy.context.view_layer.update()
if len(kit.all_objects) != len(scene.objects) or any(o.parent is None and o != root for o in scene.objects):
    raise RuntimeError('Expected one complete bridge hierarchy')


def preview(item, schedules):
    # Bake an independent review action from the native NLA channels. Each
    # path has one writer. The original nine MSFS clips stay untouched.
    data = item.animation_data
    for track in data.nla_tracks:
        track.mute = True
    data.action = bpy.data.actions.new('Review - ' + item.name)
    for track_name, start, end, back, finish, initial, final in schedules:
        action = data.nla_tracks[track_name].strips[0].action
        first, last = action.frame_range
        curves = action.layers[0].strips[0].channelbags[0].fcurves
        def sample(frame, phase):
            for curve in curves:
                value = curve.evaluate(first + (last - first) * phase)
                item.path_resolve(curve.data_path)[curve.array_index] = value
                item.keyframe_insert(data_path=curve.data_path, index=curve.array_index, frame=frame)
        for a, b, p, q in ((start, end, initial, final), (back, finish, final, initial)):
            for frame in range(round(a*24), round(b*24)+1):
                f = (frame-round(a*24)) / (round(b*24)-round(a*24))
                sample(frame, p + (q-p)*f*f*(3-2*f))
    for curve in data.action.layers[0].strips[0].channelbags[0].fcurves:
        for key in curve.keyframe_points:
            key.interpolation = 'LINEAR'


preview(obj['UAP_HoodRig'], [
    ('UAP_Hood_Left_Deployment', 1, 9, 21, 29, 0, .51),
    ('UAP_Hood_Right_Deployment', 1, 9, 21, 29, 0, .49),
    ('UAP_Hood_Left_Bend', 4, 9, 21, 26, 0, .55),
    ('UAP_Hood_Right_Bend', 4, 9, 21, 26, 0, .54),
    ('UAP_Hood_Top_Horizontal', 7, 9, 21, 23, .5, .62),
    ('UAP_Hood_Top_Vertical', 7, 9, 21, 23, .5, .58),
])
for label in ('Inner', 'Outer'):
    preview(obj['UAP_BoardingDoor_'+label], [('UAP_BoardingDoor', 10, 12.5, 17.5, 20, 0, 1)])
for t, tag in ((0,'01   At sill'), (1,'02   Extend'), (4,'03   Bend'), (9,'04   Seal'),
               (10,'05   Open'), (12.5,'06   Boarding'), (17.5,'07   Close'),
               (21,'08   Retract'), (29,'09   Parked')):
    scene.timeline_markers.new(tag, frame=round(t*24))
scene.frame_set(0)
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type != 'VIEW_3D':
            continue
        view = area.spaces.active
        view.clip_end, view.clip_start = 5000, .025
        view.overlay.show_overlays = False
        view.shading.type = 'MATERIAL'
        view.region_3d.view_distance = 31
        view.region_3d.view_location = (12, 0, 4.1)
        view.region_3d.view_rotation = Vector((-16,31,-11)).to_track_quat('-Z','Y')
        view.region_3d.view_perspective = 'PERSP'
for item in scene.objects:
    if item.type in {'ARMATURE','EMPTY'}:
        item.hide_render = True
    item.select_set(False)
bpy.context.view_layer.objects.active = root

# Use one packed copy per identical image and interpretation. Keep all
# source and review material datablocks independent and their paths portable.
images = {}
for image in list(bpy.data.images):
    if not image.packed_file:
        if image.filepath:
            raise RuntimeError('Missing embedded image '+image.name)
        continue
    key = (hashlib.sha256(image.packed_file.data).digest(), image.colorspace_settings.name,
           image.alpha_mode, image.file_format, tuple(image.size))
    if key in images and image.name.rsplit('.',1)[0] == images[key].name:
        image.user_remap(images[key])
        bpy.data.images.remove(image)
        continue
    images[key] = image
    suffix = '.jpg' if image.file_format == 'JPEG' else '.png'
    path = '//textures/' + (image.name if image.name.lower().endswith(('.png','.jpg','.jpeg')) else image.name+suffix)
    image.filepath_raw = path
    for packed in image.packed_files:
        packed.filepath = path
for text in list(bpy.data.texts):
    bpy.data.texts.remove(text)
note = bpy.data.texts.new('UAP T3 - Guide.txt')
note.write(f'UAP {version}  |  T3  |  Blender 5.2.2  |  1 unit = 1 m\n\n'
           'Play 0-720 at 24 fps. Frame 0 parked, 216 extended, 360 boarding, 720 parked.\n'
           'File > Append > Collection > UAP T3 - Bridge. Place UAP_Root at the pillar base.\n'
           '+X heads to UAP_Contact, +Z up. Keep the hierarchy and both armatures.\n'
           'Clear the Review actions on the hood rig and both door controls for manual animation.\n'
           'The muted native NLA tracks are independent. Top slides are neutral at 50%.\n'
           'The example pose illustrates a docking cycle. It does not sample an aircraft mesh.\n'
           'For UAP conversions, edit UAP Source in a copy and preserve its name.\n\n'
           '开发接入请追加集合 UAP T3 - Bridge，通过 UAP_Root 整体定位。\n'
           '时间轴仅用于演示。UAP 转换会按实际机场从 UAP Source 场景重新生成。\n'
           'Parent SHA-256 '+baseline['sha256'])
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(destination), compress=True, copy=True, relative_remap=False)
print('T3_PORTABLE_OK', destination, len(kit.all_objects), 'objects', flush=True)
