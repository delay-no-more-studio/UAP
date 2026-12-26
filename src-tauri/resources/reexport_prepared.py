"""Re-export a previously UAP-prepared bridge as SDK-friendly separate glTF."""
import bpy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jetway_animation import (BOARDING_DOOR_ANIMATION, RETIRED_Z_LINKAGE_ANIMATION,
    RETIRED_Z_LINKAGE_WARNING, apply_parked_pose, remove_z_linkage_controls,
    set_jetway_docking_speeds)
from jetway_cab_service import configure_sdk_bridge_lights
from jetway_lods import ROOF_LOD_POLICY, export_lods, set_jetway_lods
from msfs_materials import configure_full_detail_viewport
args = sys.argv[sys.argv.index('--') + 1:]
out = Path(args[0]).resolve()
sdk_root = Path(args[1]).resolve() if len(args) > 1 and args[1] != '-' else None
prepared_copy = Path(args[3]).resolve() if len(args) > 3 else None
if prepared_copy == Path(bpy.data.filepath).resolve():
    raise RuntimeError('Choose a separate path for the re-exported Blender copy')
root = bpy.data.objects.get('UAP_Root')
rig = bpy.data.objects.get('UAP_HoodRig')
if root is None or root.get('uap_profile') != 'universal_aerobridge_v1' or rig is None:
    raise RuntimeError('Selected file is not a prepared UAP model')
revision=(root.get('uap_length_fit_policy'),root.get('uap_hood_profile'))
if ('uap_services' in root or revision not in {(f'native_rail_and_cab_ik_v{number}','sill_hinged_bellows_v4') for number in (5,6,7)}
        | {(policy, f'sill_hinged_bellows_v{number}') for number in (5, 6, 7)
           for policy in ('native_rail_and_cab_ik_v8', 'native_rail_and_cab_ik_long_v1')}
        or root.get('uap_wheel_grounding_policy') != 'native_vertical_ground_lock_v3'
        or root.get('uap_roof_lod_policy') != ROOF_LOD_POLICY):
    raise RuntimeError('STALE_PREPARED_MODEL: Re-import the original baseline .blend to rebuild the full set of airport-fitted LOD meshes.')
if len(args)>2:
    fit=json.loads(root.get('uap_zgsz_chain_fit','{}'))
    # Prepared rigs are airport-specific. They must not be silently reused as
    # a generic source for another airport's anchors.
    source_target=fit.get('target_simobject')
    if not source_target or Path(source_target).resolve()!=Path(args[2]).resolve():
        raise RuntimeError('PREPARED_TARGET_CHANGED: Re-import the baseline for the newly selected airport SimObject.')
expected = ['UAP_Hood_Left_Bend', 'UAP_Hood_Left_Deployment',
            'UAP_Hood_Right_Bend', 'UAP_Hood_Right_Deployment',
            'UAP_Hood_Top_Horizontal', 'UAP_Hood_Top_Vertical']
expected_wheels = ['UAP_Wheel_Rotation', 'UAP_Wheel_Orientation']
if rig.animation_data is None or not all(name in {x.name for x in rig.animation_data.nla_tracks} for name in expected):
    raise RuntimeError('Prepared UAP hood animation tracks are missing')
animation_objects=[rig]
tracks=[('UAP_WheelPivot_A',expected_wheels[0]),
                              ('UAP_WheelPivot_B',expected_wheels[0]),
                              ('UAP_BogieSteer',expected_wheels[1])]
if revision[0] in ('native_rail_and_cab_ik_v8', 'native_rail_and_cab_ik_long_v1'):
    tracks.extend((f'UAP_BoardingDoor_{name}',BOARDING_DOOR_ANIMATION) for name in ('Outer','Inner'))
for pivot_name, track_name in tracks:
    pivot = bpy.data.objects.get(pivot_name)
    if pivot is None or pivot.animation_data is None or track_name not in {x.name for x in pivot.animation_data.nla_tracks}:
        raise RuntimeError('Prepared UAP wheel animation tracks are missing')
    animation_objects.append(pivot)
if not out.is_dir():
    raise RuntimeError('Output model directory does not exist')
