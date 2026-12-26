"""Export distant jetway LODs while retaining the roof, glazing and contact geometry."""
from copy import deepcopy
import json
import math
import struct
from xml.etree.ElementTree import SubElement

import bpy
from mathutils import Vector

from jetway_animation import apply_parked_pose

ROOF_LOD_POLICY = 'authored_roof_shells_v3'
TUNNEL_WINDOW_PREFIX = 'Bay_J19_ExteriorGlass_Stage'
LOD_SPECS = (
    ('jetway_LOD1.gltf', .35, 40.0),
    ('jetway_LOD2.gltf', .08, 10.0),
    ('jetway_LOD3.gltf', .001, 5.0),
)
DISTANT_DETAIL_LOD = 'jetway_LOD4.gltf'
FAR_LOD = 'jetway_LOD5.gltf'


def set_jetway_lods(model_info):
    lods = model_info.find('LODS')
    if lods is None:
        lods = SubElement(model_info, 'LODS')
    lods.clear()
    # Leave the thresholds and meshes of the existing tiers intact. The
    # small fallback models only take over once these tiers cannot render.
    levels = [('jetway.gltf', 100), *((name, size) for name, _, size in LOD_SPECS),
              (DISTANT_DETAIL_LOD, 1),
              (FAR_LOD, 0)]
    for file_name, size in levels:
        SubElement(lods, 'LOD', {'MinSize': str(size), 'ModelFile': file_name})


