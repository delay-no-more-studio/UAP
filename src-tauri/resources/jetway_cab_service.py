"""Passenger door and lighting equipment for the J19 rotating cab."""
import math

import bpy
from mathutils import Vector

from jetway_animation import BOARDING_DOOR_ANIMATION


def build_boarding_door(yaw, node, parent_keep, retain_faces, mesh_components, assignment):
    """Retain the glazed side panel and put the two moving leaves on separate tracks."""
    prefix = 'V05J_Cab_Bridge_J19_A__photo11_'
    slides = []
    # Allow for 71 mm panels, the T3 safety bands and the fixed sidelight.
    for label, recess, travel in zip(('Outer', 'Inner'), (.120, .230), (1.36, .80)):
        control = node('UAP_BoardingDoor_' + label, tuple(yaw.matrix_world.translation), yaw)
        slides.append((control, travel, recess))

    for label in ('parked_front_panels', 'front_gaskets', 'asymmetric_front_glass'):
        obj = bpy.data.objects[prefix + label]
        points = [obj.matrix_world @ vertex.co for vertex in obj.data.vertices]
        owners = {}
        for island in mesh_components(obj, points):
            xs = [points[index].x for index in island]
            width = max(xs) - min(xs)
            center = sum(xs) / len(xs)
            lane = 0 if .33 < center < 1.08 else 1 if -.18 < center <= .33 else None
            if width > .65:
                lane = None
            owners.update((index, lane) for index in island)
        by_lane = {i: {p.index for p in obj.data.polygons if owners[p.vertices[0]] == i}
                   for i in (0, 1, None)}
        for i, (slide, _, _) in enumerate(slides):
            if not by_lane[i]:
                raise RuntimeError('Could not recover both original boarding door leaves')
            data = obj.data.copy()
            retain_faces(data, by_lane[i])
            leaf = bpy.data.objects.new(slide.name + '_' + label, data)
            bpy.context.scene.collection.objects.link(leaf)
            leaf.matrix_world = obj.matrix_world.copy()
            parent_keep(leaf, slide)
            leaf['uap_keep_lod_geometry'] = True
            assignment[leaf.name] = slide.name
        retain_faces(obj.data, by_lane[None])
        obj['uap_keep_lod_geometry'] = True
    for slide, _, recess in slides:
        world = slide.matrix_world.copy()
        world.translation.y -= recess
        slide.matrix_world = world
    bpy.context.view_layer.update()
    return slides


def animate_boarding_door(slides):
    """Travel into the fixed sidelight pocket with separate leaves and a soft stop."""
    scene = bpy.context.scene
    frames = 2 * round(2.5 * scene.render.fps / scene.render.fps_base / 2)
    for slide, travel, _ in slides:
        parent_space = slide.parent.matrix_world @ slide.matrix_parent_inverse
        displacement = parent_space.inverted().to_3x3() @ Vector((0, travel, 0))
        closed = slide.location.copy()
        slide.animation_data_create()
        action = bpy.data.actions.new(BOARDING_DOOR_ANIMATION + '_' + slide.name)
        slide.animation_data.action = action
        for frame, phase in ((0, 0), (round(frames*.15), .07), (round(frames*.85), .93), (frames, 1)):
            slide.location = closed + displacement * phase
            slide.keyframe_insert(data_path='location', frame=frame)
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for key in curve.keyframe_points:
                            key.interpolation = 'LINEAR'
        track = slide.animation_data.nla_tracks.new()
        track.name = BOARDING_DOOR_ANIMATION
        track.strips.new(BOARDING_DOOR_ANIMATION, 0, action)
        track.mute = True
        slide.animation_data.action = None
        slide.location = closed
    return [slide for slide, _, _ in slides]


HOOD_CHANNELS = (
    ('LeftBend', 'LEFT BEND', 'percent'),
    ('RightBend', 'RIGHT BEND', 'percent'),
    ('LeftDeployment', 'LEFT DEPLOYMENT', 'degrees'),
    ('RightDeployment', 'RIGHT DEPLOYMENT', 'degrees'),
    ('TopHorizontal', 'TOP HORIZONTAL', 'percent'),
    ('TopVertical', 'TOP VERTICAL', 'percent'),
)


def boarding_door_code():
    # This animation shares the Hood component's scoped current values.
    # The SimConnect jetway status is unavailable to model behaviors.
    targets = tuple(f'(A:JETWAY HOOD {name}, {unit})' for _, name, unit in HOOD_CHANNELS)
    active = ' '.join(f'{target} abs' + (' max' if i else '') for i, target in enumerate(targets))
    errors = ' '.join(f'{target} (O:XMLVAR_JetwayHood{ident}Current) - abs' + (' max' if i else '')
                      for i, ((ident, _, _), target) in enumerate(zip(HOOD_CHANNELS, targets)))
    return (f'(A:JETWAY MOVING, bool) ! {active} 1 > and {errors} 1 < and '
            'if{ (O:UAP_BoardingDwell) (A:ANIMATION DELTA TIME, seconds) + 0.8 min (>O:UAP_BoardingDwell) } '
            'els{ 0 (>O:UAP_BoardingDwell) } (O:UAP_BoardingDwell) 0.75 > 100 *')


