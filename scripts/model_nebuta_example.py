# Nebuta lantern float, modelled in Blender (cage + subdivision, mirrored face), exported as line JSON.
# blender -b --factory-startup -P nebuta_blender.py -- --json <out.json> --prev <dir> --tag v1 [--render 1]
import bpy, bmesh, math, json, sys, os
from math import sin, cos, pi, sqrt, radians
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
def arg(k, d=None):
    return argv[argv.index(k) + 1] if k in argv else d
OUT_JSON = arg('--json')
PREV = arg('--prev')
TAG = arg('--tag', 'v1')
RENDER = arg('--render', '1') == '1'

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
SC = bpy.context.scene

def V(x, y, z): return Vector((x, y, z))

# ---------------------------------------------------------------- parts (export order = assembly order)
ORDER = [
    ('base', False, 0.62), ('wheels', False, 0.62), ('lanterns', False, 0.7),
    ('torso', False, 0.62), ('armour', False, 0.62),
    ('head', False, 0.34), ('face', False, 0.85), ('pupils', True, 1.0), ('mouth', True, 1.0),
    ('helmet', False, 0.55), ('horns', False, 0.8), ('hair', False, 0.5),
    ('arm_l', False, 0.6), ('sword', False, 0.85), ('arm_r', False, 0.6), ('hand', False, 0.8),
]
PARTS = {n: {'red': r, 'alpha': a, 'objs': []} for n, r, a in ORDER}

def apply_mods(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(ev)
    old = ob.data
    ob.modifiers.clear()
    ob.data = me
    bpy.data.meshes.remove(old)

def make(part, bm, sub=0, mirror=False, name=None):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name or part)
    bm.to_mesh(me)
    bm.free()
    at = me.attributes.new('cage', 'BOOLEAN', 'EDGE')
    at.data.foreach_set('value', [True] * len(me.edges))
    ob = bpy.data.objects.new(name or part, me)
    SC.collection.objects.link(ob)
    if mirror:
        m = ob.modifiers.new('mir', 'MIRROR')
        m.use_axis[0] = True
        m.use_mirror_merge = False
    if sub:
        s = ob.modifiers.new('sub', 'SUBSURF')
        s.levels = sub
        s.render_levels = sub
    if mirror or sub:
        apply_mods(ob)
    PARTS[part]['objs'].append(ob)
    return ob

# ---------------------------------------------------------------- cage builders
def bm_qsphere(res):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2.0)
    if res > 1:
        bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=res - 1, use_grid_fill=True)
    for v in bm.verts:
        x, y, z = v.co
        v.co = V(x * sqrt(max(0, 1 - y * y / 2 - z * z / 2 + y * y * z * z / 3)),
                 y * sqrt(max(0, 1 - z * z / 2 - x * x / 2 + z * z * x * x / 3)),
                 z * sqrt(max(0, 1 - x * x / 2 - y * y / 2 + x * x * y * y / 3)))
    return bm

def bm_box(sx, sy, sz, cuts=0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    if cuts:
        bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=cuts, use_grid_fill=True)
    bm.transform(Matrix.Diagonal((sx, sy, sz, 1)))
    return bm

def bm_lathe(prof, segs, a0=0.0, a1=2 * pi, sy=1.0):
    """revolve (r, z) around Z; r=0 rows collapse to one vertex"""
    bm = bmesh.new()
    full = abs((a1 - a0) - 2 * pi) < 1e-6
    na = segs if full else segs + 1
    angs = [a0 + (a1 - a0) * i / segs for i in range(na)]
    rows = []
    for r, z in prof:
        if r < 1e-7:
            rows.append([bm.verts.new((0, 0, z))])
        else:
            rows.append([bm.verts.new((r * cos(a), r * sin(a) * sy, z)) for a in angs])
    for i in range(len(rows) - 1):
        A, B = rows[i], rows[i + 1]
        for j in range(segs):
            j2 = (j + 1) % na if full else j + 1
            if len(A) == 1 and len(B) == 1:
                continue
            if len(A) == 1:
                bm.faces.new((A[0], B[j], B[j2]))
            elif len(B) == 1:
                bm.faces.new((A[j], A[j2], B[0]))
            else:
                bm.faces.new((A[j], A[j2], B[j2], B[j]))
    return bm

def spline(ctrl, n, closed=False):
    P = [Vector(c) for c in ctrl]
    if closed:
        m = len(P)
        out = []
        for i in range(n):
            t = i / n * m
            k = int(t) % m
            u = t - int(t)
            p0, p1, p2, p3 = P[(k - 1) % m], P[k], P[(k + 1) % m], P[(k + 2) % m]
            out.append(cr(p0, p1, p2, p3, u))
        return out
    if len(P) == 2:
        return [P[0].lerp(P[1], i / (n - 1)) for i in range(n)]
    ext = [P[0] * 2 - P[1]] + P + [P[-1] * 2 - P[-2]]
    segs = len(P) - 1
    out = []
    for i in range(n):
        t = i / (n - 1) * segs
        k = min(int(t), segs - 1)
        u = t - k
        out.append(cr(ext[k], ext[k + 1], ext[k + 2], ext[k + 3], u))
    return out

