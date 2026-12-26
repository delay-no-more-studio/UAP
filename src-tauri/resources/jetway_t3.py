"""Baiyun T3, mobile bridge only. Coordinates are metres in the prepared +X frame."""
import math

import bpy
from mathutils import Matrix, Vector


def finish(name, rgb, metal=0, rough=.42, light=0):
    mat = bpy.data.materials.new('T3_' + name)
    mat.use_nodes = True
    mat.diffuse_color = (*rgb, 1)
    p = mat.node_tree.nodes.get('Principled BSDF')
    p.inputs['Base Color'].default_value = mat.diffuse_color
    p.inputs['Roughness'].default_value = rough
    p.inputs['Metallic'].default_value = metal
    if light:
        p.inputs['Emission Color'].default_value = mat.diffuse_color
        p.inputs['Emission Strength'].default_value = light
    return mat


def finishes():
    return dict(steel=finish('BrushedSteel', (.46,.49,.52), .75,.34),
                white=finish('PearlWhite', (.79,.79,.77), .13),
                rubber=finish('EPDM', (.016,.019,.024), 0,.66),
                black=finish('Anodized', (.042,.051,.059), .55),
                yellow=finish('SafetyYellow', (.93,.62,.038), .18),
                orange=finish('Amber', (.93,.225,.017)),
                red=finish('Stop', (.63,.016,.009)),
                green=finish('Signal', (.028,.72,.27), .05,.26,1.45),
                screen=finish('LCD', (.015,.067,.094), .24,.18,.17))


