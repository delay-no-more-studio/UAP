"""Keep simulator animation channels independent and set an explicit parked pose."""
from functools import lru_cache
import json
import struct


PARKED_PHASE = {
    'UAP_Hood_Left_Bend': 0.0,
    'UAP_Hood_Left_Deployment': 0.0,
    'UAP_Hood_Right_Bend': 0.0,
    'UAP_Hood_Right_Deployment': 0.0,
    'UAP_Hood_Top_Horizontal': 0.5,
    'UAP_Hood_Top_Vertical': 0.5,
    'UAP_Wheel_Rotation': 0.0,
    'UAP_Wheel_Orientation': 0.5,
}
BOARDING_DOOR_ANIMATION = 'UAP_BoardingDoor'
RETIRED_Z_LINKAGE_ANIMATION = 'UAP_Z_Linkage_Actuation'
RETIRED_Z_LINKAGE_WARNING = 'The Z-linkage motion is exported as a glTF animation clip;'


def remove_z_linkage_controls(root):
    """Keep the parked linkage meshes on stage two and discard demo controls."""
    import bpy

    stage = bpy.data.objects.get('UAP_Telescope2')
    pivots = [obj for name in ('UAP_Z_Linkage_Knee', 'UAP_Z_Linkage_Root')
              if (obj := bpy.data.objects.get(name)) is not None]
    if pivots and stage is None:
        raise RuntimeError('Cannot retain the Z linkage without its stage-two attachment')
    for pivot in pivots:
        if pivot.animation_data is not None:
            # Legacy actions posed X at zero at their neutral, parked key.
            pivot.animation_data_clear()
            pivot.rotation_euler.x = 0.0
    bpy.context.view_layer.update()
    for pivot in pivots:
        for child in list(pivot.children):
            if child in pivots:
                continue
            world = child.matrix_world.copy()
            child.parent = stage
            child.matrix_parent_inverse = stage.matrix_world.inverted() @ world @ child.matrix_basis.inverted()
    for pivot in pivots:
        bpy.data.objects.remove(pivot, do_unlink=True)
    for action in list(bpy.data.actions):
        if action.name.startswith(RETIRED_Z_LINKAGE_ANIMATION):
            bpy.data.actions.remove(action, do_unlink=True)
    if 'uap_z_linkage_animation' in root:
        del root['uap_z_linkage_animation']
    if 'uap_warnings' in root:
        warnings = json.loads(root['uap_warnings'])
        root['uap_warnings'] = json.dumps([warning for warning in warnings
                                           if not warning.startswith(RETIRED_Z_LINKAGE_WARNING)])
    if 'uap_z_linkage_geometry' in root:
        linkage = json.loads(root['uap_z_linkage_geometry'])
        linkage.pop('animation', None)
        linkage.pop('automatic_gsx_binding', None)
        linkage['attachment'] = 'UAP_Telescope2'
        root['uap_z_linkage_geometry'] = json.dumps(linkage)
    bpy.context.view_layer.update()

# MSFS caps the speed of each node, so the two nested rail speeds can add.
# Keep the wheel ground-lock solver responsive during travel and auto-leveling.
DOCKING_SPEEDS = {
    'IK_MainHandle': (0.16, 0.60),
    'IK_SecondaryHandle': (0.10, 2.50),
}


def set_jetway_docking_speeds(model_info):
    for name, (translation, rotation) in DOCKING_SPEEDS.items():
        chain = model_info.find(f"./IKChain[@Name='{name}']")
        if chain is None:
            raise RuntimeError('Missing docking speed configuration for ' + name)
        chain.find('TranslationSpeed').text = str(translation)
        chain.find('RotationSpeed').text = str(rotation)


GROUND_FOLLOWER_JOINTS = {
    'UAP_Follower_Apron': 'LEG_EXT_LOD0',
    'UAP_Follower_StairLanding': 'UAP_Telescope3',
    'UAP_Follower_CabinHose': 'UAP_MainEnd',
    'UAP_Follower_CurtainRear': 'UAP_MainEnd',
    'UAP_Follower_CurtainFront': 'UAP_CabYaw',
}


