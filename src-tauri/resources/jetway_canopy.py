"""Aircraft-facing folding canopy for the J19 cab, in the bridge's source axes."""
import math

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

DEPLOYMENT_DEGREES = 21.5
BEND_DEGREES = 23.0
CROWN_BEND_DEGREES = 22.0
DEPLOYMENT_SECONDS = 8.0
BEND_SECONDS = 5.0
TOP_FULL_TRAVEL_SECONDS = 6.0
TOP_TRAVEL = {'Horizontal': 0.18, 'Vertical': 0.14}
SHOULDER_RADIUS = 0.12
FOLDS = 10
PAD_DEPTH = .056
PAD_CRUSH = .012
PAD_SEGMENTS = 16
# Translation of a virtual skin target, scaled by the folded fabric weight.
# Peak relaxation at the shoulder is 44 mm, not the full target travel.
PLEAT_DRIVER = .64
PLEAT_TAKEUP = .044
ANIMATIONS = tuple(f'{side}_{motion}' for side in ('Left', 'Right') for motion in ('Bend', 'Deployment')) + (
    'Top_Horizontal', 'Top_Vertical')


def _world_bounds(obj):
    points = [obj.matrix_world @ vertex.co for vertex in obj.data.vertices]
    return tuple((min(p[i] for p in points), max(p[i] for p in points)) for i in range(3))