def cr(p0, p1, p2, p3, u):
    u2, u3 = u * u, u * u * u
    return 0.5 * ((2 * p1) + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u2 + (-p0 + 3 * p1 - 3 * p2 + p3) * u3)

def bm_tube(pts, rad, ring=6, up=(0, 0, 1), cap0='flat', cap1='point', closed=False, roll=0.0):
    """sweep an ellipse (a along N, b along B) along pts; rad(t) -> (a, b); caps: 'flat' | 'point' | None"""
    bm = bmesh.new()
    n = len(pts)
    T = []
    for i in range(n):
        if closed:
            d = pts[(i + 1) % n] - pts[(i - 1) % n]
        else:
            d = pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]
        T.append(d.normalized())
    up = Vector(up)
    N0 = up - T[0] * up.dot(T[0])
    if N0.length < 1e-6:
        N0 = T[0].orthogonal()
    N = [N0.normalized()]
    for i in range(1, n):
        q = T[i - 1].rotation_difference(T[i])
        v = q @ N[-1]
        v = v - T[i] * v.dot(T[i])
        N.append(v.normalized())
    rings = []
    for i in range(n):
        t = i / n if closed else (i / (n - 1) if n > 1 else 0)
        if not closed and ((i == n - 1 and cap1 == 'point') or (i == 0 and cap0 == 'point')):
            rings.append([bm.verts.new(pts[i])])
            continue
        a, b = rad(t)
        B = T[i].cross(N[i])
        rings.append([bm.verts.new(pts[i] + N[i] * (a * cos(2 * pi * j / ring + roll)) + B * (b * sin(2 * pi * j / ring + roll)))
                      for j in range(ring)])
    pairs = [(i, i + 1) for i in range(n - 1)] + ([(n - 1, 0)] if closed else [])
    for i0, i1 in pairs:
        A, Bv = rings[i0], rings[i1]
        for j in range(ring):
            j2 = (j + 1) % ring
            if len(Bv) == 1:
                bm.faces.new((A[j], A[j2], Bv[0]))
            elif len(A) == 1:
                bm.faces.new((A[0], Bv[j2], Bv[j]))
            else:
                bm.faces.new((A[j], A[j2], Bv[j2], Bv[j]))
    if not closed:
        if cap0 == 'flat' and len(rings[0]) > 2:
            bm.faces.new(rings[0])
        if cap1 == 'flat' and len(rings[-1]) > 2:
            bm.faces.new(rings[-1])
    return bm

def taper(a0, a1, b0=None, b1=None, pw=1.0):
    b0 = a0 if b0 is None else b0
    b1 = a1 if b1 is None else b1
    return lambda t: (a0 + (a1 - a0) * t ** pw, b0 + (b1 - b0) * t ** pw)

def join_bm(*bms):
    out = bmesh.new()
    for b in bms:
        me = bpy.data.meshes.new('tmp')
        b.to_mesh(me)
        b.free()
        out.from_mesh(me)
        bpy.data.meshes.remove(me)
    return out

def TR(loc=(0, 0, 0), rx=0.0, ry=0.0, rz=0.0, s=(1, 1, 1)):
    return (Matrix.Translation(Vector(loc)) @ Matrix.Rotation(rz, 4, 'Z') @ Matrix.Rotation(ry, 4, 'Y')
            @ Matrix.Rotation(rx, 4, 'X') @ Matrix.Diagonal((s[0], s[1], s[2], 1)))

def bvh_of(ob):
    return BVHTree.FromObject(ob, bpy.context.evaluated_depsgraph_get())

def front_y(bvh, x, z, guess):
    hit = bvh.ray_cast(V(x, -20, z), V(0, 1, 0))
    if hit[0] is not None:
        return hit[0].y
    return bvh.find_nearest(V(x, guess, z))[0].y

# ================================================================ FLOAT BASE (台車)
DECK = 0.55
def boxat(sx, sy, sz, loc, cuts=0):
    b = bm_box(sx, sy, sz, cuts)
    b.transform(Matrix.Translation(V(*loc)))
    return b
make('base', boxat(2.9, 1.42, 0.08, (0, 0, DECK - 0.04)), name='deck')
# pleated skirt: zigzag around the rectangle, extruded between two heights
def skirt():
    bm = bmesh.new()
    X, Y, PL, AMP = 1.38, 0.64, 0.08, 0.028
    corners = [(-X, -Y), (X, -Y), (X, Y), (-X, Y)]
    pts = []
    for i, (x0, y0) in enumerate(corners):
        x1, y1 = corners[(i + 1) % 4]
        L = math.hypot(x1 - x0, y1 - y0)
        nseg = round(L / PL)
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        for j in range(nseg):
            t = j * L / nseg
            o = AMP if j % 2 else 0.0
            pts.append((x0 + ux * t + uy * o, y0 + uy * t - ux * o))
    lo = [bm.verts.new((x, y, 0.25)) for x, y in pts]
    hi = [bm.verts.new((x, y, DECK - 0.08)) for x, y in pts]
    m = len(pts)
    for j in range(m):
        j2 = (j + 1) % m
        bm.faces.new((lo[j], lo[j2], hi[j2], hi[j]))
    return bm
