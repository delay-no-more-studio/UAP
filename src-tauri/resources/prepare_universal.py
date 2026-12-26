"""Export Blender jetways and adapt the inspected universal aerobridge rig.

Run with Blender --background --factory-startup --disable-autoexec INPUT
--python prepare_universal.py -- OUTPUT_DIRECTORY. Never overwrites the input.
Generated rig dimensions/limits are provisional and require SDK/game validation.
"""
import bpy
import bmesh
import json
import math
import os
import sys
import uuid
from pathlib import Path
from mathutils import Matrix, Quaternion, Vector
from xml.etree.ElementTree import Element, SubElement, ElementTree, indent

sys.path.insert(0,str(Path(__file__).resolve().parent))
from jetway_lods import ROOF_LOD_POLICY, export_lods, set_jetway_lods
from jetway_long_tunnel import (GRADE_ORIGIN, LONG_GUIDE_OVERLAP, LONG_PARKED_GRADE, MAX_SILL_REACH,
    MIN_SILL_REACH, extend_tunnels, mesh_components)

output = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
script_args=sys.argv[sys.argv.index('--') + 1:]
sdk_arg=script_args[1] if len(script_args)>1 else '-'
sdk_root=Path(sdk_arg).resolve() if sdk_arg!='-' else None
target_sim=Path(script_args[2]).resolve() if len(script_args)>2 else None
source = Path(bpy.data.filepath).resolve()
if output.exists() and any(output.iterdir()):
    raise RuntimeError('Output must be a new or empty directory')
# A portable T3 file opens on its animation. Rebuild for the chosen airport
# from the preserved, editable source scene, never from preview keyframes.
if bpy.context.scene.get('uap_t3_review') and bpy.data.scenes.get('UAP Source'):
    bpy.context.window.scene = bpy.data.scenes['UAP Source']
if bpy.context.scene.name == 'UAP Source':
    for preview in list(bpy.data.scenes):
        if preview.get('uap_t3_review'):
            # Asset Browser collections have a fake user. Drop the review
            # asset flag in memory or its sample rig survives orphan purge.
            for kit in preview.collection.children:
                if kit.name == 'UAP T3 - Bridge' and kit.asset_data:
                    kit.asset_clear()
                    kit.use_fake_user = False
            bpy.data.scenes.remove(preview)
            bpy.data.orphans_purge(do_recursive=True)
required = ['V04_Bridge_J19_A', 'V05_CabPivot_Bridge_J19_A',
            'V05J_YawAxis_Bridge_J19_A', 'V05J_PitchAxis_Bridge_J19_A']
if target_sim is None or not (target_sim/'sim.cfg').is_file():
    raise RuntimeError('TARGET_SIMOBJECT_REQUIRED: Select the airport jetway SimObject folder containing sim.cfg')

prepared_root=bpy.data.objects.get('UAP_Root')
legacy_seal_names=['V05J_Cab_Bridge_J19_A__pitch_flexible_' + side
                   for side in ('side_seals_L', 'side_seals_R', 'top_seal')]
legacy_parts=[*required, *legacy_seal_names, 'Ref_Wheel_Two_Thick_Tires',
              *(f'Bay_J19_ExteriorGlass_Stage{stage}' for stage in (1,2,3))]
if (prepared_root and prepared_root.get('uap_profile')=='universal_aerobridge_v1'
        or not all(name in bpy.data.objects for name in legacy_parts)):
    from export_blender_scene import export_scene
    export_scene(output, source)
    sys.exit(0)

def extract_target_anchors(sim_root):
    """Read the target SimObject's first model LOD and resolve its native IK anchors."""
    import xml.etree.ElementTree as ET
    model_dir=sim_root/'model'
    candidates=sorted(model_dir.glob('*.xml'))
    model_info=None
    for candidate in candidates:
        try:
            parsed=ET.parse(candidate).getroot()
        except Exception:
            continue
        if parsed.tag.endswith('ModelInfo') and parsed.find('./LODS/LOD') is not None:
            model_info=parsed
            break
    if model_info is None:
        raise RuntimeError('TARGET_MODEL_INVALID: Target SimObject has no model XML with LODs')
    model_file=model_info.find('./LODS/LOD').get('ModelFile')
    model_path=model_dir/model_file
    if model_path.suffix.lower()=='.glb':
        raw=model_path.read_bytes()
        if raw[:4]!=b'glTF':raise RuntimeError('TARGET_MODEL_INVALID: Invalid GLB header')
        offset=12;doc=None
        while offset+8<=len(raw):
            length=int.from_bytes(raw[offset:offset+4],'little');kind=raw[offset+4:offset+8];offset+=8
            if kind==b'JSON':doc=json.loads(raw[offset:offset+length].decode('utf-8'))
            offset+=length
        if doc is None:raise RuntimeError('TARGET_MODEL_INVALID: GLB has no JSON chunk')
    else:
        doc=json.loads(model_path.read_text(encoding='utf-8-sig'))
    nodes=doc.get('nodes',[])
    names={node.get('name'):i for i,node in enumerate(nodes) if node.get('name')}
    parents={}
    for i,node in enumerate(nodes):
        for child in node.get('children',[]):parents[child]=i
    world_cache={}
    def world(i):
        if i in world_cache:return world_cache[i]
        node=nodes[i]
        if 'matrix' in node:
            values=node['matrix']
            local=Matrix(tuple(tuple(values[c*4+r] for c in range(4)) for r in range(4)))
        else:
            translation=node.get('translation',(0,0,0));rotation=node.get('rotation',(0,0,0,1));scale=node.get('scale',(1,1,1))
            local=Matrix.LocRotScale(Vector(translation),Quaternion((rotation[3],rotation[0],rotation[1],rotation[2])),Vector(scale))
        result=world(parents[i])@local if i in parents else local
        world_cache[i]=result
        return result
    def chain(name):
        item=model_info.find(f"./IKChain[@Name='{name}']")
        if item is None:raise RuntimeError('TARGET_MODEL_INVALID: Missing '+name)
        start=item.findtext('Start');end=item.findtext('End')
        if start not in names or end not in names:raise RuntimeError('TARGET_MODEL_INVALID: Missing IK node '+str(start)+' / '+str(end))
        return world(names[start]).translation.copy(),world(names[end]).translation.copy()
    main_start,main_end=chain('IK_MainHandle')
    # Measure the airport's authored sliding envelope along its original chain.
    # Unknown constraint axes are left unestimated rather than treated as zero.
    main_chain=model_info.find("./IKChain[@Name='IK_MainHandle']")
    start_index=names[main_chain.findtext('Start')]
    index=names[main_chain.findtext('End')]
    along=(main_end-main_start).normalized()
    added_reach=0
    slide_count=0
    while index in parents and index!=start_index:
        parent_index=parents[index]
        component=model_info.find(f"./IKConstraint[Node='{nodes[index]['name']}']/X")
        if component is not None and component.get('max') is not None:
            parent_world=world(parent_index)
            local=(parent_world.inverted()@world(index)).translation
            displacement=parent_world.to_3x3()@Vector((float(component.get('max'))-local.x,0,0))
            added_reach+=max(0, along.dot(displacement))
            slide_count+=1
        index=parent_index
    original_maximum_reach=(main_end-main_start).length+added_reach if slide_count else None
    _,contact=chain('IK_SecondaryHandle')
    wheel_start,wheel_end=chain('IK_WheelsGroundLock')
    wheel_chain=model_info.find("./IKChain[@Name='IK_WheelsGroundLock']")
    wheel_control_names=(wheel_chain.findtext('Start'),wheel_chain.findtext('End'),
                         'IK_Wheels_Ctrl_02','Wheel_Ctrl_Orient','Wheel_Ctrl_Orientation')
    leg_names=[name for name in names if name=='LEG_EXT' or name.startswith('LEG_EXT_')]
    wheel_leg_name=('LEG_EXT' if 'LEG_EXT' in names
        else next((name for name in leg_names if name.endswith('_LOD0')), 'LEG_EXT'))
    # The output has its own vertical lift and steering rig. Original bridges
    # can use different control names as long as they declare a valid ground lock.
    wheel_controls={name:world(names[name]).translation.copy()
        for name in (*wheel_control_names,wheel_leg_name) if name in names}
    if not math.isfinite(wheel_start.y-wheel_end.y) or wheel_start.y-wheel_end.y<=.25:
        raise RuntimeError('TARGET_MODEL_INVALID: Ground-lock start must be above its endpoint')
    if (main_end-main_start).x<=1 or (main_end-main_start).length>100:
        raise RuntimeError('TARGET_MODEL_INVALID: Main jetway IK chain has implausible dimensions')
    return {'simobject':str(sim_root),'model_file':model_file,
        'main_start':main_start,'main_end':main_end,'contact':contact,
        'wheel_start':wheel_start,'wheel_end':wheel_end,'wheel_controls':wheel_controls,
        'wheel_leg_name':wheel_leg_name,'maximum_main_reach_m':original_maximum_reach}

TARGET_ANCHORS=extract_target_anchors(target_sim)
ZGSZ_TARGET_MAIN_PIVOT_M=TARGET_ANCHORS['main_start'].y
ZGSZ_TARGET_MAIN_END=TARGET_ANCHORS['main_end']
ZGSZ_TARGET_CONTACT=TARGET_ANCHORS['contact']
ZGSZ_TARGET_WHEEL_LIFT=TARGET_ANCHORS['wheel_start']
ZGSZ_TARGET_WHEEL_GROUND=TARGET_ANCHORS['wheel_end']
seals = [bpy.data.objects[name] for name in legacy_seal_names]
output.mkdir(parents=True, exist_ok=True)
sim = output / 'SimObject'
model = sim / 'model'
texture_dir = sim / 'texture'
model.mkdir(parents=True)
texture_dir.mkdir(parents=True)
warnings = [
    'Experimental source adapter exported with the installed MSFS 2024 Blender exporter; package compilation and in-game behavior still need validation.',
    'Telescoping part assignment is inferred from source geometry; inspect overlaps and travel in the simulator.',
    'Moving geometry and IK anchors are fitted to the installed ZGSZ jetway chain; docking and GSX behavior still need in-game validation.',
    'The source wheel carriage is fitted to ground contact using a vertical IK chain; lift columns are extended at their original bridge attachment. In-game travel still needs validation.',
    'Mixed or procedural base-color graphs are baked to object-local UV textures; direct PBR factors, source images and supported glass properties are retained.',
]

# Remove scene context only in memory. Retain the original file unchanged.
removed=[]
for o in list(bpy.data.objects):
    if o.type == 'CAMERA' or any(c.name in ['01_Apron', '02_Fixed_Gallery', '09_Inspection_Views'] for c in o.users_collection):
        removed.append(o.name)
        bpy.data.objects.remove(o, do_unlink=True)
main = bpy.data.objects[required[0]]
origin_matrix = main.matrix_world.copy()
normalizer = origin_matrix.inverted()
originals = list(bpy.data.objects)
worlds = {o.name: normalizer @ o.matrix_world for o in originals}
parents = {o.name: o.parent.name if o.parent else None for o in originals}
# Discard old scripts/drivers only in the prepared copy; preserve rest geometry.
for o in originals:
    o.animation_data_clear()
    if o.type == 'MESH' and o.data.shape_keys:
        o.data.shape_keys.animation_data_clear()
        o.shape_key_clear()
    o.parent = None
    o.matrix_world = worlds[o.name]
for o in originals:
    if parents[o.name]:
        o.parent = bpy.data.objects[parents[o.name]]
        o.matrix_world = worlds[o.name]
bpy.context.view_layer.update()

def audit_stage_glazing(obj, expected_per_side):
    """Verify the authored individual panes and keep their frames, gaskets and UVs intact."""
    mesh=obj.data;adjacency=[[] for _ in mesh.vertices]
    for edge in mesh.edges:
        a,b=edge.vertices;adjacency[a].append(b);adjacency[b].append(a)
    seen=set();components={-1:[],1:[]}
    for vertex in mesh.vertices:
        if vertex.index in seen:continue
        stack=[vertex.index];seen.add(vertex.index);indices=[]
        while stack:
            index=stack.pop();indices.append(index)
            for other in adjacency[index]:
                if other not in seen:seen.add(other);stack.append(other)
        points=[obj.matrix_world@mesh.vertices[index].co for index in indices]
        side=-1 if sum(point.x for point in points)/len(points)<0 else 1
        faces=[poly for poly in mesh.polygons if all(index in indices for index in poly.vertices)]
        if len(indices)!=8 or len(faces)!=6:
            raise RuntimeError('UNSUPPORTED_PROFILE: Glass pane mesh is not an individual 8-vertex pane in '+obj.name)
        materials={mesh.materials[poly.material_index].name for poly in faces if poly.material_index<len(mesh.materials)}
        if materials == {'V05_glass_UAP_Black_Gasket'}:
            continue
        if not materials or not all(name.startswith('V05_glass') and 'Gasket' not in name for name in materials):
            raise RuntimeError('UNSUPPORTED_PROFILE: Individual pane lost its V05_glass material in '+obj.name)
        ys=[point.y for point in points]
        components[side].append((min(ys),max(ys)))
    for side in (-1,1):components[side].sort()
    if any(len(components[side])!=expected_per_side for side in (-1,1)):
        raise RuntimeError('UNSUPPORTED_PROFILE: '+obj.name+' expected '+str(expected_per_side)+
            ' separate authored panes per side')
    gaps=[]
    for side in (-1,1):
        for left,right in zip(components[side],components[side][1:]):gaps.append(right[0]-left[1])
    return {'object':obj.name,'panes_per_side':[expected_per_side,expected_per_side],
        'panes_total':expected_per_side*2,'mesh_components':expected_per_side*2,
        'glass_material':'V05_glass','source_gasket_clearances_m':[round(gap,4) for gap in gaps],
        'source_glazing_preserved':True}

glazing_report=[]
for stage,count in ((1,6),(2,5),(3,4)):
    glazing=bpy.data.objects.get('Bay_J19_ExteriorGlass_Stage'+str(stage))
    if glazing is None:
        raise RuntimeError('UNSUPPORTED_PROFILE: Missing stage glazing mesh '+str(stage))
    if glazing.data.materials.find('V05_glass_UAP_Black_Gasket') >= 0:
        count=8
    glazing_report.append(audit_stage_glazing(glazing,count))

def parent_keep(o, parent):
    world = o.matrix_world.copy()
    o.parent = parent
    o.matrix_world = world
    bpy.context.view_layer.update()

def node(name, location, parent=None):
    o = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(o)
    o.empty_display_type='ARROWS'
    o.empty_display_size=.45
    o.location=location
    bpy.context.view_layer.update()
    if parent: parent_keep(o,parent)
    return o

