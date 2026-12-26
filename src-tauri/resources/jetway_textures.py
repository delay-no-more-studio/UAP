"""Bake the inner wires of the two static underfloor ventilation grilles.

Each wire in the J19 asset is a 112-station torus with six section samples.
The 14 inner loops of each guard form a shallow cone at constant pitch. Fit
that cone from the authored vertices and map a repeating wire cross section
onto it. Keep the thicker perimeter, spokes, fan blades and hardware in 3D.
"""
import bmesh
import bpy
import numpy as np


SOURCE = 'V05_PCA_CloseDetails_Bridge_J19_A'
GUARDS = 'UAP_Underfloor_Grilles'
STATIONS = 112
RINGS = 14
TOLERANCE = 1.e-5  # metres


def _find_wires(bm, slot):
    """Yield only unmodified, all-quad aluminium torus components."""
    for seed in bm.verts:
        if seed.tag:
            continue
        group = []
        pending = [seed]
        seed.tag = True
        while pending:
            v = pending.pop()
            group.append(v)
            for edge in v.link_edges:
                other = edge.other_vert(v)
                if not other.tag:
                    other.tag = True
                    pending.append(other)
        if len(group) != 6 * STATIONS:
            continue
        faces = {face for v in group for face in v.link_faces}
        if len(faces) != len(group) or any(len(face.verts) != 4 or face.material_index != slot
                                          for face in faces):
            continue
        xyz = np.array([tuple(v.co) for v in sorted(group, key=lambda v: v.index)])
        # The authored order is angle, then hexagonal cross-section.
        sections = xyz.reshape(STATIONS, 6, 3)
        path = sections.mean(axis=1)
        radius = np.linalg.norm(path - path.mean(axis=0), axis=1).mean()
        wire = np.linalg.norm(sections - path[:, None, :], axis=2)
        if np.max(np.abs(wire - .0021)) <= TOLERANCE:
            yield radius, path, group, wire.mean()


def _fit_pair(wires):
    """Reject a customised or re-ordered guard instead of flattening it."""
    if len(wires) != 2 * RINGS:
        return None
    sides = sorted(wires, key=lambda w: w[1][:, 0].mean())
    cones = []
    for side in (sides[:RINGS], sides[RINGS:]):
        ordered = sorted(side, key=lambda w: w[0])
        radii = np.array([w[0] for w in ordered])
        paths = np.array([w[1] for w in ordered])
        pitch = (radii[-1] - radii[0]) / (RINGS - 1)
        step = (paths[-1] - paths[0]) / (RINGS - 1)
        fitted = paths[0] + np.arange(RINGS)[:, None, None] * step
        ring_radii = np.linalg.norm(paths - paths.mean(axis=1, keepdims=True), axis=2)
        if (abs(radii[0] - .049) > TOLERANCE or abs(radii[-1] - .464) > TOLERANCE
                or np.max(np.abs(fitted - paths)) > TOLERANCE
                or np.max(np.abs(ring_radii - radii[:, None])) > TOLERANCE):
            return None
        # Extend the carrier just into the transparent gaps on both edges.
        cones.append((paths[0] - .25 * step, paths[-1] + .25 * step))
    return cones, pitch, float(np.mean([w[3] for w in wires]))


def _texture(mat, name, pixels, data, xy):
    h, w, _ = pixels.shape
    image = bpy.data.images.new(name, width=w, height=h, alpha=True)
    image.colorspace_settings.name = 'Non-Color' if data else 'sRGB'
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    image.pack()
    node = mat.node_tree.nodes.new('ShaderNodeTexImage')
    node.image = image
    node.extension = 'REPEAT'
    node.location = xy
    return node


