"""Register the MSFS 2024 exporter and map Principled values to SDK material properties."""
from pathlib import Path
import sys


def configure_full_detail_viewport():
    """Keep the Blender scene readable at a distance and show glass transmission."""
    import bpy

    bpy.context.scene.eevee.use_raytracing = True
    for material in bpy.data.materials:
        if material.node_tree and any(node.type == 'BSDF_PRINCIPLED' and
                node.inputs['Transmission Weight'].default_value > 0 for node in material.node_tree.nodes):
            material.use_raytrace_refraction = True
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != 'VIEW_3D':
                continue
            viewport = area.spaces.active
            viewport.clip_start = max(viewport.clip_start, .03)
            viewport.clip_end = max(viewport.clip_end, 5000)
            viewport.overlay.show_relationship_lines = False
            if screen.name == 'Layout':
                viewport.shading.type = 'MATERIAL'


def enable_exporter(sdk_root):
    sdk_root = Path(sdk_root).resolve()
    addon_root = sdk_root / 'Tools' / 'Blender' / 'addons'
    modules_root = sdk_root / 'Tools' / 'Blender' / 'modules'
    if not (addon_root / 'io_scene_gltf2_msfs_2024' / '__init__.py').is_file():
        raise RuntimeError('The MSFS 2024 Blender exporter was not found in the selected SDK')
    sys.path.insert(0, str(addon_root))
    sys.path.insert(0, str(modules_root))

    # The SDK callbacks rebuild the user's full node graph when an msfs_*
    # property changes. For the inspected J19 airport materials that rebuild
    # crashes Blender 5.2. Keep callback-backed values in the SDK's ID fields
    # and skip UI-only node synchronization; the glTF exporter reads the
    # registered material fields directly.
    from io_scene_gltf2_msfs_2024.blender.material.msfs_material_properties_update import MSFS2024_MaterialPropUpdate

    def noop(material, context=None, **kwargs):
        return None

    for name in (
        'update_msfs_material_type', 'update_normal_scale', 'update_emissive_scale',
        'update_alpha_mode', 'update_alpha_cutoff', 'update_double_sided',
        'update_base_color_texture', 'update_comp_texture', 'update_normal_texture',
        'update_emissive_texture',
    ):
        setattr(MSFS2024_MaterialPropUpdate, name, staticmethod(noop))

    def install_cached_value(setter, getter, key, cast, default):
        def set_value(material, value):
            material[key] = cast(value)

        def get_value(material):
            return material.get(key, default)

        setattr(MSFS2024_MaterialPropUpdate, setter, staticmethod(set_value))
        setattr(MSFS2024_MaterialPropUpdate, getter, staticmethod(get_value))

    for setter, getter, key, cast, default in (
        ('set_base_color', 'get_base_color', 'msfs_base_color_factor', list, [1, 1, 1, 1]),
        ('set_emissive_color', 'get_emissive_color', 'msfs_emissive_factor', list, [0, 0, 0]),
        ('set_metallic_scale', 'get_metallic_scale', 'msfs_metallic_factor', float, 1.0),
        ('set_roughness_scale', 'get_roughness_scale', 'msfs_roughness_factor', float, 1.0),
    ):
        install_cached_value(setter, getter, key, cast, default)

    import addon_utils

    addon_utils.enable('io_scene_gltf2_msfs_2024', default_set=True, persistent=False)
    import bpy

    if 'io_scene_gltf2_msfs_2024' not in bpy.context.preferences.addons:
        raise RuntimeError('The MSFS 2024 exporter did not register as a Blender add-on')


def linked_images(socket):
    """Return images feeding a shader input, including through mix/normal nodes."""
    if socket is None:
        return []
    queue = [link.from_node for link in socket.links]
    seen = set()
    found = []
    while queue:
        node = queue.pop(0)
        key = node.as_pointer()
        if key in seen:
            continue
        seen.add(key)
        if node.type == 'TEX_IMAGE' and node.image:
            found.append(node.image)
            continue
        for input_socket in node.inputs:
            queue.extend(link.from_node for link in input_socket.links)
    return found