cab = bpy.data.objects[required[1]]
yaw = bpy.data.objects[required[2]]
pitch = bpy.data.objects[required[3]]
root = node('UAP_Root', (0,0,0))
base = node('UAP_MainRotation', (0,0,7.6), root)
tunnel_guide = node('UAP_TunnelIncline', (0,0,7.6), base)
stage2 = node('UAP_Telescope2', (0,9.5,6.61), tunnel_guide)
stage3 = node('UAP_Telescope3', (0,18.5,5.67), stage2)

def pane_records(glazing):
    mesh=glazing.data;adjacency=[[] for _ in mesh.vertices]
    for edge in mesh.edges:
        a,b=edge.vertices;adjacency[a].append(b);adjacency[b].append(a)
    seen=set();records=[]
    for vertex in mesh.vertices:
        if vertex.index in seen:continue
        stack=[vertex.index];seen.add(vertex.index);points=[];indices=[]
        while stack:
            index=stack.pop();indices.append(index);points.append(glazing.matrix_world@mesh.vertices[index].co)
            for other in adjacency[index]:
                if other not in seen:seen.add(other);stack.append(other)
        component_faces=[poly for poly in mesh.polygons if all(index in indices for index in poly.vertices)]
        if component_faces and all('Gasket' in mesh.materials[poly.material_index].name for poly in component_faces):
            continue
        side=-1 if sum(point.x for point in points)/len(points)<0 else 1
        y0=min(point.y for point in points);y1=max(point.y for point in points)
        def edge_values(y):
            values=[point.z for point in points if abs(point.y-y)<1e-4]
            if len(values)<2:raise RuntimeError('UNSUPPORTED_PROFILE: Pane edge does not have a complete vertical edge in '+glazing.name)
            return min(values),max(values)
        x0=min(point.x for point in points);x1=max(point.x for point in points)
        records.append({'side':side,'y0':y0,'y1':y1,'bottom0':edge_values(y0)[0],
            'top0':edge_values(y0)[1],'bottom1':edge_values(y1)[0],
            'top1':edge_values(y1)[1],'x0':x0,'x1':x1})
    return sorted(records,key=lambda item:(item['side'],item['y0']))

def append_beam(vertices,faces,start,end,half_x,half_width):
    a=Vector(start);b=Vector(end);axis=(b-a).normalized()
    across_x=Vector((1,0,0));across=axis.cross(across_x)
    if across.length<1e-6:raise RuntimeError('Degenerate beam axis in generated jetway detail')
    across.normalize();offset=len(vertices)
    for point in (a,b):
        vertices.extend([tuple(point-across_x*half_x-across*half_width),
            tuple(point+across_x*half_x-across*half_width),
            tuple(point+across_x*half_x+across*half_width),
            tuple(point-across_x*half_x+across*half_width)])
    faces.extend([(offset,offset+3,offset+2,offset+1),(offset+4,offset+5,offset+6,offset+7),
        (offset,offset+1,offset+5,offset+4),(offset+1,offset+2,offset+6,offset+5),
        (offset+2,offset+3,offset+7,offset+6),(offset+3,offset,offset+4,offset+7)])

def make_detail_object(name,vertices,faces,material,parent):
    if not faces:return None
    mesh=bpy.data.meshes.new(name+'_Mesh');mesh.from_pydata(vertices,[],faces);mesh.materials.append(material);mesh.update()
    for polygon in mesh.polygons:polygon.material_index=0
    obj=bpy.data.objects.new(name,mesh);bpy.context.scene.collection.objects.link(obj)
    obj.matrix_world=Matrix.Identity(4);parent_keep(obj,parent)
    return obj

def interpolate(a,b,factor):return a+(b-a)*factor
def pane_z(record,y,edge):
    factor=max(0.0,min(1.0,(y-record['y0'])/(record['y1']-record['y0'])))
    return interpolate(record[edge+'0'],record[edge+'1'],factor)

stage_glazing={stage:bpy.data.objects['Bay_J19_ExteriorGlass_Stage'+str(stage)] for stage in (1,2,3)}
pane_data={stage:pane_records(obj) for stage,obj in stage_glazing.items()}
aluminium=next((m for m in main.data.materials if m and m.name=='V04_aluminium'),None)
white=next((m for m in main.data.materials if m and m.name=='V05_roof_white'),None)
rubber=next((m for m in main.data.materials if m and m.name=='V04_rubber'),None)
black_rubber=bpy.data.materials.get('V05_black')
darkmetal=bpy.data.materials.get('V04_darkmetal')
if not aluminium or not white or not rubber or not black_rubber or not darkmetal:
    raise RuntimeError('UNSUPPORTED_PROFILE: Source aluminium, white retainer, and rubber materials are required')

# Stage one has the authored diagonal trusses. Extend the same bay-by-bay
# structure through stages two and three; each pane remains one bay wide.
truss_report=[{'stage':1,'diagonal_bays_per_side':6,'source_geometry':'authored and preserved'}];truss_objects=[]
for stage,parent in ((2,stage2),(3,stage3)):
    existing=bpy.data.objects.get('UAP_GlassBayTrusses_Stage'+str(stage))
    if existing is not None:
        parent_keep(existing,parent)
        truss_objects.append(existing)
        truss_report.append({'stage':stage,'source_geometry':'authored and preserved','diagonal_bays_per_side':8})
        continue
    vertices=[];faces=[];bay_count=0
    for side in (-1,1):
        side_records=sorted((item for item in pane_data[stage] if item['side']==side),key=lambda item:item['y0'])
        for index,item in enumerate(side_records):
            y0=item['y0']+.10;y1=item['y1']-.10
            z_bottom0=pane_z(item,y0,'bottom')+.12;z_top0=pane_z(item,y0,'top')-.12
            z_bottom1=pane_z(item,y1,'bottom')+.12;z_top1=pane_z(item,y1,'top')-.12
            x_face=item['x1'] if side>0 else item['x0']
            x=side*(abs(x_face)-.055)
            if index%2==0:
                start=(x,y0,z_bottom0);end=(x,y1,z_top1)
            else:
                start=(x,y0,z_top0);end=(x,y1,z_bottom1)
            append_beam(vertices,faces,start,end,.034,.034);bay_count+=1
    obj=make_detail_object('UAP_SecondaryTruss_Stage'+str(stage),vertices,faces,aluminium,parent)
    truss_objects.append(obj);truss_report.append({'stage':stage,'diagonal_bays_per_side':bay_count//2,
        'total_diagonal_members':bay_count,'material':aluminium.name})
for obj in truss_objects:
    obj['uap_keep_lod_geometry']=True

# Add black, folded dust curtains across both telescoping joints. The original
# rubber seals and white holders remain in place; these narrow covers sit in
# the gap between the two cabin glass regions.
dust_cover_objects=[];dust_cover_report=[]
for joint,(outer_stage,inner_stage,parent) in enumerate(((1,2,base),(2,3,stage2)),start=1):
    for side in (-1,1):
        outer=max((item for item in pane_data[outer_stage] if item['side']==side),key=lambda item:item['y1'])
        inner=min((item for item in pane_data[inner_stage] if item['side']==side),key=lambda item:item['y0'])
        y0=outer['y1'];y1=inner['y0']
        if y1-y0<=.02:raise RuntimeError('Unexpected telescope gap for dust cover at joint '+str(joint))
        bottom=max(outer['bottom1'],inner['bottom0'])+.04
        top=min(outer['top1'],inner['top0'])-.04
        x_face=max(abs(outer['x0']),abs(outer['x1']),abs(inner['x0']),abs(inner['x1']))+.008
        count=10;verts=[];polys=[]
        for index in range(count+1):
            fraction=index/count;y=interpolate(y0,y1,fraction)
            fold=side*(.012 if index%2==0 else -.012)
            x=side*x_face+fold
            top_z=interpolate(outer['top1'],inner['top0'],fraction)-.04
            bottom_z=interpolate(outer['bottom1'],inner['bottom0'],fraction)+.04
            # Thin closed pleat: exterior and interior skin plus folded edges.
            thick=side*.010
            off=len(verts);verts.extend([(x,y,bottom_z),(x,y,top_z),
                (x-thick,y,bottom_z),(x-thick,y,top_z)])
            if index<count:
                nxt=off+4
                polys.extend([(off+1,off+5,off+4,off),(off+2,off+6,off+7,off+3),
                    (off,off+4,off+6,off+2),(off+1,off+3,off+7,off+5)])
        name='UAP_TelescopingDustCover_Joint'+str(joint)+'_'+('L' if side<0 else 'R')
        obj=make_detail_object(name,verts,polys,black_rubber,parent);dust_cover_objects.append(obj)
        dust_cover_report.append({'joint':joint,'side':side,'pleat_count':count,
            'gap_m':round(y1-y0,4),'height_m':round(top-bottom,3),'parent':parent.name})

# The source file has no underfloor Z actuator. Add a side-mounted Z mechanism
# made from two guide bars and one hinged diagonal arm. The hydraulic barrel,
# sliding rod, and hinge pins sit beside the arm. Source +X maps to the visible
# +Y side after the bridge root is aligned to the ZGSZ SimObject axes.
linkage_x=-1.28
z_upper_left=(linkage_x,17.6,5.5);z_upper_right=(linkage_x,20.0,5.5)
z_lower_left=(linkage_x,17.6,4.72);z_lower_right=(linkage_x,20.0,4.72)
# Temporary parents retain the original attachment during the length fit.
# Flatten them into the second stage before saving or exporting the model.
actuator_pivot=node('UAP_Z_Linkage_Root',z_upper_right,stage2)
actuator_knee=node('UAP_Z_Linkage_Knee',z_lower_left,actuator_pivot)
actuator_vertices=[];actuator_faces=[]
append_beam(actuator_vertices,actuator_faces,z_upper_left,z_upper_right,.045,.045)
upper_rail=make_detail_object('UAP_Z_Linkage_UpperRail',actuator_vertices,actuator_faces,aluminium,stage2)
actuator_vertices=[];actuator_faces=[]
append_beam(actuator_vertices,actuator_faces,z_upper_right,z_lower_left,.065,.055)
arm_a=make_detail_object('UAP_Z_Linkage_Arm_A',actuator_vertices,actuator_faces,aluminium,actuator_pivot)
actuator_vertices=[];actuator_faces=[]
append_beam(actuator_vertices,actuator_faces,z_lower_left,z_lower_right,.045,.045)
arm_b=make_detail_object('UAP_Z_Linkage_LowerRail',actuator_vertices,actuator_faces,aluminium,actuator_knee)

def append_cylinder(vertices,faces,start,end,radius,segments=16):
    a=Vector(start);b=Vector(end);axis=(b-a).normalized()
    reference=Vector((1,0,0))
    if abs(axis.dot(reference))>.96:reference=Vector((0,1,0))
    u=axis.cross(reference).normalized();v=axis.cross(u).normalized();offset=len(vertices)
    for point in (a,b):
        for index in range(segments):
            angle=math.tau*index/segments
            vertices.append(tuple(point+radius*(math.cos(angle)*u+math.sin(angle)*v)))
    for index in range(segments):
        nxt=(index+1)%segments
        faces.append((offset+index,offset+nxt,offset+segments+nxt,offset+segments+index))
    faces.append(tuple(offset+index for index in reversed(range(segments))))
    faces.append(tuple(offset+segments+index for index in range(segments)))

diagonal_start=Vector(z_upper_right);diagonal_end=Vector(z_lower_left)
def along_diagonal(factor,x_offset=0.0):
    point=diagonal_start.lerp(diagonal_end,factor);point.x+=x_offset;return tuple(point)
actuator_vertices=[];actuator_faces=[]
append_cylinder(actuator_vertices,actuator_faces,along_diagonal(.08,-.13),along_diagonal(.57,-.13),.085)
cylinder=make_detail_object('UAP_Z_Linkage_HydraulicCylinder',actuator_vertices,actuator_faces,darkmetal,actuator_pivot)
actuator_vertices=[];actuator_faces=[]
append_cylinder(actuator_vertices,actuator_faces,along_diagonal(.57,-.13),along_diagonal(.94,-.13),.038)
ram=make_detail_object('UAP_Z_Linkage_HydraulicRam',actuator_vertices,actuator_faces,aluminium,actuator_knee)
hinge_objects=[]
for name,point,parent in (('Upper',z_upper_right,stage2),('Lower',z_lower_left,actuator_knee)):
    actuator_vertices=[];actuator_faces=[]
    append_cylinder(actuator_vertices,actuator_faces,
        (point[0]-.12,point[1],point[2]),(point[0]+.12,point[1],point[2]),.09)
    hinge_objects.append(make_detail_object('UAP_Z_Linkage_'+name+'HingePin',actuator_vertices,actuator_faces,darkmetal,parent))

linkage_report={'shape':'upper guide, hinged diagonal actuator arm, lower guide','side':'outside the PCA housing under the bridge guide rail',
    'parts':['UAP_Z_Linkage_UpperRail','UAP_Z_Linkage_Arm_A','UAP_Z_Linkage_LowerRail',
        'UAP_Z_Linkage_HydraulicCylinder','UAP_Z_Linkage_HydraulicRam',
        'UAP_Z_Linkage_UpperHingePin','UAP_Z_Linkage_LowerHingePin'],
    'attachment':'UAP_Telescope2'}

main_end = node('UAP_MainEnd', tuple(yaw.matrix_world.translation), stage3)
parent_keep(cab, main_end)
cab.name='UAP_SecondaryStart'
yaw.name='UAP_CabYaw'
pitch.name='UAP_CabPitch'
contact = node('UAP_Contact', tuple(pitch.matrix_world.translation + Vector((0,.25,0))), pitch)
station=float(main.get('parking_bay_lift_station_source_y_m',23.7938))+.2
# Rebuild the installed ZGSZ three-control wheel-lift chain, retaining native
# IK node names, parenting and the separate wheel orientation/leg branches.
wheel_start = node('IK_Wheels_Ctrl_01', (0,station,4.6), stage3)
wheel_ctrl02 = node('IK_Wheels_Ctrl_02', (0,station+3.6,4.6), wheel_start)
wheel_lower_slide = node('UAP_LiftLowerSlide', (0,station+4.6,4.6), wheel_ctrl02)
wheel_end = node('IK_Wheels_Ctrl_03', (0,station+6.8,4.6), wheel_lower_slide)
wheel_orient = node('Wheel_Ctrl_Orient', (0,station+6.8,4.6), wheel_end)
wheel_leg_name=TARGET_ANCHORS['wheel_leg_name']
wheel_leg = node(wheel_leg_name, (0,station+6.8,4.6), wheel_end)
source_tires=bpy.data.objects.get('Ref_Wheel_Two_Thick_Tires')
if source_tires is None:
    raise RuntimeError('UNSUPPORTED_PROFILE: Main wheel/tire geometry is required for GSX animations')