def _closed_mesh(name, vertices, faces, material, parent_keep, parent=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    if material:
        mesh.materials.append(material)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    if parent:
        parent_keep(obj, parent)
    return obj


def _loft_section(vertices, faces, profiles, solid):
    start = len(vertices)
    count = len(profiles[0][1])
    for x, outline_points in profiles:
        vertices.extend((x, y, z) for y, z in outline_points)
    for index in range(len(profiles) - 1 if solid else len(profiles)):
        a = start + index * count
        b = start + ((index + 1) % len(profiles)) * count
        faces.extend((a + i, a + (i + 1) % count, b + (i + 1) % count, b + i)
                     for i in range(count))
    if solid:
        faces.append(tuple(start + i for i in reversed(range(count))))
        faces.append(tuple(start + (len(profiles) - 1) * count + i for i in range(count)))


def _apply_ribbed_tread(deck, level):
    material = bpy.data.materials.new('UAP_BoardingPlatform_NonSlip')
    material.use_nodes = True
    material.diffuse_color = (.048, .052, .055, 1)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    finish = nodes.get('Principled BSDF')
    finish.inputs['Base Color'].default_value = material.diffuse_color
    finish.inputs['Roughness'].default_value = .84
    # Put eight grooves in a 64 mm tile, along the direction of travel.
    # A packed tangent-space normal keeps the walking surface flush.
    size = 64
    ridge_normals = [Vector((.44 * math.sin(math.tau * (i + .5) / 8), 0, 1)).normalized()
                     for i in range(size)]
    image = bpy.data.images.new('UAP_BoardingPlatform_RibbedRubber_Normal', width=size, height=size, alpha=False)
    image.colorspace_settings.name = 'Non-Color'
    image.pixels.foreach_set([c for n in ridge_normals for c in (.5 + .5*n.x, .5, .5 + .5*n.z, 1)] * size)
    image.update()
    image.pack()
    texture = nodes.new('ShaderNodeTexImage')
    texture.image = image
    normal = nodes.new('ShaderNodeNormalMap')
    links.new(texture.outputs['Color'], normal.inputs['Color'])
    links.new(normal.outputs['Normal'], finish.inputs['Normal'])
    deck.data.materials.append(material)
    uv = deck.data.uv_layers.new(name='BoardingPlatform')
    for face in deck.data.polygons:
        if all(abs(deck.data.vertices[index].co.z - level) < .001 for index in face.vertices):
            face.material_index = 1
            for index in face.loop_indices:
                p = deck.data.vertices[deck.data.loops[index].vertex_index].co
                uv.data[index].uv = (p.x / .064, p.y / .064)


def _coat_bellows(obj, fabric, width):
    """Tile a low-amplitude coated-weave normal over the unfolded cloth."""
    # Parametrize with the parked *material* arc length, not the small
    # projected fold spacing. This UV set moves with the articulated cloth.
    mesh = obj.data
    uv = mesh.uv_layers.new(name='CanopyCut')
    coords = []
    for i, v in enumerate(mesh.vertices):
        u = coords[i-width][0] + (v.co-mesh.vertices[i-width].co).length if i >= width else 0
        t = coords[i-1][1] + (v.co-mesh.vertices[i-1].co).length if i % width else 0
        coords.append((u, t))
    for loop in mesh.loops:
        uv.data[loop.index].uv = tuple(d/.032 for d in coords[loop.vertex_index])
    size = 128
    image = bpy.data.images.new('UAP_Canopy_Weave_Normal', width=size, height=size, alpha=False)
    image.colorspace_settings.name = 'Non-Color'
    pixels = []
    for y in range(size):
        for x in range(size):
            a, b = math.tau*(x+.5)/16, math.tau*(y+.5)/16
            # The warp and weft alternate at the crossing of two strands.
            dx = .055*math.sin(2*a) + .040*math.sin(a)*math.cos(b)
            dy = .055*math.sin(2*b) + .040*math.cos(a)*math.sin(b)
            n = Vector((dx,dy,1)).normalized()
            pixels.extend((.5+.5*n.x, .5+.5*n.y, .5+.5*n.z, 1))
    image.pixels.foreach_set(pixels)
    image.update()
    image.pack()
    nodes, links = fabric.node_tree.nodes, fabric.node_tree.links
    texture = nodes.new('ShaderNodeTexImage')
    texture.image = image
    normal = nodes.new('ShaderNodeNormalMap')
    links.new(texture.outputs['Color'], normal.inputs['Color'])
    links.new(normal.outputs['Normal'], nodes['Principled BSDF'].inputs['Normal'])


def _recess_cab_fittings(fittings, half_width, floor_half_width, underside):
    """Fit the axle and its mates behind the sill while retaining their axes."""
    outward = max(abs(x) for obj in fittings for x in _world_bounds(obj)[0])
    scale = (half_width - .008 - floor_half_width) / (outward - floor_half_width)
    for obj in fittings:
        low = _world_bounds(obj)[2][0]
        low_taper = max(0.0, underside - low)
        inverse = obj.matrix_world.inverted()
        for vertex in obj.data.vertices:
            point = obj.matrix_world @ vertex.co
            distance = floor_half_width + (abs(point.x) - floor_half_width) * scale
            point.x = math.copysign(distance, point.x)
            if point.z < underside + .03:
                point.z += low_taper * (underside + .03 - point.z) / (underside + .03 - low)
            vertex.co = inverse @ point
        obj.data.update()


def build_boarding_platform(housing, frame, threshold, bumper, hinge_fittings, parent_keep):
    """Replace the short threshold with a full-width aircraft-side floor and boxed sill."""
    pitch = threshold.parent
    sill_x, sill_y, sill_z = _world_bounds(threshold)
    bumper_x, _, bumper_z = _world_bounds(bumper)
    panel_x, panel_y, panel_z = _world_bounds(housing)
    back, front = sill_y[0], sill_y[1] + .32
    level = sill_z[1]
    half_width = max(abs(x) for x in bumper_x)
    matrix = frame.matrix_world.copy()
    matrix.translation.y += .20
    frame.matrix_world = matrix
    bpy.context.view_layer.update()
    # The new beam replaces the old transverse frame bar at floor height.
    # Remove its coplanar top so the full tread renders as one surface.
    bm = bmesh.new()
    bm.from_mesh(frame.data)
    old_bar = [face for face in bm.faces
               if frame.data.materials[face.material_index].name == 'V04_darkmetal'
               and all((matrix @ vertex.co).z <= level + .001 for vertex in face.verts)]
    bmesh.ops.delete(bm, geom=old_bar, context='FACES')
    bm.to_mesh(frame.data)
    bm.free()
    inverse = matrix.inverted()
    # Keep the jamb inner faces while trimming its outside to the deck edge.
    for vertex in frame.data.vertices:
        point = matrix @ vertex.co
        point.x = math.copysign(min(abs(point.x), half_width + .004), point.x)
        vertex.co = inverse @ point
    frame.data.update()
    beam_height = .159
    _recess_cab_fittings(hinge_fittings, half_width, max(abs(x) for x in sill_x), level - beam_height)
    _, frame_y, frame_z = _world_bounds(frame)

    def plate(name, sections, material):
        vertices, faces = [], []
        _loft_section(vertices, faces, sections, True)
        return _closed_mesh(name, vertices, faces, bpy.data.materials[material], parent_keep, pitch)

    # The flat tread meets the cab floor at its hinge. The lower flange
    # returns under the deck and connects to the moving hinge ears.
    beam = ((back - .032, level - .046), (back, level),
            (front - .033, level), (front, level - .033),
            (front, level - .097), (front - .053, level - beam_height),
            (back + .030, level - beam_height), (back - .032, level - .102))
    deck = plate('UAP_BoardingPlatform_Deck', (
        (-half_width, beam), (half_width, beam)), 'V04_aluminium')
    _apply_ribbed_tread(deck, level)

    # A cushioned nose sits just below the walking surface. Only its
    # rubber tip reaches the plane defined by IK_SecondaryHandle.
    nose = ((front - .023, level - .040), (front + .007, level - .014),
            (front + .047, level - .014), (front + .073, level - .035),
            (front + .073, level - .086), (front + .050, level - .111),
            (front - .023, level - .111))
    inset_nose = tuple((y - .055, z) for y, z in nose)
    pad = plate('UAP_BoardingPlatform_AircraftBumper', (
        (-half_width + .001, inset_nose), (-half_width + .078, nose),
        (half_width - .078, nose), (half_width - .001, inset_nose)), 'V04_rubber')

    # Close the roof between the cab and forward-shifted canopy jamb.
    roof = ((panel_y[1] - .040, panel_z[1] - .030),
            (frame_y[0] + .045, frame_z[1] - .086),
            (frame_y[0] + .045, frame_z[1] - .035),
            (panel_y[1] - .040, panel_z[1] + .015))
    cover = plate('UAP_BoardingPlatform_FrameHeader', (
        (panel_x[0], roof), (panel_x[1], roof)), 'V05_roof_white')

    bpy.data.objects.remove(threshold, do_unlink=True)
    bpy.data.objects.remove(bumper, do_unlink=True)
    # Retain the measured lower bellows pivot height above the new deck.
    contact = Vector((0, _world_bounds(pad)[1][1], level))
    return deck, pad, cover, contact, sum(bumper_z) / 2, {
        'depth_to_rubber_nose_m': contact.y - back,
        'structural_depth_m': front - back,
        'width_m': 2 * half_width,
        'beam_height_m': beam_height,
        'travel_with': pitch.name,
        'nose_forward_of_metal_m': contact.y - front,
        'flush_sill_sides': True,
        'tread_rib_pitch_m': .008,
    }


def _outline(half_width, bottom, top):
    """Walk from the left hinge over the rounded roof to the right hinge."""
    radius = SHOULDER_RADIUS
    shoulder = top - radius
    left = [(-half_width, bottom + (shoulder - bottom) * i / 16, -1, 0) for i in range(16)]
    for i in range(9):
        angle = math.pi / 2 * i / 8
        nx, nz = -math.cos(angle), math.sin(angle)
        left.append((-half_width + radius + radius * nx, shoulder + radius * nz, nx, nz))
    flat_half = half_width - radius
    middle = [(-flat_half + 2 * flat_half * i / 16, top, 0, 1) for i in range(1, 16)]
    return left + middle + [(-x, z, -nx, nz) for x, z, nx, nz in reversed(left)]


def _fit_canopy_mount(frame, covers, outline, rear_station, rear_edge, parent_keep):
    """Seat the rigid collar and bodywork inside the curved fabric attachment."""
    def profile(offset):
        return [(x + nx * offset, z + nz * offset) for x, z, nx, nz in outline]

    def axial_loft(sections):
        vertices, faces = [], []
        _loft_section(vertices, faces, sections, True)
        return [(x, y, z) for y, x, z in vertices], faces

    # A continuous, dark clamping ring supports the cloth behind the first fold.
    # Keep the original frame object and its parent, including the sill pivot.
    collar = profile(-.016) + profile(-.056)[::-1]
    vertices, faces = axial_loft(((rear_edge[0] - .030, collar), (rear_edge[1], collar)))
    old_mesh = frame.data
    mesh = bpy.data.meshes.new(old_mesh.name + '_RoundedCollar')
    inverse = frame.matrix_world.inverted()
    mesh.from_pydata([inverse @ Vector(point) for point in vertices], [], faces)
    mesh.materials.append(bpy.data.materials['V04_rubber'])
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)
    bm.free()
    frame.data = mesh
    frame['uap_keep_lod_geometry'] = True
    if not old_mesh.users:
        bpy.data.meshes.remove(old_mesh)

    # Draw the end of the roof header and side returns back under that same
    # round profile. Their cab-side ends retain the original square section.
    def envelope(offset):
        course = profile(offset)
        foot = min(z for _, z in course) - .35
        return course + [(course[-1][0], foot), (course[0][0], foot)]

    back = min(_world_bounds(obj)[1][0] for obj in covers) - .05
    wide, narrow = envelope(.24), envelope(-.018)
    vertices, faces = axial_loft((
        (back, wide), (rear_station - .20, wide),
        (rear_station - .007, narrow), (rear_edge[1] + .05, narrow),
    ))
    cutter = _closed_mesh('UAP_CanopyMountCutter', vertices, faces, None, parent_keep)
    for cover in covers:
        bpy.context.view_layer.objects.active = cover
        fit = cover.modifiers.new('Round canopy collar clearance', 'BOOLEAN')
        fit.operation = 'INTERSECT'
        fit.solver = 'EXACT'
        fit.object = cutter
        bpy.ops.object.modifier_apply(modifier=fit.name)
        if not cover.data.polygons:
            raise RuntimeError('Canopy collar trim removed ' + cover.name)
    bpy.data.objects.remove(cutter, do_unlink=True)


