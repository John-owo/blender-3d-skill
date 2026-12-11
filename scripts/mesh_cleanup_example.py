"""把「別的工具產生的網格」整理成能用的模型（Blender 背景模式）。

適用：照片建模（Meshroom／COLMAP／RealityScan）掃出來的、AI 圖轉 3D（TripoSR、
Stable Fast 3D、Hunyuan3D、TRELLIS 等）生成的 glb／obj／ply／stl。

做的事（依序）：匯入 → 合併 → 清掉游離碎片與重複點 → 換成 Z 向上、底在 z=0、
置中 → 縮放到指定高度 → 減面到目標三角面數 → 平滑著色 → 匯出 GLB
→ 出 4 張 Workbench 預覽（正面、側面、3/4、俯視）。

執行：
  blender.exe -b --factory-startup -P mesh_cleanup_example.py -- \
      --in <輸入檔> --out <輸出.glb> --prev <預覽資料夾> \
      [--height 2.7] [--faces 20000] [--min-island 0.01] [--up Y|Z] [--tag v1]

--up 是輸入檔「哪一軸朝上」：glTF／多數 AI 工具是 Y，照片建模工具多半是 Z 或要看掃描設定。
不確定就先用預覽圖看，躺著或倒著就換 --up 重跑。
--min-island 是碎片門檻（占最大塊體積外框對角線的比例），低於它的游離塊會被刪。

腳本不會替你補洞或重建拓樸；掃描出來破很大的網格要先在原工具裡修，或人工處理。
"""
import bpy, bmesh, sys, os, math, argparse
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--in", dest="src", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--prev", default=None)
ap.add_argument("--height", type=float, default=2.7)
ap.add_argument("--faces", type=int, default=20000, help="減面目標（三角面）；0 = 不減")
ap.add_argument("--min-island", type=float, default=0.01)
ap.add_argument("--up", default="Y", choices=["Y", "Z"])
ap.add_argument("--tag", default="v1")
a = ap.parse_args(argv)

# ---- 清空場景 -------------------------------------------------------------
bpy.ops.wm.read_factory_settings(use_empty=True)

# ---- 匯入 -----------------------------------------------------------------
ext = os.path.splitext(a.src)[1].lower()
if ext in (".glb", ".gltf"):
    bpy.ops.import_scene.gltf(filepath=a.src)
elif ext == ".obj":
    bpy.ops.wm.obj_import(filepath=a.src)
elif ext == ".ply":
    bpy.ops.wm.ply_import(filepath=a.src)
elif ext == ".stl":
    bpy.ops.wm.stl_import(filepath=a.src)
elif ext == ".fbx":
    bpy.ops.import_scene.fbx(filepath=a.src)
else:
    raise SystemExit(f"不支援的格式：{ext}")

meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not meshes:
    raise SystemExit("檔案裡沒有網格")

# 把物件的父子變換烘進頂點，再合併成一個
for o in bpy.context.scene.objects:
    o.select_set(False)
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
if len(meshes) > 1:
    bpy.ops.object.join()
obj = bpy.context.view_layer.objects.active
obj.name = "model"
for o in list(bpy.context.scene.objects):
    if o is not obj:
        bpy.data.objects.remove(o, do_unlink=True)

# ---- 轉成 Z 向上 ----------------------------------------------------------
if a.up == "Y":
    obj.rotation_euler = (math.radians(90), 0, 0)
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)


def bbox(o):
    # 直接掃頂點；不用 o.bound_box，它在用 bmesh 改過網格後可能還是舊的（含已刪的碎片）
    m = o.matrix_world
    pts = [m @ v.co for v in o.data.vertices]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


# ---- 清理：重複點、游離碎片 -----------------------------------------------
bm = bmesh.new()
bm.from_mesh(obj.data)
n0 = len(bm.faces)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)

