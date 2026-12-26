"""Blender background test for the exported v7 source before packaging.

Run with blender -b --disable-autoexec --python-exit-code 1 PREPARED.blend
-P tools/check_canopy.py. Samples the six NLA actions in memory only.
"""
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src-tauri/resources'))
from jetway_canopy import ANIMATIONS, FOLDS, PAD_CRUSH, PAD_DEPTH, PAD_SEGMENTS, TOP_TRAVEL

obj = bpy.context.scene.objects
rig = obj['UAP_HoodRig']
bellows = obj['UAP_HoodBellows']
seal = obj['UAP_HoodFrontSeal']
tracks = rig.animation_data.nla_tracks
assert set(t.name for t in tracks) == {'UAP_Hood_' + name for name in ANIMATIONS}
assert bpy.data.images['UAP_Canopy_Weave_Normal'].packed_file
width = len(seal.data.vertices) // PAD_SEGMENTS
assert len(bellows.data.vertices) == width * (4*FOLDS+1)
for part in (bellows, seal):
    for v in part.data.vertices:
        assert 1 <= len(v.groups) <= 4
        assert abs(sum(g.weight for g in v.groups)-1) < 1.e-5
assert all(t.mute for t in tracks), 'Check the prepared source, before retiming the review'
actions = {}
writers = set()
for label in ANIMATIONS:
    strip = tracks['UAP_Hood_'+label].strips[0]
    curves = [curve for layer in strip.action.layers for group in layer.strips
              for bag in group.channelbags for curve in bag.fcurves]
    for curve in curves:
        assert all(point.interpolation == 'LINEAR' for point in curve.keyframe_points)
        key = (curve.data_path, curve.array_index)
        assert key not in writers, 'Two clips would overwrite the same property'
        writers.add(key)
    actions[label] = (curves, strip.action_frame_end)

surfaces = [[list(face.vertices) for face in part.data.polygons] for part in (bellows, seal)]
reference = [v.co.copy() for v in bellows.data.vertices]
pose_count = 0


def pose(left, right, horizontal=0., vertical=0.):
    """Left and right take normalized (bend, deploy), slides take signed phases."""
    global pose_count
    pose_count += 1
    for label, phase in zip(ANIMATIONS, (*left, *right, (horizontal+1)/2, (vertical+1)/2)):
        curves, frames = actions[label]
        for curve in curves:
            rig.path_resolve(curve.data_path)[curve.array_index] = curve.evaluate(phase * frames)
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    cloth, foam = [[v.co.copy() for v in part.evaluated_get(graph).data.vertices] for part in (bellows, seal)]
    assert max((a-b).length for a,b in zip(reference[:width], cloth)) < 1.e-5
    centers = [(foam[k]+foam[k+PAD_SEGMENTS//2])*.5 for k in range(0,len(foam),PAD_SEGMENTS)]
    # The two lowest rows include the hanging hem below the sill hinge.
    assert max((a-b).length for a,b in zip(centers[2:-2], cloth[-width+2:-2])) < 1.e-5
    for side, pos in [('Left', 0), ('Right', -1)]:
        hinge = rig.data.bones['Hood_'+side+'_Deployment'].head_local
        assert (hinge-centers[pos]).length < 1.e-5
    for points, faces in zip((cloth, foam), surfaces):
        tree = BVHTree.FromPolygons(points, faces)
        for a,b in tree.overlap(tree):
            if a < b:
                assert not set(faces[a]).isdisjoint(faces[b]), f'Self-intersection in pose {pose_count}'
    return centers, cloth, foam


rest = (0., 0.)
full = (1., 1.)
parked, _, _ = pose(rest,rest)
partial, _, _ = pose(full,rest)
assert (partial[-8]-parked[-8]).length < 1.e-5
assert partial[8].y - parked[8].y > .35
# Front left door example in the MSFS 2024 SDK, [INTERACTIVE POINTS].
left, right = (.72,16/21.5), (.85,3/21.5)
pose(left,right,-.02,.33)
mid = width//2
asymmetric, _, _ = pose(left,right)
for axis, travel in TOP_TRAVEL.items():
    args = (1,0) if axis == 'Horizontal' else (0,1)
    direction = Vector((0,*args))
    for sign in (-1, 1):
        moved, _, _ = pose(left,right, *(sign*x for x in args))
        assert (moved[mid]-asymmetric[mid]-direction*travel*sign).length < 1.e-5

# Track mid-height pleat relief, seal thickness and crown travel over a full cycle.
samples = []
for step in range(17):
    phase = step/16
    centers, cloth, foam = pose((phase,phase), (phase,phase))
    radius = abs(cloth[2*width+13].x - (cloth[13].x + cloth[4*width+13].x)*.5)
    front = mid*PAD_SEGMENTS + PAD_SEGMENTS//4
    depth = (foam[front] - foam[front+PAD_SEGMENTS//2]).length
    assert abs(depth-(2*PAD_DEPTH-PAD_CRUSH*phase)) < 1.e-5
    samples.append((centers[mid].y, radius, depth))
assert all(b[0]>a[0] and 0<b[1]<a[1] and b[2]<a[2] for a,b in zip(samples,samples[1:]))
back, _, _ = pose(rest,rest)
assert max((a-b).length for a,b in zip(back,parked)) < 1.e-5
print('UAP_CANOPY_OK', pose_count, 'poses, parked and deployed measurements (m)', samples[0], samples[-1])
