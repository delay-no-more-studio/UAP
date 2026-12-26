"""Lengthen the J19's three nested shells for airports with long-travel bridges."""
import math

import bpy
from mathutils import Matrix, Vector


# CIMC-TianDa model TD-LS-Y-D-B-3-45.7/22.7-P (AG21-061).
MIN_SILL_REACH = 22.7
MAX_SILL_REACH = 45.7
LONG_GUIDE_OVERLAP = 1.20
LONG_PARKED_GRADE = -0.04
GRADE_ORIGIN = 1.9

PCA_MOUNT_PARTS = (
    'V05_Equipment_Bridge_J19_A',
    'V05_PCA_CloseDetails_Bridge_J19_A',
    'Ref_PCA_CIMC_Official_Vector',
    'Ref_PCA_SideLouverPanels',
    'Ref_PCA_FlatSuspensionPlates',
    'Ref_PCA_ThinMountEars',
    'Ref_PCA_PlateFasteners',
    'Ref_Rail_PCA_Mount_Transverse_Channels',
    'Ref_PCA_Hose_White_U_Saddles',
    'Ref_PCA_Hose_Dark_Retaining_Straps',
)
PCA_DUCT_PARTS = (
    'Ref_PCA_Trolley_Yellow_Delivery_Duct_And_Continuous_Wound_Hose',
    'Ref_PCA_Trolley_Black_Ribbing_And_Clamping_Bands',
    'Ref_PCA_Trolley_Measured_PCA_End_Flange_And_Hose_Couplers',
)


def mesh_components(obj, points):
    links = [[] for _ in points]
    for edge in obj.data.edges:
        a, b = edge.vertices
        links[a].append(b)
        links[b].append(a)
    unseen = set(range(len(points)))
    while unseen:
        i = unseen.pop()
        island = [i]
        for index in island:
            adjacent = unseen.intersection(links[index])
            unseen.difference_update(adjacent)
            island.extend(adjacent)
        yield island


def _mapped_point(point, distance, old_grade, new_grade):
    new_station = point.y + distance
    return Vector((point.x, new_station,
                   point.z + distance * old_grade + (new_grade - old_grade) * (new_station - GRADE_ORIGIN)))


def _remap_shell(obj, cut, preceding, added, bay_pitch, old_grade, grade, reverse_bays=False):
    world = obj.matrix_world
    inverse = world.inverted()
    points = [world @ vertex.co for vertex in obj.data.vertices]
    for island in mesh_components(obj, points):
        lo = min(points[i].y for i in island)
        hi = max(points[i].y for i in island)
        # Continuous rails and skins get a longer span. Local brackets,
        # end fittings and transverse profiles move as complete components.
        longitudinal = hi - lo > 1.5 * bay_pitch
        # With an odd number of new bays the downstream diagonals change
        # handedness. Turn the rectangular members 180 degrees in plan in
        # the levelled frame, preserving winding and their local section.
        if reverse_bays and lo > cut:
            x_center = sum(points[i].x for i in island) / len(island)
            for i in island:
                p = points[i]
                p.x = 2*x_center - p.x
                p.z += (lo + hi - 2*p.y) * old_grade
                p.y = lo + hi - p.y
        for i in island:
            station = points[i].y if longitudinal else (lo + hi) / 2
            distance = preceding + (added if station > cut else 0.0)
            obj.data.vertices[i].co = inverse @ _mapped_point(points[i], distance, old_grade, grade)
    obj.data.update()


