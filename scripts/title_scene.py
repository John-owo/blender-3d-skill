r"""Blender template: lit 3D title shot (extruded text + metal accent on a studio floor, orbiting camera, depth of
field), rendered with Cycles on the GPU to a PNG sequence and encoded to mp4 with ffmpeg.

usage:
  "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" -b --factory-startup -P title_scene.py -- ^
      --out D:\video-agent\<slug>\source\generated\title.mp4 [--text "標題"] [--sub "副標"] [--seconds 5] [--fps 30]
      [--size 1920x1080] [--samples 64] [--font C:\Windows\Fonts\msjhbd.ttc] [--accent 1f5fbf] [--text-size 0.6] [--still 30]

--still N renders only frame N to <out>.png: use it to check the look before paying for the whole animation.
Copy this file per shot and edit the scene section; keep the render/encode section as is.
"""
import math, os, subprocess, sys
import bpy

a = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []


def opt(name, default=None):
    return a[a.index(name) + 1] if name in a else default


OUT = os.path.abspath(opt('--out', 'title.mp4'))
FPS = int(opt('--fps', 30))
N = round(float(opt('--seconds', 5)) * FPS)
W, H = (int(v) for v in opt('--size', '1920x1080').split('x'))
ACC = tuple(int(opt('--accent', '1f5fbf')[i:i + 2], 16) / 255 for i in (0, 2, 4))
FONT = opt('--font', r'C:\Windows\Fonts\msjhbd.ttc')

# ---------- scene ----------
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
world = bpy.data.worlds.new('w'); sc.world = world
world.use_nodes = True
world.node_tree.nodes['Background'].inputs[0].default_value = (0.012, 0.014, 0.02, 1)


def mat(name, color, metallic=0.0, rough=0.4):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Metallic'].default_value = metallic
    b.inputs['Roughness'].default_value = rough
    return m


bpy.ops.mesh.primitive_plane_add(size=60)
bpy.context.object.data.materials.append(mat('floor', (0.03, 0.035, 0.045), 0.0, 0.22))

font = bpy.data.fonts.load(FONT) if os.path.exists(FONT) else None


def text(body, size, z, extrude, material):
    bpy.ops.object.text_add(location=(0, 0, z), rotation=(math.radians(90), 0, 0))
    o = bpy.context.object
    o.data.body = body
    if font: o.data.font = font
    o.data.align_x = 'CENTER'
    o.data.size, o.data.extrude, o.data.bevel_depth, o.data.bevel_resolution = size, extrude, size * 0.012, 3
    o.data.materials.append(material)
    return o


title = text(opt('--text', '衛星定位終端'), float(opt('--text-size', 0.6)), 0.75, 0.08, mat('title', (0.82, 0.83, 0.85), 1.0, 0.28))
sub = text(opt('--sub', 'SatLoRa Beacon'), 0.32, 0.22, 0.03, mat('sub', ACC, 0.2, 0.35))

bpy.ops.mesh.primitive_torus_add(location=(0, 1.6, 1.3), rotation=(math.radians(72), 0, 0), major_radius=2.4, minor_radius=0.035,
                                 major_segments=128, minor_segments=24)
ring = bpy.context.object
bpy.ops.object.shade_smooth()
em = bpy.data.materials.new('ring'); em.use_nodes = True
e = em.node_tree.nodes['Principled BSDF']
e.inputs['Base Color'].default_value = (*ACC, 1)
e.inputs['Emission Color'].default_value = (*ACC, 1)
e.inputs['Emission Strength'].default_value = 6.0
ring.data.materials.append(em)
ring.rotation_euler[2] = 0
ring.keyframe_insert('rotation_euler', frame=1)
ring.rotation_euler[2] = math.radians(60)
ring.keyframe_insert('rotation_euler', frame=N)