make('base', skirt(), name='skirt')
# chassis beam under the skirt
make('base', boxat(2.7, 1.2, 0.05, (0, 0, 0.225)), name='chassis')
# wheels: axis along y, sitting just outside the skirt
wb = []
for x in (-1.0, 1.0):
    for y in (-0.71, 0.71):
        w = bm_lathe([(0.035, -0.045), (0.155, -0.045), (0.155, 0.045), (0.035, 0.045)], 12)
        w.transform(TR((x, y, 0.155), rx=pi / 2))
        wb.append(w)
make('wheels', join_bm(*wb), name='wheels')
# front-corner lanterns on poles
LANT = [(0, -0.02), (0.05, -0.02), (0.05, 0), (0.1, 0.05), (0.12, 0.13), (0.1, 0.21), (0.05, 0.26), (0.05, 0.28), (0, 0.28)]
lb = []
for x in (-1.32, 1.32):
    lb.append(bm_tube(spline([V(x, -0.62, DECK), V(x, -0.62, 1.08)], 2), lambda t: (0.017, 0.017), ring=4, cap0='flat', cap1='flat'))
    lb.append(bm_tube(spline([V(x, -0.62, 1.06), V(x, -0.8, 1.06)], 2), lambda t: (0.013, 0.013), ring=4, cap0='flat', cap1='flat'))
    l = bm_lathe([(r * 1.25, z * 1.25) for r, z in LANT], 10)
    l.transform(Matrix.Translation(V(x, -0.8, 0.7)))
    lb.append(l)
make('lanterns', join_bm(*lb), name='lanterns')

# ================================================================ BODY
def torso_ring(z, rx, ry, n=12, sq=0.75, yo=0.05):
    out = []
    for k in range(n):
        a = -pi / 2 + 2 * pi * k / n
        c, s = cos(a), sin(a)
        out.append((rx * math.copysign(abs(c) ** sq, c), yo + ry * math.copysign(abs(s) ** sq, s), z))
    return out
def torso():
    bm = bmesh.new()
    rows = [(DECK, 0.64, 0.42), (0.8, 0.62, 0.42), (1.05, 0.7, 0.45), (1.3, 0.86, 0.46), (1.5, 0.86, 0.42), (1.64, 0.54, 0.32)]
    R = [[bm.verts.new(p) for p in torso_ring(*r)] for r in rows]
    top = bm.verts.new((0, 0.05, 1.7))
    n = len(R[0])
    for i in range(len(R) - 1):
        for j in range(n):
            j2 = (j + 1) % n
            bm.faces.new((R[i][j], R[i][j2], R[i + 1][j2], R[i + 1][j]))
    for j in range(n):
        bm.faces.new((R[-1][j], R[-1][(j + 1) % n], top))
    return bm
TORSO = make('torso', torso(), sub=1, name='torso')
tb = bvh_of(TORSO)
# belt (obi)
belt = [V(*p) for p in torso_ring(0.78, 0.65, 0.45, n=24)]
make('torso', bm_tube(belt, lambda t: (0.065, 0.03), ring=4, up=(0, 0, 1), closed=True), name='belt')
ks = bm_lathe([(0.71, 0.76), (0.79, 0.66), (0.75, 0.66), (0.85, 0.555)], 12, sy=0.68)
ks.transform(Matrix.Translation(V(0, 0.05, 0)))
make('torso', ks, name='kusazuri')
# crossed collar: two flat bands on the chest surface, one over the other
def collar(sx, lift):
    ctrl = [(0.36 * sx, 1.68), (0.2 * sx, 1.42), (0.02 * sx, 1.15), (-0.12 * sx, 0.97)]
    pts = spline([V(x, 0, z) for x, z in ctrl], 12)
    pts = [V(p.x, front_y(tb, p.x, p.z, -0.4) - lift, p.z) for p in pts]
    return bm_tube(pts, lambda t: (0.022, 0.08), ring=4, up=(0, -1, 0), cap0='flat', cap1='flat')
make('torso', join_bm(collar(1, 0.05), collar(-1, 0.025)), sub=1, name='collar')
# shoulder caps and hanging shoulder plates (osode), mirrored
pb = bm_qsphere(3)
pb.transform(TR((0.84, 0.04, 1.54), ry=-0.35, s=(0.34, 0.36, 0.21)))
make('armour', pb, sub=1, mirror=True, name='pauldron')
ob = bm_box(0.62, 0.07, 0.68, cuts=2)
for v in ob.verts:
    v.co.y += 0.2 * (v.co.x / 0.31) ** 2
ob.transform(TR((1.08, 0.02, 1.2), ry=-0.42, rz=0.55))
make('armour', ob, sub=1, mirror=True, name='osode')

