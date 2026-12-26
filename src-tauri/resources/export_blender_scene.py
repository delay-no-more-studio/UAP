"""Export a Blender scene without requiring a particular jetway model."""
import json
from uuid import uuid4
from xml.etree import ElementTree as ET

import bpy


def authored_jetway_xml(source):
    """An authored MSFS rig travels with its node and animation declarations."""
    embedded = bpy.data.texts.get('jetway.xml')
    sidecar = source.with_name('jetway.xml')
    if embedded is None and not sidecar.is_file():
        return None
    model = ET.fromstring(embedded.as_string() if embedded else sidecar.read_text(encoding='utf-8-sig'))
    if model.tag != 'ModelInfo':
        raise RuntimeError('jetway.xml must contain an MSFS ModelInfo element')
    return model


def export_scene(output, source):
    authored = authored_jetway_xml(source)
    renderable_types = {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META', 'CURVES'}
    objects = bpy.context.view_layer.objects
    if not any(obj.type in renderable_types and obj.visible_get() for obj in objects):
        raise RuntimeError('BLEND_NO_VISIBLE_GEOMETRY: The active Blender scene contains no visible model geometry.')

    sim = output / 'SimObject'
    model = sim / 'model'
    model.mkdir(parents=True)
    gltf = model / ('jetway.gltf' if authored is not None else 'jetway.glb')
    declared = {animation.get('name') for animation in authored.findall('Animation')} if authored is not None else set()
    track_names = {track.name for obj in objects if obj.animation_data
                   for track in obj.animation_data.nla_tracks if not track.mute}
    animation_mode = 'NLA_TRACKS' if declared and declared <= track_names else 'ACTIONS'
    has_shape_keys = any(obj.type == 'MESH' and obj.data.shape_keys for obj in objects)
    result = bpy.ops.export_scene.gltf(
        filepath=str(gltf), export_format='GLTF_SEPARATE' if authored is not None else 'GLB',
        use_active_scene=True, use_visible=True, export_apply=not has_shape_keys, export_yup=True,
        export_cameras=False, export_lights=False, export_animations=True,
        export_animation_mode=animation_mode, export_skins=True, export_morph=True,
    )
    if 'FINISHED' not in result or not gltf.is_file():
        raise RuntimeError('Blender did not export the model geometry')

    if authored is not None:
        authored.set('guid', '{' + str(uuid4()) + '}')
        for lods in authored.findall('LODS'):
            authored.remove(lods)
        lods = ET.Element('LODS')
        authored.insert(0, lods)
        ET.SubElement(lods, 'LOD', {'MinSize': '0', 'ModelFile': gltf.name})
        ET.indent(authored)
        ET.ElementTree(authored).write(model / 'jetway.xml', encoding='utf-8', xml_declaration=True)
        (model / 'model.cfg').write_text('[models]\nnormal=jetway.xml\n', encoding='utf-8')
        (sim / 'sim.cfg').write_text('[VERSION]\nmajor=1\nminor=0\n[GENERAL]\ncategory=StaticObject\n'
            '[fltsim.0]\ntitle=UAP_Blender_Jetway\nmodel=\ntexture=\n'
            '[UAP]\nadapter=blender_scene\nvalidation=experimental\n', encoding='utf-8')

    destination = output / 'universal_aerobridge_uap.blend'
    if authored is not None and 'jetway.xml' not in bpy.data.texts:
        bpy.data.texts.new('jetway.xml').write(ET.tostring(authored, encoding='unicode'))
    bpy.ops.wm.save_as_mainfile(filepath=str(destination), compress=True, copy=True)
    (output / 'conversion-report.json').write_text(json.dumps({
        'profile': 'blender_scene', 'source': str(source), 'prepared_blend': str(destination),
        'native_rig_provided': authored is not None,
    }, indent=2), encoding='utf-8')
    print('UAP_CONVERSION_COMPLETE', sim, flush=True)