def _needs_base_color_bake(socket):
    """Whether a Principled color chain cannot be represented by glTF directly."""
    if socket is None or not socket.is_linked:
        return False
    queue = [link.from_node for link in socket.links]
    seen = set()
    while queue:
        node = queue.pop()
        key = node.as_pointer()
        if key in seen:
            continue
        seen.add(key)
        if node.type == 'TEX_IMAGE' and node.image:
            continue
        # These nodes only route UV coordinates and do not alter sampled color.
        if node.type in {'TEX_COORD', 'UV_MAP', 'MAPPING', 'NORMAL_MAP'}:
            for input_socket in node.inputs:
                queue.extend(link.from_node for link in input_socket.links)
            continue
        # Any color operation, procedural texture, or node group changes the
        # appearance and needs to be evaluated by Blender before SDK export.
        return True
    return False


def bake_base_color(material, objects, resolution=2048):
    """Bake a non-glTF Principled base-color graph to an object-local UV image.

    Baking is scoped to one object so unrelated UV layouts can never overwrite
    each other. Materials shared by objects are copied before changing them.
    """
    import bpy

    output = next((node for node in material.node_tree.nodes
                   if node.type == 'OUTPUT_MATERIAL' and node.is_active_output), None)
    bsdf = None
    if output and output.inputs['Surface'].is_linked:
        bsdf = output.inputs['Surface'].links[0].from_node
    if bsdf is None or bsdf.type != 'BSDF_PRINCIPLED':
        raise RuntimeError('Cannot bake material without an active Principled BSDF: ' + material.name)
    base = bsdf.inputs.get('Base Color')
    if not _needs_base_color_bake(base):
        return []

    candidates = []
    for obj in objects:
        if obj.type != 'MESH':
            continue
        slot_indices = {poly.material_index for poly in obj.data.polygons
                        if poly.material_index < len(obj.material_slots)
                        and obj.material_slots[poly.material_index].material == material}
        if slot_indices:
            candidates.append((obj, slot_indices))
    baked = []
    for obj, slot_indices in candidates:
        # The object must own its UV layout and material image; this prevents
        # shared-material objects with overlapping 0..1 UVs from corrupting it.
        if obj.data.uv_layers.active is None:
            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.uv.smart_project(island_margin=0.02)
            bpy.ops.object.mode_set(mode='OBJECT')

        clone = material.copy()
        clone.name = material.name + '_UAP_Baked_' + obj.name
        for index in slot_indices:
            obj.material_slots[index].link = 'OBJECT'
            obj.material_slots[index].material = clone
        nodes = clone.node_tree.nodes
        clone_output = next(node for node in nodes
                            if node.type == 'OUTPUT_MATERIAL' and node.is_active_output)
        clone_bsdf = next(node for node in nodes if node.type == 'BSDF_PRINCIPLED')
        color_input = clone_bsdf.inputs.get('Base Color')
        if color_input is None:
            raise RuntimeError('Principled BSDF has no Base Color input: ' + clone.name)

        image = bpy.data.images.new('UAP_Baked_BaseColor_' + obj.name + '_' + material.name,
                                    width=resolution, height=resolution, alpha=True)
        image.file_format = 'PNG'
        image.colorspace_settings.name = 'sRGB'
        image_node = nodes.new('ShaderNodeTexImage')
        image_node.image = image
        nodes.active = image_node
        for node in nodes:
            node.select = node == image_node

        emission = nodes.new('ShaderNodeEmission')
        emission.inputs['Color'].default_value = tuple(color_input.default_value)
        if color_input.is_linked:
            clone.node_tree.links.new(color_input.links[0].from_socket,
                                      emission.inputs['Color'])
        previous_surface_sources = [link.from_socket
                                    for link in clone_output.inputs['Surface'].links]
        for link in list(clone_output.inputs['Surface'].links):
            clone.node_tree.links.remove(link)
        clone.node_tree.links.new(emission.outputs[0], clone_output.inputs['Surface'])
        scene = bpy.context.scene
        previous_engine = scene.render.engine
        scene.render.engine = 'CYCLES'
        scene.cycles.samples = 16
        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        try:
            result = bpy.ops.object.bake(type='EMIT', margin=8, use_clear=True)
            if 'FINISHED' not in result:
                raise RuntimeError('Blender did not finish baking material ' + material.name)
        except Exception as error:
            raise RuntimeError('Could not bake base color for material ' + material.name +
                               ' on object ' + obj.name + ': ' + str(error)) from error
        finally:
            scene.render.engine = previous_engine
        for link in list(clone.node_tree.links):
            if link.to_node == clone_output and link.to_socket == clone_output.inputs['Surface']:
                clone.node_tree.links.remove(link)
        for source_socket in previous_surface_sources:
            clone.node_tree.links.new(source_socket, clone_output.inputs['Surface'])
        nodes.remove(emission)
        for link in list(clone.node_tree.links):
            if link.to_node == color_input:
                clone.node_tree.links.remove(link)
        color_input.default_value = (1, 1, 1, 1)
        clone.node_tree.links.new(image_node.outputs['Color'], color_input)
        baked.append({'object': obj.name, 'material': clone.name, 'image': image,
                      'source_material': material.name, 'mode': 'baked_base_color'})
    return baked