def export_far_lod(model, base, name=FAR_LOD):
    """Keep the native IK hierarchy and animate a lightweight distant silhouette."""
    detailed = name == DISTANT_DETAIL_LOD
    nodes = [{k: deepcopy(v) for k, v in node.items() if k in
              ('name', 'children', 'translation', 'rotation', 'scale', 'matrix', 'extensions')}
             for node in base['nodes']]
    names = {node['name']: i for i, node in enumerate(nodes) if 'name' in node}
    for node in nodes:
        extensions = node.get('extensions', {})
        if 'ASOBO_unique_id' in extensions:
            node['extensions'] = {'ASOBO_unique_id': extensions['ASOBO_unique_id']}
        else:
            node.pop('extensions', None)

    palette = ((.73, .72, .67, 1), (.10, .22, .30, .32), (.026, .025, .023, 1),
               (.60, .35, .038, 1), (.24, .28, .30, 1))
    materials = [{'name': label, 'pbrMetallicRoughness': {'baseColorFactor': color,
                  'metallicFactor': 0, 'roughnessFactor': .62}}
                 for label, color in zip(('Bridge shell', 'Glazing', 'Canopy and tires', 'PCA', 'Metal frames'), palette)]
    materials[1].update(alphaMode='BLEND', doubleSided=True)
    materials[1]['pbrMetallicRoughness']['roughnessFactor'] = .24
    materials[4]['doubleSided'] = True
    payload = bytearray()
    views = []
    accessors = []
    meshes = []

    def add_view(content):
        payload.extend(bytes((-len(payload)) % 4))
        views.append({'buffer': 0, 'byteOffset': len(payload), 'byteLength': len(content)})
        payload.extend(content)
        return len(views) - 1

    original_buffers = [(model / item['uri']).read_bytes() for item in base['buffers']]
    copied = {}

    def copy_accessor(index):
        if index not in copied:
            data = dict(base['accessors'][index])
            view = base['bufferViews'][data['bufferView']]
            start = view.get('byteOffset', 0)
            data['bufferView'] = add_view(original_buffers[view['buffer']][start:start+view['byteLength']])
            if 'byteStride' in view:
                views[-1]['byteStride'] = view['byteStride']
            copied[index] = len(accessors)
            accessors.append(data)
        return copied[index]

    animations = deepcopy(base['animations'])
    for clip in animations:
        for sampler in clip['samplers']:
            for tag in ('input', 'output'):
                sampler[tag] = copy_accessor(sampler[tag])

    def add_vectors(vectors, component=5126, layout='VEC3', pack='f'):
        flat = [coord for vector in vectors for coord in vector]
        accessors.append({'bufferView': add_view(struct.pack(f'<{len(flat)}{pack}', *flat)),
                          'componentType': component, 'count': len(vectors), 'type': layout})
        return len(accessors) - 1

    def coordinates(name, owner):
        source = bpy.data.objects[name]
        local = bpy.data.objects[owner].matrix_world.inverted() @ source.matrix_world
        return [(v.x, v.z, -v.y) for v in (local @ vertex.co for vertex in source.data.vertices)]

    def bounds(name, owner):
        points = coordinates(name, owner)
        return ([min(v[i] for v in points) for i in range(3)],
                [max(v[i] for v in points) for i in range(3)])

    groups = {}

    def pane(owner, minimum, maximum, depth):
        points, normals, indices = groups.setdefault(owner, {}).setdefault(1, ([], [], []))
        lo, hi = minimum, maximum
        start = len(points)
        points.extend(((lo[0], lo[1], depth), (hi[0], lo[1], depth),
                       (hi[0], hi[1], depth), (lo[0], hi[1], depth)))
        normals.extend([(0, 0, 1)] * 4)
        indices.extend(start + i for i in (0, 1, 2, 0, 2, 3))

    def frame(owner, a, b, width):
        points, normals, indices = groups.setdefault(owner, {}).setdefault(4, ([], [], []))
        a, b = Vector(a), Vector(b)
        normal = Vector((0, 0, 1))
        offset = normal.cross(b - a).normalized() * (width / 2)
        start = len(points)
        points.extend((a-offset, b-offset, b+offset, a+offset))
        normals.extend([normal] * 4)
        indices.extend(start + i for i in (0, 1, 2, 0, 2, 3))

    def box(owner, minimum, maximum, material):
        points, normals, indices = groups.setdefault(owner, {}).setdefault(material, ([], [], []))
        for axis in range(3):
            first, second = (axis+1) % 3, (axis+2) % 3
            for sign in (-1, 1):
                normal = [0, 0, 0]
                normal[axis] = sign
                corners = []
                for a, b in ((0,0), (1,0), (1,1), (0,1)):
                    vertex = [0, 0, 0]
                    vertex[axis] = (maximum if sign > 0 else minimum)[axis]
                    vertex[first] = (maximum if a else minimum)[first]
                    vertex[second] = (maximum if b else minimum)[second]
                    corners.append(vertex)
                if sign < 0:
                    corners.reverse()
                indices.extend(len(points) + i for i in (0,1,2,0,2,3))
                points.extend(corners)
                normals.extend([normal] * 4)

    def cylinder(owner, minimum, maximum, axis, material):
        points, normals, indices = groups.setdefault(owner, {}).setdefault(material, ([], [], []))
        u, v = (axis+1) % 3, (axis+2) % 3
        sides = 12
        def ring(t, cap_normal=None):
            start = len(points)
            for i in range(sides):
                a = i * math.tau / sides
                normal = [0, 0, 0]
                normal[u], normal[v] = math.cos(a), math.sin(a)
                point = [(lo+hi)/2 + n*(hi-lo)/2 for lo, hi, n in zip(minimum, maximum, normal)]
                point[axis] = t
                points.append(point)
                normals.append(cap_normal or normal)
            return start
        lo, hi = ring(minimum[axis]), ring(maximum[axis])
        for i in range(sides):
            j = (i+1) % sides
            indices.extend((lo+i, lo+j, hi+j, lo+i, hi+j, hi+i))
        for sign, height in ((-1, minimum[axis]), (1, maximum[axis])):
            normal = [0, 0, 0]
            normal[axis] = sign
            start = ring(height, normal)
            for i in range(1, sides-1):
                face = (start, start+i, start+i+1)
                indices.extend(face if sign > 0 else reversed(face))

    for i, owner in enumerate(('UAP_TunnelIncline', 'UAP_Telescope2', 'UAP_Telescope3'), 1):
        roof = bounds(f'UAP_Roof_Stage{i}', owner)
        box(owner, *roof, 0)
        lo, hi = bounds(f'Bay_J19_ExteriorGlass_Stage{i}', owner)
        for depth in (lo[2], hi[2]):
            pane(owner, lo, hi, depth)
            if detailed:
                bays = max(2, round((hi[0]-lo[0])/1.35))
                outside = depth+(.008 if depth > 0 else -.008)
                inside = depth-(.045 if depth > 0 else -.045)
                for bay in range(bays):
                    left = lo[0]+(hi[0]-lo[0])*bay/bays
                    right = lo[0]+(hi[0]-lo[0])*(bay+1)/bays
                    frame(owner, (left,lo[1],outside), (left,hi[1],outside), .052)
                    diagonal = (left, right) if bay % 2 else (right, left)
                    frame(owner, (diagonal[0],lo[1],inside), (diagonal[1],hi[1],inside), .048)
                for height in (.42,.49):
                    y = lo[1]+(hi[1]-lo[1])*height
                    frame(owner,(lo[0],y,inside),(hi[0],y,inside),.037)
        box(owner, (lo[0], lo[1]-.23, lo[2]-.06), (hi[0], lo[1], hi[2]+.06), 0)

    root = 'UAP_Root'
    lo, hi = bounds('UAP_Bridge_fixed', root)
    cx, cz = (lo[0]+hi[0])/2, (lo[2]+hi[2])/2
    cylinder(root, (cx-.33, lo[1], cz-.33), (cx+.33, hi[1]-.75, cz+.33), 1, 0)
    box(root, (lo[0], hi[1]-.75, lo[2]), hi, 0)
    box(root, *bounds('UAP_Roof_Rotunda', root), 0)

    cab = 'UAP_CabPitch'
    lo, hi = bounds('UAP_HoodBellows', cab)
    # The front roof/housing alone covers only the visor. Fill the cabin
    # through to the rotating pedestal so the distant body stays continuous.
    yaw = 'UAP_CabYaw'
    turn_lo, turn_hi = bounds('V05J_Cab_Bridge_J19_A__yaw_moving_floor_turntable', yaw)
    _, roof_hi = bounds('V05J_Cab_Bridge_J19_A__yaw_moving_roof_turntable', yaw)
    cylinder(yaw, turn_lo, (turn_hi[0], roof_hi[1], turn_hi[2]), 1, 0)
    box(cab, (lo[0]-1.77, lo[1]-.12, lo[2]+.025), (lo[0]+.025, hi[1], hi[2]-.025), 0)
    box(cab, (lo[0], hi[1]-.18, lo[2]), hi, 2)
    for z in (lo[2], hi[2]-.16):
        box(cab, (lo[0], lo[1], z), (hi[0], hi[1]-.18, z+.16), 2)
    box(cab, (lo[0]-.22, lo[1]-.12, lo[2]), (hi[0], lo[1], hi[2]), 0)
    for side in ('A', 'B'):
        wheel = 'UAP_WheelPivot_' + side
        cylinder(wheel, *bounds('UAP_MainTire_' + side, wheel), 0, 2)
    for name in ('UAP_LiftOuterColumns', 'UAP_LiftMiddleColumns', 'UAP_LiftRamColumns'):
        owner = bpy.data.objects[name].parent.name
        points = coordinates(name, owner)
        mid = (min(p[2] for p in points) + max(p[2] for p in points)) / 2
        for side in (-1, 1):
            column = [p for p in points if side * (p[2] - mid) > 0]
            lo = [min(p[i] for p in column) for i in range(3)]
            hi = [max(p[i] for p in column) for i in range(3)]
            box(owner, lo, hi, 0)
    drawbar = 'UAP_PCA_ReelDrawbar'
    owner = bpy.data.objects[drawbar].parent.name
    box(owner, *bounds(drawbar, owner), 0)
    reel = 'UAP_PCA_CrossheadReel'
    box(reel, *bounds('Ref_PCA_Trolley_Open_Circular_Reel_Cheeks_Radial_Supports', reel), 3)

    for name in ('V05_Equipment_Bridge_J19_A', 'V05_CabAC_Bridge_J19_A',
                 'Parking_Bridge_J19_A__parking_service_landing'):
        owner = bpy.data.objects[name].parent.name
        box(owner, *bounds(name, owner), 0)

    if detailed:
        support = 'Ref_PCA_FlatSuspensionPlates'
        owner = bpy.data.objects[support].parent.name
        lo, hi = bounds(support, owner)
        for fraction in (.015, .5, .985):
            x = lo[0] + (hi[0]-lo[0])*fraction
            for z in (lo[2]+.06,hi[2]-.06):
                box(owner,(x-.032,lo[1],z-.03),(x+.032,hi[1],z+.03),0)
        lo, hi = bounds('V05_Equipment_Bridge_J19_A', owner)
        for side in (lo[2]-.005,hi[2]+.005):
            for fraction in (.22,.54):
                x = lo[0]+(hi[0]-lo[0])*fraction
                for level in range(6):
                    y = lo[1]+(hi[1]-lo[1])*(.21+.11*level)
                    half = (hi[0]-lo[0])*.125
                    frame(owner,(x-half,y,side),(x+half,y,side),.044)
        for side in ('A','B'):
            wheel = 'UAP_WheelPivot_' + side
            lo, hi = bounds('UAP_MainTire_' + side, wheel)
            center = [(a+b)/2 for a,b in zip(lo,hi)]
            for x in (lo[0],hi[0]):
                radius = (hi[1]-lo[1])*.31
                cylinder(wheel,(x-.012,center[1]-radius,center[2]-radius),
                         (x+.012,center[1]+radius,center[2]+radius),0,4)

    ladder = 'Ref_RightDoor_Roof_Ladder_And_Safety_Cage'
    owner = bpy.data.objects[ladder].parent.name
    lo, hi = bounds(ladder, owner)
    for x in (lo[0] + .05, hi[0] - .09):
        box(owner, (x, lo[1], hi[2] - .12), (x + .04, hi[1], hi[2] - .05), 0)
    for height in (.25, .50, .75):
        y = lo[1] + height * (hi[1] - lo[1])
        box(owner, (lo[0] + .05, y, hi[2] - .12), (hi[0] - .05, y + .03, hi[2] - .05), 0)

    def primitive(points, normals, indices, material):
        position = add_vectors(points)
        accessors[position].update(min=[min(v[i] for v in points) for i in range(3)],
                                   max=[max(v[i] for v in points) for i in range(3)])
        index_accessor = len(accessors)
        accessors.append({'bufferView': add_view(struct.pack(f'<{len(indices)}H', *indices)),
                          'componentType': 5123, 'count': len(indices), 'type': 'SCALAR'})
        return {'attributes': {'POSITION': position, 'NORMAL': add_vectors(normals)},
                'material': material, 'indices': index_accessor}

    total = 0
    for owner, colors in groups.items():
        primitives = []
        for material, (points, normals, indices) in colors.items():
            total += len(points)
            primitives.append(primitive(points, normals, indices, material))
        index = len(nodes)
        shell_name = owner + '_DistanceShell'
        nodes.append({'name': shell_name, 'mesh': len(meshes),
                      'extensions': {'ASOBO_unique_id': {'id': shell_name}}})
        nodes[names[owner]].setdefault('children', []).append(index)
        meshes.append({'primitives': primitives})

    # Reuse the installed follower's own joints and inverse bind transforms.
    # The apron end stays with the wheel carriage as the upper end follows the
    # cabin or stair landing through vertical travel.
    stair = 'Parking_Bridge_J19_A__parking_service_stair_run'
    hose = 'Ref_PCA_Trolley_Yellow_Delivery_Duct_And_Continuous_Wound_Hose'
    source_skin = base['skins'][base['nodes'][names[stair]]['skin']]
    skin = deepcopy(source_skin)
    skin['inverseBindMatrices'] = copy_accessor(skin['inverseBindMatrices'])
    apron_joint = skin['joints'].index(names['UAP_Follower_Apron'])
    for name, end_name, cross_section, material in (
        (stair, 'UAP_Follower_StairLanding', 4, 0),
        (hose, 'UAP_Follower_CabinHose', 6, 3),
    ):
        coords = coordinates(name, name)
        lo, hi = min(p[1] for p in coords), max(p[1] for p in coords)
        ring_centers = []
        sample_count = (4 if detailed else 2) if name == stair else (13 if detailed else 7)
        for ring in range(sample_count):
            progress = ring / (sample_count - 1)
            height = lo + progress * (hi - lo)
            nearby = sorted(coords, key=lambda p: abs(p[1] - height))[:64]
            center = Vector(tuple(sum(v[i] for v in nearby) / len(nearby) for i in range(3)))
            ring_centers.append(center)

        points, normals, indices, weights = [], [], [], []
        for ring, center in enumerate(ring_centers):
            tangent = (ring_centers[min(ring + 1, sample_count - 1)] -
                       ring_centers[max(ring - 1, 0)]).normalized()
            across = Vector((0, 0, 1))
            up = tangent.cross(across).normalized()
            across = up.cross(tangent).normalized()
            for i in range(cross_section):
                angle = math.tau * i / cross_section + (math.pi / 4 if name == stair else 0)
                if name == stair:
                    radial = .72 * math.cos(angle) * across + .14 * math.sin(angle) * up
                else:
                    radial = .18 * (math.cos(angle) * across + math.sin(angle) * up)
                points.append(tuple(center + radial))
                normals.append(tuple(radial.normalized()))
                progress = ring / (sample_count - 1)
                weights.append((1 - progress, progress, 0, 0))
                if ring:
                    a = (ring - 1) * cross_section + i
                    b = (ring - 1) * cross_section + (i + 1) % cross_section
                    indices.extend((a, b, b + cross_section, a, b + cross_section, a + cross_section))
        end = len(points) - cross_section
        for i in range(1, cross_section - 1):
            indices.extend((0, i + 1, i, end, end + i, end + i + 1))
        end_joint = skin['joints'].index(names[end_name])
        part = primitive(points, normals, indices, material)
        part['attributes'].update(
            JOINTS_0=add_vectors([(apron_joint, end_joint, 0, 0)] * len(points), 5123, 'VEC4', 'H'),
            WEIGHTS_0=add_vectors(weights, layout='VEC4'))
        nodes[names[name]].update(mesh=len(meshes), skin=0)
        meshes.append({'primitives': [part]})
        total += len(points)

    file_name = DISTANT_DETAIL_LOD if detailed else FAR_LOD
    budget = 2500 if detailed else 1000
    if total > budget:
        raise RuntimeError(f'{file_name} exceeds the {budget}-vertex budget: {total}')
    buffer_name = file_name.removesuffix('.gltf') + '.bin'
    document = {'asset': {'version': '2.0', 'generator': 'UAP distant jetway'},
                'nodes': nodes, 'scene': base.get('scene', 0), 'scenes': base['scenes'],
                'animations': animations, 'materials': materials, 'meshes': meshes, 'skins': [skin],
                'buffers': [{'uri': buffer_name, 'byteLength': len(payload)}],
                'bufferViews': views, 'accessors': accessors, 'extensionsUsed': ['ASOBO_unique_id']}
    # Package Tool requires an ID on every node once a model declares this extension.
    used_ids = set()
    for node in nodes:
        fallback = node.get('name') or f'LevelNode_{len(used_ids)}'
        uid = node.setdefault('extensions', {}).setdefault('ASOBO_unique_id', {'id': fallback})['id']
        if uid in used_ids:
            raise RuntimeError(f'{file_name} has duplicate ASOBO_unique_id {uid}')
        used_ids.add(uid)
    (model / buffer_name).write_bytes(payload)
    (model / file_name).write_text(json.dumps(document, separators=(',', ':')), encoding='utf-8')
    return {'file': file_name, 'min_size': 1 if detailed else 0, 'vertices': total,
            'draw_groups': sum(len(mesh['primitives']) for mesh in meshes)}