def build_bridge_lighting(stages, glazing, yaw, main_end, parent_keep, make_detail_object):
    """Keep the practical lamps attached to their tunnel, platform, or cab."""
    lights = []
    diffuser = bpy.data.materials.new('UAP_Light_WhiteDiffuser')
    diffuser.use_nodes = True
    bsdf = diffuser.node_tree.nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value = (.68, .70, .72, 1)
    bsdf.inputs['Emission Color'].default_value = (1, .91, .81, 1)
    bsdf.inputs['Emission Strength'].default_value = 1.8
    bsdf.inputs['Roughness'].default_value = .58
    diffuser['uap_night_fixture'] = True

    def lamp(label, owner, point, direction, intensity, cone, kelvin=4200, beacon=False):
        name = 'UAP_Light_' + label
        data = bpy.data.lights.new(name, 'SPOT')
        data.energy = intensity / 8
        data.spot_size = math.radians(cone)
        data.spot_blend = .65
        data.color = (1, .91, .80) if not beacon else (1, .48, .08)
        light = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(light)
        light.location = point
        light.rotation_euler = Vector(direction).to_track_quat('-Z', 'Y').to_euler()
        light['uap_light_cd'] = intensity
        light['uap_light_kelvin'] = kelvin
        light['uap_light_cone'] = cone
        light['uap_light_beacon'] = beacon
        bpy.context.view_layer.update()
        parent_keep(light, owner)
        lights.append({'node': name, 'parent': owner.name, 'candela': intensity,
                       'color_temperature_K': kelvin, 'night_only': not beacon})

    for index, owner in enumerate(stages, 1):
        glass = glazing[index]
        roof = bpy.data.objects[f'UAP_Roof_Stage{index}']
        roof_inverse = roof.matrix_world.inverted()
        ray = (roof_inverse.to_3x3() @ Vector((0,0,1))).normalized()
        points = [glass.matrix_world @ vertex.co for vertex in glass.data.vertices]
        lo = min(p.y for p in points)
        hi = max(p.y for p in points)
        spacing = 3.05
        count = max(1, round((hi-lo) / spacing))
        for i in range(count):
            factor = (i + .5) / count
            station = lo+(hi-lo)*factor
            origin = Vector((0,station,min(p.z for p in points)-.15))
            hit, position, _, _ = roof.ray_cast(roof_inverse @ origin,ray)
            if not hit:
                raise RuntimeError(f'No inner roof surface over tunnel {index} at {station:.3f} m')
            ceiling = (roof.matrix_world @ position).z-.065
            name = f'Tunnel{index}_{i+1:02d}'
            vertices = [(sx*.107, station+sy*.60, ceiling+z)
                        for z in (0, .048) for sx, sy in ((-1,-1),(1,-1),(1,1),(-1,1))]
            fixture = make_detail_object('UAP_LampHousing_'+name, vertices,
                ((3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)), diffuser, owner)
            fixture['uap_keep_lod_geometry'] = True
            lamp(name, owner, (0,station,ceiling-.055), (0,0,-1), 320, 103)
    center = main_end.matrix_world.translation
    lamp('CabCeiling', yaw, center + Vector((0,1.32,2.32)), (0,0,-1), 245, 100)
    lamp('DoorThreshold', yaw, center + Vector((0,2.35,2.35)), (0,.35,-1), 180, 85)
    lamp('ServiceStair', stages[-1], center + Vector((2.14,-.93,1.91)), (0,-.55,-1), 260, 84)
    lamp('ApronDrive', stages[-1], center + Vector((-1.03,-5.07,-.28)), (0,.30,-1), 520, 67)
    lamp('AircraftNose', yaw, center + Vector((-.91,1.14,-.26)), (0,.72,-.70), 375, 66)
    indicator = bpy.data.objects['V05J_Cab_Bridge_J19_A__photo11_roof_indicator']
    bounds = [indicator.matrix_world @ vertex.co for vertex in indicator.data.vertices]
    beacon = sum(bounds, Vector()) / len(bounds)
    beacon.z = max(point.z for point in bounds)+.035
    lamp('MotionBeacon', yaw, beacon, (0,0,-1), 65, 155, 2200, beacon=True)
    return lights


def configure_sdk_bridge_lights(objects):
    from io_scene_gltf2_msfs_2024.blender.msfs_lights import MSFS2024LightType, set_light_data

    for obj in objects:
        if obj.type != 'LIGHT' or 'uap_light_cd' not in obj:
            continue
        data = obj.data
        name = data.name
        set_light_data(MSFS2024LightType.STREET_LIGHT, data)
        data.name = name
        p = data.msfs_light_properties
        p.msfs_light_use_temperature = True
        p.msfs_light_temperature = obj['uap_light_kelvin']
        p.msfs_light_intensity = obj['uap_light_cd']
        p.msfs_light_cone_angle = obj['uap_light_cone']
        p.msfs_light_day_night_cycle = not obj['uap_light_beacon']
        p.msfs_light_lens_flare = False
        if obj['uap_light_beacon']:
            p.msfs_light_daytime_intensity = obj['uap_light_cd']
            p.msfs_light_flash_frequency = 48
            p.msfs_light_flash_duration = .26