def _add_panes(obj, records, cut, preceding, added, old_grade, grade):
    world = obj.matrix_world
    inverse = world.inverted()
    source = obj.data
    points = [world @ vertex.co for vertex in source.vertices]
    polygons = list(source.polygons)
    output_points = [None] * len(points)
    output_faces = [tuple(polygon.vertices) for polygon in polygons]
    face_sources = list(range(len(polygons)))
    intervals = []
    seeds = {}
    for side in (-1, 1):
        side_panes = [pane for pane in records if pane['side'] == side]
        seeds[side] = min(side_panes, key=lambda pane: abs(pane['y1'] - cut))
    faces_by_vertex = [[] for _ in points]
    for face in polygons:
        faces_by_vertex[face.vertices[0]].append(face)
    replicated_seams = 0
    for island in mesh_components(obj, points):
        side = 1 if points[island[0]].x > 0 else -1
        lo = min(points[i].y for i in island)
        hi = max(points[i].y for i in island)
        # Glass and the single EPDM seam between panes are separate mesh
        # islands. Pin the seam at the cut to the far end of the insertion.
        # Previously it drifted to either end by floating-point rounding,
        # leaving the inserted panes without their black seals.
        is_seam = (abs((lo + hi) / 2 - cut) < .0002 and hi - lo < .004
                   and any('Gasket' in source.materials[f.material_index].name
                           for i in island for f in faces_by_vertex[i]))
        distance = preceding + (added if is_seam or (lo + hi) / 2 > cut else 0.0)
        for i in island:
            output_points[i] = inverse @ _mapped_point(points[i], distance, old_grade, grade)
        seed = seeds[side]
        if not is_seam and (abs(lo - seed['y0']) > .005 or abs(hi - seed['y1']) > .005):
            continue
        pitch = seed['y1'] - seed['y0'] + .002
        count = max(1, round(added / pitch))
        bay = added / count
        for number in range(count):
            station0 = cut + preceding + number * bay
            y0 = station0 - .001 if is_seam else station0 + .001
            y1 = station0 + .001 if is_seam else station0 + bay - .001
            indices = {}
            for i in island:
                point = points[i]
                station = y0 + (point.y - lo) / (hi - lo) * (y1 - y0)
                indices[i] = len(output_points)
                output_points.append(inverse @ _mapped_point(point, station - point.y, old_grade, grade))
            for i in island:
                for face in faces_by_vertex[i]:
                    output_faces.append(tuple(indices[j] for j in face.vertices))
                    face_sources.append(face.index)
            if is_seam:
                replicated_seams += 1
            else:
                intervals.append((side, y0, y1))
    if not intervals or len(intervals) % 2 or replicated_seams != len(intervals):
        raise RuntimeError(f'Could not repeat complete left and right glass bays in {obj.name}')
    mesh = bpy.data.meshes.new(source.name + '_LongTravel')
    mesh.from_pydata(output_points, [], output_faces)
    for material in source.materials:
        mesh.materials.append(material)
    for face, i in zip(mesh.polygons, face_sources):
        face.material_index = polygons[i].material_index
    for layer in source.uv_layers:
        dest = mesh.uv_layers.new(name=layer.name)
        for face, i in zip(mesh.polygons, face_sources):
            for new_loop, old_loop in zip(face.loop_indices, polygons[i].loop_indices):
                dest.data[new_loop].uv = layer.data[old_loop].uv
    mesh.update()
    obj.data = mesh
    return intervals


def _add_roof_seams(number, control, start, length, make_detail_object):
    roof = bpy.data.objects[f'UAP_Roof_Stage{number}']
    world = roof.matrix_world
    inverse = world.inverted()
    rays = inverse.to_3x3() @ Vector((0, 0, -1))
    half_width = max(abs((world @ vertex.co).x) for vertex in roof.data.vertices) - .055
    positions, faces = [], []
    count = round(length / .40)
    for i in range(count):
        y = start + length * (i + .5) / count
        corners = []
        for x, offset in ((-half_width, -.014), (half_width, -.014), (half_width, .014), (-half_width, .014)):
            hit, local, _, _ = roof.ray_cast(inverse @ Vector((x, y + offset, 20)), rays)
            if not hit:
                raise RuntimeError(f'Added roof bay is open at stage {number}, station {y:.2f}')
            corners.append(world @ local)
        off = len(positions)
        positions.extend(point + Vector((0, 0, z)) for z in (-.002, .012) for point in corners)
        faces.extend(tuple(off + j for j in face) for face in
                     ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)))
    return make_detail_object(f'UAP_AddedRoofSeams_Stage{number}', positions, faces, roof.data.materials[0], control)


def _fit_pca_mount(stage, old_grade, grade):
    """Fit the rigid under-tunnel assembly to the new rail grade at its own station."""
    parts = [bpy.data.objects.get(name) for name in PCA_MOUNT_PARTS]
    duct = [bpy.data.objects.get(name) for name in PCA_DUCT_PARTS]
    reel_frame = bpy.data.objects.get('Ref_PCA_Trolley_Open_Frame_Four_Casters_White_Upstands')
    if not reel_frame or not all(obj is not None and obj.parent == stage for obj in parts + duct):
        return None

    channels = bpy.data.objects['Ref_Rail_PCA_Mount_Transverse_Channels']
    beam_center = sum((channels.matrix_world @ Vector(p) for p in channels.bound_box), Vector()) / 8
    front_station = bpy.data.objects['UAP_MainEnd'].matrix_world.translation.y
    rise = (grade - old_grade) * (beam_center.y - front_station)
    change = math.atan(grade) - math.atan(old_grade)
    correction = (Matrix.Translation(beam_center + Vector((0, 0, rise)))
                  @ Matrix.Rotation(change, 4, 'X') @ Matrix.Translation(-beam_center))
    for obj in parts:
        obj.matrix_world = correction @ obj.matrix_world

    # The port and the brackets are rigid. Blend the shift through the hanging
    # span and leave the entire wound hose and reel connection in place.
    apron = min((reel_frame.matrix_world @ v.co).z for v in reel_frame.data.vertices)
    low = apron + 1.70
    couplers = duct[-1]
    high = min((couplers.matrix_world @ v.co).z for v in couplers.data.vertices
               if (couplers.matrix_world @ v.co).z > apron + 3.0)
    for obj in duct:
        world = obj.matrix_world
        inverse = world.inverted()
        for vertex in obj.data.vertices:
            point = world @ vertex.co
            weight = min(1.0, max(0.0, (point.z - low) / (high - low)))
            vertex.co = inverse @ point.lerp(correction @ point, weight * weight * (3 - 2 * weight))
        obj.data.update()
    bpy.context.view_layer.update()
    return {'parent': stage.name, 'rotation_adjustment_deg': math.degrees(change),
            'mount_center_vertical_adjustment_m': rise, 'assembly': list(PCA_MOUNT_PARTS)}