def _hinge_weights(x, z, nx, nz, half_width, bottom, top):
    if nz < 0.9999:
        side = 'Left' if nx < 0 else 'Right'
        height = (z - bottom) / (top - bottom)
        bend = max(0.0, min(1.0, (height - 0.40) / 0.22))
        crown = max(0.0, min(1.0, (height - 0.69) / 0.23))
        return {f'Hood_{side}_Deployment': 1 - bend, f'Hood_{side}_Bend': bend * (1 - crown),
                f'Hood_{side}_Crown': bend * crown}
    across = (x + half_width - SHOULDER_RADIUS) / (2 * (half_width - SHOULDER_RADIUS))
    if across < 0.25:
        return {'Hood_Left_Crown': 1 - across * 4, 'Hood_Left_Roof_Crown': across * 4}
    if across > 0.75:
        return {'Hood_Right_Crown': (across - 0.75) * 4, 'Hood_Right_Roof_Crown': (1 - across) * 4}
    blend = (across - 0.25) * 2
    return {'Hood_Left_Roof_Crown': 1 - blend, 'Hood_Right_Roof_Crown': blend}


def _skinned_mesh(name, arm, vertices, faces, weights, material):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(material)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = arm
    groups = {bone.name: obj.vertex_groups.new(name=bone.name) for bone in arm.data.bones}
    for i, row in enumerate(weights):
        for name, weight in row.items():
            if weight > 1e-6:
                groups[name].add([i], weight, 'REPLACE')
    skin = obj.modifiers.new('Hood armature', 'ARMATURE')
    skin.object = arm
    return obj