texture_dir=out.parent/'texture'
texture_dir.mkdir(parents=True,exist_ok=True)
for obj in animation_objects:
    for track in obj.animation_data.nla_tracks:
        track.mute = True
def enable_export_tracks():
    for obj in animation_objects:
        for track in obj.animation_data.nla_tracks:
            track.mute = False
bpy.context.scene.frame_set(50)
remove_z_linkage_controls(root)
bpy.ops.object.select_all(action='DESELECT')
for obj in bpy.context.scene.objects:
    if obj.type!='CAMERA' and (obj.type!='LIGHT' or 'uap_light_cd' in obj):
        obj.select_set(True)
gltf_path = out / 'jetway.gltf'

def save_prepared_model():
    # Saving a separate copy leaves the selected model and its paths intact.
    if prepared_copy is not None:
        configure_full_detail_viewport()
        bpy.ops.wm.save_as_mainfile(filepath=str(prepared_copy), compress=True, copy=True)

used_sdk_exporter = False
if sdk_root is not None:
    from msfs_materials import (enable_exporter, apply_msfs_material,
        collect_principled_material, make_comp_texture, bake_base_color)
    enable_exporter(sdk_root)
    configure_sdk_bridge_lights(bpy.context.scene.objects)
    from io_scene_gltf2_msfs_2024.io.exp import export_settings, texture_lib
    from msfs_materials import validate_saved_comp_texture
    from io_scene_gltf2_msfs_2024.io.exp.gltf_hooks import Export
    # Capture standard Blender Principled values when re-exporting a prepared
    # copy. The SDK exporter clears them; they are restored in standard glTF
    # after its geometry, rig and animation hooks have run.
    used_materials={obj.material_slots[poly.material_index].material
        for obj in bpy.context.scene.objects if obj.type=='MESH' and obj.select_get()
        for poly in obj.data.polygons
        if poly.material_index < len(obj.material_slots)
        and obj.material_slots[poly.material_index].material}
    bake_report=[]
    for material in sorted(used_materials,key=lambda item:item.name):
        bake_report.extend(bake_base_color(material,bpy.context.scene.objects))
    used_materials={obj.material_slots[poly.material_index].material
        for obj in bpy.context.scene.objects if obj.type=='MESH' and obj.select_get()
        for poly in obj.data.polygons
        if poly.material_index < len(obj.material_slots)
        and obj.material_slots[poly.material_index].material}
    material_report=[]
    baked_material_names={item['material'] for item in bake_report}
    for material in sorted(used_materials,key=lambda item:item.name):
        report=collect_principled_material(material)
        if report:
            if report['name'] in baked_material_names:
                report['base_color_mode']='baked'
            report['comp_image']=make_comp_texture(report,'UAP_OMR_'+material.name)
            material_report.append(report)
    if not material_report:
        raise RuntimeError('No supported Principled BSDF materials were found in the prepared model')
    for item in material_report:
        apply_msfs_material(item['material'],item)
    save_prepared_model()
    enable_export_tracks()
    from msfs_materials import use_embedded_textures
    use_embedded_textures(material_report)
    export_settings.init_setting_presets(bpy.context.scene)
    settings = bpy.context.scene.msfs_multi_exporter_settings_presets.get('Default')
    if settings is None:
        raise RuntimeError('The SDK exporter did not create its default settings preset')
    settings.enable_msfs_extension = True
    settings.generate_texturelib = True
    settings.export_animations = True
    settings.export_skins = True
    settings.export_morph = False
    settings.export_current_frame = False
    settings.export_force_sampling = True
    Export.msfs_export_settings = settings
    result = bpy.ops.export_scene.gltf(filepath=str(gltf_path), export_format='GLTF_SEPARATE',
        export_image_format='AUTO', export_keep_originals=True, export_tangents=False,
        export_materials='EXPORT', use_selection=True, use_visible=True,
        export_animations=True, export_animation_mode='NLA_TRACKS', export_nla_strips=True,
        export_skins=True, export_morph=False, export_extras=False, export_yup=True,
        export_cameras=False, export_lights=True, export_force_sampling=True,
        export_optimize_animation_keep_anim_armature=False)
    if 'FINISHED' not in result:
        raise RuntimeError('The MSFS 2024 Blender exporter did not finish')
    used_sdk_exporter = True