# Do not use the source object's origin: the combined tire object has an
# unrelated origin. Its evaluated vertex bounds give a stable common assembly
# anchor (the tire axle center) for both the lift/leg and wheel orientation.
tire_bounds=[source_tires.matrix_world @ Vector(corner) for corner in source_tires.bound_box]
wheel_source_anchor=Vector(tuple((min(p[i] for p in tire_bounds)+max(p[i] for p in tire_bounds))/2 for i in range(3)))
for assembly_root in (wheel_orient,wheel_leg):
    world=assembly_root.matrix_world.copy();world.translation=wheel_source_anchor
    assembly_root.matrix_world=world
bpy.context.view_layer.update()
bearing=bpy.data.objects.get('Ref_Wheel_Central_Vertical_Slew_Bearing')
if bearing is None:
    raise RuntimeError('Wheel ground fit requires the original slew bearing')
bearing_bounds=[bearing.matrix_world @ Vector(corner) for corner in bearing.bound_box]
steer_center=Vector(tuple((min(p[i] for p in bearing_bounds)+max(p[i] for p in bearing_bounds))/2
    for i in range(3)))
wheel_steer=node('UAP_BogieSteer',steer_center,wheel_orient)

# Split the combined source mesh by connected components, preserving UVs/materials.
# The authored floor and lower skin can be one island across all cabins. Such
# an island must be cut at the cabin interfaces before assigning its faces;
# moving its centroid's cabin would otherwise drag the entire bridge floor.
glazing_spans=[]
for stage in (1,2,3):
    glazing=bpy.data.objects['Bay_J19_ExteriorGlass_Stage'+str(stage)]
    points=[glazing.matrix_world@v.co for v in glazing.data.vertices]
    glazing_spans.append((min(p.y for p in points),max(p.y for p in points)))
surface_boundaries=[1.9,*[(glazing_spans[i][1]+glazing_spans[i+1][0])/2 for i in (0,1)]]
surface_partition_report={'boundaries_source_m':[round(v,6) for v in surface_boundaries],
    'cross_cabin_islands':0,'source_surface_area_preserved':True}
surface_bm=bmesh.new();surface_bm.from_mesh(main.data)
surface_layer=surface_bm.faces.layers.int.new('uap_cross_cabin_surface')
remaining=set(surface_bm.verts)
while remaining:
    first=remaining.pop();pending=[first];island={first}
    while pending:
        vertex=pending.pop()
        for edge in vertex.link_edges:
            other=edge.other_vert(vertex)
            if other in remaining:
                remaining.remove(other);island.add(other);pending.append(other)
    ys=[v.co.y for v in island]
    if min(ys)>=surface_boundaries[1] or max(ys)<=surface_boundaries[2]:continue
    faces={face for vertex in island for face in vertex.link_faces}
    materials={main.data.materials[face.material_index].name for face in faces}
    # Only the measured continuous floor/skin island qualifies. Keep the
    # authored trusses, wheels, retainers and other structural islands intact.
    if not materials or not materials.issubset({'Q3_Photographed_gray_jetway_floor','V05_roof_white'}):continue
    surface_partition_report['cross_cabin_islands']+=1
    for face in faces:face[surface_layer]=1
if surface_partition_report['cross_cabin_islands']:
    area_before=sum(face.calc_area() for face in surface_bm.faces)
    for boundary in surface_boundaries:
        faces=[face for face in surface_bm.faces if face[surface_layer]]
        edges={edge for face in faces for edge in face.edges}
        vertices={vertex for face in faces for vertex in face.verts}
        bmesh.ops.bisect_plane(surface_bm,geom=[*vertices,*edges,*faces],dist=1e-6,
            plane_co=Vector((0,boundary,0)),plane_no=Vector((0,1,0)),
            clear_inner=False,clear_outer=False)
    area_after=sum(face.calc_area() for face in surface_bm.faces)
    if abs(area_after-area_before)>max(1e-4,area_before*1e-6):
        raise RuntimeError('Cross-cabin partition changed authored surface area')
    surface_partition_report['surface_area_before']=round(area_before,6)
    surface_partition_report['surface_area_after']=round(area_after,6)
    surface_bm.to_mesh(main.data);main.data.update()
surface_bm.free()
# The original lacks per-stage rigging; assignments are explicitly reported.
mesh=main.data
links=[[] for _ in mesh.vertices]
for e in mesh.edges:
    a,b=e.vertices
    links[a].append(b);links[b].append(a)
component={}; groups={}; component_id=0
roof_candidates=set()
window_candidates=set()
for v in mesh.vertices:
    if v.index in component: continue
    stack=[v.index]; component[v.index]=component_id; indices=[]
    while stack:
        i=stack.pop();indices.append(i)
        for j in links[i]:
            if j not in component:component[j]=component_id;stack.append(j)
    points=[mesh.vertices[i].co for i in indices]
    start,end=min(p.y for p in points),max(p.y for p in points)
    center=(start+end)/2
    owner=sum(center>boundary for boundary in surface_boundaries)
    if owner>=2 and abs(center-surface_boundaries[owner-1])<0.18:
        outer_glass=max(item['x1'] for item in pane_data[owner-1])
        inner_glass=max(item['x1'] for item in pane_data[owner])
        if max(abs(p.x) for p in points)>(outer_glass+inner_glass)/2:
            owner-=1
    stage_number=max(1,owner)
    groups[component_id]='fixed' if end<1.9 else 'stage'+str(stage_number)
    span=glazing_spans[stage_number-1]
    lowest_glass_top=min(min(record['top0'],record['top1']) for record in pane_data[stage_number])
    if end>=1.9 and end-start>=.8*(span[1]-span[0]) and min(p.z for p in points)>=lowest_glass_top-.25:
        roof_candidates.add(component_id)
    width_min,width_max=min(p.x for p in points),max(p.x for p in points)
    glazing_edge=max(pane['x1'] for pane in pane_data[stage_number])
    if (end>=1.9 and start>=span[0]-.35 and end<=span[1]+.35
            and width_max-width_min<.23 and abs(abs((width_min+width_max)/2)-glazing_edge)<.40
            and max(p.z for p in points)-min(p.z for p in points)>.65):
        window_candidates.add(component_id)
    component_id+=1
roof_components=roof_candidates-{component[p.vertices[0]] for p in mesh.polygons
    if mesh.materials[p.material_index]!=white}
roof_meshes=[]
window_meshes=[]
drive=mesh.attributes.get('v05_drive_component')
cross_cabin=mesh.attributes.get('uap_cross_cabin_surface')
face_groups=[]
for p in mesh.polygons:
    d=drive.data[p.index].value if drive else 0
    group='wheels' if d==2 else 'stage3' if d in [1,8,9] else groups[component[p.vertices[0]]]
    if cross_cabin and cross_cabin.data[p.index].value:
        center=sum(mesh.vertices[i].co.y for i in p.vertices)/len(p.vertices)
        group=('terminal_deck','stage1','stage2','stage3')[sum(center>boundary for boundary in surface_boundaries)]
    elif group=='fixed' and mesh.materials[p.material_index].name=='Q3_Photographed_gray_jetway_floor':
        group='terminal_deck'
    elif group.startswith('stage') and component[p.vertices[0]] in roof_components:
        group='roof_'+group
    elif (group.startswith('stage') and component[p.vertices[0]] in window_candidates
          and mesh.materials[p.material_index].name in {'V04_aluminium','V04_darkmetal'}):
        group='window_'+group
    face_groups.append(group)
owners={'fixed':root,'terminal_deck':base,'stage1':base,'stage2':stage2,'stage3':stage3,'wheels':wheel_leg}
assignment={}

def retain_faces(data, keep):
    bm=bmesh.new()
    bm.from_mesh(data)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm,geom=[face for face in bm.faces if face.index not in keep],context='FACES')
    bmesh.ops.delete(bm,geom=[vertex for vertex in bm.verts if not vertex.link_faces],context='VERTS')
    bm.to_mesh(data)
    bm.free()
    data.update()

for key in sorted(set(face_groups)):
    copy=mesh.copy()
    retain_faces(copy,{i for i,group in enumerate(face_groups) if group==key})
    stage_key=key.removeprefix('roof_').removeprefix('window_')
    if key.startswith('roof_'):
        name='UAP_Roof_Stage'+stage_key[-1]
    elif key.startswith('window_'):
        name='UAP_WindowFrame_Stage'+stage_key[-1]
    else:
        name='UAP_Bridge_'+key
    part=bpy.data.objects.new(name,copy)
    bpy.context.scene.collection.objects.link(part)
    part.matrix_world=main.matrix_world.copy()
    parent_keep(part,owners[stage_key]);assignment[part.name]=stage_key
    if key=='terminal_deck':
        part['uap_keep_lod_geometry']=True
    if key.startswith('roof_'):roof_meshes.append(part)
    if key.startswith('window_'):
        part['uap_keep_lod_geometry']=True
        window_meshes.append(part.name)
if len(roof_meshes)!=3:
    raise RuntimeError('Could not isolate the authored roof of each telescoping section')

# The source wheel meshes are two real tire islands with a shared hub mesh.
# Split only those wheel surfaces by connected component, retain materials and
# UVs, and put each side under a pivot centered on its measured tire axis.
def connected_mesh_centers(obj):
    adjacency=[set() for _ in obj.data.vertices]
    for edge in obj.data.edges:
        a,b=edge.vertices;adjacency[a].add(b);adjacency[b].add(a)
    seen=set();centers=[]
    for vertex in obj.data.vertices:
        if vertex.index in seen:continue
        stack=[vertex.index];seen.add(vertex.index);points=[]
        while stack:
            index=stack.pop();points.append(obj.matrix_world @ obj.data.vertices[index].co)
            for neighbor in adjacency[index]:
                if neighbor not in seen:seen.add(neighbor);stack.append(neighbor)
        centers.append(sum(points,Vector())/len(points))
    return sorted(centers,key=lambda point:point.y,reverse=True)

def split_by_nearest_pivot(obj, centers, prefix):
    bm=bmesh.new();bm.from_mesh(obj.data);bm.faces.ensure_lookup_table()
    edge_faces={}
    for face in bm.faces:
        for edge in face.edges:edge_faces.setdefault(edge,[]).append(face)
    side_by_face={};unseen=set(face.index for face in bm.faces);face_by_index={f.index:f for f in bm.faces}
    while unseen:
        first=unseen.pop();stack=[face_by_index[first]];component=[face_by_index[first]]
        while stack:
            face=stack.pop()
            for edge in face.edges:
                for neighbor in edge_faces[edge]:
                    if neighbor.index in unseen:
                        unseen.remove(neighbor.index);stack.append(neighbor);component.append(neighbor)
        vertices={v for face in component for v in face.verts}
        points=[obj.matrix_world @ v.co for v in vertices]
        center=sum(points,Vector())/len(points)
        side=min(range(len(centers)),key=lambda i:(center-centers[i]).length_squared)
        for face in component:side_by_face[face.index]=side
    parts=[]
    for side,side_name in enumerate(['A','B']):
        part_bm=bm.copy();part_bm.faces.ensure_lookup_table()
        bmesh.ops.delete(part_bm,geom=[f for f in part_bm.faces if side_by_face.get(f.index)!=side],context='FACES')
        bmesh.ops.delete(part_bm,geom=[e for e in part_bm.edges if not e.link_faces],context='EDGES')
        bmesh.ops.delete(part_bm,geom=[v for v in part_bm.verts if not v.link_edges],context='VERTS')
        if not part_bm.faces:
            part_bm.free();continue
        data=bpy.data.meshes.new(prefix+'_'+side_name+'_Mesh');part_bm.to_mesh(data);part_bm.free();data.update()
        for material in obj.data.materials:data.materials.append(material)
        part=bpy.data.objects.new(prefix+'_'+side_name,data);bpy.context.scene.collection.objects.link(part)
        part.matrix_world=obj.matrix_world.copy();parts.append((side,part))
    bm.free()
    return parts

source_hubs=bpy.data.objects.get('Ref_Wheel_Ribbed_Wheel_Discs_Hubs_Bolts')
if source_hubs is None:
    raise RuntimeError('UNSUPPORTED_PROFILE: Main wheel/tire geometry is required for GSX animations')
wheel_centers=connected_mesh_centers(source_tires)
if len(wheel_centers)!=2:
    raise RuntimeError('UNSUPPORTED_PROFILE: Expected two separate main tire meshes')
wheel_centers.sort(key=lambda p:p.x)
wheel_axle=(wheel_centers[1]-wheel_centers[0]).normalized()
if wheel_axle.dot(Vector((1,0,0)))<0.999:
    raise RuntimeError('The measured wheel axle no longer matches the transverse roll axis')
wheel_pivots=[];wheel_radii=[]
for side,tire in split_by_nearest_pivot(source_tires,wheel_centers,'UAP_MainTire'):
    points=[tire.matrix_world @ Vector(corner) for corner in tire.bound_box]
    center=wheel_centers[side]
    radius=(max(p.z for p in points)-min(p.z for p in points))/2
    if radius<=0:raise RuntimeError('Main tire radius could not be measured')
    wheel_radii.append(radius)
    pivot=node('UAP_WheelPivot_'+['A','B'][side],tuple(wheel_centers[side]),wheel_steer)
    parent_keep(tire,pivot)
    assignment[tire.name]=pivot.name
    wheel_pivots.append(pivot)
for side,hub in split_by_nearest_pivot(source_hubs,wheel_centers,'UAP_WheelHub'):
    pivot=bpy.data.objects.get('UAP_WheelPivot_'+['A','B'][side])
    parent_keep(hub,pivot);assignment[hub.name]=pivot.name
originals.remove(source_tires);originals.remove(source_hubs)
bpy.data.objects.remove(source_tires,do_unlink=True)
bpy.data.objects.remove(source_hubs,do_unlink=True)
wheel_radius=sum(wheel_radii)/len(wheel_radii)

for child in list(main.children):
    if child.name in {'Ref_Wheel_Two_Thick_Tires','Ref_Wheel_Ribbed_Wheel_Discs_Hubs_Bolts'}:continue
    name=child.name
    if name=='Ref_Rail_Telescope_Sliders_Rollers_And_Plates':
        # This source mesh combines three separated sets of roller trucks.
        # They support different tunnels and must travel with their own rails.
        world=child.matrix_world.copy()
        cuts=[(glazing_spans[i][1]+glazing_spans[i+1][1])/2 for i in (0,1)]
        for index,owner in enumerate((base,stage2,stage3)):
            data=child.data.copy()
            bm=bmesh.new()
            bm.from_mesh(data)
            bmesh.ops.delete(bm,geom=[face for face in bm.faces
                if sum((world@face.calc_center_median()).y>cut for cut in cuts)!=index],context='FACES')
            bmesh.ops.delete(bm,geom=[vertex for vertex in bm.verts if not vertex.link_faces],context='VERTS')
            bm.to_mesh(data)
            bm.free()
            part=bpy.data.objects.new(f'{name}_Stage{index+1}',data)
            bpy.context.scene.collection.objects.link(part)
            part.matrix_world=world
            parent_keep(part,owner)
            assignment[part.name]=owner.name
        originals.remove(child)
        bpy.data.objects.remove(child,do_unlink=True)
        continue
    # The crosshead joins the column feet to the wheel carriage. Keeping it
    # on stage3 excluded it from the ground drop and left it floating above
    # the bearing while the tires were correctly lowered.
    owner=wheel_leg if name.startswith('Ref_Wheel_') else stage3
    if name in {'Ref_Wheel_Open_Load_Bearing_Chassis','Ref_Wheel_Small_Follower_Wheels_And_Linkage',
                'Ref_Wheel_Thin_Tube_Rectangular_Protection','Ref_Wheel_Transverse_Motor_Gearbox_Bearing_Mounts'}:
        owner=wheel_steer
    if 'Stage_01' in name: owner=base
    elif 'Stage_02' in name: owner=stage2
    parent_keep(child,owner);assignment[name]=owner.name
