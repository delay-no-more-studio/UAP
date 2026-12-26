"""Rigid wheel grounding from identified tire surfaces and an authored up axis."""
import math
from mathutils import Matrix, Vector

def solve_wheel_grounding(root_world, tire_surfaces, ground_point=(0,0,0),
                          ground_normal=(0,0,1), local_up=(0,0,1), tolerance=0.005):
    normal=Vector(ground_normal);up=root_world.to_3x3()@Vector(local_up)
    if normal.length<1e-8 or up.length<1e-8:
        raise RuntimeError('WHEEL_GROUND_FRAME_INVALID: Ground normal and wheel up axis must be nonzero')
    normal.normalize();up.normalize()
    surfaces=[list(points) for points in tire_surfaces]
    if not surfaces or any(not points for points in surfaces):
        raise RuntimeError('WHEEL_GEOMETRY_REQUIRED: Identify every load-bearing tire mesh')
    origin=root_world.translation.copy()
    rotation=up.rotation_difference(normal).to_matrix().to_4x4()
    level=Matrix.Translation(origin)@rotation@Matrix.Translation(-origin)
    ground=Vector(ground_point)
    distances=[min(normal.dot(level@Vector(point)-ground) for point in points) for points in surfaces]
    if not all(math.isfinite(value) for value in distances):
        raise RuntimeError('WHEEL_GEOMETRY_INVALID: Tire vertices are not finite')
    if max(distances)-min(distances)>tolerance:
        raise RuntimeError('WHEEL_CONTACTS_INCONSISTENT: Tire bottoms differ by '+str(max(distances)-min(distances))+' m after leveling')
    offset=min(distances)
    transform=Matrix.Translation(-normal*offset)@level
    contacts=[min(normal.dot(transform@Vector(point)-ground) for point in points) for points in surfaces]
    if any(abs(value)>tolerance for value in contacts):
        raise RuntimeError('WHEEL_GROUNDING_FAILED: Not every tire touches the ground plane')
    return transform, {'method':'evaluated tire surfaces and rigid ground-plane alignment',
        'automatic':True,'tire_count':len(surfaces),'ground_normal':list(normal),'ground_point':list(ground),
        'correction_along_normal_m':-offset,'level_rotation_degrees':math.degrees(up.angle(normal)),
        'tire_contact_errors_m':contacts,'rigid_dimensions_preserved':True,'all_tires_grounded':True,
        'scope':'export rest pose; simulator IK must maintain contact during motion'}