def collect_principled_material(material):
    """Capture supported Principled inputs and their packed/source images."""
    if not material.use_nodes or not material.node_tree:
        return None
    output = next((node for node in material.node_tree.nodes
                   if node.type == 'OUTPUT_MATERIAL' and node.is_active_output), None)
    if output is None or not output.inputs['Surface'].is_linked:
        return None
    links = list(output.inputs['Surface'].links)
    bsdf = links[0].from_node if len(links) == 1 else None
    if bsdf is None or bsdf.type != 'BSDF_PRINCIPLED':
        return None
    inputs = bsdf.inputs
    base = inputs.get('Base Color')
    alpha = inputs.get('Alpha')
    color = tuple(base.default_value) if base else (1, 1, 1, 1)
    if alpha and not alpha.is_linked:
        color = (*color[:3], float(alpha.default_value))
    normal = inputs.get('Normal')
    normal_images = linked_images(normal)
    emission = inputs.get('Emission Color') or inputs.get('Emission')
    emission_strength = inputs.get('Emission Strength')
    metallic = inputs.get('Metallic')
    roughness = inputs.get('Roughness')
    transmission = inputs.get('Transmission Weight') or inputs.get('Transmission')
    ior = inputs.get('IOR')
    base_images = linked_images(base)
    roughness_images = linked_images(roughness)
    metallic_images = linked_images(metallic)
    # MSFS stores AO, roughness and metallic in the R/G/B channels of its
    # OMR map. Blender has no AO input on Principled BSDF, so recognize
    # explicitly named image nodes used for the standalone AO texture.
    ao_images = []
    for node in material.node_tree.nodes:
        if node.type == 'TEX_IMAGE' and node.image and any(
                token in (node.name + ' ' + node.label + ' ' + node.image.name).lower()
                for token in ('ambient occlusion', 'occlusion', 'ao map', '_ao', '-ao')):
            ao_images.append(node.image)
    return {
        'name': material.name,
        'base_color_texture': bool(base_images),
        'normal_texture': bool(normal_images),
        'base_color_factor': list(color),
        'metallic': float(metallic.default_value) if metallic else 0.0,
        'roughness': float(roughness.default_value) if roughness else 0.8,
        'base_image': base_images[0] if base_images else None,
        'normal_image': normal_images[0] if normal_images else None,
        'roughness_image': roughness_images[0] if roughness_images else None,
        'metallic_image': metallic_images[0] if metallic_images else None,
        'ao_image': ao_images[0] if ao_images else None,
        'emissive_color': tuple(emission.default_value[:3]) if emission else (0, 0, 0),
        'emissive_strength': float(emission_strength.default_value) if emission_strength else 0.0,
        'transmission': float(transmission.default_value) if transmission and not transmission.is_linked else 0.0,
        'ior': float(ior.default_value) if ior else 1.5,
        'double_sided': not material.use_backface_culling,
        'alpha_mode': 'BLEND' if alpha and (alpha.is_linked or float(alpha.default_value) < 0.999) else 'OPAQUE',
        'material': material,
        'base_color_mode': 'direct_image' if base_images else ('baked' if material.get('uap_base_color_baked') else 'factor'),
    }