else:
    save_prepared_model()
    enable_export_tracks()
    bpy.ops.export_scene.gltf(filepath=str(gltf_path), export_format='GLTF_SEPARATE',
        export_animations=True, export_animation_mode='NLA_TRACKS', export_nla_strips=True,
        export_skins=True, export_morph=False, export_extras=False, export_yup=True,
        export_cameras=False, export_lights=True, export_force_sampling=True,
        export_optimize_animation_keep_anim_armature=False)
gltf = json.loads(gltf_path.read_text(encoding='utf-8'))
if len(gltf.get('buffers', [])) != 1 or not gltf['buffers'][0].get('uri'):
    raise RuntimeError('glTF did not produce a separate binary buffer')
if not any(mesh.get('primitives') for mesh in gltf.get('meshes', [])):
    raise RuntimeError('Re-export contains no renderable mesh geometry')
if used_sdk_exporter:
    material_by_name={item['name']:item for item in material_report}
    texture_index_by_image={}
    def add_material_image(image):
        key=image.as_pointer()
        if key in texture_index_by_image:return texture_index_by_image[key]
        safe=''.join(c if c.isalnum() or c in '-_' else '_' for c in image.name).strip('_') or 'texture'
        filename='uap_'+safe+'.png'
        image_copy=image.copy()
        image_copy.filepath_raw=str(texture_dir/filename)
        image_copy.file_format='PNG'
        image_copy.save()
        bpy.data.images.remove(image_copy)
        image_index=len(gltf.setdefault('images',[]))
        gltf['images'].append({'name':image.name,'uri':'../texture/'+filename})
        texture_index=len(gltf.setdefault('textures',[]))
        gltf['textures'].append({'source':image_index})
        texture_index_by_image[key]=texture_index
        return texture_index
    for gltf_material in gltf.get('materials',[]):
        source_material=material_by_name.get(gltf_material.get('name'))
        if source_material is None:
            raise RuntimeError('No source Principled material was captured for '+gltf_material.get('name','<unnamed>'))
        pbr=gltf_material.setdefault('pbrMetallicRoughness',{})
        pbr['baseColorFactor']=source_material['export_base_color_factor']
        pbr['metallicFactor']=source_material['export_metallic_factor']
        pbr['roughnessFactor']=source_material['export_roughness_factor']
        emissive=source_material['emissive_color']; strength=source_material['emissive_strength']
        gltf_material['emissiveFactor']=[max(0.0,min(1.0,float(channel)*strength)) for channel in emissive]
        if source_material['base_image']:
            pbr['baseColorTexture']={'index':add_material_image(source_material['base_image'])}
        if source_material['normal_image']:
            gltf_material['normalTexture']={'index':add_material_image(source_material['normal_image'])}
        if source_material.get('comp_image'):
            pbr['metallicRoughnessTexture']={'index':add_material_image(source_material['comp_image'])}
        gltf_material['doubleSided']=source_material['double_sided']
        if source_material['export_alpha_mode']!='OPAQUE':
            gltf_material['alphaMode']=source_material['export_alpha_mode']
        else:
            gltf_material.pop('alphaMode',None)
        extensions=gltf_material.get('extensions',{})
        extensions.pop('KHR_materials_transmission',None)
        extensions.pop('KHR_materials_ior',None)
        if not extensions:
            gltf_material.pop('extensions',None)
    for extension_name in ('KHR_materials_transmission','KHR_materials_ior'):
        if not any(extension_name in material.get('extensions',{}) for material in gltf.get('materials',[])):
            gltf['extensionsUsed']=[name for name in gltf.get('extensionsUsed',[]) if name!=extension_name]
            gltf['extensionsRequired']=[name for name in gltf.get('extensionsRequired',[]) if name!=extension_name]
    apply_parked_pose(gltf_path,gltf)
    texture_lib.export_gltfs_texture_lib([str(gltf_path)])
    for item in gltf.get('images',[]):
        uri=item.get('uri')
        if not uri:
            continue
        image_path=(out/uri).resolve()
        if not image_path.is_file() or not Path(str(image_path)+'.xml').is_file():
            raise RuntimeError('MSFS TextureLib did not create the texture image and XML configuration for '+str(uri))
    for item in material_report:
        if item.get('comp_image') is None:
            continue
        exported=next((m for m in gltf.get('materials',[]) if m.get('name')==item['name']),None)
        texture=(exported or {}).get('pbrMetallicRoughness',{}).get('metallicRoughnessTexture')
        if texture is None:
            raise RuntimeError('OMR texture reference is missing for '+item['name'])
        uri=gltf['images'][gltf['textures'][texture['index']]['source']].get('uri')
        validate_saved_comp_texture(item['comp_image'],(out/uri).resolve())
    gltf=json.loads(gltf_path.read_text(encoding='utf-8'))
    missing_pbr=[m.get('name','<unnamed>') for m in gltf.get('materials',[])
        if 'baseColorFactor' not in m.get('pbrMetallicRoughness',{})]
    if missing_pbr:
        raise RuntimeError('MSFS re-export omitted PBR base colors: '+', '.join(missing_pbr[:12]))
    material_by_name={item['name']:item for item in material_report}
    missing_omr=[m.get('name','<unnamed>') for m in gltf.get('materials',[])
        if material_by_name.get(m.get('name'),{}).get('omr_texture_generated')
        and 'metallicRoughnessTexture' not in m.get('pbrMetallicRoughness',{})]
    if missing_omr:
        raise RuntimeError('MSFS re-export omitted generated metallic/roughness textures: '+', '.join(missing_omr[:12]))
    if any(r['base_image'] or r['normal_image'] for r in material_report) and not gltf.get('images'):
        raise RuntimeError('MSFS re-export omitted source material images')
    (out.parent/'material-export-report.json').write_text(json.dumps({
        'materials':[
            {k:v for k,v in item.items() if k not in {'base_image','normal_image','roughness_image','metallic_image','comp_image','material'}}
            for item in material_report],
        'baked_base_color':[{'object':item['object'],'source_material':item['source_material'],
                             'material':item['material'],'image':item['image'].name,'mode':item['mode']}
                            for item in bake_report],
    },indent=2),encoding='utf-8')