class Assembly:
    """Batch fitted metalwork by moving part so it stays with its hinge or slide."""
    def __init__(self, origin=(0,0,0)):
        self.origin = Vector(origin)
        self.points, self.faces, self.slots, self.indices = [], [], [], []

    def add(self, points, faces, mat):
        start = len(self.points)
        self.points.extend(self.origin + Vector(p) for p in points)
        if mat not in self.slots:
            self.slots.append(mat)
        for face in faces:
            self.faces.append(tuple(i + start for i in face))
            self.indices.append(self.slots.index(mat))
        return range(start, len(self.points))

    def box(self, p, size, mat, tilt=0):
        rotation = Matrix.Rotation(tilt, 3, 'X')
        corners = [Vector(p) + rotation @ Vector((i*size[0]/2,j*size[1]/2,k*size[2]/2))
                   for k in (-1,1) for i,j in ((-1,-1),(1,-1),(1,1),(-1,1))]
        return self.add(corners, ((3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),
                                  (2,3,7,6),(3,0,4,7)), mat)

    def tube(self, a, b, r, mat, n=12, end=None):
        axis = (Vector(b)-Vector(a)).normalized()
        u = axis.orthogonal().normalized()
        v = axis.cross(u)
        points = [Vector(p) + radius*(math.cos(i*math.tau/n)*u + math.sin(i*math.tau/n)*v)
                  for p,radius in ((a,r),(b,r if end is None else end)) for i in range(n)]
        faces = [(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
        return self.add(points, [*faces, tuple(reversed(range(n))), tuple(range(n,2*n))], mat)

    def object(self, name, owner, bevel=0):
        data = bpy.data.meshes.new(name)
        data.from_pydata(self.points, [], self.faces)
        data.update()
        for m in self.slots:
            data.materials.append(m)
        for face, index in zip(data.polygons, self.indices):
            face.material_index = index
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        obj.parent = owner
        obj.matrix_parent_inverse = owner.matrix_world.inverted()
        obj['uap_keep_lod_geometry'] = True
        if bevel:
            edge = obj.modifiers.new('Small edge breaks','BEVEL')
            edge.width, edge.segments = bevel, 2
            edge.harden_normals = True
        return obj


def _fit_passenger_opening(scene, anchor):
    """Fit the J19 passenger opening in cab coordinates, keeping all three tracks.

    The photo-reference frame left only 1.73 m from its raised lower rail
    to the transom. Recess the track in the deck, raise the transom and
    widen the outer leaf at its closing edge. Keep the lock stile, running
    clearance, slide travel and console side fixed. Dimensions in metres.
    """
    fixed = 'V05J_Cab_Bridge_J19_A__photo11_'
    for obj in scene.objects:
        leaf = obj.name.startswith('UAP_BoardingDoor_')
        if obj.type != 'MESH' or not (leaf or obj.name.startswith(fixed)):
            continue
        if not any(part in obj.name for part in
                   ('parked_front_panels', 'front_gaskets', 'asymmetric_front_glass', 'front_frame')):
            continue
        world = obj.matrix_world.copy()
        inverse = world.inverted()
        for vertex in obj.data.vertices:
            p = world @ vertex.co - anchor
            if leaf:
                if obj.name.startswith('UAP_BoardingDoor_Outer'):
                    # Keep both pane borders and the meeting seal square.
                    p.y -= .155 * min(1, max(0, (-p.y - .45) / .36))
                if p.z < .10:
                    p.z -= .076
                elif p.z > 1.35:
                    p.z += .38
            else:
                if p.y < -.9:
                    p.y -= .155
                if 1.35 < p.z < 2.0:
                    p.z += .38
                elif obj.name.endswith('front_frame') and .003 < p.z < .101:
                    # Only the transverse lower rail is sunk. The vertical
                    # jambs start on the walking surface.
                    p.z = -.092 if p.z < .01 else .001
            vertex.co = inverse @ (anchor + p)
        obj.data.update()


def _fit_handrails():
    """Use each section's actual deck, independent of airport elevation.

    AC-158-CA-2025-01 §6.2.12.4 gives 850–900 and 650–700 mm above
    the floor. Translate the supports with each of the two tubes.
    """
    from jetway_long_tunnel import mesh_components
    for stage, lateral in enumerate((1.280, 1.160, 1.045), 1):
        deck = bpy.data.objects['UAP_TunnelDeck_Stage' + str(stage)]
        frame = bpy.data.objects['UAP_WindowFrame_Stage' + str(stage)]
        shell = bpy.data.objects['UAP_Bridge_stage' + str(stage)]
        def vertical_hit(obj, point, direction):
            inverse = obj.matrix_world.inverted()
            ray = inverse.to_3x3() @ Vector((0, 0, direction))
            ok, location, _, _ = obj.ray_cast(inverse @ point, ray)
            return (obj.matrix_world @ location).z if ok else None
        center = sum((deck.matrix_world @ Vector(p) for p in deck.bound_box), Vector()) / 8
        center.y = lateral
        floor = vertical_hit(deck, center + Vector((0, 0, 1)), -1)
        if floor is None:
            continue
        center.z = floor + .75
        upper = vertical_hit(frame, center, 1)
        lower = vertical_hit(frame, center, -1)
        if upper is None or lower is None:
            continue
        # The upper ray strikes the underside of the 70 mm top rail.
        # Leave 3 mm bias for the slightly steeper approach at the ends.
        offsets = (.672 + floor - lower, .872 + floor - upper - .070)
        for obj in (frame, shell):
            inverse = obj.matrix_world.inverted().to_3x3()
            points = [obj.matrix_world @ v.co for v in obj.data.vertices]
            for island in mesh_components(obj, points):
                if len(island) != (96 if obj == frame else 24):
                    continue
                mid = sum((points[i] for i in island), Vector()) / len(island)
                if abs(abs(mid.y) - lateral) > .07:
                    continue
                # Use the local deck station to distinguish high and low,
                # including the small wall brackets on sloping tunnels.
                mid.z += 1
                surface = vertical_hit(deck, mid, -1)
                if surface is None or not .36 < mid.z - 1 - surface < 1.12:
                    continue
                delta = inverse @ Vector((0, 0, offsets[int(mid.z - 1 - surface > .72)]))
                for i in island:
                    obj.data.vertices[i].co += delta
            obj.data.update()


def build_details(m):
    objs = bpy.data.objects
    yaw = objs['UAP_CabYaw']
    anchor = yaw.matrix_world.translation
    _fit_passenger_opening(bpy.context.scene, anchor)
    _fit_handrails()
    white, steel, black, rubber, yellow = (m[k] for k in ('white','steel','black','rubber','yellow'))
    # T3 819/819L: three safety bands, split at the two telescoping door leaves.
    for label in ('Inner','Outer'):
        leaf = objs['UAP_BoardingDoor_'+label]
        panel = objs[leaf.name+'_parked_front_panels']
        points = [panel.matrix_world @ v.co for v in panel.data.vertices]
        low, high = min(p.y for p in points), max(p.y for p in points)
        a = Assembly((max(p.x for p in points), (low+high)/2, anchor.z))
        a.box((.003,0,.327),(.006,high-low-.042,.454),steel)
        if label == 'Inner':
            # Overlap the fixed jamb in depth when closed. This rebated
            # stile slides behind the fixed glass with the inner leaf.
            a.box((-.035,(high-low)/2+.060,1.092),(.059,.124,2.176),white)
            a.box((-.012,(high-low)/2+.113,1.092),(.021,.025,2.176),rubber)
        for h in (.267,.548,.896):
            for s in (-1,1):
                a.box((.007,s*.207,h),(.016,.047,.064),black)
                a.tube((.013,s*.207,h-.021),(.018,s*.207,h-.021),.006,steel,6)
            # Slim, radiused crash strip. An outboard tube would foul the
            # next panel as the three parallel tracks slide over each other.
            a.box((.016,0,h),(.018,high-low,.039),yellow)
            for dz in (-.019,.019):
                a.tube((.016,(low-high)/2,h+dz),(.016,(high-low)/2,h+dz),.009,yellow,8)
        a.object('UAP_T3_DoorGuard_'+label,leaf,.0016)

    # The console is on the fixed sidelight side of the rotating head. Keep
    # the two sliding door pockets clear in front of the work surface.
    a = Assembly(anchor + Vector((1.092,.62,0)))
    a.box((0,0,.405),(.496,.864,.807),white)
    a.box((-.253,0,.448),(.012,.788,.615),steel)
    for i in range(6):
        a.box((-.261,0,.246+i*.022),(.008,.476,.009),black)
    a.box((0,0,.826),(.58,.93,.054),steel)
    for y in (-.080,.188):
        a.box((.063,y,.866),(.229,.259,.024),black)
        a.box((.063,y,.880),(.19,.224,.005),m['screen'])
    a.box((.188,.053,.921),(.015,.55,.144),black)
    a.box((.151,.053,.99),(.09,.55,.014),black)
    # Facing +X, the operator's left is +Y. Grab rail and shrouded stop
    # are on the left, direction keys and drive joystick on the right.
    for x in (-.076,.082):
        a.tube((x,.36,.85),(x,.36,.865),.019,steel)
        a.tube((x,.36,.855),(x,.36,.931),.009,steel)
    a.tube((-.076,.36,.93),(.082,.36,.93),.009,steel)
    for i in range(11):
        y = .391-i*.060
        a.tube((-.199,y,.851),(-.199,y,.865),.021,steel)
        a.tube((-.199,y,.865),(-.199,y,.879),.016,black)
        if i < 3:
            a.box((-.199,y,.880),(.013,.004,.002),white)
        else:
            sign = 1 if i%2 else -1
            dx,dy = (sign,0) if i in (3,4,9,10) else (0,sign)
            a.box((-.199,y,.880),(.003+.011*abs(dx),.003+.011*abs(dy),.002),white)
            a.add([(-.199+.010*dx,y+.010*dy,.8812),
                   (-.199+.002*dx-.006*dy,y+.002*dy+.006*dx,.8812),
                   (-.199+.002*dx+.006*dy,y+.002*dy-.006*dx,.8812)],[(0,1,2)],white)
    for i,columns in enumerate((3,3,2)):
        for j in range(columns):
            x,y = .034+i*.064,-.35+(j-(columns-1)/2)*.060
            a.tube((x,y,.85),(x,y,.864),.021,black)
            a.tube((x,y,.864),(x,y,.874),.018,
                   (m['green'] if j else m['red']) if i==2 else white)
    a.tube((-.145,-.365,.852),(-.145,-.365,.929),.049,rubber,end=.022)
    a.tube((-.145,-.365,.925),(-.15,-.365,.98),.012,black)
    a.tube((-.15,-.365,.978),(-.15,-.365,1.028),.028,rubber,end=.022)
    a.tube((.161,.396,.85),(.161,.396,.873),.043,yellow)
    a.tube((.161,.396,.873),(.161,.396,.9),.026,m['red'])
    for j in range(12):
        start = -math.pi*.59 + j*math.pi*.098
        a.tube(*[(.161+.040*math.cos(t),.396+.040*math.sin(t),.892)
                 for t in (start,start+math.pi*.098)],.004,yellow,8)
        a.tube((.161+.040*math.cos(start),.396+.040*math.sin(start),.87),
               (.161+.040*math.cos(start),.396+.040*math.sin(start),.892),.006,yellow,8)
    a.tube((.21,.39,.84),(.21,.39,1.33),.016,steel)
    a.box((.175,.323,1.32),(.041,.274,.21),steel)
    a.box((.151,.323,1.32),(.009,.254,.19),black)
    a.box((.145,.323,1.32),(.005,.221,.152),m['screen'])
    for y in (-.388,.388):
        for z in (.16,.728):
            a.tube((-.26,y,z),(-.27,y,z),.008,black,8)
    a.object('UAP_T3_Console_DualHMI_CCTV_Joystick',yaw,.002)

    a = Assembly(anchor)
    # Captive kick strip, sill warning and operator-side inspection mirrors.
    a.box((1.737,.678,.69),(.009,.143,.137),white)
    a.box((1.745,.678,.729),(.009,.122,.022),m['red'])
    a.box((1.746,.678,.655),(.010,.086,.013),m['red'])
    for side in (-1,1):
        a.tube((1.91,side*1.32,1.58),(1.91,side*1.56,1.58),.014,black)
        a.tube((1.894,side*1.56,1.58),(1.935,side*1.56,1.58),.119,rubber,24)
        a.tube((1.935,side*1.56,1.58),(1.949,side*1.56,1.58),.108,steel,24,.093)
        a.box((2.102,side*1.269,.19),(.063,.055,.35),m['orange'])
        for z in (.10,.215,.33):
            a.box((2.136,side*1.269,z),(.007,.063,.043),rubber,.31)
        a.box((2.065,side*1.025,2.42),(.16,.116,.108),white)
        a.tube((2.139,side*1.025,2.415),(2.176,side*1.025,2.4),.036,black)
        a.tube((2.176,side*1.025,2.4),(2.184,side*1.025,2.397),.023,m['screen'])
    a.object('UAP_T3_Cab_Mirrors_Cameras_Markers',yaw,.002)
    a = Assembly(objs['UAP_Contact'].matrix_world.translation)
    # Thin anti-slip marking, flush with the sill rather than a 10 mm step.
    a.box((-.124,0,.00025),(.054,2.666,.0005),yellow)
    for i in range(11):
        a.box((-.124,(i-5)*.24,.00075),(.016,.044,.0005),black)
    a.object('UAP_T3_Threshold_Marking',objs['UAP_CabPitch'])

    guard = objs['Ref_Wheel_Thin_Tube_Rectangular_Protection']
    for i, slot in enumerate(guard.data.materials):
        if 'aluminium' in slot.name:
            guard.data.materials[i] = yellow
    for name in ('UAP_LiftMiddleColumns','UAP_LiftRamColumns'):
        piece = objs[name]
        piece.data.materials[0] = black
    a = Assembly(objs['UAP_BogieSteer'].matrix_world.translation)
    for side in (-1,1):
        a.box((.15,side*1.776,.177),(.342,.041,.135),black)
        for i in range(3):
            a.box((.15+(i-1)*.10,side*1.8,.177),(.082,.016,.089),m['orange'])
    a.object('UAP_T3_Bogie_Reflectors', objs['UAP_BogieSteer'], .002)