originals.remove(main)
bpy.data.objects.remove(main,do_unlink=True)
for o in originals:
    if o.name not in bpy.data.objects or o==cab or o.parent: continue
    if o.name.startswith('Bay_J19_ExteriorGlass_Stage'):
        owner={'1':base,'2':stage2,'3':stage3}[o.name[-1]]
    elif o.type=='MESH': owner=stage3
    else: owner=root
    parent_keep(o,owner);assignment[o.name]=owner.name

# Build the boarding floor and align the moving bellows to its contact edge.
from jetway_canopy import (
    ANIMATIONS as animations, BEND_DEGREES, BEND_SECONDS, CROWN_BEND_DEGREES, DEPLOYMENT_DEGREES,
    DEPLOYMENT_SECONDS, TOP_FULL_TRAVEL_SECONDS, TOP_TRAVEL,
    build_boarding_platform, build_canopy, build_platform_sides, configure_cab_glass,
)
cab_prefix='V05J_Cab_Bridge_J19_A__pitch_'
housing=bpy.data.objects['V05J_Cab_Bridge_J19_A__video_front_side_housing']
hood_frame=bpy.data.objects[cab_prefix+'contact_frame']
hinge_fittings=tuple(bpy.data.objects[cab_prefix+name] for name in (
    'fixed_bearing_brackets', 'axle_pins', 'moving_ears',
))
deck,bumper,header,physical_contact,hood_pivot_height,deck_report=build_boarding_platform(
    housing, hood_frame, bpy.data.objects[cab_prefix+'contact_threshold'],
    bpy.data.objects[cab_prefix+'front_bumper'], hinge_fittings, parent_keep,
)
configure_cab_glass(bpy.data.materials['Ref_CloseCab_Smoke_Glass'])
legacy_side_windows=bpy.data.objects['V05J_Cab_Bridge_J19_A__video_front_side_two_windows']
legacy_side_windows['uap_keep_lod_geometry']=True
platform_details,platform_report=build_platform_sides(housing,hood_frame,deck,parent_keep)
mount_returns=platform_details[2]
arm,canopy_meshes,canopy_report=build_canopy(
    pitch, hood_frame, (header,mount_returns), physical_contact, hood_pivot_height, deck_report['width_m']/2,
    seals, parent_keep,
)
cab_detail_meshes=(*canopy_meshes,*platform_details)
boarding_surfaces=(deck,bumper,header,mount_returns)
for obj in cab_detail_meshes:
    obj['uap_cab_detail']=True
for obj in boarding_surfaces:
    obj['uap_keep_lod_geometry']=True
contact_world=contact.matrix_world.copy()
contact_world.translation=physical_contact
contact.matrix_world=contact_world
bpy.context.view_layer.update()
wheel_animation_names=['UAP_Wheel_Rotation','UAP_Wheel_Orientation']
# Positive SDK wheel speed advances the contact patch backward. Positive
# steering is clockwise viewed from above in the airport's native frame.
wheel_tracks=[
    *((pivot,'UAP_Wheel_Rotation',0,[(0,0.0),(50,-math.pi),(100,-math.tau)]) for pivot in wheel_pivots),
    (wheel_steer,'UAP_Wheel_Orientation',2,[(0,math.pi/2),(50,0.0),(100,-math.pi/2)]),
]
wheel_animation_objects=[item[0] for item in wheel_tracks]
for pivot,track_name,axis,keys in wheel_tracks:
    pivot.rotation_mode='XYZ';pivot.animation_data_create()
    action=bpy.data.actions.new(track_name+'_'+pivot.name)
    pivot.animation_data.action=action
    for frame,value in keys:
        pivot.rotation_euler[axis]=value
        pivot.keyframe_insert(data_path='rotation_euler',index=axis,frame=frame,group=pivot.name)
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fcurve in bag.fcurves:
                    for key in fcurve.keyframe_points:key.interpolation='LINEAR'
    track=pivot.animation_data.nla_tracks.new();track.name=track_name
    track.strips.new(action.name,0,action);track.mute=True
    pivot.animation_data.action=None
    pivot.rotation_euler=(0,0,0)
bpy.context.scene.frame_start=0
bpy.context.scene.frame_end=max(100,math.ceil(max(track.strips[0].frame_end for track in arm.animation_data.nla_tracks)))
bpy.context.scene.frame_set(50)
root['uap_profile']='universal_aerobridge_v1'
root['uap_hood_profile']=canopy_report['profile']
root['uap_roof_lod_policy']=ROOF_LOD_POLICY
root['uap_status']='EXPERIMENTAL_SOURCE_SDK_AND_GAME_UNVERIFIED'
root['uap_warnings']=json.dumps(warnings)
root['uap_individual_stage_glazing']=json.dumps(glazing_report)
root['uap_added_stage_trusses']=json.dumps(truss_report)
root['uap_added_telescoping_dust_covers']=json.dumps(dust_cover_report)
root['uap_source_window_frames_and_gaskets_preserved']=True
root['uap_z_linkage_geometry']=json.dumps(linkage_report)
root['uap_source']=str(source)
# Rebase to the installed ZGSZ model's 6.35 m main pivot and fit the moving
# bridge to its native IK endpoints. The source J19 main end is much farther
# from the pivot than the ZGSZ Pivot (about 28.8 m vs 15.7 m); leaving it at
# source dimensions makes otherwise-correct airport placements overshoot.
anchor_delta = base.location.z - ZGSZ_TARGET_MAIN_PIVOT_M
if anchor_delta <= 0:
    raise RuntimeError('J19 main pivot is unexpectedly below the ZGSZ target anchor')
base.location.z = ZGSZ_TARGET_MAIN_PIVOT_M
fixed_support = bpy.data.objects.get('UAP_Bridge_fixed')
if fixed_support is None:
    raise RuntimeError('Missing UAP_Bridge_fixed support for ZGSZ anchor adaptation')
fixed_support['uap_keep_lod_geometry']=True
adjacency=[[] for _ in fixed_support.data.vertices]
for edge in fixed_support.data.edges:
    a,b=edge.vertices;adjacency[a].append(b);adjacency[b].append(a)
seen=set();post_count=0;cap_count=0
cap_islands=[]
for vertex in fixed_support.data.vertices:
    if vertex.index in seen:continue
    stack=[vertex.index];seen.add(vertex.index);indices=[]
    while stack:
        idx=stack.pop();indices.append(idx)
        for other in adjacency[idx]:
            if other not in seen:seen.add(other);stack.append(other)
    points=[fixed_support.matrix_world@fixed_support.data.vertices[idx].co for idx in indices]
    zmin=min(point.z for point in points);zmax=max(point.z for point in points)
    if 0.15 < zmin < 0.25 and 7.0 < zmax < 7.2:
        # Put the stationary bearing cap beneath the hinged passenger floor.
        # The cap would break through the floor when it banked if both shared Z.
        factor=(ZGSZ_TARGET_MAIN_PIVOT_M-.15-.2)/(zmax-.2)
        for idx in indices:
            point=fixed_support.matrix_world@fixed_support.data.vertices[idx].co
            point.z=0.2+(point.z-0.2)*factor
            fixed_support.data.vertices[idx].co=fixed_support.matrix_world.inverted()@point
        post_count+=1
    elif zmin > 7.0:
        for idx in indices:
            point=fixed_support.matrix_world@fixed_support.data.vertices[idx].co
            point.z-=anchor_delta
            fixed_support.data.vertices[idx].co=fixed_support.matrix_world.inverted()@point
        cap_count+=1
        wide=all(max(point[axis] for point in points)-min(point[axis] for point in points)>2.0 for axis in (0,1))
        cap_islands.append((wide,zmax,indices))
if post_count != 1 or cap_count == 0:
    raise RuntimeError('Unexpected fixed-support topology for ZGSZ anchor adaptation: '+json.dumps({'post_components':post_count,'cap_components':cap_count}))
# Keep the circular cover and its small raised fittings. A collapsed fitting
# can turn its visible face downwards and read as a triangular hole.
cover_height=max((height for wide,height,_ in cap_islands if wide),default=None)
if cover_height is None:
    raise RuntimeError('Could not isolate the rotunda roof cover')
roof_cap_islands=[indices for wide,height,indices in cap_islands if wide or height>cover_height+.002]
cap_vertices={index for island in roof_cap_islands for index in island}
cap_faces={face.index for face in fixed_support.data.polygons if face.vertices[0] in cap_vertices}
cap_data=fixed_support.data.copy()
retain_faces(cap_data,cap_faces)
retain_faces(fixed_support.data,set(range(len(fixed_support.data.polygons)))-cap_faces)
cap=bpy.data.objects.new('UAP_Roof_Rotunda',cap_data)
bpy.context.scene.collection.objects.link(cap)
cap.matrix_world=fixed_support.matrix_world.copy()
parent_keep(cap,root)
assignment[cap.name]='fixed'
roof_meshes.append(cap)
for obj in roof_meshes:
    obj['uap_keep_lod_geometry']=True
roof_report={'policy':ROOF_LOD_POLICY,'components':len(roof_components)+len(roof_cap_islands),
    'meshes':[{'name':obj.name,'vertices':len(obj.data.vertices),'faces':len(obj.data.polygons)}
              for obj in roof_meshes]}
fixed_support.data.update();bpy.context.view_layer.update()
root['uap_target_main_pivot_m']=ZGSZ_TARGET_MAIN_PIVOT_M
root['uap_main_pivot_adjustment_m']=-round(anchor_delta,4)
root['uap_support_post_component_count']=post_count
root['uap_support_cap_component_count']=cap_count
anchor_report={'source_main_pivot_m':round(base.location.z+anchor_delta,4),'target_main_pivot_m':ZGSZ_TARGET_MAIN_PIVOT_M,
    'adjustment_m':-round(anchor_delta,4),'support_post_components':post_count,'support_cap_components':cap_count,
    'wheel_ground_lock':'IK_WheelsGroundLock','target_simobject':TARGET_ANCHORS['simobject'],
    'target_model_file':TARGET_ANCHORS['model_file'],'anchors_extracted_from_target_model':True}
print('ZGSZ_ANCHOR_ADAPTATION',json.dumps(anchor_report),flush=True)
# Put the airport reach inside the available stroke of the nested tunnels.
# The source depicts almost fully extended shells. Slide the inner shells
# along their rails while retaining each section's full-size cross section,
# glazing, trusses, floor and attached equipment.
bpy.context.view_layer.update()
source_main_end = main_end.matrix_world.translation.copy()
source_main_distance = (source_main_end - base.matrix_world.translation).y
if source_main_distance <= 0:
    raise RuntimeError('J19 main end is not along the expected +Y travel axis')
target_reach=ZGSZ_TARGET_MAIN_END.x-TARGET_ANCHORS['main_start'].x
if not math.isfinite(target_reach) or target_reach<=0:
    raise RuntimeError('Target jetway reach must be finite and positive')
first=next(item for item in pane_data[1] if item['side']==1)
last=next(item for item in reversed(pane_data[3]) if item['side']==1)
tunnel_grade=(last['bottom1']-first['bottom0'])/(last['y1']-first['y0'])
# Keep the outer guide engaged at full extension and keep the cabin and
# forward rims clear of the next outer mouth at full retraction.
guide_overlap=0.85
target_maximum_reach=TARGET_ANCHORS['maximum_main_reach_m']
sill_offset=contact.matrix_world.translation.y-source_main_end.y
original_parked_reach=target_reach
long_tunnel=None
sleeve_length=1.65
ram_length=1.42
guide_engagement=0.30
wheel_lift_min=0.025
wheel_lift_max=sleeve_length-guide_engagement
if target_maximum_reach is not None and target_maximum_reach+sill_offset>=40:
    guide_overlap=LONG_GUIDE_OVERLAP
    original_retraction=sum(inner[0]-outer[1]+guide_overlap
        for outer,inner in zip(glazing_spans,glazing_spans[1:]))
    extra=MAX_SILL_REACH-(source_main_distance+sill_offset-original_retraction)
    target_reach=max(target_reach,MIN_SILL_REACH-sill_offset)
    # Predict the Z of the rigid front assembly after its rail displacement.
    # If the default grade would exhaust the lift, aim for the airport's
    # parked sill elevation within the normal 10% slope and mechanical limits.
    grade=LONG_PARKED_GRADE
    station=source_main_end.y + target_reach - source_main_distance - GRADE_ORIGIN
    columns=bpy.data.objects['UAP_Bridge_wheels']
    column_z=[(columns.matrix_world @ v.co).z for v in columns.data.vertices]
    tire_z=min((o.matrix_world @ v.co).z for o in bpy.context.scene.objects
               if o.name.startswith('UAP_MainTire_') for v in o.data.vertices)
    lower_z=min(column_z)-tire_z+ram_length
    offset=(target_reach-source_main_distance)*tunnel_grade - tunnel_grade*station
    predicted=max(column_z)+offset+grade*station
    if not lower_z+2*wheel_lift_min <= predicted <= lower_z+2*wheel_lift_max:
        desired=(ZGSZ_TARGET_CONTACT.y-contact.matrix_world.translation.z-offset)/station
        lo=max(-.10,(lower_z+2*wheel_lift_min+.02-max(column_z)-offset)/station)
        hi=min( .10,(lower_z+2*wheel_lift_max-.02-max(column_z)-offset)/station)
        if not math.isfinite(desired) or lo>hi:
            raise RuntimeError('TARGET_WHEEL_STROKE: No safe parked grade for these lift columns')
        grade=max(lo,min(hi,desired))
        warnings.append(f'PARKED_GRADE: Adjusted to {grade:.2%} to preserve lift-column travel.')
    long_tunnel=extend_tunnels((base,stage2,stage3),stage_glazing,pane_data,glazing_spans,
        tunnel_grade,extra,append_beam,make_detail_object,pane_records,aluminium,grade)
    tunnel_grade=grade
    source_main_distance=(main_end.matrix_world.translation-base.matrix_world.translation).y