def extend_tunnels(controls, glazing, pane_data, spans, old_grade, extra, append_beam,
                   make_detail_object, pane_records, aluminium, grade):
    """Insert bays and extend the guide/skin profiles, preserving the cab and chassis."""
    added = extra / len(controls)
    rigid_worlds = {}
    shell_worlds = {}
    stage_report = []
    for number, control in enumerate(controls, 1):
        preceding = (number - 1) * added
        panes = [pane for pane in pane_data[number] if pane['side'] == 1]
        cut = (panes[2]['y1'] + panes[3]['y0']) / 2
        bay_pitch = panes[3]['y0'] - panes[2]['y0']
        glass = glazing[number]
        intervals = _add_panes(glass, pane_data[number], cut, preceding, added, old_grade, grade)
        shell_worlds[glass] = glass.matrix_world.copy()
        prefix = f'Ref_Rail_Stage_{number:02d}_'
        continuous = {f'UAP_Bridge_stage{number}', f'UAP_Roof_Stage{number}',
                      f'UAP_WindowFrame_Stage{number}'}
        for child in control.children:
            if child == glass or child in controls or child.name in ('UAP_TunnelIncline', 'UAP_Bridge_terminal_deck'):
                continue
            world = child.matrix_world.copy()
            # Authored J19 trusses and generated fallback trusses both span
            # the cut. Shifting their entire mesh as a single attachment
            # would put two braces in inserted bays and leave others empty.
            truss = child.name.startswith(('UAP_SecondaryTruss_', 'UAP_GlassBayTrusses_'))
            if child.name in continuous or child.name.startswith(prefix) or truss:
                _remap_shell(child, cut, preceding, added, bay_pitch, old_grade, grade,
                             reverse_bays=truss and (len(intervals)//2) % 2 == 1)
                shell_worlds[child] = world
                continue
            if number == 3:
                # All cab, wheels, stair and PCA attachments share one forward
                # datum so the factory connections keep their mating positions.
                anchor = bpy.data.objects['UAP_MainEnd'].matrix_world.translation.copy()
                distance = preceding + added
            elif child.type == 'MESH':
                anchor = sum((world @ Vector(corner) for corner in child.bound_box), Vector()) / 8
                distance = preceding + (added if anchor.y > cut else 0.0)
            else:
                anchor = world.translation.copy()
                distance = preceding + (added if anchor.y > cut else 0.0)
            world.translation += _mapped_point(anchor, distance, old_grade, grade) - anchor
            rigid_worlds[child] = world

        records = pane_records(glass)
        vertices, faces = [], []
        for side, lo, hi in intervals:
            pane = next(p for p in records if p['side'] == side and abs(p['y0'] - lo) < .0001)
            index = sum(p['side'] == side and p['y0'] < pane['y0'] for p in records)
            x = (pane['x0'] + pane['x1']) / 2 - side * .045
            bottom = (x, lo + .09, pane['bottom0'] + .12)
            top = (x, hi - .09, pane['top1'] - .12)
            if index % 2:
                bottom = (x, hi - .09, pane['bottom1'] + .12)
                top = (x, lo + .09, pane['top0'] - .12)
            append_beam(vertices, faces, bottom, top, .036, .036)
            append_beam(vertices, faces, (x, lo - .001, pane['bottom0']),
                        (x, lo - .001, pane['top0']), .022, .023)
        detail = make_detail_object(f'UAP_AddedTunnelBays_Stage{number}', vertices, faces, aluminium, control)
        detail['uap_keep_lod_geometry'] = True
        shell_worlds[detail] = detail.matrix_world.copy()
        roof_seams = _add_roof_seams(number, control, cut + preceding, added, make_detail_object)
        shell_worlds[roof_seams] = roof_seams.matrix_world.copy()
        spans[number - 1] = (min(p['y0'] for p in records), max(p['y1'] for p in records))
        stage_report.append({'stage': number, 'added_length_m': added, 'glass_bays_added_per_side': len(intervals)//2,
                             'seals_added_per_side': len(intervals)//2,
                             'length_m': spans[number - 1][1] - spans[number - 1][0]})

    control_worlds = {control: control.matrix_world.copy() for control in controls}
    for number, control in enumerate(controls[1:], 1):
        world = control_worlds[control]
        world.translation = _mapped_point(world.translation, number * added, old_grade, grade)
        control.matrix_world = world
        bpy.context.view_layer.update()
    for obj, world in {**shell_worlds, **rigid_worlds}.items():
        obj.matrix_world = world
    bpy.context.view_layer.update()
    pca_mount = _fit_pca_mount(controls[-1], old_grade, grade)
    return {'reference_model': 'CIMC-TianDa TD-LS-Y-D-B-3-45.7/22.7-P (AG21-061)',
            'reference_stowed_sill_reach_m': MIN_SILL_REACH,
            'reference_extended_sill_reach_m': MAX_SILL_REACH, 'sections': stage_report,
            'rail_grade_degrees': math.degrees(math.atan(grade)), 'pca_mount': pca_mount}