# ================================================================ HEAD
HC = V(0, -0.08, 2.22)
RX, RY, RZ = 0.66, 0.52, 0.7
def head():
    bm = bm_qsphere(6)
    p = 0.74
    for v in bm.verts:
        ux, uy, uz = v.co
        sx = math.copysign(abs(ux) ** p, ux)
        sy = math.copysign(abs(uy) ** 0.85, uy)
        sz = math.copysign(abs(uz) ** p, uz)
        x, y, z = RX * sx, RY * sy, RZ * sz
        x *= 1 + 0.16 * max(0, 1 - abs(uz + 0.3) / 0.6)        # broad cheeks / jaw
        if uz < -0.6:
            x *= 1 - 0.25 * (-uz - 0.6) / 0.4                    # chin narrows a little
        if uy < 0:
            y -= 0.07 * max(0, 1 - abs(uz + 0.2) / 0.75) * (-uy)  # mid face comes forward
            if uz > 0.3:
                y += 0.14 * (uz - 0.3) * (-uy)                   # forehead slopes back
        v.co = V(x, y, z) + HC
    return bm
HEAD = make('head', head(), sub=1, name='head')
hb = bvh_of(HEAD)
def hy(x, z):
    return front_y(hb, x, z, HC.y - 0.3)

def on_face(ctrl, n, lift, liftfn=None):
    pts = spline([V(x, 0, z) for x, z in ctrl], n)
    out = []
    for i, p in enumerate(pts):
        t = i / (n - 1)
        l = lift + (liftfn(t) if liftfn else 0)
        out.append(V(p.x, hy(p.x, p.z) - l, p.z))
    return out

# ---- eyes (mirrored): bulging eyeball, iris ring, red pupil, heavy upper lid with a flicked tail, lower lid
EX, EZ = 0.26, HC.z + 0.06
TILT = -0.26
ERX, ERY, ERZ = 0.17, 0.1, 0.095
ys = hy(EX, EZ)
EC = V(EX, ys + 0.035, EZ)
eb = bm_qsphere(3)
eb.transform(Matrix.Translation(EC) @ Matrix.Rotation(TILT, 4, 'Y') @ Matrix.Diagonal((ERX, ERY, ERZ, 1)))
make('face', eb, sub=1, mirror=True, name='eyeball')
PC = V(EX - 0.035, EC.y - ERY * 0.96, EZ - 0.006)
pu = bm_lathe([(0, 0.014), (0.026, 0.009), (0.042, 0)], 12)
pu.transform(TR(PC, rx=pi / 2))
make('pupils', pu, mirror=True, name='pupil')
ir = bm_lathe([(0.047, 0.0), (0.072, -0.012)], 14)
ir.transform(TR(PC, rx=pi / 2))
make('face', ir, mirror=True, name='iris')
def eye_local(lx, lz):
    c, s = cos(TILT), sin(TILT)
    return EC.x + lx * c + lz * s, EC.z - lx * s + lz * c
up_ctrl = [eye_local(ERX * 1.1 * cos(f), ERZ * 0.95 * sin(f)) for f in (pi, 0.8 * pi, 0.55 * pi, 0.3 * pi, 0.08 * pi)]
up_ctrl += [eye_local(ERX * 1.35, ERZ * 0.45), eye_local(ERX * 1.7, ERZ * 1.0)]
lid = on_face(up_ctrl, 14, 0.03, lambda t: 0.05 * sin(pi * min(1, t * 1.4)))
make('face', bm_tube(lid, lambda t: (0.04, 0.02 + 0.035 * sin(pi * min(1, t * 1.25)) + 0.004), ring=6, up=(0, -1, 0), cap0='point', cap1='point'),
     mirror=True, name='lid_up')
lo_ctrl = [eye_local(ERX * 1.02 * cos(f), ERZ * 1.0 * sin(f)) for f in (1.08 * pi, 1.3 * pi, 1.5 * pi, 1.7 * pi, 1.95 * pi)]
lid2 = on_face(lo_ctrl, 12, 0.012, lambda t: 0.02 * sin(pi * t))
make('face', bm_tube(lid2, lambda t: (0.02, 0.008 + 0.016 * sin(pi * t)), ring=6, up=(0, -1, 0), cap0='point', cap1='point'),
     mirror=True, name='lid_lo')
# ---- brows (mirrored): thick, furrowed, sweeping up and out with flame flicks
BZ = EZ + 0.15
brow = on_face([(0.05, BZ - 0.06), (0.15, BZ - 0.01), (0.29, BZ + 0.07), (0.43, BZ + 0.17), (0.56, BZ + 0.3), (0.66, BZ + 0.46)], 14, 0.07,
               lambda t: 0.03 * (1 - t))
bb = [bm_tube(brow, lambda t: (0.06 * (1 - 0.5 * t), 0.105 * (1 - t) ** 0.55 + 0.008), ring=6, up=(0, -1, 0), cap0='flat', cap1='point')]
for (x0, z0, x1, z1) in [(0.12, BZ + 0.0, 0.14, BZ + 0.15), (0.25, BZ + 0.07, 0.3, BZ + 0.24), (0.38, BZ + 0.15, 0.46, BZ + 0.32), (0.5, BZ + 0.25, 0.6, BZ + 0.42)]:
    fl = on_face([(x0, z0), ((x0 + x1) / 2 + 0.012, (z0 + z1) / 2), (x1, z1)], 6, 0.06)
    bb.append(bm_tube(fl, taper(0.035, 0.004, 0.05, 0.004), ring=5, up=(0, -1, 0), cap0='flat', cap1='point'))