tunnel_axis=Vector((0,1,tunnel_grade))
rigid_meshes={obj:obj.matrix_world.copy() for obj in bpy.context.scene.objects if obj.type=='MESH'}
minimum_retractions=[inner[0]-outer[1]+guide_overlap
    for outer,inner in zip(glazing_spans,glazing_spans[1:])]
cabin_entry=bpy.data.objects.get('V05J_Cab_Bridge_J19_A__cab_rear_entry_interface')
if cabin_entry is None:
    raise RuntimeError('UNSUPPORTED_PROFILE: The cabin rear entry interface is missing')
cabin_rear_station=min((cabin_entry.matrix_world@v.co).y for v in cabin_entry.data.vertices)
maximum_retractions=[glazing_spans[1][1]-glazing_spans[0][1]-0.45,
                     cabin_rear_station-glazing_spans[1][1]-0.35]
if long_tunnel:
    physical_minimum=source_main_distance-sum(maximum_retractions)
    if MIN_SILL_REACH-sill_offset<physical_minimum-.002:
        raise RuntimeError('The long-travel shells cannot safely retract to the manufacturer reference length')
    reserve=max(0, MIN_SILL_REACH-sill_offset-physical_minimum)
    maximum_retractions=[limit-reserve/2 for limit in maximum_retractions]
minimum_reach=source_main_distance-sum(maximum_retractions)
maximum_reach=source_main_distance-sum(minimum_retractions)
if long_tunnel:
    target_reach=max(target_reach,minimum_reach)
    long_tunnel.update({'parked_sill_reach_m':target_reach+sill_offset,
        'minimum_sill_reach_m':minimum_reach+sill_offset,'maximum_sill_reach_m':maximum_reach+sill_offset,
        'individual_horizontal_strokes_m':[high-low for low,high in zip(minimum_retractions,maximum_retractions)],
        'minimum_guide_overlap_m':guide_overlap,
        'airport_parked_main_reach_m':original_parked_reach,'parked_extension_change_m':target_reach-original_parked_reach})
    if abs(long_tunnel['maximum_sill_reach_m']-MAX_SILL_REACH)>.01:
        raise RuntimeError('The long-travel shells miss the calibrated maximum sill reach')
    if long_tunnel['parked_extension_change_m']>.01:
        warnings.append(f"LONG_TUNNEL_PARKING: The real-length three-stage bridge parks "
            f"{long_tunnel['parked_extension_change_m']:.1f} m farther out than the original SimObject. "
            "Check clearance at adjacent stands before installing this model.")
if target_maximum_reach is not None and target_maximum_reach>maximum_reach+(0.1 if long_tunnel else 1):
    warnings.append(f'TARGET_TELESCOPE_ENVELOPE: Original jetway travel envelope is about '
        f'{target_maximum_reach:.1f} m and this bridge can extend to {maximum_reach:.1f} m. '
        'Parkings that require the original long stroke can exceed this model鈥檚 reach.')
if not minimum_reach<=target_reach<=maximum_reach:
    raise RuntimeError(f'TARGET_TELESCOPE_REACH: {target_reach:.2f} m lies outside the physical tunnel stroke '
        f'({minimum_reach:.2f} to {maximum_reach:.2f} m). Select a compatible bridge profile.')
fraction=(maximum_reach-target_reach)/(maximum_reach-minimum_reach)
retractions=[low+(high-low)*fraction for low,high in zip(minimum_retractions,maximum_retractions)]
for control,retraction in zip((stage2,stage3),retractions):
    world=control.matrix_world.copy()
    world.translation-=tunnel_axis*retraction
    control.matrix_world=world
    bpy.context.view_layer.update()
rigid_shape_error=max((max(abs(obj.matrix_world[r][c]-world[r][c])
    for r in range(3) for c in range(3)) for obj,world in rigid_meshes.items()),default=0.0)
if rigid_shape_error>0.0001:
    raise RuntimeError('Sliding the telescopes changed rigid geometry: '+str(rigid_shape_error))
if abs(main_end.matrix_world.translation.y-base.matrix_world.translation.y-target_reach)>1e-4:
    raise RuntimeError('The nested tunnels did not meet the requested rest reach')

# Use the sill bumper as the main aircraft contact. The hood is animated
# independently from this anchor to fit the fuselage above the door sill.
physical_contact=contact.matrix_world.translation
physical_contact_gltf=Vector((physical_contact.y,physical_contact.z,physical_contact.x))
contact_fit_report={'method':'center of the sill bumper at actual floor level',
    'contact_gltf_m':[round(float(v),6) for v in physical_contact_gltf],
    'original_airport_contact_gltf_m':[round(float(v),6) for v in ZGSZ_TARGET_CONTACT],
    'original_contact_to_hood_error_m':round((ZGSZ_TARGET_CONTACT-physical_contact_gltf).length,6)}
if (wheel_ctrl02.parent!=wheel_start or wheel_lower_slide.parent!=wheel_ctrl02
        or wheel_end.parent!=wheel_lower_slide or wheel_orient.parent!=wheel_end or wheel_leg.parent!=wheel_end):
    raise RuntimeError('Wheel control hierarchy does not match the native ZGSZ chain')
wheel_meshes=[]
stack=[wheel_end];visited=set()
while stack:
    parent=stack.pop()
    if parent in visited:continue
    visited.add(parent)
    for child in parent.children:
        stack.append(child)
        if child.type=='MESH':wheel_meshes.append(child)
if not wheel_meshes:
    raise RuntimeError('Native wheel controls have no attached wheel/lift geometry')
# Rebasing the bridge pivot changes the tire elevation. Reframe the IK chain
# on a vertical axis and translate the rigid carriage back to the apron,
# adjusting only the existing lift columns at their bearing interface.
# Preserve every descendant's world transform while changing the control frame;
# otherwise rotating a parent turns the wheels and detaches the carriage.
wheel_descendants=[]
stack=list(wheel_end.children)
while stack:
    obj=stack.pop();wheel_descendants.append(obj);stack.extend(obj.children)
wheel_worlds={obj:obj.matrix_world.copy() for obj in wheel_descendants}
tires=[obj for obj in wheel_meshes if obj.name.startswith('UAP_MainTire_')]
lift_columns=bpy.data.objects.get('UAP_Bridge_wheels')
if len(tires)!=2 or lift_columns is None:
    raise RuntimeError('Wheel ground fit requires both tires and the authored lift columns')
from wheel_grounding import solve_wheel_grounding
evaluated_surfaces=[]
depsgraph=bpy.context.evaluated_depsgraph_get()
for tire in tires:
    evaluated=tire.evaluated_get(depsgraph);mesh=evaluated.to_mesh()
    try: evaluated_surfaces.append([evaluated.matrix_world@vertex.co for vertex in mesh.vertices])
    finally: evaluated.to_mesh_clear()
ground_transform,automatic_ground_report=solve_wheel_grounding(wheel_orient.matrix_world,evaluated_surfaces)
ground_offset=-automatic_ground_report['correction_along_normal_m']
column_points=[lift_columns.matrix_world@vertex.co for vertex in lift_columns.data.vertices]
column_top=max(point.z for point in column_points)
bearing_top=max((bearing.matrix_world@vertex.co).z for vertex in bearing.data.vertices)
if not math.isfinite(ground_offset) or column_top-bearing_top < 0.1:
    raise RuntimeError('Wheel fit has invalid tire/column interface dimensions')
axle=wheel_orient.matrix_world.translation.copy()
# Before root yaw/export, Blender Z is vertical. The constraint translates
# along local X, so point that axis down rather than along the bridge/apron.
# The native ground lock expects the quarter turn about the bridge width
# axis. A twist around the downward X axis would point the free Bank axis
# across the wrong plane and let the solver flip the bogie.
vertical_frame=Matrix(((0,-1,0),(0,0,1),(-1,0,0))).to_4x4()
crosshead=bpy.data.objects.get('Ref_Wheel_Upper_Crosshead_Column_Feet')
if crosshead is None or crosshead.parent!=wheel_leg:
    raise RuntimeError('Wheel carriage crosshead must move with the bearing and tires')
column_bottom=min(point.z for point in column_points)+automatic_ground_report['correction_along_normal_m']
lower_height=column_bottom+ram_length
nominal_slide=(column_top-lower_height)/2
if not wheel_lift_min<=nominal_slide<=wheel_lift_max:
    raise RuntimeError('TARGET_WHEEL_STROKE: The rest pose is outside the supported lift-column stroke')
middle_height=column_top-nominal_slide
wheel_chain_nodes=(wheel_start,wheel_ctrl02,wheel_lower_slide,wheel_end)
wheel_mount=node('UAP_WheelMount',tuple(wheel_start.matrix_world.translation),stage3)
parent_keep(wheel_start,wheel_mount)
for obj,height in zip(wheel_chain_nodes,(column_top,middle_height,lower_height,0.0)):
    world=vertical_frame.copy();world.translation=Vector((axle.x,axle.y,height))
    obj.matrix_world=world;bpy.context.view_layer.update()
wheel_control_scales={obj.name:[float(value) for value in obj.scale] for obj in wheel_chain_nodes}
if any(abs(value-1)>1e-4 for scale in wheel_control_scales.values() for value in scale):
    raise RuntimeError('Native wheel IK controls must have unit scale: '+json.dumps(wheel_control_scales))
for obj in wheel_descendants:
    world=ground_transform@wheel_worlds[obj]
    obj.matrix_world=world;bpy.context.view_layer.update()
# Build concentric rigid rectangular sleeves from the two measured source
# footprints. The native IK prismatic joints move the sleeves relative to one
# another, while the lower rams and the bogie follow the ground lock.
column_material=lift_columns.data.materials[0]
column_sections=[]
for label,parent,top,length,width_factor in (
        ('Outer',wheel_start,column_top,sleeve_length,1.0),
        ('Middle',wheel_ctrl02,middle_height,sleeve_length,0.77),
        ('Ram',wheel_lower_slide,lower_height,ram_length,0.54)):
    vertices=[];faces=[]
    for side in (-1,1):
        points=[p for p in column_points if p.x*side>0]
        x0,x1=min(p.x for p in points),max(p.x for p in points)
        y0,y1=min(p.y for p in points),max(p.y for p in points)
        cx,cy=(x0+x1)/2,(y0+y1)/2
        hx,hy=(x1-x0)*width_factor/2,(y1-y0)*width_factor/2
        if label=='Ram':
            append_beam(vertices,faces,(cx,cy,top),(cx,cy,top-length),hx,hy)
            continue
        wall=0.012
        offset=len(vertices)
        for z in (top,top-length):
            for x,y in ((hx,hy),(hx-wall,hy-wall)):
                vertices.extend((cx+sx*x,cy+sy*y,z) for sx,sy in ((-1,-1),(1,-1),(1,1),(-1,1)))
        for i in range(4):
            j=(i+1)%4
            faces.extend((tuple(offset+k for k in quad) for quad in (
                (i,i+8,j+8,j),(i+4,j+4,j+12,i+12),
                (i,j,j+4,i+4),(i+8,i+12,j+12,j+8))))
    section=make_detail_object('UAP_Lift'+label+'Columns',vertices,faces,column_material,parent)
    section['uap_keep_lod_geometry']=True
    column_sections.append(section)
wheel_meshes.remove(lift_columns)
wheel_meshes.extend(column_sections)
bpy.data.objects.remove(lift_columns,do_unlink=True)
assignment.pop('UAP_Bridge_wheels')
assignment.update((section.name,section.parent.name) for section in column_sections)
crosshead_points=[crosshead.matrix_world@v.co for v in crosshead.data.vertices]
crosshead_bottom=min(p.z for p in crosshead_points)
crosshead_top=max(p.z for p in crosshead_points)
fitted_bearing_top=max((bearing.matrix_world@v.co).z for v in bearing.data.vertices)
fitted_column_bottom=min((column_sections[-1].matrix_world@v.co).z for v in column_sections[-1].data.vertices)
if crosshead_bottom>fitted_bearing_top+0.005 or fitted_column_bottom>crosshead_top+0.025:
    raise RuntimeError('Wheel carriage has a detached bearing/crosshead/column interface')
wheel_carriage_interfaces={'crosshead_parent':crosshead.parent.name,
    'crosshead_bottom_z_m':crosshead_bottom,'crosshead_top_z_m':crosshead_top,
    'bearing_top_z_m':fitted_bearing_top,'column_bottom_z_m':fitted_column_bottom,
    'column_crosshead_gap_m':max(0.0,fitted_column_bottom-crosshead_top)}
ground_fit_points=[obj.matrix_world@vertex.co for obj in tires for vertex in obj.data.vertices]
wheel_radius=sum((max((obj.matrix_world@v.co).z for v in obj.data.vertices)-
    min((obj.matrix_world@v.co).z for v in obj.data.vertices))/2 for obj in tires)/len(tires)
if abs(min(point.z for point in ground_fit_points))>0.005 or abs(wheel_end.matrix_world.translation.z)>0.005:
    raise RuntimeError('Wheel ground fit failed to place tire contact and IK endpoint on the apron')
wheel_ground_fit={'tire_drop_m':round(ground_offset,6),'tire_contact_z_m':round(min(point.z for point in ground_fit_points),6),
    'ground_endpoint_z_m':round(wheel_end.matrix_world.translation.z,6),'lift_axis':'local X maps to Blender -Z',
    'column_top_z_m':round(column_top,6),'rigid_carriage_preserved':True,
    'lift_column_sections':[obj.name for obj in column_sections],
    'lift_total_height_range_m':[lower_height+2*wheel_lift_min,lower_height+2*wheel_lift_max],
    'minimum_sleeve_engagement_m':guide_engagement,
    'control_local_scales':wheel_control_scales,
    'steering_node':wheel_steer.name,'roll_nodes':[pivot.name for pivot in wheel_pivots],
    'measured_source_axle':list(wheel_axle),
    'carriage_interfaces':wheel_carriage_interfaces}
wheel_ground_fit['automatic_calibration']=automatic_ground_report
(sim/'wheel-ground-report.json').write_text(json.dumps(automatic_ground_report,indent=2),encoding='utf-8')

# Attach the original castered reel in front of the main bogie, with a
# drawbar on the non-steering frame and the reel itself on the apron.
cart_prefix='Ref_PCA_Trolley_'
cart_frame=bpy.data.objects[cart_prefix+'Open_Frame_Four_Casters_White_Upstands']
cart_points=[cart_frame.matrix_world@v.co for v in cart_frame.data.vertices]
cart_x=(min(p.x for p in cart_points)+max(p.x for p in cart_points))/2
cart_rear=min(p.y for p in cart_points)
cart_contact=min(p.z for p in cart_points)
bearing_center=wheel_steer.matrix_world.translation
steering_clearance=max(math.hypot(p.x-bearing_center.x,p.y-bearing_center.y)
    for obj in wheel_steer.children_recursive if obj.type=='MESH'
    for p in (obj.matrix_world@v.co for v in obj.data.vertices))