def export_lods(model, base):
    materials = {material['name']: i for i, material in enumerate(base['materials'])}
    reports = []
    for name, ratio, min_size in LOD_SPECS:
        path = model / name
        modifiers = []
        bevels = []
        try:
            for obj in bpy.context.scene.objects:
                # Preserve the hardware. Skip only the added sub-pixel T3
                # edge rounding outside LOD0, without altering the .blend.
                if obj.name.startswith('UAP_T3_'):
                    edge = obj.modifiers.get('Small edge breaks')
                    if edge is not None:
                        bevels.append((edge, edge.show_viewport, edge.show_render))
                        edge.show_viewport = edge.show_render = False
                if (obj.type != 'MESH' or obj.get('uap_closed_glass_pane', False)
                        or obj.name.startswith(TUNNEL_WINDOW_PREFIX)
                        or obj.get('uap_keep_lod_geometry', False)):
                    continue
                cab_detail = obj.get('uap_cab_detail', False)
                polygons = len(obj.data.polygons)
                if polygons < 12:
                    continue
                modifier = obj.modifiers.new('UAP_Distant_LOD_Decimate', 'DECIMATE')
                modifiers.append((obj, modifier))
                modifier.decimate_type = 'COLLAPSE'
                modifier.ratio = max(ratio, .22 if cab_detail else 12 / polygons)
                if obj.get('uap_grille_wires_baked'):
                    # Before replacing the inner wires, these were the measured
                    # triangle counts for the remaining housing, blades and
                    # outer hoops. Preserve those budgets on the smaller mesh.
                    minimum = {'jetway_LOD1.gltf': 4312, 'jetway_LOD2.gltf': 1166,
                               'jetway_LOD3.gltf': 396}[name]
                    modifier.ratio = max(modifier.ratio, min(1, minimum / len(obj.data.loop_triangles)))
                modifier.use_collapse_triangulate = True
                weighted = next((i for i, other in enumerate(obj.modifiers)
                                 if other.type == 'WEIGHTED_NORMAL'), len(obj.modifiers) - 1)
                obj.modifiers.move(len(obj.modifiers) - 1, weighted)
            result = bpy.ops.export_scene.gltf(filepath=str(path), export_format='GLTF_SEPARATE',
                export_image_format='AUTO', export_keep_originals=True, export_tangents=False,
                export_materials='EXPORT', use_selection=True, use_visible=True, export_apply=True,
                export_animations=True, export_animation_mode='NLA_TRACKS', export_nla_strips=True,
                export_skins=True, export_morph=False, export_extras=False, export_yup=True,
                export_cameras=False, export_lights=True, export_force_sampling=True,
                export_optimize_animation_keep_anim_armature=False)
            if 'FINISHED' not in result:
                raise RuntimeError('Blender failed to export ' + name)
        finally:
            for edge,viewport,render in bevels:
                edge.show_viewport, edge.show_render = viewport,render
            for obj, modifier in modifiers:
                obj.modifiers.remove(modifier)
        lod = json.loads(path.read_text(encoding='utf-8'))
        primitives = [primitive for mesh in lod.get('meshes', []) for primitive in mesh.get('primitives', [])]
        if not lod.get('skins') or not primitives:
            raise RuntimeError(name + ' is missing geometry or its animation skin')
        for primitive in primitives:
            if 'material' in primitive:
                material = lod['materials'][primitive['material']]['name']
                if material not in materials:
                    raise RuntimeError(name + ' uses an unknown material ' + material)
                primitive['material'] = materials[material]
        lod['materials'] = base['materials']
        for key in ('images', 'textures', 'samplers', 'extensionsUsed', 'extensionsRequired'):
            if key in base:
                lod[key] = base[key]
            else:
                lod.pop(key, None)
        apply_parked_pose(path, lod)
        count = sum(lod['accessors'][primitive['attributes']['POSITION']]['count'] for primitive in primitives)
        reports.append({'file': name, 'ratio': ratio, 'min_size': min_size,
                        'vertices': count})
    reports.extend((export_far_lod(model, base, DISTANT_DETAIL_LOD), export_far_lod(model, base)))
    return reports