make('face', join_bm(*bb), mirror=True, name='brows')
# furrow ridges between the brows
fu = on_face([(0.035, BZ + 0.03), (0.05, BZ + 0.12), (0.042, BZ + 0.22)], 6, 0.02)
make('face', bm_tube(fu, taper(0.02, 0.006, 0.022, 0.006), ring=5, up=(0, -1, 0), cap0='point', cap1='point'), mirror=True, name='furrow')
# ---- nose: bridge (centred), broad tip, flared wings (mirrored)
NZ = HC.z - 0.15
br = on_face([(0, EZ + 0.04), (0, EZ - 0.08), (0, NZ + 0.03)], 6, 0.02, lambda t: 0.05 * t)
make('face', bm_tube(br, taper(0.04, 0.065, 0.05, 0.1), ring=6, up=(0, -1, 0), cap0='point', cap1='flat'), name='bridge')
nt = bm_qsphere(3)
nt.transform(TR((0, hy(0, NZ) - 0.075, NZ), s=(0.12, 0.09, 0.085)))
make('face', nt, sub=1, name='nose_tip')
nw = bm_qsphere(2)
nw.transform(TR((0.13, hy(0.13, NZ - 0.03) - 0.035, NZ - 0.035), s=(0.085, 0.07, 0.07)))
make('face', nw, sub=1, mirror=True, name='nose_wing')
# ---- carved planes: under-eye ridge and snarling nasolabial fold (mirrored)
ue = on_face([(0.11, EZ - 0.15), (0.25, EZ - 0.18), (0.4, EZ - 0.11), (0.5, EZ - 0.0)], 10, 0.015)
nl = on_face([(0.17, NZ + 0.02), (0.27, NZ - 0.08), (0.35, NZ - 0.22), (0.38, NZ - 0.38)], 10, 0.02)
make('face', join_bm(bm_tube(ue, lambda t: (0.018, 0.008 + 0.022 * sin(pi * t)), ring=5, up=(0, -1, 0), cap0='point', cap1='point'),
                     bm_tube(nl, lambda t: (0.03, 0.01 + 0.03 * sin(pi * min(1, t * 1.1))), ring=5, up=(0, -1, 0), cap0='point', cap1='point')),
     mirror=True, name='ridges')
# ---- mouth: wide open grimace, corners pulled down; layered red lips, recessed red inside, teeth, fangs and tusks
MZ, MW, MH = HC.z - 0.4, 0.33, 0.15
def mpt(f, sx=1.0, sz=1.0):
    return MW * sx * cos(f), MZ + MH * sz * sin(f) - 0.045 * cos(f) ** 2
NL_ = 32
lip_in = [V(x, hy(x, z) - 0.045, z) for x, z in (mpt(2 * pi * i / NL_) for i in range(NL_))]
lip_out = []
for i in range(NL_):
    f = 2 * pi * i / NL_
    x, z = mpt(f, 1.2, 1.42)
    z += 0.012 * sin(6 * f) * (1 if sin(f) > 0 else 0.5)
    lip_out.append(V(x, hy(x, z) - 0.025, z))
make('mouth', join_bm(bm_tube(lip_in, lambda t: (0.045, 0.045 + 0.02 * max(0, sin(2 * pi * t))), ring=6, up=(0, -1, 0), closed=True),
                      bm_tube(lip_out, lambda t: (0.022, 0.026), ring=4, up=(0, -1, 0), closed=True)), name='lips')
def mouth_dish():
    bm = bmesh.new()
    segs = 16
    c = bm.verts.new((0, hy(0, MZ) + 0.08, MZ))
    rows = []
    for r in (0.5, 0.92):
        row = []
        for k in range(segs):
            f = 2 * pi * k / segs
            x = MW * r * cos(f)
            z = MZ + MH * r * sin(f) - 0.045 * cos(f) ** 2 * r
            row.append(bm.verts.new((x, hy(x, z) + 0.08 * (1 - r * r) - 0.005, z)))
        rows.append(row)
    for k in range(segs):
        k2 = (k + 1) % segs
        bm.faces.new((c, rows[0][k], rows[0][k2]))
        bm.faces.new((rows[0][k], rows[1][k], rows[1][k2], rows[0][k2]))
    return bm
make('mouth', mouth_dish(), name='mouth_in')
def zt(x): return MZ + MH * 0.82 * sqrt(max(0, 1 - (x / MW) ** 2)) - 0.045 * (x / MW) ** 2
def zb(x): return MZ - MH * 0.82 * sqrt(max(0, 1 - (x / MW) ** 2)) - 0.045 * (x / MW) ** 2
tb_ = []
for i in range(6):
    x = -0.2 + i * 0.08
    t_ = bm_box(0.074, 0.04, 0.09)
    t_.transform(Matrix.Translation(V(x, hy(x, zt(x) - 0.06) - 0.05, zt(x) - 0.06)))
    tb_.append(t_)