reel_station=bearing_center.y+steering_clearance+.12
reel_offset=Vector((0,reel_station-cart_rear,-cart_contact))
reel=node('UAP_PCA_CrossheadReel',(cart_x,reel_station,0),wheel_leg)
cart_parts=[]
duct_parts=[]
for obj in list(bpy.context.scene.objects):
    if not obj.name.startswith(cart_prefix):
        continue
    label=obj.name.removeprefix(cart_prefix)
    if label.startswith(('Yellow_Delivery','Black_Ribbing','Measured_PCA_End')):
        duct_parts.append(obj)
        continue
    moved=obj.matrix_world.copy()
    moved.translation+=reel_offset
    parent_keep(obj,reel)
    obj.matrix_world=moved
    obj['uap_keep_lod_geometry']=True
    assignment[obj.name]=reel.name
    cart_parts.append(obj.name)
for name in ('Ref_PCA_Hose_Dark_Retaining_Straps','Ref_PCA_Hose_White_U_Saddles'):
    obj=bpy.data.objects[name]
    parent_keep(obj,main_end)
    obj['uap_keep_lod_geometry']=True
    assignment[obj.name]=main_end.name
vertices=[];faces=[]
drawbar_top=crosshead_bottom+.12
for x in (cart_x-.44,cart_x+.44):
    hitch_y=reel_station+.04
    append_beam(vertices,faces,(x,bearing_center.y,drawbar_top),(x,hitch_y,drawbar_top),.043,.048)
    append_beam(vertices,faces,(x,hitch_y,drawbar_top),(x,hitch_y,.257),.043,.048)
drawbar=make_detail_object('UAP_PCA_ReelDrawbar',vertices,faces,white,wheel_leg)
drawbar['uap_keep_lod_geometry']=True
assignment[drawbar.name]=wheel_leg.name
bpy.context.view_layer.update()
reel_points=[child.matrix_world@v.co for child in reel.children for v in child.data.vertices]
reel_clearance=min(math.hypot(p.x-bearing_center.x,p.y-bearing_center.y) for p in reel_points)-steering_clearance
if reel_clearance<.10 or abs(min(p.z for p in reel_points))>.003:
    raise RuntimeError('The PCA reel must sit on the apron ahead of the full steering sweep')

# Preserve the source's continuous ribbed duct. Its upper mounts and bottom
# coupling move independently, with the middle span taking up lift travel.
from jetway_animation import BOARDING_DOOR_ANIMATION, DOCKING_SPEEDS, GROUND_FOLLOWER_JOINTS
from jetway_cab_service import (animate_boarding_door, boarding_door_code, build_boarding_door,
    build_bridge_lighting, configure_sdk_bridge_lights)
follower_data=bpy.data.armatures.new('UAP_GroundFollowerRig')
follower_rig=bpy.data.objects.new('UAP_GroundFollowerRig',follower_data)
bpy.context.scene.collection.objects.link(follower_rig)
bpy.context.view_layer.objects.active=follower_rig
bpy.ops.object.mode_set(mode='EDIT')
for name in GROUND_FOLLOWER_JOINTS:
    proxy=follower_data.edit_bones.new(name)
    proxy.head=(0,0,0)
    proxy.tail=(0,1,0)
bpy.ops.object.mode_set(mode='OBJECT')
parent_keep(follower_rig,root)

def skin_follower(obj, upper_bone, upper_weights, ground_offset, lower_bone='UAP_Follower_Apron'):
    lower=obj.vertex_groups.new(name=lower_bone)
    upper=obj.vertex_groups.new(name=upper_bone)
    bind_offset=obj.matrix_world.inverted().to_3x3()@ground_offset
    for vertex,weight in zip(obj.data.vertices,upper_weights):
        vertex.co+=bind_offset*(1-weight)
        if weight<1:
            lower.add([vertex.index],1-weight,'REPLACE')
        if weight>0:
            upper.add([vertex.index],weight,'REPLACE')
    obj.data.update()
    parent_keep(obj,follower_rig)
    modifier=obj.modifiers.new('Native bridge and apron anchors','ARMATURE')
    modifier.object=follower_rig
    obj['uap_keep_lod_geometry']=True
    assignment[obj.name]=follower_rig.name

def span_weight(value, low, high):
    return min(1.0,max(0.0,(value-low)/(high-low)))

# Leave the terminal cuff rigid even when a lower terminal or a more
# retracted tunnel puts the entire hose below the nominal blend height.
delivery_duct=next(obj for obj in duct_parts if 'Yellow_Delivery' in obj.name)
duct_top=max((delivery_duct.matrix_world@vertex.co).z for vertex in delivery_duct.data.vertices)
duct_upper_lock=min(4.08,duct_top-.12)
if duct_upper_lock<=1.70:
    raise RuntimeError('TARGET_HOSE_STROKE: Insufficient room for the PCA delivery duct')
for obj in duct_parts:
    points=[obj.matrix_world@v.co for v in obj.data.vertices]
    weights=[span_weight(p.z,1.70,duct_upper_lock) for p in points]
    weights=[w*w*(3-2*w) for w in weights]
    skin_follower(obj,'UAP_Follower_CabinHose',weights,reel_offset)
pca_report={'reel':reel.name,'support':drawbar.name,'support_parent':wheel_leg.name,
    'parts':cart_parts,'duct_parts':[obj.name for obj in duct_parts],'duct_upper_mount':main_end.name,
    'lower_mount':wheel_leg.name,'source_duct_continuous':True,
    'reel_wheel_sweep_clearance_m':round(reel_clearance,4),
    'reel_fore_of_axle_m':round(reel_station-bearing_center.y,4)}

# Treat each tread and fitting as a rigid part of a changing stair run. The
# stringers and long rails share the same two hinge endpoints. Tall uprights
# all get the weight of their own station, so they stay straight.
stair_prefix='Parking_Bridge_J19_A__parking_service_'
stair_meshes=[bpy.data.objects[stair_prefix+part] for part in ('stair_run','stair_details','rails')]
stair_foot=min((obj.matrix_world@v.co).z for obj in stair_meshes for v in obj.data.vertices)
stair_run=stair_meshes[0]

stair_points=[stair_run.matrix_world@v.co for v in stair_run.data.vertices]
tread_stations=[]
for island in mesh_components(stair_run,stair_points):
    points=[stair_points[i] for i in island]
    width=max(p.x for p in points)-min(p.x for p in points)
    length=max(p.y for p in points)-min(p.y for p in points)
    if width>.70 and .20<length<.27:
        tread_stations.append(sum(p.y for p in points)/len(points))
tread_stations.sort()
if len(tread_stations)<15:
    raise RuntimeError('Could not identify the original service stair treads')
low,high=tread_stations[0],tread_stations[-1]
stair_outboard=math.copysign(.42,sum(p.x for p in stair_points))
for obj in stair_meshes:
    points=[obj.matrix_world@v.co for v in obj.data.vertices]
    weights=[0.0]*len(points)
    for island in mesh_components(obj,points):
        station=[points[i].y for i in island]
        if obj.name.endswith('rails') and min(station)>high-.43:
            for i in island:
                weights[i]=1.0
        elif max(station)-min(station)>.75:
            for i in island:
                weights[i]=span_weight(points[i].y,low,high)
        else:
            center_station=sum(station)/len(station)
            if obj==stair_run and max(points[i].x for i in island)-min(points[i].x for i in island)>.70:
                center_station=min(tread_stations,key=lambda y:abs(y-center_station))
            for i in island:
                weights[i]=span_weight(center_station,low,high)
    skin_follower(obj,'UAP_Follower_StairLanding',weights,Vector((stair_outboard,0,-stair_foot)))
stair_report={'meshes':[o.name for o in stair_meshes],'ground_anchor':wheel_leg.name,
    'upper_anchor':stage3.name,'treads':len(tread_stations),'source_foot_drop_m':stair_foot,
    'outboard_foot_adjustment_m':stair_outboard}

door_slides=build_boarding_door(yaw,node,parent_keep,retain_faces,mesh_components,assignment)
lighting_report=build_bridge_lighting((base,stage2,stage3),stage_glazing,yaw,main_end,
    parent_keep,make_detail_object)

# A continuous walking surface across the cabin entry, next to a distinct
# revolving circular floor. The tunnel-side ring and door jamb ride with
# the tunnel end. Keep the floor leaves and bearing skirt at different levels.
cab_prefix='V05J_Cab_Bridge_J19_A__'
discard={'cab_floor_exact_rear_interface','cab_floor_structure',
         'yaw_fixed_floor_underlap','yaw_fixed_upper_arc_tracks'}
for obj in list(cab.children):
    label=obj.name.removeprefix(cab_prefix)
    if label in discard:
        assignment.pop(obj.name,None)
        bpy.data.objects.remove(obj,do_unlink=True)
    elif label.startswith(('yaw_fixed_','cab_rear_entry','video_rear_')):
        parent_keep(obj,main_end)
        assignment[obj.name]=main_end.name
legacy_trim_name='Ref_Rotunda_360_Roof_Perimeter_And_Seal'
legacy_trim=bpy.data.objects[legacy_trim_name]
assignment.pop(legacy_trim_name,None)
bpy.data.objects.remove(legacy_trim,do_unlink=True)
front_connector_name='Ref_Rotunda_Front_Floor_Connector'
front_connector=bpy.data.objects[front_connector_name]
front_station=max((front_connector.matrix_world@v.co).y for v in front_connector.data.vertices)
assignment.pop(front_connector_name,None)
bpy.data.objects.remove(front_connector,do_unlink=True)
for name in ('yaw_moving_floor_turntable','yaw_moving_roof_turntable','yaw_fixed_floor_labyrinth_seal'):
    bpy.data.objects[cab_prefix+name]['uap_keep_lod_geometry']=True
floor_seal=bpy.data.objects[cab_prefix+'yaw_fixed_floor_labyrinth_seal']
seal_world=floor_seal.matrix_world.copy()
seal_world.translation.z-=.022
floor_seal.matrix_world=seal_world
center=main_end.matrix_world.translation
curtain_radius=1.395
curtain_rear_angle=math.radians(107.5)
curtain_front_angle=math.radians(51.5)
curtain_yaw_limit=48
curtain_parts=[]
for label in ('yaw_fixed_silver_outer_shields','yaw_moving_silver_inner_shields'):
    old=bpy.data.objects[cab_prefix+label]
    assignment.pop(old.name,None)
    bpy.data.objects.remove(old,do_unlink=True)
for side,label in ((-1,'Left'),(1,'Right')):
    vertices=[];faces=[];weights=[]
    folds=36
    for i in range(folds*2+1):
        progress=i/(folds*2)
        angle=(1-progress)*curtain_rear_angle+progress*curtain_front_angle
        rear_overlap=.045*max(0,1-progress/.14)
        front_overlap=.018*max(0,1-(1-progress)/.12)
        radius=curtain_radius+rear_overlap+front_overlap-(.014 if i%2 else 0)
        for z in (center.z-.014,center.z+2.536):
            vertices.append((center.x+side*radius*math.sin(angle),
                center.y+radius*math.cos(angle),z))
            weights.append(progress)
        if i:
            quad=(2*i-2,2*i,2*i+1,2*i-1)
            faces.append(quad if side==1 else tuple(reversed(quad)))
    curtain=make_detail_object('UAP_RotatingCurtain_'+label,vertices,faces,
        bpy.data.materials['Ref_CloseCab_Brushed_Silver'],main_end)
    skin_follower(curtain,'UAP_Follower_CurtainFront',weights,Vector(),
        lower_bone='UAP_Follower_CurtainRear')
    curtain_parts.append(curtain.name)
entry_points=[cabin_entry.matrix_world@v.co for v in cabin_entry.data.vertices]
entry_station=min(p.y for p in entry_points)
radius=1.353
def make_cabin_threshold(name, owner, station, half_width, side):
    rim=[(center.x+x,center.y+side*math.sqrt(radius**2-x**2))
         for x in (-half_width+2*half_width*i/32 for i in range(33))]
    outline=[(center.x-half_width,station),(center.x+half_width,station),*reversed(rim)]
    if side>0:
        outline.reverse()
    count=len(outline)
    vertices=[(x,y,center.z+dz) for dz in (-.052,-.002) for x,y in outline]
    faces=[tuple(reversed(range(count))),tuple(range(count,2*count))]
    faces.extend((i,(i+1)%count,(i+1)%count+count,i+count) for i in range(count))
    deck=make_detail_object(name,vertices,faces,
        bpy.data.materials['Q3_Photographed_gray_jetway_floor'],owner)
    uv=deck.data.uv_layers.new()
    for loop in deck.data.loops:
        point=deck.data.vertices[loop.vertex_index].co
        uv.data[loop.index].uv=(point.x-center.x,point.y-center.y)
    deck['uap_keep_lod_geometry']=True
    assignment[deck.name]=owner.name

make_cabin_threshold('UAP_CabinSlidingThreshold',main_end,entry_station,1.145,-1)
make_cabin_threshold('UAP_CabinVestibuleThreshold',yaw,front_station,1.3,1)
for number,owner in enumerate((base,stage2,stage3),1):
    shell=bpy.data.objects['UAP_Bridge_stage'+str(number)]
    floor_faces={poly.index for poly in shell.data.polygons
                 if shell.data.materials[poly.material_index].name=='Q3_Photographed_gray_jetway_floor'}
    floor_mesh=shell.data.copy()
    retain_faces(floor_mesh,floor_faces)
    retain_faces(shell.data,set(range(len(shell.data.polygons)))-floor_faces)
    walking_surface=bpy.data.objects.new('UAP_TunnelDeck_Stage'+str(number),floor_mesh)
    bpy.context.scene.collection.objects.link(walking_surface)
    walking_surface.matrix_world=shell.matrix_world.copy()
    parent_keep(walking_surface,owner)
    walking_surface['uap_keep_lod_geometry']=True
    assignment[walking_surface.name]='stage'+str(number)
joint_report={'terminal_deck_parent':base.name,'cabin_threshold_parent':main_end.name,
    'cabin_turntable_parent':yaw.name,'turntable_radial_clearance_m':radius-1.34,
    'removed_cover_layers':sorted([*(cab_prefix+name for name in discard),legacy_trim_name,front_connector_name]),
    'curtain_parts':curtain_parts,'curtain_owners':[main_end.name,yaw.name],
    'curtain_yaw_limit_degrees':curtain_yaw_limit}

wheel_local_points=[wheel_orient.matrix_world.inverted() @ (obj.matrix_world @ vertex.co)
    for obj in wheel_meshes for vertex in obj.data.vertices]
if not wheel_local_points or not all(math.isfinite(float(value)) for p in wheel_local_points for value in p):
    raise RuntimeError('Wheel/lift geometry has invalid coordinates in its native control frame')