def _wire_material(source, pitch, radius):
    """Sub-texel area coverage and a round tangent-space normal across a wire."""
    mat = source.copy()
    mat.name = GUARDS
    mat.use_backface_culling = False
    bsdf = mat.node_tree.nodes.get('Principled BSDF')
    width, height = 256, 16
    dx = (np.arange(width) + .5 - width / 2).astype(np.float32)
    pixel_radius = radius * width / pitch
    color = np.ones((height, width, 4), dtype=np.float32)
    color[:, :, 3] = np.clip(pixel_radius + .5 - np.abs(dx), 0, 1)
    # Bake the original tint as sRGB so Blender and the glTF exporter use
    # identical colors and a unit base-color multiplier.
    rgb = np.array(bsdf.inputs['Base Color'].default_value[:3])
    color[:, :, :3] = np.where(rgb < .0031308, rgb * 12.92, 1.055 * rgb ** (1 / 2.4) - .055)
    normal = np.ones_like(color)
    x = np.where(color[0, :, 3] > 0, np.clip(dx / pixel_radius, -1, 1), 0)
    normal[:, :, 0] = .5 + .5 * x
    normal[:, :, 1] = .5
    normal[:, :, 2] = .5 + .5 * np.sqrt(1 - x*x)
    base = _texture(mat, GUARDS + '_ALBD', color, False, (-620, 350))
    normals = _texture(mat, GUARDS + '_NORM', normal, True, (-620, -80))
    converter = mat.node_tree.nodes.new('ShaderNodeNormalMap')
    converter.location = (-300, -80)
    links = mat.node_tree.links
    bsdf.inputs['Base Color'].default_value = (1, 1, 1, 1)
    links.new(base.outputs['Color'], bsdf.inputs['Base Color'])
    links.new(base.outputs['Alpha'], bsdf.inputs['Alpha'])
    links.new(normals.outputs['Color'], converter.inputs['Color'])
    links.new(converter.outputs['Normal'], bsdf.inputs['Normal'])
    return mat


def _carrier(parent, cones, mat):
    verts, quads, uvs = [], [], []
    for inner, outer in cones:
        start = len(verts)
        verts.extend(inner.tolist())
        verts.extend(outer.tolist())
        for i in range(STATIONS):
            a = start + i
            b = start + (i + 1) % STATIONS
            quads.append((a, a + STATIONS, b + STATIONS, b))
            v, end = i / STATIONS, (i + 1) / STATIONS
            uvs.extend(((.25, v), (RINGS - .25, v), (RINGS - .25, end), (.25, end)))
    mesh = bpy.data.meshes.new(GUARDS)
    mesh.from_pydata(verts, [], quads, shade_flat=False)
    mesh.materials.append(mat)
    layer = mesh.uv_layers.new()
    layer.data.foreach_set('uv', np.array(uvs, dtype=np.float32).ravel())
    mesh.update()
    guards = bpy.data.objects.new(GUARDS, mesh)
    parent.users_collection[0].objects.link(guards)
    guards.parent = parent
    # Keep the entire UV domain, including the centre opening, in LOD 0–3.
    guards['uap_keep_lod_geometry'] = True
    return guards


def bake_hidden_details(scene):
    """Only operate on eligible derivatives. Leave third-party meshes intact."""
    obj = scene.objects.get(SOURCE)
    if (not obj or obj.type != 'MESH' or obj.modifiers or obj.data.shape_keys
            or scene.objects.get(GUARDS)):
        return {'applied': False, 'reason': 'No eligible static twin grille'}
    slot = obj.data.materials.find('V05_aluminium')
    if slot < 0:
        return {'applied': False, 'reason': 'No source metal'}
    source = obj.data.materials[slot]
    bsdf = source.node_tree.nodes.get('Principled BSDF') if source.node_tree else None
    if not bsdf or any(bsdf.inputs[key].is_linked for key in ('Base Color', 'Normal', 'Alpha')):
        return {'applied': False, 'reason': 'Custom grille material'}
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        wires = list(_find_wires(bm, slot))
        pair = _fit_pair(wires)
        if pair is None:
            return {'applied': False, 'reason': 'Custom grille geometry'}
        cones, pitch, radius = pair
        before = len(obj.data.loop_triangles)
        bmesh.ops.delete(bm, geom=[v for _, _, group, _ in wires for v in group], context='VERTS')
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        bm.to_mesh(obj.data)
        obj.data.update()
    finally:
        bm.free()
    guards = _carrier(obj, cones, _wire_material(source, pitch, radius))
    obj['uap_grille_wires_baked'] = True
    after = len(obj.data.loop_triangles) + len(guards.data.loop_triangles)
    return {'applied': True, 'object': SOURCE, 'carrier': guards.name,
            'wire_count': len(wires), 'pitch_m': round(float(pitch), 7),
            'wire_diameter_m': round(radius * 2, 7),
            'triangles_before': before, 'triangles_after': after,
            'triangles_saved': before - after,
            'packed_textures': [node.image.name for node in guards.data.materials[0].node_tree.nodes
                                if node.type == 'TEX_IMAGE' and node.image]}