def _mounting_hinges(arm, to_arm, deck_half_width, pivot, height):
    vertices, faces = [], []
    for side in (-1, 1):
        # Mount the lower pin directly over the beam, within its side plane.
        x0, x1 = sorted((side * (deck_half_width - .063), side * (deck_half_width - .010)))
        y0, y1 = pivot - .065, pivot + .020
        z0, z1 = height - .080, height + .016
        first = len(vertices)
        vertices.extend(to_arm @ Vector(p) for p in (
            (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
            (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)))
        faces.extend(tuple(first + i for i in face) for face in (
            (0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)))
        first = len(vertices)
        count = 12
        for x in (x0, x1):
            vertices.extend(to_arm @ Vector((x, pivot + .022 * math.cos(math.tau * i / count),
                                            height + .022 * math.sin(math.tau * i / count))) for i in range(count))
        faces.extend((first + i, first + (i + 1) % count, first + count + (i + 1) % count, first + count + i)
                     for i in range(count))
        faces.append(tuple(first + i for i in reversed(range(count))))
        faces.append(tuple(first + count + i for i in range(count)))
    mesh = bpy.data.meshes.new('UAP_HoodSillHinges')
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(bpy.data.materials['V04_aluminium'])
    mesh.update()
    obj = bpy.data.objects.new(mesh.name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = arm


def configure_cab_glass(material):
    """Use a light neutral tint and real transmission on the cab sight glass."""
    material.use_nodes = True
    material.diffuse_color = (.64, .78, .83, 1)
    finish = next(node for node in material.node_tree.nodes if node.type == 'BSDF_PRINCIPLED')
    finish.inputs['Base Color'].default_value = material.diffuse_color
    finish.inputs['Roughness'].default_value = .11
    finish.inputs['Metallic'].default_value = 0
    finish.inputs['IOR'].default_value = 1.47
    finish.inputs['Transmission Weight'].default_value = 1
    finish.inputs['Alpha'].default_value = 1
    material.surface_render_method = 'DITHERED'
    material.use_raytrace_refraction = True


def build_platform_sides(housing, frame, deck, parent_keep):
    """Recess the operator's sight windows into the cab and close the sill sides."""
    panel_x, panel_y, panel_z = _world_bounds(housing)
    _, _, sill_z = _world_bounds(deck)
    _, frame_y, frame_z = _world_bounds(frame)
    station = panel_y[1] - 0.205
    centers = ((station, panel_z[0] + 0.54), (station, panel_z[0] + 1.40))
    width, height, radius = 0.232, 0.59, 0.041

    def outline(center, inset=0.0):
        hy, hz, r = width / 2 - inset, height / 2 - inset, radius - inset
        y, z = center
        points = []
        for i, (sy, sz) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
            for j in range(5):
                angle = math.pi / 2 * (i + j / 4)
                points.append((y + sy * (hy - r) + r * math.cos(angle),
                               z + sz * (hz - r) + r * math.sin(angle)))
        return points

    # The original housing already has two apertures in the positive-X wall.
    # Keep their matching frames and cut only the opposite, unglazed wall.
    wall = panel_x[0]
    cut_points, cut_faces = [], []
    for center in centers:
        points = outline(center)
        _loft_section(cut_points, cut_faces, ((wall - .08, points), (0, points)), True)
    cutter = _closed_mesh('UAP_PlatformWindowCut', cut_points, cut_faces, None, parent_keep)
    inner_returns = bpy.data.objects['V05D_Cab_Bridge_J19_A__details_door_side_returns']
    for shell in (housing, inner_returns):
        bpy.context.view_layer.objects.active = shell
        cut = shell.modifiers.new('Recessed side window openings', 'BOOLEAN')
        cut.operation = 'DIFFERENCE'
        cut.solver = 'EXACT'
        cut.object = cutter
        shell.modifiers.move(len(shell.modifiers) - 1, 0)
        bpy.ops.object.modifier_apply(modifier=cut.name)
    bpy.data.objects.remove(cutter, do_unlink=True)

    glass = bpy.data.materials.new('UAP_Operator_Window_Tinted_Glass')
    configure_cab_glass(glass)
    frame_points, frame_faces, glass_points, glass_faces = [], [], [], []
    for center in centers:
        edge, inner = outline(center), outline(center, .020)
        _loft_section(frame_points, frame_faces, (
            (wall - .002, edge), (wall + .038, edge), (wall + .038, inner), (wall + .016, inner)), False)
        _loft_section(glass_points, glass_faces, ((wall + .025, inner), (wall + .033, inner)), True)
    frames = _closed_mesh('UAP_Platform_InspectionWindowGaskets', frame_points, frame_faces,
                          bpy.data.materials['V04_rubber'], parent_keep, housing.parent)
    glazing = _closed_mesh('UAP_Platform_InspectionWindowGlass', glass_points, glass_faces,
                           glass, parent_keep, housing.parent)

    # A metal return closes the exposed strip between the window housing and
    # the rear bellows frame. It overlaps the housing on the outboard sides.
    return_points, return_faces = [], []
    return_profile = ((panel_y[1] - .024, sill_z[1] - .008),
                      (frame_y[0] + .044, sill_z[1] - .008),
                      (frame_y[0] + .044, frame_z[1] - .074),
                      (panel_y[1] - .024, panel_z[1] - .030))
    for sign, wall in ((-1, panel_x[0]), (1, panel_x[1])):
        _loft_section(return_points, return_faces,
                      ((wall - sign * .048, return_profile), (wall + sign * .004, return_profile)), True)
    returns = _closed_mesh('UAP_Platform_BellowsMountReturns', return_points, return_faces,
                           housing.data.materials[housing.data.polygons[0].material_index], parent_keep, deck.parent)

    bpy.context.view_layer.update()
    inv = housing.matrix_world.inverted()
    inner_inv = inner_returns.matrix_world.inverted()
    wall = panel_x[0]
    direction = inv.to_3x3() @ Vector((1, 0, 0))
    inner_direction = inner_inv.to_3x3() @ Vector((1, 0, 0))
    for y, z in centers:
        opening = Vector((wall - .015, y, z))
        adjacent_sheet = inv @ Vector((wall - .015, y + width * .63, z))
        if housing.ray_cast(inv @ opening, direction, distance=.10)[0]:
            raise RuntimeError('Cab side window did not cut through the housing')
        if inner_returns.ray_cast(inner_inv @ opening, inner_direction, distance=.40)[0]:
            raise RuntimeError('Cab side window is blocked by the inner door return')
        if not housing.ray_cast(adjacent_sheet, direction, distance=.10)[0]:
            raise RuntimeError('Mounting sheet was lost beside the cab side window')
    return (frames, glazing, returns), {
        'recessed_side_windows': 2, 'opposite_authored_windows_retained': 2, 'glazing_recess_m': 0.025,
        'window_openings_through_inner_returns': True,
        'side_returns_close_to_bellows_mount': True}


def build_canopy(pitch, frame, covers, contact, bottom, deck_half_width, original_seals, parent_keep):
    """Build the canopy on measured cab interfaces and bake six independent clips."""
    _, rear_y, _ = _world_bounds(frame)
    side_x, _, side_z = _world_bounds(original_seals[0])
    half_width = abs(sum(side_x) / 2)
    top = side_z[1] - 0.022
    rear_station = rear_y[0] - 0.035
    hinge_station = contact.y - 0.075
    frame_depth = hinge_station - rear_station
    if not 0.12 < frame_depth < 0.35 or not 2.3 < top - bottom < 3.0:
        raise RuntimeError('Canopy attachment geometry is outside the J19 profile')

    outline = _outline(half_width, bottom, top)
    _fit_canopy_mount(frame, covers, outline, rear_station, rear_y, parent_keep)

    data = bpy.data.armatures.new('UAP_HoodSkin')
    arm = bpy.data.objects.new('UAP_HoodRig', data)
    bpy.context.scene.collection.objects.link(arm)
    arm.matrix_world = pitch.matrix_world.copy()
    parent_keep(arm, pitch)
    to_arm = arm.matrix_world.inverted()
    to_arm_vector = to_arm.to_3x3()
    bpy.ops.object.select_all(action='DESELECT')
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')

    def bone(name, point, parent=None):
        result = data.edit_bones.new(name)
        result.head = to_arm @ Vector(point)
        result.tail = to_arm @ (Vector(point) + Vector((0, 0, 0.2)))
        if parent is not None:
            result.parent = parent
        return result

    anchor = bone('Hood_FrameAnchor', (0, rear_station, bottom))
    # Six independent, linear MSFS clips. Auxiliary joints only have a
    # single writer, so a partial bend never overwrites a deployment key.
    drivers = {key: {} for key in ANIMATIONS}

    def slide(channel, name, origin, parent, direction):
        drivers[channel][name] = Vector(direction)
        return bone(name, origin, parent)

    for side, sign in (('Left', -1), ('Right', 1)):
        root = 'Hood_' + side + '_'
        x = sign * half_width
        tip = (x, hinge_station, top)
        # The two roof sliders precede their copy of the articulation.
        # Thus even on an inclined crown, vertical stays vertical in the
        # cab and horizontal stays parallel to the boarding platform.
        up = slide('Top_Vertical', root+'Top_Vertical', tip, anchor, (0, 0, TOP_TRAVEL['Vertical']))
        fore = slide('Top_Horizontal', root+'Top_Horizontal', tip, up, (0, TOP_TRAVEL['Horizontal'], 0))
        for prefix, parent in (('', anchor), ('Roof_', fore)):
            for label, fraction, angle in (('Deployment', 0, DEPLOYMENT_DEGREES),
                                           ('Bend', .53, BEND_DEGREES),
                                           ('Crown', .75, CROWN_BEND_DEGREES)):
                point = (x, hinge_station, bottom + fraction * (top - bottom))
                name = root + prefix + label
                channel = side + ('_Deployment' if label == 'Deployment' else '_Bend')
                parent = bone(name, point, parent)
                drivers[channel][name] = angle
                if not prefix or label == 'Crown':
                    # The back of the pad remains attached to the bow. Only
                    # the forward-facing foam flattens as the bow articulates.
                    slide(channel, name+'_Foam', point, parent, (0, -PAD_CRUSH, 0))
        # Travel of each pleat crest is apportioned between the two
        # actuators, both expressed in the stationary collar frame.
        for axis, direction in (('Side', Vector((-sign, 0, 0))), ('Roof', Vector((0, 0, -1)))):
            stem = root + axis + '_Tension'
            pull = slide(side+'_Deployment', stem+'_Base', tip, anchor, direction * (.60 * PLEAT_DRIVER))
            slide(side+'_Bend', stem, tip, pull, direction * (.40 * PLEAT_DRIVER))
    bpy.ops.object.mode_set(mode='OBJECT')

    front_weights = [_hinge_weights(*point, half_width, bottom, top) for point in outline]
    vertices, weights, faces = [], [], []
    folds = FOLDS
    samples = (0.0, .25, .5, .75)
    sections = [(fold + sample) / folds for fold in range(folds) for sample in samples] + [1.0]
    for index, depth in enumerate(sections):
        fold_profile = math.sin(math.pi * folds * depth) ** 2
        for (x, z, nx, nz), row in zip(outline, front_weights):
            # The folds deepen toward the roof, where the hinged frame travels furthest.
            height = (z - bottom) / (top - bottom)
            # Allocate longer pleats over the high-travel crown. A V fold
            # with two 109 mm legs has enough reserve for the top stroke.
            ridge = (.025 + .083 * height**1.65) * fold_profile
            # The rear cloth laps over the narrow jamb. The lower hem meets
            # the floor below its higher hinge axis.
            lap = .013 * max(0.0, min(1.0, (.65 - depth) / .17))
            hem = .057 * max(0.0, 1 - (z - bottom) / .18)
            point = (x + nx * (ridge + lap), rear_station + frame_depth * depth, z + nz * ridge - hem)
            vertices.append(to_arm @ Vector(point))
            skin = {name: weight * depth for name, weight in row.items() if weight > 1.e-6}
            # Share a small part of the fixed collar weight with two
            # inward-moving tension targets. Work on the crests alone,
            # leaving valleys, the rear hem and the seal seam unchanged.
            takeup = min((1-depth)/(abs(nx)+nz), fold_profile * height**1.8 * PLEAT_TAKEUP / PLEAT_DRIVER)
            side = 'Left' if x < 0 else 'Right'
            if nz < .9999:
                skin['Hood_'+side+'_Side_Tension'] = takeup * abs(nx)
                skin['Hood_'+side+'_Roof_Tension'] = takeup * nz
            else:
                # One pull target leaves room for both bows and the collar.
                skin['Hood_'+side+'_Roof_Tension'] = takeup
            skin['Hood_FrameAnchor'] = 1 - sum(skin.values())
            if min(skin.values()) < -1.e-6 or sum(w > 1.e-6 for w in skin.values()) > 4:
                raise ValueError('Hood must fit four normalized glTF skin weights')
            weights.append(skin)
        if index:
            offset = (index - 1) * len(outline)
            faces.extend((offset + i, offset + i + 1, offset + i + len(outline) + 1, offset + i + len(outline))
                         for i in range(len(outline) - 1))
    fabric = bpy.data.materials.new('UAP_Canopy_Coated_Fabric')
    fabric.use_nodes = True
    fabric.diffuse_color = (.037, .041, .043, 1)
    finish = fabric.node_tree.nodes.get('Principled BSDF')
    finish.inputs['Base Color'].default_value = fabric.diffuse_color
    finish.inputs['Roughness'].default_value = .82
    bellows = _skinned_mesh('UAP_HoodBellows', arm, vertices, faces, weights, fabric)
    _coat_bellows(bellows, fabric, len(outline))
    for poly in bellows.data.polygons:
        poly.use_smooth = True

    # The soft U-shaped contact pad covers the forward edges of the fabric.
    vertices, weights, faces = [], [], []
    pad_segments = PAD_SEGMENTS
    for (x, z, nx, nz), row in zip(outline, front_weights):
        for segment in range(pad_segments):
            angle = math.tau * segment / pad_segments
            normal = 0.035 * math.cos(angle)
            forward = PAD_DEPTH * math.sin(angle)
            vertices.append(to_arm @ Vector((x + nx * normal, hinge_station + forward, z + nz * normal)))
            crush = max(0, math.sin(angle)) ** 2
            skin = {name: w*(1-crush) for name,w in row.items()}
            skin.update({name+'_Foam': w*crush for name,w in row.items()})
            weights.append(skin)
    for i in range(len(outline) - 1):
        current, following = i * pad_segments, (i + 1) * pad_segments
        for j in range(pad_segments):
            k = (j + 1) % pad_segments
            faces.append((current + j, following + j, following + k, current + k))
    faces.append(tuple(reversed(range(pad_segments))))
    faces.append(tuple(range(len(vertices) - pad_segments, len(vertices))))
    seal = _skinned_mesh('UAP_HoodFrontSeal', arm, vertices, faces, weights, bpy.data.materials['V04_rubber'])
    for poly in seal.data.polygons:
        poly.use_smooth = len(poly.vertices) == 4
    _mounting_hinges(arm, to_arm, deck_half_width, hinge_station, bottom)

    for obj in original_seals:
        bpy.data.objects.remove(obj, do_unlink=True)

    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    arm.animation_data_create()
    for label in ANIMATIONS:
        motion = label.rsplit('_', 1)[1]
        duration = {'Deployment': DEPLOYMENT_SECONDS, 'Bend': BEND_SECONDS}.get(motion, TOP_FULL_TRAVEL_SECONDS)
        frame_count = 2 * round(duration * fps / 2)
        action = bpy.data.actions.new(f'UAP_Hood_{label}')
        arm.animation_data.action = action
        for name, driver in drivers[label].items():
            control = arm.pose.bones[name]
            direction = control.bone.matrix_local.to_3x3().inverted() @ to_arm_vector
            control.rotation_mode = 'QUATERNION'
            for frame, phase in ((0, 0), (frame_count // 2, 0.5), (frame_count, 1)):
                if isinstance(driver, Vector):
                    amount = 2 * phase - 1 if motion in TOP_TRAVEL else phase
                    control.location = direction @ (driver * amount)
                    control.keyframe_insert(data_path='location', frame=frame, group=name)
                else:
                    angle = driver
                    control.rotation_quaternion = Quaternion(direction @ Vector((-1, 0, 0)), math.radians(angle * phase))
                    control.keyframe_insert(data_path='rotation_quaternion', frame=frame, group=name)
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for point in curve.keyframe_points:
                            point.interpolation = 'LINEAR'
        track = arm.animation_data.nla_tracks.new()
        track.name = action.name
        track.strips.new(action.name, 0, action)
        track.mute = True
    arm.animation_data.action = None
    for control in arm.pose.bones:
        control.matrix_basis = Matrix.Identity(4)

    return arm, (bellows, seal), {
        'shape': 'sill-hinged front frame, continuous U-shaped fabric and padded leading edge',
        'parked_axial_depth_m': frame_depth + PAD_DEPTH,
        'seal_free_depth_m': 2 * PAD_DEPTH,
        'seal_max_face_deflection_m': PAD_CRUSH,
        'pleat_target_relaxation_m': PLEAT_TAKEUP,
        'contact_model': 'stroke-driven compliance, not aircraft mesh collision or force feedback',
        'control_ranges': {
            label: {name: (('translation', value.length * (2 if label.startswith('Top_') else 1))
                           if isinstance(value, Vector) else ('rotation', value))
                    for name, value in specs.items()} for label, specs in drivers.items()
        },
        'deployment_angle_deg': DEPLOYMENT_DEGREES,
        'bend_angle_deg': BEND_DEGREES,
        'crown_bend_angle_deg': CROWN_BEND_DEGREES,
        'neutral_top_deployment_travel_m': (top - bottom) * math.sin(math.radians(DEPLOYMENT_DEGREES)),
        'deployment_full_travel_s': DEPLOYMENT_SECONDS,
        'bend_full_travel_s': BEND_SECONDS,
        'top_full_travel_s': TOP_FULL_TRAVEL_SECONDS,
        'folds': folds,
        'shoulder_radius_m': SHOULDER_RADIUS,
        'parked_clear_opening_m': [2 * (half_width - .035), top - .035 - contact.z],
        'profile': 'sill_hinged_bellows_v7',
    }