wheel_local_bounds=[[round(float(min(p[i] for p in wheel_local_points)),5),
                     round(float(max(p[i] for p in wheel_local_points)),5)] for i in range(3)]
fitted_main_end=main_end.matrix_world.translation.copy()
fit_report={
    'target_simobject':TARGET_ANCHORS['simobject'],
    'source_main_end_travel_m':round(source_main_distance,4),
    'long_tunnel':long_tunnel,
    'longitudinal_scale':1.0,
    'vertical_scale':1.0,
    'rigid_subtree_transform_max_error':rigid_shape_error,
    'assembly_scale_by_source_axis':{'width':1.0,'length':1.0,'height':1.0},
    'source_assembly_proportions_preserved':long_tunnel is None,
    'width_to_height_ratio_multiplier':1.0,
    'telescope':{'source_grade_degrees':math.degrees(math.atan(tunnel_grade)),
        'guide_overlap_at_maximum_extension_m':guide_overlap,
        'rest_horizontal_retractions_m':retractions,
        'rest_reach_m':target_reach,'minimum_reach_m':minimum_reach,'maximum_reach_m':maximum_reach},
    'target_native_main_chain_length_m':round((ZGSZ_TARGET_MAIN_END-TARGET_ANCHORS['main_start']).length,4),
    'target_main_end_gltf_m':list(ZGSZ_TARGET_MAIN_END),
    'target_contact_gltf_m':list(ZGSZ_TARGET_CONTACT),
    'target_wheel_lift_gltf_m':list(ZGSZ_TARGET_WHEEL_LIFT),
    'target_wheel_ground_gltf_m':list(ZGSZ_TARGET_WHEEL_GROUND),
    'native_wheel_controls':{name:[round(float(v),6) for v in point]
        for name,point in TARGET_ANCHORS['wheel_controls'].items()},
    'source_wheel_assembly_anchor_blender_m':[round(float(v),6) for v in wheel_source_anchor],
    'wheel_control_hierarchy':[obj.name for obj in wheel_chain_nodes],
    'wheel_lift_constraint':{'nodes':[wheel_ctrl02.name,wheel_lower_slide.name],
        'axis':'X','min':wheel_lift_min,'max':wheel_lift_max},
    'cabin_contact_anchor':{'target_gltf_m':[round(float(v),6) for v in ZGSZ_TARGET_CONTACT],
        'source_cabin_proportions_preserved':True,'physical_hood_fit':contact_fit_report},
    'wheel_support_fit':{'rigid_carriage_geometry_preserved':True,
        'lift_columns_extended':True,'control_frame_rebuilt':True},
    'wheel_ground_fit':wheel_ground_fit,
    'wheel_geometry_validation':{'mesh_objects':len(wheel_meshes),'bounds_in_wheel_orientation_frame_m':wheel_local_bounds,
        'finite_vertices':len(wheel_local_points),'parenting_validated':True},
    'target_main_start_gltf_m':list(TARGET_ANCHORS['main_start']),
    'target_model_file':TARGET_ANCHORS['model_file'],
    'fitted_main_end_blender_m':[round(float(v),4) for v in fitted_main_end],
    'scope':'Rigid tunnel sections fitted through their available retraction stroke; wheel bogie independently grounded, steered and rolled.',
}
root['uap_zgsz_chain_fit']=json.dumps(fit_report)
root['uap_length_fit_policy']='native_rail_and_cab_ik_long_v1' if long_tunnel else 'native_rail_and_cab_ik_v8'
root['uap_wheel_grounding_policy']='native_vertical_ground_lock_v3'
print('ZGSZ_CHAIN_FIT',json.dumps(fit_report),flush=True)
# The supplied bridge is authored with +Y as its travel direction. The ZGSZ
# SimObject replaced here uses +X (its native Translation_Ramp nodes move along
# +X), so rotate the complete replacement frame while retaining its terminal
# anchor at the SimObject origin. Apply after parent_keep has preserved all
# source rest transforms; otherwise those calls would cancel the root rotation.
root.rotation_euler[2]=math.radians(-90.0)
bpy.context.view_layer.update()

# The ramp slides in parent-local X. Point X along the actual tunnel axis,
# including its pitch, so extension cannot separate the tunnel floor/rails.
# Give the rotunda's IK joint a neutral rotation independently of the fixed
# rail grade, so the engine can apply heading and bank about its design axes.
rest_mesh_worlds={o:o.matrix_world.copy() for o in bpy.context.scene.objects if o.type=='MESH'}
slide_rotation=Matrix.Rotation(-math.atan(tunnel_grade),4,'Y')
cab_children={child:child.matrix_world.copy() for child in cab.children}
cab_transform=cab.matrix_world.copy()
cab_transform.translation=yaw.matrix_world.translation.copy()
cab.matrix_world=cab_transform
bpy.context.view_layer.update()
for child,world in cab_children.items():
    child.matrix_world=world
bpy.context.view_layer.update()
for control in (root,base,tunnel_guide,stage2,stage3,wheel_mount,main_end,cab,yaw,pitch,contact):
    child_worlds={child:child.matrix_world.copy() for child in control.children}
    child_bases={child:child.matrix_basis.copy() for child in control.children}
    control_world=Matrix.Translation(control.matrix_world.translation)
    if control in (tunnel_guide,stage2,stage3):
        control_world@=slide_rotation
    control.matrix_parent_inverse=Matrix.Identity(4)
    control.matrix_world=control_world
    bpy.context.view_layer.update()
    for child,world in child_worlds.items():
        # Keep the full affine transform, including inherited shear. Assigning
        # matrix_world alone decomposes it to TRS and moves angled trusses.
        child.matrix_parent_inverse=control.matrix_world.inverted()@world@child_bases[child].inverted()
        child.matrix_basis=child_bases[child]
    bpy.context.view_layer.update()
rest_frame_error=max((max(abs(o.matrix_world[r][c]-world[r][c]) for r in range(4) for c in range(4))
                      for o,world in rest_mesh_worlds.items()),default=0.0)
if rest_frame_error>0.0001:
    raise RuntimeError('Native control reframe changed approved rest geometry: '+str(rest_frame_error))
door_animation_objects=animate_boarding_door(door_slides)
# The SDK localizes skin vertices in the frame above the common joint
# ancestor. Place the follower mesh and control assembly in that frame.
follower_worlds={obj:obj.matrix_world.copy() for obj in follower_rig.children}
follower_rig.parent=stage2
follower_rig.matrix_parent_inverse=Matrix.Identity(4)
follower_rig.matrix_basis=Matrix.Identity(4)
bpy.context.view_layer.update()
for obj,world in follower_worlds.items():
    obj.data.transform(stage2.matrix_world.inverted()@world)
    obj.matrix_parent_inverse=Matrix.Identity(4)
    obj.matrix_basis=Matrix.Identity(4)
    obj.data.update()
bpy.context.view_layer.update()
for obj in follower_worlds:
    rest_mesh_worlds.pop(obj)
# glTF node TRS cannot carry shear from the old nonuniform parent scale.
# Bake that affine remainder into only affected mesh coordinates, retaining
# the world surface. Otherwise Blender looks correct but exported trusses move.
shear_baked_meshes=[]
for obj in rest_mesh_worlds:
    world=obj.matrix_world.copy()
    axes=[world.to_3x3().col[i].normalized() for i in range(3)]
    if max(abs(axes[i].dot(axes[j])) for i in range(3) for j in range(i+1,3))<1e-6:
        continue
    location,rotation,scale=world.decompose()
    representable=Matrix.LocRotScale(location,rotation,scale)
    correction=representable.inverted()@world
    if obj.data.users>1:obj.data=obj.data.copy()
    obj.data.transform(correction)
    obj.matrix_parent_inverse=Matrix.Identity(4)
    obj.matrix_world=representable
    obj.data.update();bpy.context.view_layer.update()
    shear_baked_meshes.append(obj.name)
native_control_frame={'travel_axis':'X','main_vertical_rotation':'Bank',
    'tunnel_incline_node':tunnel_guide.name,'cabin_rotation_center':yaw.name,
    'rest_mesh_transform_max_error':rest_frame_error,
    'shear_baked_meshes':shear_baked_meshes,
    'wheel_final_segment_m':lower_height,
    'telescope_rest_x_m':{o.name:float(o.location.x) for o in (stage2,stage3)}}
telescope_limits={}
for control,rest,low,high in zip((stage2,stage3),retractions,minimum_retractions,maximum_retractions):
    scale=tunnel_axis.length
    telescope_limits[control.name]=(control.location.x+(rest-high)*scale,control.location.x+(rest-low)*scale)
native_control_frame['telescope_limits_x_m']=telescope_limits
print('NATIVE_CONTROL_FRAME',json.dumps(native_control_frame),flush=True)

# Transparent draw sorting is per object in MSFS. Separate the closed panes
# only in the derived copy and leave the approved source geometry untouched.
from msfs_materials import configure_full_detail_viewport, separate_closed_glass_panes
from jetway_animation import apply_parked_pose, remove_z_linkage_controls
remove_z_linkage_controls(root)
tunnel_glass=bpy.data.materials.get('V05_glass_UAP_Tinted_Bays')
if tunnel_glass is not None:
    tunnel_glass.diffuse_color=(.36,.57,.70,1)
    tunnel_bsdf=tunnel_glass.node_tree.nodes.get('Principled BSDF')
    tunnel_bsdf.inputs['Base Color'].default_value=tunnel_glass.diffuse_color
glass_render_report=separate_closed_glass_panes(bpy.context.scene.objects)
print('GLASS_RENDER_SURFACES',json.dumps(glass_render_report),flush=True)
from jetway_t3 import build_details, finishes
from jetway_textures import bake_hidden_details
build_details(finishes())
bpy.context.view_layer.update()
texture_report = bake_hidden_details(bpy.context.scene)
print('HIDDEN_DETAIL_TEXTURES', json.dumps(texture_report), flush=True)

# No embedded scripts are exported to glTF. The prepared Blend is saved below,
# after SDK material properties have been assigned.
def save_parked_blend_for_export():
    configure_full_detail_viewport()
    bpy.ops.wm.save_as_mainfile(filepath=str(output/'universal_aerobridge_uap.blend'),compress=True)
    for obj in (arm,*wheel_animation_objects,*door_animation_objects):
        for track in obj.animation_data.nla_tracks:
            track.mute=False
# The SDK exporter is invoked in selection-only mode so unrelated airport
# objects cannot leak into the SimObject. Explicitly select the normalized
# jetway geometry and its rig; without this, Blender exports only the active
# armature and UAP would accept a model with no meshes.
bpy.ops.object.select_all(action='DESELECT')
for obj in bpy.context.scene.objects:
    if obj.type!='CAMERA' and (obj.type!='LIGHT' or 'uap_light_cd' in obj):obj.select_set(True)
used_sdk_exporter=False
if sdk_root is not None:
    from msfs_materials import (enable_exporter, apply_msfs_material,
        collect_principled_material, make_comp_texture, bake_base_color)
    enable_exporter(sdk_root)
    configure_sdk_bridge_lights(bpy.context.scene.objects)
    from io_scene_gltf2_msfs_2024.io.exp import export_settings,texture_lib
    from io_scene_gltf2_msfs_2024.io.exp.gltf_hooks import Export
    # The MSFS exporter discards the Khronos exporter閳ユ獨 material payload and
    # rebuilds it from its own msfs_* material properties. The source airport
    # asset uses ordinary Principled BSDF materials, so copy their supported
    # values before export instead of letting the SDK hook turn them into
    # name-only, grey materials.
    used_materials={obj.material_slots[poly.material_index].material
        for obj in bpy.context.scene.objects if obj.type=='MESH' and obj.select_get()
        for poly in obj.data.polygons
        if poly.material_index < len(obj.material_slots)
        and obj.material_slots[poly.material_index].material}
    bake_report=[]
    for material in sorted(used_materials,key=lambda item:item.name):
        bake_report.extend(bake_base_color(material,bpy.context.scene.objects))
    material_report=[]
    baked_material_names={item['material'] for item in bake_report}
    used_materials={obj.material_slots[poly.material_index].material
        for obj in bpy.context.scene.objects if obj.type=='MESH' and obj.select_get()
        for poly in obj.data.polygons
        if poly.material_index < len(obj.material_slots)
        and obj.material_slots[poly.material_index].material}
    for material in sorted(used_materials,key=lambda item:item.name):
        report=collect_principled_material(material)
        if report:
            if report['name'] in baked_material_names:
                report['base_color_mode']='baked'
            report['comp_image']=make_comp_texture(report,'UAP_OMR_'+material.name)
            material_report.append(report)
    if not material_report:
        raise RuntimeError('The SDK exporter found no supported Principled BSDF materials')
    for item in material_report:
        apply_msfs_material(item['material'],item)
    save_parked_blend_for_export()
    from msfs_materials import use_embedded_textures
    use_embedded_textures(material_report)
    export_settings.init_setting_presets(bpy.context.scene)
    settings=bpy.context.scene.msfs_multi_exporter_settings_presets.get('Default')
    if settings is None:raise RuntimeError('The SDK exporter did not create its default settings preset')
    settings.enable_msfs_extension=True;settings.generate_texturelib=True
    settings.export_animations=True;settings.export_skins=True;settings.export_morph=False
    settings.export_current_frame=False;settings.export_force_sampling=True
    Export.msfs_export_settings=settings
    result=bpy.ops.export_scene.gltf(filepath=str(model/'jetway.gltf'),export_format='GLTF_SEPARATE',
        export_image_format='AUTO',export_keep_originals=True,export_tangents=False,
        export_materials='EXPORT',use_selection=True,use_visible=True,
        export_animations=True,export_animation_mode='NLA_TRACKS',export_nla_strips=True,
        export_skins=True,export_morph=False,export_extras=False,export_yup=True,
        export_cameras=False,export_lights=True,export_force_sampling=True,
        export_optimize_animation_keep_anim_armature=False)
    if 'FINISHED' not in result:raise RuntimeError('The MSFS 2024 Blender exporter did not finish')
    used_sdk_exporter=True
else:
    save_parked_blend_for_export()
    bpy.ops.export_scene.gltf(filepath=str(model/'jetway.gltf'),export_format='GLTF_SEPARATE',
        export_animations=True,export_animation_mode='NLA_TRACKS',export_nla_strips=True,
        export_skins=True,export_morph=False,export_extras=False,export_yup=True,
        export_cameras=False,export_lights=True,export_force_sampling=True,
        export_optimize_animation_keep_anim_armature=False)

# Validate real channels/skins and retain only varying channels so the six hood
# behaviors can control separate bones without redundant rest-pose tracks.
path=model/'jetway.gltf';gltf=json.loads(path.read_text(encoding='utf-8'))
if not any(mesh.get('primitives') for mesh in gltf.get('meshes',[])):
    raise RuntimeError('Generated glTF contains no mesh geometry; the SimObject would be invisible')