for i in range(5):
    x = -0.16 + i * 0.08
    t_ = bm_box(0.074, 0.04, 0.075)
    t_.transform(Matrix.Translation(V(x, hy(x, zb(x) + 0.05) - 0.045, zb(x) + 0.05)))
    tb_.append(t_)
make('face', join_bm(*tb_), name='teeth')
fx = 0.2
fang = on_face([(fx, zt(fx)), (fx + 0.005, zt(fx) - 0.11), (fx - 0.012, zt(fx) - 0.23)], 6, 0.06)
tx = 0.27
tusk = on_face([(tx, zb(tx) - 0.02), (tx + 0.035, zb(tx) + 0.14), (tx + 0.09, zb(tx) + 0.29)], 7, 0.06, lambda t: 0.06 * t)
make('face', join_bm(bm_tube(fang, taper(0.038, 0.0, 0.038, 0.0), ring=5, up=(0, -1, 0), cap0='flat', cap1='point'),
                     bm_tube(tusk, taper(0.048, 0.0, 0.048, 0.0), ring=5, up=(0, -1, 0), cap0='flat', cap1='point')),
     mirror=True, name='fangs')
# chin ridge
ch = on_face([(-0.17, MZ - 0.24), (0, MZ - 0.29), (0.17, MZ - 0.24)], 8, 0.015)
make('face', bm_tube(ch, lambda t: (0.02, 0.01 + 0.03 * sin(pi * t)), ring=5, up=(0, -1, 0), cap0='point', cap1='point'), name='chin')

# ================================================================ HELMET, HORNS, HAIR
HB = [(0.7, 0.36), (0.7, 0.46), (0.64, 0.62), (0.5, 0.76), (0.28, 0.85), (0, 0.88)]
bw = bm_lathe(HB, 12, sy=0.88)
bw.transform(Matrix.Translation(HC))
make('helmet', bw, sub=1, name='bowl')
vs = bm_lathe([(0.7, 0.42), (0.84, 0.35)], 8, a0=radians(-140), a1=radians(-40), sy=0.88)
vs.transform(Matrix.Translation(HC))
make('helmet', vs, name='visor')
sk = bm_lathe([(0.7, 0.38), (0.84, 0.24), (0.8, 0.23), (0.95, 0.08), (0.91, 0.07), (1.06, -0.08)], 16, a0=radians(-28), a1=radians(208), sy=0.92)
sk.transform(Matrix.Translation(HC))
make('helmet', sk, name='shikoro')
pl = bm_box(0.38, 0.06, 0.15, cuts=1)
pl.transform(Matrix.Translation(HC + V(0, -0.635, 0.5)))
make('helmet', pl, sub=1, name='horn_plate')
cr_ = bm_lathe([(0, 0.03), (0.06, 0.024), (0.12, 0.0)], 12)
cr_.transform(TR(HC + V(0, -0.58, 0.68), rx=pi / 2))
make('helmet', cr_, name='crest')
horn = spline([HC + V(*p) for p in [(0.09, -0.66, 0.48), (0.26, -0.71, 0.6), (0.48, -0.7, 0.78), (0.66, -0.65, 0.97), (0.72, -0.58, 1.13)]], 14)
make('horns', bm_tube(horn, lambda t: (0.03 * (1 - 0.6 * t), 0.085 * (1 - t) ** 0.8 + 0.004), ring=6, up=(0, 1, 0), cap0='flat', cap1='point'),
     mirror=True, name='horn')
# wild hair: flat flame-like locks fanning out from under the helmet, behind the face
hl = []
for e_deg, L in [(-64, 0.62), (-40, 0.78), (-16, 0.88), (8, 0.86), (30, 0.74), (50, 0.56)]:
    e = radians(e_deg)
    d = V(cos(e), 0.55, sin(e)).normalized()
    pp = V(-sin(e), 0, cos(e))
    b = HC + V(0.52 * cos(e), 0.12, 0.56 * sin(e))
    ctrl = [b, b + d * L * 0.3 - pp * 0.04, b + d * L * 0.62 - pp * 0.07 + V(0, 0.04, 0),
            b + d * L * 0.88 + pp * 0.07 + V(0, 0.08, 0), b + d * L + pp * 0.17 + V(0, 0.1, 0)]
    pts = spline(ctrl, 11)
    hl.append(bm_tube(pts, lambda t: (0.04 * (1 - t) + 0.005, 0.15 * (1 - t) ** 0.65 + 0.005), ring=5, up=(0, 1, 0), cap0='flat', cap1='point'))
make('hair', join_bm(*hl), mirror=True, name='hair')

HS = 1.22
PIV = V(0, HC.y, HC.z - RZ)
MSC = Matrix.Translation(PIV) @ Matrix.Diagonal((HS, HS, HS, 1)) @ Matrix.Translation(-PIV)
for n in ('head', 'face', 'pupils', 'mouth', 'helmet', 'horns', 'hair'):
    for ob in PARTS[n]['objs']:
        ob.matrix_world = MSC @ ob.matrix_world