def make_comp_texture(report, name):
    """Pack AO, roughness and metallic into glTF/Asobo OMR channels.

    Always emit a map: many authored bridge materials use scalar Principled
    values rather than image nodes, and the MSFS exporter needs an explicit
    texture for those values to survive its material conversion reliably.
    Scalar-only materials get a small constant map; linked images retain their
    per-pixel variation.
    """
    if is_glass_material(report):
        return None
    ao = report.get('ao_image')
    rough = report.get('roughness_image')
    metal = report.get('metallic_image')
    import bpy
    import numpy as np

    images = [image for image in (ao, rough, metal) if image is not None]
    width = max([4] + [int(image.size[0]) for image in images])
    height = max([4] + [int(image.size[1]) for image in images])

    def channel(image, channel, fallback):
        if image is None:
            return np.full((height, width), fallback, dtype=np.float32)
        rgba = np.empty((int(image.size[1]), int(image.size[0]), 4), dtype=np.float32)
        image.pixels.foreach_get(rgba.ravel())
        if rgba.shape[:2] != (height, width):
            source = bpy.data.images.new(name + '_resize_source', width=image.size[0], height=image.size[1], alpha=True, float_buffer=True)
            source.pixels.foreach_set(rgba.ravel())
            source.scale(width, height)
            rgba = np.empty((height, width, 4), dtype=np.float32)
            source.pixels.foreach_get(rgba.ravel())
            bpy.data.images.remove(source)
        if channel == 'luma':
            return rgba[:, :, :3].mean(axis=2)
        return rgba[:, :, channel]

    # MSFS/glTF OMR layout: occlusion in R, roughness in G, metallic in B.
    pixels = np.ones((height, width, 4), dtype=np.float32)
    pixels[:, :, 0] = channel(ao, 'luma', 1.0)
    pixels[:, :, 1] = channel(rough, 'luma', report['roughness'])
    pixels[:, :, 2] = channel(metal, 'luma', report['metallic'])
    image = bpy.data.images.new(name, width=width, height=height, alpha=True, float_buffer=False)
    image.colorspace_settings.name = 'Non-Color'
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    # MSFS properties are backed by exporter ID properties in UAP, which do
    # not register an Image datablock user. Without a fake user Blender drops
    # generated pixels when saving the prepared .blend; pack them so the copy
    # remains valid for re-export as well.
    image.pack()
    image.use_fake_user = True
    return image


def is_glass_material(report):
    # A glazing assembly also contains opaque rubber named "glass gasket".
    # Name matching must not turn those seals into transparent mirrors.
    name = report['name'].lower()
    if report['transmission'] <= 0.0 and any(token in name for token in ('gasket', 'rubber', 'seal')):
        return False
    return (report['transmission'] > 0.0 or
            any(token in name for token in ('glass', 'window')))


def validate_saved_comp_texture(source_image, path):
    """Read an exported OMR PNG back and ensure its channel pixels survived."""
    import bpy
    import numpy as np

    decoded = bpy.data.images.load(str(path), check_existing=False)
    try:
        decoded.colorspace_settings.name = 'Non-Color'
        if tuple(decoded.size) != tuple(source_image.size):
            raise RuntimeError('OMR texture dimensions changed during export: ' + str(path))
        expected = np.empty((int(source_image.size[0]) * int(source_image.size[1]) * 4,), dtype=np.float32)
        actual = np.empty_like(expected)
        source_image.pixels.foreach_get(expected)
        decoded.pixels.foreach_get(actual)
        if not np.allclose(expected, actual, atol=1.0 / 255.0 + 1e-4):
            raise RuntimeError('OMR texture channel data changed or was cleared during export: ' + str(path))
    finally:
        bpy.data.images.remove(decoded)