if used_sdk_exporter:
    material_by_name={item['name']:item for item in material_report}
    texture_index_by_image={}
    def add_material_image(image):
        key=image.as_pointer()
        if key in texture_index_by_image:return texture_index_by_image[key]
        safe=''.join(c if c.isalnum() or c in '-_' else '_' for c in image.name).strip('_') or 'texture'
        filename='uap_'+safe+'.png'
        image_path=texture_dir/filename
        image_copy=image.copy()
        image_copy.filepath_raw=str(image_path)
        image_copy.file_format='PNG'
        image_copy.save()
        bpy.data.images.remove(image_copy)
        image_index=len(gltf.setdefault('images',[]))
        # MSFS packages resolve model textures from the SimObject texture
        # directory; keep the URI relative to model/ so PackageTool compiles
        # and includes the referenced KTX2 asset.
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
        gltf_material['doubleSided']=source_material['export_double_sided']
        if source_material['export_alpha_mode']!='OPAQUE':
            gltf_material['alphaMode']=source_material['export_alpha_mode']
        else:
            gltf_material.pop('alphaMode',None)
        extensions=gltf_material.get('extensions',{})
        # MSFS 2024 has its own Glass material type; Khronos transmission and
        # IOR extensions do not configure the simulator's scenery shader.
        extensions.pop('KHR_materials_transmission',None)
        extensions.pop('KHR_materials_ior',None)
        if not extensions:
            gltf_material.pop('extensions',None)
    for extension_name in ('KHR_materials_transmission','KHR_materials_ior'):
        if not any(extension_name in material.get('extensions',{}) for material in gltf.get('materials',[])):
            gltf['extensionsUsed']=[name for name in gltf.get('extensionsUsed',[]) if name!=extension_name]
            gltf['extensionsRequired']=[name for name in gltf.get('extensionsRequired',[]) if name!=extension_name]
    path.write_text(json.dumps(gltf,separators=(',',':')),encoding='utf-8')
    (sim/'material-export-report.json').write_text(json.dumps({
        'materials':[
            {k:v for k,v in item.items() if k not in {'base_image','normal_image','roughness_image','metallic_image','ao_image','comp_image','material'}}
            for item in material_report],
        'baked_base_color':[{'object':item['object'],'source_material':item['source_material'],
                             'material':item['material'],'image':item['image'].name,'mode':item['mode']}
                            for item in bake_report],
    },indent=2),encoding='utf-8')
    gltf=json.loads(path.read_text(encoding='utf-8'))
    missing_pbr=[m.get('name','<unnamed>') for m in gltf.get('materials',[])
        if 'baseColorFactor' not in m.get('pbrMetallicRoughness',{})]
    if missing_pbr:
        raise RuntimeError('MSFS export omitted PBR base colors for materials: '+', '.join(missing_pbr[:12]))
    material_by_name={item['name']:item for item in material_report}
    missing_omr=[m.get('name','<unnamed>') for m in gltf.get('materials',[])
        if material_by_name.get(m.get('name'),{}).get('omr_texture_generated')
        and 'metallicRoughnessTexture' not in m.get('pbrMetallicRoughness',{})]
    if missing_omr:
        raise RuntimeError('MSFS export omitted generated metallic/roughness textures for materials: '+', '.join(missing_omr[:12]))
    expected_textures=any(r['base_image'] or r['normal_image'] for r in material_report)
    if expected_textures and not gltf.get('images'):
        raise RuntimeError('MSFS export omitted source material images')
buffers=gltf.get('buffers',[])
if len(buffers)!=1 or not buffers[0].get('uri'):
    raise RuntimeError('SDK source glTF must contain one external binary buffer')
binary_path=model/buffers[0]['uri']
if binary_path.parent!=model or not binary_path.is_file():
    raise RuntimeError('SDK source glTF has an invalid or missing binary buffer')
motions=apply_parked_pose(path,gltf)
clip_report=[{'name':name,'moving_channels':len(channels)} for name,channels in motions.items()]
hood_motion_contract=[]
for name in animations:
    motion=name.rsplit('_',1)[1]
    clip_name='UAP_Hood_'+name
    channels=motions[clip_name]
    expected=canopy_report['control_ranges'][name]
    clip=next(c for c in gltf['animations'] if c['name']==clip_name)
    targets=[gltf['nodes'][channel['target']['node']]['name'] for channel in clip['channels']]
    if len(channels)!=len(expected) or set(targets)!=set(expected):
        raise RuntimeError('Unexpected canopy control set in '+clip_name)
    for target,(path_type,samples) in zip(targets,channels):
        path_name,range_value=expected[target]
        if path_type!=path_name:
            raise RuntimeError('Unexpected canopy key channel in '+clip_name)
        if path_name=='rotation':
            dot=sum(a*b for a,b in zip(samples[0],samples[-1]))
            dot/=math.sqrt(sum(a*a for a in samples[0])*sum(a*a for a in samples[-1]))
            travel=math.degrees(2*math.acos(min(1.0,abs(dot))))
        else:
            travel=math.dist(samples[0],samples[-1])
        if abs(travel-range_value)>0.001:
            raise RuntimeError('Incorrect canopy travel in '+clip_name+' / '+target)
    hood_motion_contract.append({'clip':clip_name,'controls':expected})
if len(motions.get(BOARDING_DOOR_ANIMATION,[]))!=2:
    raise RuntimeError('Both leaves must travel in the exported boarding door clip')
if used_sdk_exporter:
    exported_lights={node['name']:node['extensions']['ASOBO_street_light'] for node in gltf['nodes']
                     if 'ASOBO_street_light' in node.get('extensions',{})}
    if {item['node'] for item in lighting_report}!=set(exported_lights):
        raise RuntimeError('The SDK exporter omitted the bridge night lights')
if not gltf.get('skins'):
    raise RuntimeError('Generated glTF source is missing the hood skin')
if used_sdk_exporter:
    texture_lib.export_gltfs_texture_lib([str(path)])
    for item in gltf.get('images',[]):
        uri=item.get('uri')
        if not uri:
            continue
        image_path=(model/uri).resolve()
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
        from msfs_materials import validate_saved_comp_texture
        validate_saved_comp_texture(item['comp_image'],(model/uri).resolve())
if used_sdk_exporter and 'Asobo Studio MSFS2024 Blender I/O' not in gltf.get('asset',{}).get('generator',''):
    raise RuntimeError('The output does not identify the MSFS 2024 exporter')

lod_report=export_lods(model,gltf)

xml=Element('ModelInfo',{'guid':'{'+str(uuid.uuid4())+'}','version':'1.1'})
set_jetway_lods(xml)
for name,start,end in [
    ('IK_MainHandle',base.name,main_end.name),
    ('IK_SecondaryHandle',cab.name,contact.name),
    ('IK_WheelsGroundLock',wheel_start.name,wheel_end.name),
]:
    translation_speed,rotation_speed=DOCKING_SPEEDS.get(name,(10,90))
    chain=SubElement(xml,'IKChain',{'Name':name})
    for tag,text in [('Start',start),('End',end),('TranslationSpeed',translation_speed),('RotationSpeed',rotation_speed)]:SubElement(chain,tag).text=str(text)
def constraint(o,axes):
    c=SubElement(xml,'IKConstraint');SubElement(c,'Node').text=o.name
    for axis,limits in axes.items():
        SubElement(c,axis,{} if limits is None else {'min':str(limits[0]),'max':str(limits[1])})
constraint(base,{'Heading':None,'Bank':(-12.6,10.0)})
for o in (stage2,stage3):constraint(o,{'X':telescope_limits[o.name]})
constraint(cab,{'Pitch':None,'Bank':None,'Heading':(-curtain_yaw_limit,curtain_yaw_limit)})
constraint(wheel_start,{})
constraint(wheel_ctrl02,{'X':(wheel_lift_min,wheel_lift_max)})
constraint(wheel_lower_slide,{'X':(wheel_lift_min,wheel_lift_max)})
constraint(wheel_end,{})
behaviors=SubElement(xml,'Behaviors');SubElement(behaviors,'Include',{'ModelBehaviorFile':'Asobo\\Misc\\SimObjects.xml'})
hood=SubElement(behaviors,'Component',{'ID':'Hood'})
for name in animations:
    label='UAP_Hood_'+name
    SubElement(xml,'Animation',{'name':label,'guid':str(uuid.uuid4()),'type':'Standard'})
    template=SubElement(hood,'UseTemplate',{'Name':'ASOBO_Jetway_Hood_'+name})
    SubElement(template,'ANIM_NAME').text=label
    if name.endswith('Deployment'):
        SubElement(template,'DEGREE_PER_SECOND').text=str(DEPLOYMENT_DEGREES/DEPLOYMENT_SECONDS)
        SubElement(template,'MIN_ANGLE').text='0'
        SubElement(template,'MAX_ANGLE').text=str(DEPLOYMENT_DEGREES)
    else:
        duration=TOP_FULL_TRAVEL_SECONDS if name.startswith('Top_') else BEND_SECONDS
        SubElement(template,'PERCENT_PER_SECOND').text=str(100/duration)
for name in wheel_animation_names:SubElement(xml,'Animation',{'name':name,'guid':str(uuid.uuid4()),'type':'Standard'})
SubElement(xml,'Animation',{'name':BOARDING_DOOR_ANIMATION,'guid':str(uuid.uuid4()),'type':'Standard'})
door_behavior=SubElement(hood,'UseTemplate',{'Name':'ASOBO_GT_Anim_Code'})
SubElement(door_behavior,'ANIM_NAME').text=BOARDING_DOOR_ANIMATION
SubElement(door_behavior,'ANIM_CODE').text=boarding_door_code()
SubElement(door_behavior,'ANIM_LAG').text='40'
SubElement(door_behavior,'ANIM_LENGTH').text='100'
beacon=SubElement(behaviors,'Component',{'ID':'UAP_MotionBeacon','Node':'UAP_Light_MotionBeacon'})
visibility=SubElement(beacon,'UseTemplate',{'Name':'ASOBO_GT_Visibility_Code'})
SubElement(visibility,'VISIBILITY_CODE').text='(A:JETWAY MOVING, bool)'
wheels=SubElement(behaviors,'Component',{'ID':'Wheels'})
roll=SubElement(wheels,'UseTemplate',{'Name':'ASOBO_Jetway_Wheel_Roll'})
SubElement(roll,'ANIM_NAME').text='UAP_Wheel_Rotation';SubElement(roll,'WHEEL_RADIUS').text=str(round(wheel_radius,4))
orientation=SubElement(wheels,'UseTemplate',{'Name':'ASOBO_Jetway_Wheel_Orientation'})
SubElement(orientation,'ANIM_NAME').text='UAP_Wheel_Orientation'
for tag,value in [('MIN_ANGLE','-90'),('MAX_ANGLE','90'),('MIN_TO_MAX','1'),('SPEED','30'),('SMOOTH_TIME_FACTOR','0.3')]:SubElement(orientation,tag).text=value
indent(xml);ElementTree(xml).write(model/'jetway.xml',encoding='utf-8',xml_declaration=True)
(model/'model.cfg').write_text('[models]\nnormal=jetway.xml\n',encoding='utf-8')
(sim/'sim.cfg').write_text('[VERSION]\nmajor=1\nminor=0\n[GENERAL]\ncategory=StaticObject\n[fltsim.0]\ntitle=UAP_Universal_Aerobridge_Experimental\nmodel=\ntexture=\n[UAP]\nadapter=universal_aerobridge_v1\nvalidation=experimental\n',encoding='utf-8')
report={'profile':'universal_aerobridge_v1','source':str(source),'prepared_blend':str(output/'universal_aerobridge_uap.blend'),
    'length_fit_policy':root['uap_length_fit_policy'],
    'source_directory':str(sim),'removed_context':removed,'assignments':assignment,'animations':clip_report,
    'hood_motion_contract':hood_motion_contract,'canopy':canopy_report,'platform_sides':platform_report,
    'boarding_platform':deck_report,
    'native_control_frame':native_control_frame,
    'docking_travel_envelope':{'source_main_maximum_reach_m':maximum_reach,
        'airport_original_main_maximum_estimate_m':target_maximum_reach,
        'sill_offset_m':sill_offset,'model_maximum_sill_reach_m':maximum_reach+sill_offset},
    'native_docking_speed_caps':{name:{'translation_mps_per_node':values[0],
        'rotation_deg_per_second_per_node':values[1]} for name,values in DOCKING_SPEEDS.items()},
    'skins':len(gltf['skins']),'nodes':len(gltf['nodes']),'meshes':len(gltf.get('meshes',[])),
    'materials':len(gltf.get('materials',[])),'wheel_radius_m':wheel_radius,'msfs_sdk_exporter':used_sdk_exporter,
    'target_simobject':TARGET_ANCHORS['simobject'],'target_model_file':TARGET_ANCHORS['model_file'],
    'zgsz_anchor_adaptation':anchor_report,'zgsz_chain_fit':fit_report,
    'glass_render_surfaces':glass_render_report,
    'telescoping_surface_partition':surface_partition_report,
    'roof_lod_geometry':roof_report,
    'retained_window_frames':window_meshes,
    'pca_stowage':pca_report,'service_stairs':stair_report,'passenger_joints':joint_report,
    'hidden_detail_textures':texture_report,
    'lighting':lighting_report,'boarding_door':{'animation':BOARDING_DOOR_ANIMATION,
        'slides':[{ 'node':slide.name,'travel_m':travel,'recess_m':recess} for slide,travel,recess in door_slides],
        'open_condition':'body stopped, six hood channels settled for 0.75 seconds',
        'travel_seconds':2.5},
    'individual_stage_glazing':glazing_report,'added_stage_trusses':truss_report,
    'added_telescoping_dust_covers':dust_cover_report,'z_linkage_geometry':linkage_report,
    'lods':lod_report,'warnings':warnings}
(output/'conversion-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
(output/'README.txt').write_text('UAP experimental source model\nImport the SimObject folder in UAP.\n'
    'The approved tunnel geometry is retained and staged through rail travel.\n'
    'The missing diagonal trusses on stages two and three, black rubber telescope dust covers, and under-rail Z linkage with guide bars, hydraulic cylinder, and hinge pins are included.\n'
    'The Z linkage follows the second tunnel stage as a parked assembly.\n'
    'The cab has a sill-hinged folding canopy. Its deployment and fit adjustments are driven through the six native hood variables.\n'
    'The bridge chain and ground-lock anchors are fitted from the installed airport jetway model.\n'
    'The separate glTF and texture assets were exported with the MSFS 2024 Blender SDK exporter. The package has not been compiled or checked in-game.\n\n'
    'Validation notes:\n- '+ '\n- '.join(warnings),encoding='utf-8')
print('UAP_CONVERSION_COMPLETE',str(sim),flush=True)