HCS = PIV + (HC - PIV) * HS

# ================================================================ ARMS, SWORD, HAND
S1, E1, F1 = V(-0.82, 0.04, 1.5), V(-1.42, -0.1, 1.84), V(-1.42, -0.24, 2.38)
ab = [bm_tube(spline([S1, (S1 + E1) / 2 + V(-0.04, -0.03, 0.03), E1], 6), taper(0.24, 0.19), ring=8, cap0='flat', cap1='flat'),
      bm_tube(spline([E1, (E1 + F1) / 2 + V(-0.03, -0.02, 0), F1], 6), taper(0.18, 0.13), ring=8, cap0='flat', cap1='flat')]
el = bm_qsphere(2)
el.transform(TR(E1, s=(0.19, 0.19, 0.19)))
ab.append(el)
make('arm_l', join_bm(*ab), name='arm_l')
D = V(-0.3, 0.05, 1).normalized()
fq = D.to_track_quat('Z', 'Y').to_matrix().to_4x4()
fi = bm_box(0.27, 0.24, 0.28, cuts=1)
fi.transform(Matrix.Translation(F1) @ fq)
make('arm_l', fi, sub=1, name='fist')
grip = bm_tube(spline([F1 - D * 0.2, F1 + D * 0.23], 4), lambda t: (0.036, 0.036), ring=6, cap0='flat', cap1='flat')
tsuba = bm_lathe([(0.03, -0.013), (0.11, -0.013), (0.11, 0.013), (0.03, 0.013), (0.03, -0.013)], 12)
tsuba.transform(Matrix.Translation(F1 + D * 0.25) @ fq)
K = V(-D.z, 0, D.x).normalized() * -1
B0 = F1 + D * 0.27
LB = 0.92
blade = [B0 + D * LB * (i / 13) + K * 0.14 * (i / 13) ** 2 for i in range(14)]
bl = bm_tube(blade, lambda t: (0.012, 0.048 * (1 - 0.35 * t)), ring=4, up=(0, 1, 0), cap0='flat', cap1='point')
make('sword', join_bm(grip, tsuba, bl), name='sword')
S2, E2, W2 = V(0.82, 0.04, 1.5), V(1.32, -0.3, 1.32), V(1.24, -0.8, 1.58)
ar = [bm_tube(spline([S2, (S2 + E2) / 2 + V(0.04, 0, -0.04), E2], 6), taper(0.24, 0.19), ring=8, cap0='flat', cap1='flat'),
      bm_tube(spline([E2, (E2 + W2) / 2 + V(0.03, 0, -0.03), W2], 6), taper(0.18, 0.11), ring=8, cap0='flat', cap1='flat')]
el2 = bm_qsphere(2)
el2.transform(TR(E2, s=(0.19, 0.19, 0.19)))
ar.append(el2)
make('arm_r', join_bm(*ar), name='arm_r')
# open hand, palm toward the viewer, fingers spread
PCn = W2 + V(0, -0.03, 0.17)
pm = bm_box(0.34, 0.1, 0.36, cuts=1)
pm.transform(TR(PCn, rx=0.15))
make('hand', pm, sub=1, name='palm')
fg = []
for dx, ang, L in [(-0.12, -0.32, 0.3), (-0.042, -0.1, 0.35), (0.042, 0.1, 0.33), (0.12, 0.32, 0.26)]:
    b = PCn + V(dx, 0.0, 0.16)
    d = V(sin(ang), -0.12, cos(ang)).normalized()
    pts = spline([b, b + d * L * 0.45, b + d * L * 0.8 + V(0, -0.04, 0), b + d * L + V(0, -0.1, -0.02)], 8)
    fg.append(bm_tube(pts + [pts[-1] + (pts[-1] - pts[-2]).normalized() * 0.03], taper(0.048, 0.03), ring=6, cap0='flat', cap1='point'))
tb0 = PCn + V(-0.15, -0.02, -0.07)
fg.append(bm_tube(spline([tb0, tb0 + V(-0.12, -0.06, 0.06), tb0 + V(-0.21, -0.1, 0.15), tb0 + V(-0.25, -0.13, 0.23)], 8), taper(0.055, 0.036), ring=6, cap0='flat', cap1='flat'))
make('hand', join_bm(*fg), name='fingers')