def bind_ground_followers(gltf):
    """Parent exported follower joints to the native controls in bind pose."""
    from mathutils import Matrix, Quaternion, Vector

    nodes = gltf['nodes']
    names = {node.get('name'): i for i, node in enumerate(nodes)}
    if 'UAP_Follower_Apron' not in names:
        return
    parents = {child: i for i, node in enumerate(nodes) for child in node.get('children', [])}
    targets = GROUND_FOLLOWER_JOINTS.copy()
    targets['UAP_Follower_Apron'] = next(nodes[index]['name']
        for index in nodes[names['IK_Wheels_Ctrl_03']].get('children', [])
        if nodes[index]['name'].startswith('LEG_EXT'))

    @lru_cache(maxsize=None)
    def world(index):
        node = nodes[index]
        if 'matrix' in node:
            m = node['matrix']
            local = Matrix(tuple(tuple(m[col*4+row] for col in range(4)) for row in range(4)))
        else:
            x, y, z, w = node.get('rotation', (0, 0, 0, 1))
            local = Matrix.LocRotScale(Vector(node.get('translation', (0, 0, 0))),
                Quaternion((w, x, y, z)), Vector(node.get('scale', (1, 1, 1))))
        return world(parents[index]) @ local if index in parents else local

    mapping = {names[proxy]: names[target] for proxy, target in targets.items() if proxy in names}
    skin = next((skin for skin in gltf['skins'] if set(mapping) <= set(skin['joints'])), None)
    if skin is None:
        raise RuntimeError('Ground followers are missing an apron, stair or duct IK binding')
    for joint, target in mapping.items():
        local = world(target).inverted() @ world(joint)
        translation, rotation, scale = local.decompose()
        nodes[joint].pop('matrix', None)
        nodes[joint].update(translation=list(translation),
            rotation=[rotation.x, rotation.y, rotation.z, rotation.w], scale=list(scale))
        nodes[parents[joint]]['children'].remove(joint)
        nodes[target].setdefault('children', []).append(joint)
    skin['skeleton'] = names['UAP_Telescope3']


def apply_parked_pose(path, gltf):
    """The exporter can write the first NLA sample into the default node pose."""
    buffers = [(path.parent / entry['uri']).read_bytes() for entry in gltf['buffers']]

    def read_accessor(index):
        accessor = gltf['accessors'][index]
        if accessor['componentType'] != 5126:
            raise RuntimeError('Expected floating-point animation samples')
        view = gltf['bufferViews'][accessor['bufferView']]
        size = {'SCALAR': 1, 'VEC3': 3, 'VEC4': 4}[accessor['type']]
        offset = view.get('byteOffset', 0) + accessor.get('byteOffset', 0)
        stride = view.get('byteStride', size * 4)
        return [struct.unpack_from('<' + 'f' * size, buffers[view['buffer']], offset + i * stride)
                for i in range(accessor['count'])]

    motions = {}
    parked_phases = PARKED_PHASE.copy()
    if any(clip['name'] == BOARDING_DOOR_ANIMATION for clip in gltf.get('animations', [])):
        parked_phases[BOARDING_DOOR_ANIMATION] = 0.0
    for clip in gltf.get('animations', []):
        name = clip['name']
        if name not in parked_phases:
            continue
        channels = []
        motions[name] = []
        for channel in clip['channels']:
            sampler = clip['samplers'][channel['sampler']]
            samples = read_accessor(sampler['output'])
            if not any(any(abs(a-b)>1e-6 for a,b in zip(value,samples[0])) for value in samples[1:]):
                continue
            target = channel['target']
            times = [time[0] for time in read_accessor(sampler['input'])]
            neutral_time = times[0] + (times[-1] - times[0]) * parked_phases[name]
            neutral = min(range(len(times)), key=lambda i: abs(times[i] - neutral_time))
            if abs(times[neutral] - neutral_time)>1e-5:
                raise RuntimeError('Missing parked-pose key in ' + name)
            node = gltf['nodes'][target['node']]
            node[target['path']] = list(samples[neutral])
            channels.append(channel)
            motions[name].append((target['path'], samples))
        if not channels:
            raise RuntimeError('No moving animation channels in ' + name)
        clip['channels'] = channels
    missing = parked_phases.keys() - motions.keys()
    if missing:
        raise RuntimeError('Missing animation clips: ' + ', '.join(sorted(missing)))
    bind_ground_followers(gltf)
    path.write_text(json.dumps(gltf, separators=(',', ':')), encoding='utf-8')
    return motions