def apply_msfs_material(material, report):
    """Map source Principled values to supported MSFS 2024 material types."""
    is_glass = is_glass_material(report)
    material.msfs_material_type = 'msfs_glass' if is_glass else 'msfs_standard'
    if hasattr(material, 'get') and material.get('uap_night_fixture', False):
        material.msfs_day_night_cycle = True
    color = list(report['base_color_factor'])
    if is_glass:
        # MSFS Glass uses alpha blend and a near-zero base alpha. KHR
        # transmission alone is ignored by the MSFS 2024 scenery shader.
        color[3] = 0.01
        # Keep the approved source tint. An arbitrary tint multiplier and zero
        # roughness previously made the game output differ from the baseline.
    material.msfs_base_color_factor = color
    # Values represented by the OMR image must use a unit multiplier; otherwise
    # the source factor would be applied a second time by glTF/MSFS.
    has_omr = report.get('comp_image') is not None
    material.msfs_metallic_factor = 0.0 if is_glass else (1.0 if has_omr else report['metallic'])
    material.msfs_roughness_factor = 1.0 if has_omr else report['roughness']
    material.msfs_alpha_mode = 'BLEND' if is_glass else report['alpha_mode']
    # A closed pane already has outward-facing front and rear surfaces. Drawing
    # both sides of both surfaces layers reflections and lights the backfaces
    # with unflipped normals in MSFS. Open sheets retain their authored setting.
    closed_glass = (is_glass and hasattr(material, 'get') and
                    bool(material.get('uap_closed_glass_surface', False)))
    material.msfs_double_sided = False if closed_glass else report['double_sided']
    material.msfs_normal_scale = 1.0
    material.msfs_emissive_factor = report.get('emissive_color', (0, 0, 0))
    material.msfs_emissive_scale = report.get('emissive_strength', 0.0)
    if is_glass and hasattr(material, 'msfs_glass_width'):
        material.msfs_glass_width = 0.0
    if report['base_image'] is not None:
        material.msfs_base_color_texture = report['base_image']
    if report['normal_image'] is not None:
        material.msfs_normal_texture = report['normal_image']
    if report.get('comp_image') is not None:
        material.msfs_occlusion_metallic_roughness_texture = report['comp_image']
    report['is_msfs_glass'] = is_glass
    report['export_base_color_factor'] = color
    report['glass_tint_multiplier'] = 1.0
    report['export_roughness_factor'] = report['roughness']
    report['export_metallic_factor'] = 0.0 if is_glass else report['metallic']
    if has_omr and not is_glass:
        report['export_roughness_factor'] = 1.0
        report['export_metallic_factor'] = 1.0
    report['omr_texture_generated'] = has_omr
    report['export_alpha_mode'] = 'BLEND' if is_glass else report['alpha_mode']
    report['export_double_sided'] = material.msfs_double_sided
    report['closed_glass_surface'] = closed_glass