# ================================================================ EXPORT
def export(path):
    out = []
    allp = []
    for name, red, alpha in ORDER:
        P, E, F = [], [], []
        for ob in PARTS[name]['objs']:
            me = ob.data
            me.calc_loop_triangles()
            off = len(P)
            mw = ob.matrix_world
            for v in me.vertices:
                c = mw @ v.co
                P.append((c.x, c.z, -c.y))
            cage = me.attributes.get('cage')
            for e in me.edges:
                if cage is None or cage.data[e.index].value:
                    E += [e.vertices[0] + off, e.vertices[1] + off]
            for t in me.loop_triangles:
                F += [t.vertices[0] + off, t.vertices[1] + off, t.vertices[2] + off]
        out.append({'name': name, 'red': red, 'alpha': alpha, 'P': P, 'edges': E, 'faces': F})
        allp += P
    mn = [min(p[i] for p in allp) for i in range(3)]
    mx = [max(p[i] for p in allp) for i in range(3)]
    s = 2.7 / (mx[1] - mn[1])
    cx, cz = (mn[0] + mx[0]) / 2, (mn[2] + mx[2]) / 2
    Q = 1000
    parts = []
    nv = ne = nf = 0
    for o in out:
        pos = []
        for x, y, z in o['P']:
            pos += [round((x - cx) * s * Q), round((y - mn[1]) * s * Q), round((z - cz) * s * Q)]
        parts.append({'name': o['name'], 'red': o['red'], 'alpha': o['alpha'], 'positions': pos, 'edges': o['edges'], 'faces': o['faces']})
        nv += len(o['P']); ne += len(o['edges']) // 2; nf += len(o['faces']) // 3
        print('  part %-9s verts %5d edges %5d tris %5d' % (o['name'], len(o['P']), len(o['edges']) // 2, len(o['faces']) // 3))
    doc = {'q': Q, 'note': 'Nebuta lantern float, modelled in Blender; positions are ints / q, y up, facing +z, base on y=0',
           'size': [round((mx[0] - mn[0]) * s, 3), 2.7, round((mx[2] - mn[2]) * s, 3)], 'parts': parts}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, separators=(',', ':'))
    print('TOTAL verts %d edges %d tris %d  json %d bytes' % (nv, ne, nf, os.path.getsize(path)))

if OUT_JSON:
    export(OUT_JSON)

# ================================================================ PREVIEW RENDERS
if RENDER and PREV:
    os.makedirs(PREV, exist_ok=True)
    SC.render.engine = 'BLENDER_WORKBENCH'
    SC.render.resolution_x = SC.render.resolution_y = 1000
    SC.render.resolution_percentage = 100
    SC.view_settings.view_transform = 'Standard'
    if SC.world is None:
        SC.world = bpy.data.worlds.new('w')
    sh = SC.display.shading
    sh.light = 'STUDIO'
    sh.color_type = 'OBJECT'
    sh.show_cavity = True
    sh.show_object_outline = True
    SC.world.color = (0.012, 0.012, 0.014)
    cd = bpy.data.cameras.new('cam')
    cam = bpy.data.objects.new('cam', cd)
    SC.collection.objects.link(cam)
    SC.camera = cam
    objs = [ob for n in PARTS for ob in PARTS[n]['objs']]
    for n in PARTS:
        for ob in PARTS[n]['objs']:
            ob.color = (0.78, 0.06, 0.18, 1) if PARTS[n]['red'] else (0.85, 0.82, 0.76, 1)
    def shoot(path, loc, target, lens):
        cam.location = loc
        cam.rotation_euler = (target - loc).to_track_quat('-Z', 'Y').to_euler()
        cd.lens = lens
        SC.render.filepath = path
        bpy.ops.render.render(write_still=True)
    tgt = V(0, 0, 1.8)
    a = radians(28)
    q34 = tgt + V(sin(a), -cos(a), 0.22) * 11
    shoot(os.path.join(PREV, f'{TAG}-34-solid.png'), q34, tgt, 62)
    shoot(os.path.join(PREV, f'{TAG}-face-solid.png'), HCS + V(0.0, -6, 0.15), HCS + V(0, 0, 0.1), 85)
    # line look: dark occluders + wireframe copies in flat light (close to the site's rendering)
    sh.light = 'FLAT'
    sh.show_cavity = False
    sh.show_object_outline = False
    SC.world.color = (0.011, 0.011, 0.012)
    for n in PARTS:
        for ob in PARTS[n]['objs']:
            ob.color = (0.011, 0.011, 0.012, 1)
            w = ob.copy()
            w.data = ob.data.copy()
            cg = w.data.attributes.get('cage')
            if cg is not None:
                bmw = bmesh.new()
                bmw.from_mesh(w.data)
                lay = bmw.edges.layers.bool.get('cage')
                drop = [e for e in bmw.edges if lay is not None and not e[lay]]
                if drop:
                    bmesh.ops.dissolve_edges(bmw, edges=drop, use_verts=False, use_face_split=False)
                bmw.to_mesh(w.data)
                bmw.free()
            SC.collection.objects.link(w)
            m = w.modifiers.new('wf', 'WIREFRAME')
            m.thickness = 0.0075
            m.use_replace = True
            m.use_even_offset = False
            al = PARTS[n]['alpha']
            w.color = (0.78, 0.03, 0.09, 1) if PARTS[n]['red'] else (0.9 * al, 0.86 * al, 0.79 * al, 1)
            m2 = ob.modifiers.new('shr', 'DISPLACE')
            m2.strength = -0.004
    shoot(os.path.join(PREV, f'{TAG}-34-line.png'), q34, tgt, 62)
    shoot(os.path.join(PREV, f'{TAG}-face-line.png'), HCS + V(0.0, -6, 0.15), HCS + V(0, 0, 0.1), 85)
print('DONE')