def area(loc, energy, size, color=(1, 1, 1)):
    bpy.ops.object.light_add(type='AREA', location=loc)
    o = bpy.context.object
    o.data.energy, o.data.size, o.data.color = energy, size, color
    c = o.constraints.new('TRACK_TO'); c.target = title; c.track_axis = 'TRACK_NEGATIVE_Z'; c.up_axis = 'UP_Y'


area((-4.5, -4.0, 4.5), 900, 4.0, (1.0, 0.96, 0.9))    # key
area((5.0, -2.5, 2.0), 260, 5.0, (0.75, 0.85, 1.0))    # fill
area((0.0, 4.5, 3.5), 700, 2.5, ACC)                   # rim from behind, in the accent colour

# camera on an orbiting pivot, slow push-in, focus on the title
bpy.ops.object.empty_add(location=(0, 0, 0.7)); pivot = bpy.context.object
bpy.ops.object.camera_add(location=(0, -7.2, 1.25)); cam = bpy.context.object
cam.parent = pivot
c = cam.constraints.new('TRACK_TO'); c.target = pivot; c.track_axis = 'TRACK_NEGATIVE_Z'; c.up_axis = 'UP_Y'
cam.data.lens = 55
cam.data.dof.use_dof, cam.data.dof.focus_object, cam.data.dof.aperture_fstop = True, title, 2.8
sc.camera = cam
pivot.rotation_euler[2] = math.radians(-14); pivot.keyframe_insert('rotation_euler', frame=1)
pivot.rotation_euler[2] = math.radians(14); pivot.keyframe_insert('rotation_euler', frame=N)
cam.location[1] = -7.2; cam.keyframe_insert('location', frame=1)
cam.location[1] = -6.4; cam.keyframe_insert('location', frame=N)
for ob in (pivot, cam, ring):   # constant-speed moves read as a deliberate camera, eased ones as a slideshow
    act = ob.animation_data.action
    curves = getattr(act, 'fcurves', None)
    if curves is None:          # Blender 4.4+/5: slotted actions keep curves in layers/strips/channelbags
        curves = [fc for layer in act.layers for strip in layer.strips for bag in strip.channelbags for fc in bag.fcurves]
    for fc in curves:
        for kp in fc.keyframe_points: kp.interpolation = 'LINEAR'

# ---------- render ----------
sc.render.engine = 'CYCLES'
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = W, H, 100
sc.render.fps, sc.frame_start, sc.frame_end = FPS, 1, N
sc.cycles.samples = int(opt('--samples', 64))
sc.cycles.use_denoising = True
sc.view_settings.view_transform = 'AgX'
prefs = bpy.context.preferences.addons['cycles'].preferences
device = 'CPU'
for kind in ('OPTIX', 'CUDA', 'HIP', 'ONEAPI'):   # NVIDIA first, then AMD (HIP, e.g. RX 9070 XT), then Intel
    try:
        prefs.compute_device_type = kind
        prefs.get_devices()
        gpus = [d for d in prefs.devices if d.type == kind]
        if gpus:
            for d in prefs.devices: d.use = d.type == kind
            sc.cycles.device = 'GPU'; device = f'{kind}: {gpus[0].name}'
            break
    except Exception:
        continue
print('RENDER DEVICE', device)
sc.render.image_settings.file_format = 'PNG'
if opt('--still'):
    sc.frame_set(int(opt('--still')))
    sc.render.filepath = os.path.splitext(OUT)[0] + '.png'
    bpy.ops.render.render(write_still=True)
    print('STILL', sc.render.filepath)
else:
    frames = os.path.splitext(OUT)[0] + '_frames'
    os.makedirs(frames, exist_ok=True)
    sc.render.filepath = os.path.join(frames, 'f_')
    bpy.ops.render.render(animation=True)
    r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-framerate', str(FPS), '-start_number', '1', '-i', os.path.join(frames, 'f_%04d.png'),
                        '-c:v', 'libx264', '-preset', 'slow', '-crf', '16', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', OUT])
    print('VIDEO', OUT if r.returncode == 0 else 'ffmpeg failed')