def separate_closed_glass_panes(objects):
    """Give closed panes independent transparent sorting without moving geometry.

    Process unmodified, unskinned meshes only. Retain opaque gasket faces in
    their source object. Clone the glass material so open sheets sharing the
    material keep their original backface policy.
    """
    import bpy
    import bmesh
    from mathutils import Matrix, Vector
    reports = []
    material_copies = {}
    for obj in list(objects):
        if (obj.type != 'MESH' or obj.modifiers or obj.vertex_groups or obj.animation_data
                or obj.constraints or obj.parent_type != 'OBJECT' or obj.data.shape_keys):
            continue
        glass_slots = {i for i, material in enumerate(obj.data.materials)
                       if material and (report := collect_principled_material(material))
                       and is_glass_material(report)}
        if not glass_slots:
            continue
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bm.faces.ensure_lookup_table()
        pending = {face for face in bm.faces if face.material_index in glass_slots}
        components = []
        while pending:
            first = pending.pop()
            group = {first}
            stack = [first]
            while stack:
                face = stack.pop()
                for edge in face.edges:
                    for other in edge.link_faces:
                        if other in pending and other.material_index == first.material_index:
                            pending.remove(other)
                            group.add(other)
                            stack.append(other)
            edges = {edge for face in group for edge in face.edges}
            # Each edge must be bounded by exactly two faces of this component.
            if all(len(edge.link_faces) == 2 and all(face in group for face in edge.link_faces)
                   for edge in edges):
                components.append({face.index for face in group})
        if not components:
            bm.free()
            continue
        components.sort(key=min)
        original_matrix = obj.matrix_world.copy()
        original_parent = obj.parent
        removed = set()
        for number, indices in enumerate(components, 1):
            pane_bm = bm.copy()
            pane_bm.faces.ensure_lookup_table()
            bmesh.ops.delete(pane_bm, geom=[face for face in pane_bm.faces if face.index not in indices], context='FACES')
            bmesh.ops.delete(pane_bm, geom=[v for v in pane_bm.verts if not v.link_faces], context='VERTS')
            # Closed volumes can use single-sided lighting only with outward normals.
            bmesh.ops.recalc_face_normals(pane_bm, faces=list(pane_bm.faces))
            # Give each draw object an origin at its pane, not the common
            # bridge origin, so distance-based transparent sorting is meaningful.
            center = sum((vertex.co for vertex in pane_bm.verts), Vector()) / len(pane_bm.verts)
            for vertex in pane_bm.verts:
                vertex.co -= center
            mesh = bpy.data.meshes.new(obj.name + '_Pane_' + str(number))
            pane_bm.to_mesh(mesh)
            pane_bm.free()
            for material in obj.data.materials:
                if material and material in [obj.data.materials[i] for i in glass_slots]:
                    if material not in material_copies:
                        copy = material.copy()
                        copy.name = material.name + '_ClosedPane'
                        copy['uap_closed_glass_surface'] = True
                        copy.use_backface_culling = True
                        material_copies[material] = copy
                    mesh.materials.append(material_copies[material])
                else:
                    mesh.materials.append(material)
            mesh.update()
            pane = bpy.data.objects.new(mesh.name, mesh)
            pane['uap_closed_glass_pane'] = True
            for collection in obj.users_collection:
                collection.objects.link(pane)
            pane.parent = original_parent
            pane.matrix_parent_inverse = obj.matrix_parent_inverse.copy()
            pane.matrix_basis = obj.matrix_basis @ Matrix.Translation(center)
            bpy.context.view_layer.update()
            expected_matrix = original_matrix @ Matrix.Translation(center)
            error = max(abs(pane.matrix_world[r][c] - expected_matrix[r][c]) for r in range(4) for c in range(4))
            if error > 1e-4:
                raise RuntimeError('Glass pane transform changed during separation: ' + pane.name)
            removed.update(indices)
        bmesh.ops.delete(bm, geom=[face for face in bm.faces if face.index in removed], context='FACES')
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
        # Preserve the source object as the gasket/opaque part or an empty mesh;
        # rig references remain valid and no other parent assignment changes.
        data = obj.data.copy()
        bm.to_mesh(data)
        bm.free()
        obj.data = data
        data.update()
        reports.append({'object': obj.name, 'closed_panes': len(components),
                        'separate_draw_objects': True, 'closed_surface_double_sided': False,
                        'draw_origins_at_pane_centers': True,
                        'source_vertices_and_uvs_retained': True})
    return reports

def use_embedded_textures(materials):
    """Export packed pixels, ignoring old author paths in the SDK pass.

    Call only after saving the Blender copy. The SDK's keep-originals path
    tries to repack a file from disk even if the image is already in memory.
    UAP emits the PNGs and the glTF texture references from these pixels.
    """
    for record in materials:
        for slot in ('base_image', 'normal_image', 'comp_image'):
            image = record.get(slot)
            if image and image.packed_file and image.filepath:
                image.filepath_raw = ''