else:
    apply_parked_pose(gltf_path,gltf)
clips = {clip.get('name'): clip for clip in gltf.get('animations', [])}
if not gltf.get('skins') or any(name not in clips or not clips[name].get('channels') for name in expected + expected_wheels):
    raise RuntimeError('Re-export is missing the rig or moving hood/wheel animation channels')
export_lods(out, gltf)
xml_path = out / 'jetway.xml'
if xml_path.is_file():
    import xml.etree.ElementTree as ET
    tree = ET.parse(xml_path)
    model_info = tree.getroot()
    set_jetway_docking_speeds(model_info)
    set_jetway_lods(model_info)
    include = model_info.find('./Behaviors/Include')
    if include is not None:
        include.attrib.pop('Path', None)
        include.set('ModelBehaviorFile', r'Asobo\Misc\SimObjects.xml')
    for animation in model_info.findall('./Animation'):
        if animation.get('name') == RETIRED_Z_LINKAGE_ANIMATION:
            model_info.remove(animation)
            continue
        animation.set('type', 'Standard')
        animation.attrib.pop('typeParam', None)
        animation.attrib.pop('typeParam2', None)
        animation.attrib.pop('length', None)
    tree.write(xml_path, encoding='utf-8', xml_declaration=True)
if prepared_copy is not None and prepared_copy.parent != Path(bpy.data.filepath).resolve().parent:
    report_path = prepared_copy.with_name('conversion-report.json')
    if report_path.is_file():
        report = json.loads(report_path.read_text(encoding='utf-8'))
        if report.pop('z_linkage_animation', None) is not None:
            report['z_linkage_geometry'] = json.loads(root['uap_z_linkage_geometry'])
            report['warnings'] = [warning for warning in report.get('warnings', [])
                                  if not warning.startswith(RETIRED_Z_LINKAGE_WARNING)]
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
if used_sdk_exporter and 'Asobo Studio MSFS2024 Blender I/O' not in gltf.get('asset', {}).get('generator', ''):
    raise RuntimeError('The output does not identify the MSFS 2024 exporter')
print('UAP_PREPARED_REEXPORT_COMPLETE', 'MSFS_SDK_EXPORTER=' + str(used_sdk_exporter), flush=True)
