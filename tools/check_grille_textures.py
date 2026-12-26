"""Regression check for a prepared J19 export, including its SDK sidecars.

blender -b --factory-startup --disable-autoexec universal_aerobridge_uap.blend \
    --python-exit-code 1 --python tools/check_grille_textures.py
"""
import json
import struct
import sys
from pathlib import Path
from xml.etree import ElementTree

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src-tauri/resources'))
from jetway_textures import GUARDS, SOURCE, bake_hidden_details


def pixels(image):
    assert tuple(image.size) == (256, 16), image.name
    values = np.empty((16, 256, 4), dtype=np.float32)
    image.pixels.foreach_get(values.ravel())
    return values


def check_maps(model, gltf, mat):
    pbr = mat['pbrMetallicRoughness']
    assert mat['alphaMode'] == 'BLEND' and mat['doubleSided']
    for slot, suffix, usage in ((pbr['baseColorTexture'], '_ALBD', 'MTL_BITMAP_DECAL0'),
                                 (mat['normalTexture'], '_NORM', 'MTL_BITMAP_NORMAL')):
        image = bpy.data.images[GUARDS + suffix]
        assert image.packed_file and image.packed_file.size > 0
        texture = gltf['textures'][slot['index']]
        png = model / gltf['images'][texture['source']]['uri']
        config = ElementTree.parse(str(png) + '.xml')
        assert config.findtext('BitmapSlot') == usage
        decoded = bpy.data.images.load(str(png), check_existing=False)
        try:
            decoded.colorspace_settings.name = image.colorspace_settings.name
            data = pixels(decoded)
            assert np.allclose(data, pixels(image), atol=.004), png
            if suffix == '_ALBD':
                # The projected wire diameter divided by its pitch.
                assert abs(float(data[:, :, 3].mean()) - .0042 / .0319231) < .001
                assert data[0, 128, 3] == 1 and data[0, 0, 3] == 0
            else:
                assert data[0, 113, 0] < .15 and data[0, 142, 0] > .85
                assert data[0, 128, 2] > .99
        finally:
            bpy.data.images.remove(decoded)


def check_lod(model, filename, minimum):
    gltf = json.loads((model / filename).read_text(encoding='utf-8'))
    nodes = {node.get('name'): node for node in gltf['nodes']}

    def primitives(name):
        return gltf['meshes'][nodes[name]['mesh']]['primitives']

    def count(primitive):
        return gltf['accessors'][primitive['indices']]['count'] // 3

    assert sum(map(count, primitives(SOURCE))) >= minimum
    grille, = primitives(GUARDS)
    assert count(grille) == 448
    accessor = gltf['accessors'][grille['attributes']['TEXCOORD_0']]
    assert accessor['type'] == 'VEC2' and accessor['componentType'] == 5126
    view = gltf['bufferViews'][accessor['bufferView']]
    binary = (model / gltf['buffers'][view['buffer']]['uri']).read_bytes()
    offset = view.get('byteOffset', 0) + accessor.get('byteOffset', 0)
    uv = {struct.unpack_from('<2f', binary, offset + i * view.get('byteStride', 8))
          for i in range(accessor['count'])}
    assert {u for u, _ in uv} == {.25, 13.75} and len(uv) == 226
    check_maps(model, gltf, gltf['materials'][grille['material']])


scene = bpy.context.scene
assert scene.objects[GUARDS].parent == scene.objects[SOURCE]
assert not bake_hidden_details(scene)['applied'], 'Double baking is not allowed'
model = Path(bpy.data.filepath).parent / 'SimObject/model'
lods = ElementTree.parse(model / 'jetway.xml').findall('./LODS/LOD')
assert [float(lod.get('MinSize')) for lod in lods] == [100, 40, 10, 5, 1, 0]
# Measured non-wire triangles in the original SDK export.
for lod, minimum in zip(lods, (9248, 4312, 1166, 396)):
    check_lod(model, lod.get('ModelFile'), minimum)
print('UNDERFLOOR_GRILLES_OK')