# 找連通塊，刪掉太小的
seen, islands = set(), []
for f in bm.faces:
    if f.index in seen:
        continue
    stack, comp = [f], []
    seen.add(f.index)
    while stack:
        cur = stack.pop()
        comp.append(cur)
        for e in cur.edges:
            for nb in e.link_faces:
                if nb.index not in seen:
                    seen.add(nb.index)
                    stack.append(nb)
    islands.append(comp)


def diag(faces):
    vs = {v for f in faces for v in f.verts}
    lo = Vector((min(v.co.x for v in vs), min(v.co.y for v in vs), min(v.co.z for v in vs)))
    hi = Vector((max(v.co.x for v in vs), max(v.co.y for v in vs), max(v.co.z for v in vs)))
    return (hi - lo).length


if islands:
    diags = [diag(c) for c in islands]
    big = max(diags)
    kill = [f for c, d in zip(islands, diags) if d < big * a.min_island for f in c]
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    # 刪面後留下的游離點與邊
    loose = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
n1 = len(bm.faces)
bm.to_mesh(obj.data)
bm.free()
print(f"[cleanup] 面 {n0} → {n1}（刪掉 {len(islands) and sum(1 for d in diags if d < big * a.min_island)} 個游離塊，共 {len(islands)} 塊）")

# ---- 置中、底在 z=0、縮放 -------------------------------------------------
lo, hi = bbox(obj)
h = hi.z - lo.z
s = a.height / h if h > 0 else 1.0
obj.scale = (s, s, s)
bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
lo, hi = bbox(obj)
obj.location = (-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z)
bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)

# ---- 減面 -----------------------------------------------------------------
bpy.ops.object.mode_set(mode="OBJECT")
tri = sum(max(1, len(p.vertices) - 2) for p in obj.data.polygons)
if a.faces and tri > a.faces:
    mod = obj.modifiers.new("decimate", "DECIMATE")
    mod.ratio = a.faces / tri
    bpy.ops.object.modifier_apply(modifier=mod.name)
tri2 = sum(max(1, len(p.vertices) - 2) for p in obj.data.polygons)
print(f"[cleanup] 三角面 {tri} → {tri2}")

for p in obj.data.polygons:
    p.use_smooth = True

# ---- 匯出 GLB -------------------------------------------------------------
os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
bpy.ops.object.select_all(action="DESELECT")
obj.select_set(True)
bpy.ops.export_scene.gltf(filepath=a.out, export_format="GLB", use_selection=True, export_yup=True)
print(f"[export] {a.out}  {os.path.getsize(a.out)/1024:.0f} KB")

# ---- 預覽（Workbench，約幾秒） --------------------------------------------
if a.prev:
    os.makedirs(a.prev, exist_ok=True)
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.render.resolution_x = sc.render.resolution_y = 800
    sc.display.shading.light = "STUDIO"
    sc.display.shading.color_type = "MATERIAL" if obj.data.materials else "SINGLE"
    sc.display.shading.single_color = (0.8, 0.8, 0.8)
    sc.view_settings.view_transform = "Standard"
    sc.world = bpy.data.worlds.new("w")
    sc.world.color = (0.12, 0.12, 0.13)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"
    lo, hi = bbox(obj)
    cam.data.ortho_scale = max(hi.x - lo.x, hi.y - lo.y, hi.z - lo.z) * 1.25
    mid = Vector((0, 0, a.height / 2))
    d = a.height * 4
    views = {
        "front": (0, -1, 0.05),
        "side": (1, 0, 0.05),
        "three_quarter": (0.8, -0.8, 0.45),
        "top": (0, -0.02, 1),
    }
    for name, v in views.items():
        dirv = Vector(v).normalized()
        cam.location = mid + dirv * d
        cam.rotation_euler = (mid - cam.location).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = os.path.join(a.prev, f"{name}_{a.tag}.png")
        bpy.ops.render.render(write_still=True)
    print(f"[preview] {a.prev}")
