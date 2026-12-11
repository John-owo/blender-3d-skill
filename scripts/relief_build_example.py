# 照片投影浮雕：把 P028（使用者拍的入口睡魔）去背、分層、配上手動設定的深度，
# 輸出 nebuta-relief.json / .bin 與 nebuta-body.webp / nebuta-sign.webp 的來源 PNG，給 tour3d.js 與 demo 頁用。
# 執行：見同資料夾的 build.sh（blender -b --factory-startup -P build_relief.py -- <p028-2048.png> <輸出資料夾> <除錯圖資料夾>）
# 座標一律用 1800x1350 的預覽圖座標（與描輪廓時看的格線圖相同），程式內再換算成 2048x1536。
# 深度單位是公尺，沿拍照鏡頭的光軸；數值是對照其他角度的照片估的，不是量出來的。
import sys, json, time, numpy as np
import OpenImageIO as oiio

argv = sys.argv[sys.argv.index('--') + 1:]
SRC, OUT, DBG = argv[0], argv[1], argv[2]
W, H = 2048, 1536
S = W / 1800.0
DS = 0.25                      # 深度圖解析度（相對於 2048）
DW, DH = int(W * DS), int(H * DS)
STEP = 16                      # 網格間距（2048 座標）
F_PX = 0.6636 * W              # 針孔焦距：vivo X200 主鏡頭 5.6 mm ≈ 23 mm 等效
BACK = 0.10                    # 身體整體比招牌再往後的距離（對照右前方的照片：招牌離身體比原先估的遠）


def load(path):
    b = oiio.ImageBuf(path)
    a = b.get_pixels(oiio.UINT8)
    return np.asarray(a).reshape(b.spec().height, b.spec().width, -1)[:, :, :3].copy()


def save(path, arr):
    h, w = arr.shape[:2]
    c = 1 if arr.ndim == 2 else arr.shape[2]
    spec = oiio.ImageSpec(w, h, c, oiio.UINT8)
    spec.attribute('oiio:UnassociatedAlpha', 1)
    out = oiio.ImageBuf(spec)
    out.set_pixels(oiio.ROI(0, w, 0, h), np.ascontiguousarray(arr.reshape(h, w, c)))
    out.write(path)


def poly_mask(pts, w=W, h=H, s=S):
    p = np.array(pts, float) * s
    x0, y0 = np.floor(p.min(0)).astype(int)
    x1, y1 = np.ceil(p.max(0)).astype(int)
    x0 = max(x0, 0); y0 = max(y0, 0); x1 = min(x1, w - 1); y1 = min(y1, h - 1)
    m = np.zeros((h, w), bool)
    if x1 < x0 or y1 < y0:
        return m
    X, Y = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
    inside = np.zeros(X.shape, bool)
    n = len(p)
    for i in range(n):
        xa, ya = p[i]; xb, yb = p[(i + 1) % n]
        if ya == yb:
            continue
        inside ^= ((ya > Y) != (yb > Y)) & (X < xa + (Y - ya) * (xb - xa) / (yb - ya))
    m[y0:y1 + 1, x0:x1 + 1] = inside
    return m


def dilate(m, k):
    c = m.copy()
    for _ in range(k):
        e = c.copy()
        e[1:, :] |= c[:-1, :]; e[:-1, :] |= c[1:, :]; e[:, 1:] |= c[:, :-1]; e[:, :-1] |= c[:, 1:]
        c = e
    return c


def erode(m, k):
    return ~dilate(~m, k)


def blur(a, k):
    a = a.astype(np.float32)
    for _ in range(k):
        p = np.pad(a, 1, mode='edge')
        a = (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:] + p[1:-1, 1:-1]) / 5.0
    return a


def edist(m, R):
    d = np.zeros(m.shape, np.float32); cur = m.copy()
    for _ in range(R):
        d += cur
        e = cur.copy()
        e[1:, :] &= cur[:-1, :]; e[:-1, :] &= cur[1:, :]; e[:, 1:] &= cur[:, :-1]; e[:, :-1] &= cur[:, 1:]
        cur = e
        if not cur.any():
            break
    return d


def pillow(m, R):
    # 鼓起的剖面用正弦：邊緣的坡度有限，轉動時邊緣不會被拉成長條（半圓剖面的邊緣是垂直的）
    t = np.clip(edist(m, R) / R, 0, 1)
    return np.sin(t * np.pi / 2)


def plane(anchors, off=0.0, w=DW, h=DH, s=S * DS):
    # 錨點 (x, y, 深度) 擬合成平面。錨點要分散；三點接近共線時平面會歪得很誇張。
    X, Y = np.meshgrid(np.arange(w) / s, np.arange(h) / s)      # 回到 1800 座標
    a = np.array(anchors, float)
    if len(a) == 1:
        return np.full((h, w), a[0, 2] + off, np.float32)
    if len(a) == 2:
        v = a[1, :2] - a[0, :2]
        t = ((X - a[0, 0]) * v[0] + (Y - a[0, 1]) * v[1]) / (v @ v)
        return (a[0, 2] + (a[1, 2] - a[0, 2]) * t + off).astype(np.float32)
    A = np.c_[a[:, 0], a[:, 1], np.ones(len(a))]
    c = np.linalg.lstsq(A, a[:, 2], rcond=None)[0]
    return (c[0] * X + c[1] * Y + c[2] + off).astype(np.float32)


# ---------------------------------------------------------------- 輪廓（1800 座標）
P_BODY = [(0,348),(70,347),(135,352),(192,360),(225,383),(243,425),(249,470),(250,496),(300,496),(332,493),(340,478),
 (364,446),(394,420),(427,405),(467,398),(507,398),(547,411),(587,428),(627,442),(660,450),(664,400),(666,330),(672,298),
 (690,263),(715,238),(750,220),(800,206),(850,196),(862,190),(900,188),(930,191),(947,202),(960,224),(966,250),(970,290),(964,322),
 (988,345),(1004,366),(1012,340),(1032,306),(1060,289),(1082,298),(1093,340),(1103,380),(1121,405),(1125,440),(1108,477),
 (1078,497),(1050,508),(1085,490),(1140,468),(1200,454),(1260,447),(1305,449),(1332,455),(1342,480),(1356,510),(1374,540),
 (1390,562),(1425,585),(1455,612),(1478,638),(1492,655),(1492,640),(1500,600),(1522,558),(1548,523),(1578,495),(1610,485),
 (1648,497),(1683,516),(1715,531),(1745,548),(1767,568),(1781,600),(1784,630),(1776,667),(1758,702),(1735,735),(1700,762),
 (1665,792),(1630,815),(1590,832),(1555,848),(1520,862),(1490,885),(1492,905),(1488,950),(1488,1012),(1520,1028),(1560,1042),
 (1600,1054),(1640,1066),(1680,1086),(1720,1106),(1760,1127),(1800,1150),(1800,1350),(472,1350),(454,1310),(440,1260),
 (435,1200),(439,1150),(452,1094),(445,900),(0,720)]
P_SIGN = [(0,668),(45,660),(92,670),(102,694),(450,695),(850,698),(1000,696),(1058,684),(1085,662),(1120,651),(1160,660),
 (1170,690),(1167,720),(1162,800),(1158,1000),(1152,1060),(1140,1082),(1000,1090),(850,1094),(450,1097),(200,1088),
 (100,1078),(58,1057),(43,1010),(0,1002)]
P_FISTCUT = [(1180,770),(1165,792),(1150,820),(1100,838),(1084,853),(1081,900),(1089,946),(1104,973),(1134,989),(1180,990)]

img = load(SRC)
R_, G_, B_ = [img[:, :, i].astype(np.int16) for i in range(3)]
lum = (R_ + G_ + B_) // 3
X2, Y2 = np.meshgrid(np.arange(W), np.arange(H))

body = poly_mask(P_BODY); sign = poly_mask(P_SIGN); fistcut = poly_mask(P_FISTCUT)
sign_only = sign & ~fistcut

# 去背：從輪廓外往內，吃掉相連的天空色與灰牆色（最多約 30 px）
sky = (lum > 105) & (B_ >= R_ + 8) & (B_ >= G_ - 4)
wall = (np.abs(R_ - G_) < 14) & (B_ - R_ >= -4) & (B_ - R_ < 34) & (lum > 56) & (lum < 150) & (X2 < 700 * S)
bgl = sky | wall
big = dilate(body, 5)
cur = ~big
for _ in range(34):
    cur = (dilate(cur, 1) & bgl) | cur
body_m = big & ~cur
body_m = body_m & ~sign_only
body_m = erode(dilate(body_m, 1), 1)


def fade(alpha, left):
    a = alpha.astype(np.float32)
    a = a * np.clip(X2 / (left * S), 0, 1)                                     # 左緣（照片裁切處）
    a = a * np.clip((H - 1 - Y2) / (95 * S), 0, 1)                             # 下緣
    a = a * np.where(Y2 > 1090 * S, np.clip((W - 1 - X2) / (70 * S), 0, 1), 1)   # 右下緣
    return a


a_body = fade(blur(body_m, 1), 46)      # 左袖被照片左緣切掉：淡出
a_sign = fade(blur(sign_only, 1), 10)   # 招牌左端幾乎就在照片邊上：只收一點邊


def bleed(rgb, m, k=10):                       # 把圖案顏色往透明區外推，避免邊緣取樣到背景色
    rgb = rgb.astype(np.float32).copy(); filled = m.copy()
    for _ in range(k):
        acc = np.zeros_like(rgb); cnt = np.zeros(m.shape, np.float32)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            sh = np.roll(filled, (dy, dx), (0, 1))
            acc += np.roll(rgb, (dy, dx), (0, 1)) * sh[:, :, None]; cnt += sh
        new = ~filled & (cnt > 0)
        rgb[new] = acc[new] / cnt[new][:, None]
        filled |= new
    rgb[~filled] = 0
    return rgb


def rgba(m, a):
    c = bleed(img, m)
    return np.dstack([np.clip(c, 0, 255), np.clip(a * 255, 0, 255)]).astype(np.uint8)


def crop_of(a):                                # 貼圖只留有內容的範圍（省記憶體）
    ys, xs = np.where(a > 0.004)
    x0 = max(0, xs.min() - 4) // 4 * 4; y0 = max(0, ys.min() - 4) // 4 * 4
    x1 = min(W, (xs.max() + 8) // 4 * 4); y1 = min(H, (ys.max() + 8) // 4 * 4)
    return int(x0), int(y0), int(x1 - x0), int(y1 - y0)


tex_body = rgba(body_m, a_body); tex_sign = rgba(sign_only, a_sign)
crops = [crop_of(a_body), crop_of(a_sign)]
for name, t, (x0, y0, w, h) in (('nebuta-body', tex_body, crops[0]), ('nebuta-sign', tex_sign, crops[1])):
    save(OUT + '/' + name + '.png', t[y0:y0 + h, x0:x0 + w])


# ---------------------------------------------------------------- 線稿版貼圖（和其他站的線框同一種畫法：暖白的線，只有招牌的紅字是紅的）
# 線＝照片裡的墨線。用「大範圍模糊 − 小範圍模糊」取暗線：細的墨線整條亮起來，大片黑色（頭髮、黑條紋）只亮內緣一圈。
def blur_half(a, k):                          # 大範圍模糊先縮一半再做，快四倍
    h, w = a.shape
    s = blur(a.reshape(h // 2, 2, w // 2, 2).mean((1, 3)), k)
    return np.repeat(np.repeat(s, 2, 0), 2, 1)


def dilate_f(a, k):                           # 灰階膨脹：把線加粗（縮到網頁上才不會糊掉）
    for _ in range(k):
        p = np.pad(a, 1, mode='edge')
        a = np.maximum.reduce([a, p[:-2, 1:-1], p[2:, 1:-1], p[1:-1, :-2], p[1:-1, 2:]])
    return a


lumf = (0.299 * R_ + 0.587 * G_ + 0.114 * B_).astype(np.float32) / 255.0
ink = np.clip((blur_half(lumf, 26) - blur(lumf, 4) - 0.03) / 0.07, 0, 1)
ink = blur(dilate_f(ink, 2), 1)
# 招牌亮面：字直接填滿（描邊字太細），「歓迎」和英文那行用蘋果紅
P_PANEL = [(172,797),(1026,781),(1028,1036),(190,1043)]
panel = poly_mask(P_PANEL)
glyph = blur(np.clip((0.72 - lumf) / 0.12, 0, 1), 1)
red = dilate(panel & (R_ - G_ > 70) & (R_ > 170), 3)
PAPER = np.array([243, 239, 230], np.float32); APPLE = np.array([200, 16, 46], np.float32)


def line_tex(m, a):
    rim = blur((m & ~erode(m, 4)).astype(np.float32), 1)                # 外輪廓補一圈，亮色邊也有線
    la = np.where(panel, glyph, np.maximum(ink, rim * 0.9))
    la = np.clip(la * 1.15, 0, 1) * a
    rgb = np.where((red & panel)[:, :, None], APPLE, PAPER)
    # 不帶透明度：線色直接乘上濃淡、畫在黑底上，網頁端用加色混合疊上去（黑＝不畫）。
    # 帶透明度的 WebP 透明度是無失真壓縮，線稿這種細線很佔空間（276 KB）；改成黑底 RGB 之後只要三分之一左右。
    return np.clip(rgb * la[:, :, None], 0, 255).astype(np.uint8)


line_body = line_tex(body_m, a_body); line_sign = line_tex(sign_only, a_sign)
for name, t, (x0, y0, w, h) in (('nebuta-body-line', line_body, crops[0]), ('nebuta-sign-line', line_sign, crops[1])):
    save(OUT + '/' + name + '.png', t[y0:y0 + h, x0:x0 + w])
# 輪廓遮罩：線稿幾乎都是透明的，擋住後面的線要另外一張「整個輪廓」的透明度（build.sh 會縮成 1/4，很小）
for name, a, (x0, y0, w, h) in (('nebuta-body-mask', a_body, crops[0]), ('nebuta-sign-mask', a_sign, crops[1])):
    al = (np.clip(a, 0, 1) * 255).astype(np.uint8)
    save(OUT + '/' + name + '.png', np.dstack([np.full((H, W, 3), 255, np.uint8), al])[y0:y0 + h, x0:x0 + w])


# ---------------------------------------------------------------- 深度
def pm(pts):
    return poly_mask(pts, DW, DH, S * DS)


def rr(r):
    return max(2, int(round(r * S * DS)))


def compose(base, parts):
    d = np.full((DH, DW), base, np.float32)
    for p in parts:
        m = pm(p['poly'])
        pd = plane(p['at'], p.get('off', BACK)) - p.get('bulge', 0) * pillow(m, rr(p.get('R', 60)))
        if 'bulge2' in p:                      # 第二層鼓起：範圍大、很淺，給平台一點弧度
            pd = pd - p['bulge2'] * pillow(m, rr(p['R2']))
        soft = blur(dilate(m, p.get('grow', 0)), p.get('feather', 4))
        d = d * (1 - soft) + pd * soft
    return d


# 由後往前疊。off=0 的零件（前臂、拳頭）直接接在招牌上，不跟著身體往後。
BODY_PARTS = [
 dict(name='flapL',   poly=[(0,345),(250,345),(255,500),(120,610),(0,620)], at=[(120,360,1.88),(120,600,1.70),(250,420,1.90),(0,480,1.78)], bulge=.05, R=60, feather=7),
 dict(name='torso',   poly=[(600,440),(1340,450),(1300,700),(700,700)], at=[(900,560,1.88)], bulge=.04, R=80),
 dict(name='sleeveL', poly=[(0,560),(250,495),(340,495),(400,410),(520,395),(660,450),(700,560),(720,700),(0,700)],
      at=[(150,640,1.58),(620,450,1.95),(350,690,1.70)], bulge=.09, R=70),
 dict(name='armL',    poly=[(95,700),(110,640),(200,600),(330,590),(380,640),(370,700)], at=[(120,680,1.46),(360,620,1.70)], off=0, bulge=.06, R=40, grow=2, feather=3),
 dict(name='shoulderR', poly=[(1020,520),(1140,468),(1260,447),(1340,458),(1400,570),(1300,700),(1100,700),(1040,600)],
      at=[(1100,520,1.90),(1330,500,1.86),(1250,680,1.76)], bulge=.04, R=60),
 dict(name='flapR',   poly=[(1492,655),(1500,600),(1545,518),(1575,488),(1650,492),(1745,548),(1784,625),(1765,707),(1700,778),(1600,831),(1520,862),(1500,700)],
      at=[(1520,650,1.84),(1760,620,1.98),(1600,820,1.82)], bulge=.07, R=60),
 dict(name='sleeveR', poly=[(1180,640),(1250,560),(1350,555),(1492,655),(1500,700),(1560,850),(1490,890),(1250,900),(1200,800)],
      at=[(1300,650,1.68),(1480,680,1.82),(1400,880,1.70)], bulge=.08, R=60),
 dict(name='tuft',    poly=[(1000,366),(1012,340),(1060,289),(1093,340),(1125,440),(1078,497),(1020,522),(1000,480)], at=[(1060,400,1.87)], bulge=.03, R=40),
 # 頭：臉做成幾乎平的平台，高低落差放在邊緣 75 px 內（左邊是黑髮、上面是帽子、下面是鬍子）。
 # 不要做成中間最凸的圓頂：實際最凸的是鼻子，而且鼻子右邊在照片裡幾乎沒有像素，
 # 圓頂一轉動，臉的左半被壓扁、右半被撐開，五官會滑位（2026-12-09 使用者指出鼻子怪怪的）。
 # 右邊臉的輪廓外沒有頭髮可以放落差，所以多邊形往右多畫 60 px，讓落差落在髮束和背景上。
 dict(name='head',    poly=[(666,440),(666,330),(690,263),(750,220),(850,196),(900,186),(1000,200),(1040,290),(1065,366),(1070,440),(1050,530),(1000,610),(900,640),(830,640),(760,600),(700,520)],
      at=[(680,400,1.87),(1000,400,1.85),(850,620,1.85)], bulge=.14, R=75, bulge2=.03, R2=170, grow=3, feather=4),
 dict(name='skirtR',  poly=[(1160,990),(1250,900),(1490,890),(1568,925),(1420,990),(1385,1010),(1300,1100),(1160,1100)], at=[(1250,1000,1.62),(1500,930,1.72)], bulge=.05, R=50),
 dict(name='hakama',  poly=[(445,1092),(1160,1085),(1300,1040),(1420,998),(1800,1150),(1800,1350),(460,1350),(420,1200)],
      at=[(500,1100,1.62),(500,1340,1.57),(1750,1180,1.84),(1100,1340,1.56),(1750,1340,1.78)], off=BACK * 0.5, bulge=.16, R=150),
 dict(name='fist',    poly=[(1170,795),(1195,755),(1230,720),(1280,695),(1330,688),(1385,700),(1415,735),(1400,780),(1340,825),(1290,850),(1250,862),(1248,905),(1235,940),(1210,968),(1175,985),(1135,988),(1105,972),(1090,945),(1082,900),(1085,852),(1100,838),(1150,822)],
      at=[(1120,900,1.33),(1150,990,1.34),(1300,690,1.58),(1400,740,1.74)], off=0, bulge=.07, R=50, grow=5, feather=3),
]


def slope_limit(d, s, dref=1.8, iters=220):
    # 限制坡度（深度差÷橫向距離 ≤ s）：近的物體照舊，較遠的部分在交界處緩緩接上來。
    # 陡面在照片裡幾乎是側面，轉動時會被拉成長條；斷開又會留下鋸齒狀的洞，所以改成緩坡。
    c = s * dref / (F_PX * DS)                 # 深度圖一格的橫向距離 × 坡度
    d = d.astype(np.float32).copy()
    for _ in range(iters):
        p = np.pad(d, 1, mode='edge')
        n = np.minimum.reduce([
            p[:-2, 1:-1] + c, p[2:, 1:-1] + c, p[1:-1, :-2] + c, p[1:-1, 2:] + c,
            p[:-2, :-2] + c * 1.414, p[:-2, 2:] + c * 1.414, p[2:, :-2] + c * 1.414, p[2:, 2:] + c * 1.414])
        nd = np.minimum(d, n)
        if np.abs(nd - d).max() < 1e-5:
            break
        d = nd
    return d


SLOPE = 1.1
d_body = slope_limit(compose(1.90 + BACK, BODY_PARTS), SLOPE)

# 招牌：在這張照片裡左右兩端一樣高，所以幾乎平行於畫面（左端只略近）
Xd, Yd = np.meshgrid(np.arange(DW) / (S * DS), np.arange(DH) / (S * DS))
d_sign = (1.34 + 0.06 * Xd / 1165.0).astype(np.float32)
d_sign += (np.clip((735 - Yd) / 38.0, 0, 1.6) * 0.10).astype(np.float32)      # 捲軸頂面往後退
handL = pm([(0,835),(60,832),(98,850),(100,985),(40,990),(0,985)])
d_sign -= 0.05 * pillow(handL, rr(40)) * blur(handL, 2)
d_sign = blur(slope_limit(d_sign, SLOPE, dref=1.4), 1)

# ---------------------------------------------------------------- 網格取樣
cols, rows = W // STEP + 1, H // STEP + 1
gi = np.minimum((np.arange(cols) * STEP * DS).astype(int), DW - 1)
gj = np.minimum((np.arange(rows) * STEP * DS).astype(int), DH - 1)
gx = np.minimum(np.arange(cols) * STEP, W - 1); gy = np.minimum(np.arange(rows) * STEP, H - 1)


def grid(depth, alpha):
    d = depth[np.ix_(gj, gi)]
    v = dilate(alpha > 0.03, STEP)[np.ix_(gy, gx)]
    return np.round(d * 10000).astype('<u2'), v.astype('<u2')


chunks = []
for d, a in ((d_body, a_body), (d_sign, a_sign)):
    g, v = grid(d, a)
    g[v == 0] = 0                              # fmt 2：無效格點的深度寫 0，不另外存一份有效表（檔案小一半）
    chunks += [g.tobytes()]
open(OUT + '/nebuta-relief.bin', 'wb').write(b''.join(chunks))
meta = dict(v=int(time.time()), W=W, H=H, step=STEP, cols=cols, rows=rows, f=F_PX, unit=1e-4, pivot=1.78,
            bin='nebuta-relief.bin', fmt=2,
            layers=[dict(name='body', tex='nebuta-body.webp', line='nebuta-body-line.webp', mask='nebuta-body-mask.webp', crop=crops[0]),
                    dict(name='sign', tex='nebuta-sign.webp', line='nebuta-sign-line.webp', mask='nebuta-sign-mask.webp', crop=crops[1])],
            note='P028 照片投影浮雕；bin 是每層一個 uint16 深度陣列（cols x rows，深度 x unit = 公尺，0 = 沒有這個格點）；深度為手動設定，背面沒有資料')
json.dump(meta, open(OUT + '/nebuta-relief.json', 'w', encoding='utf-8'), ensure_ascii=False)

# ---------------------------------------------------------------- 除錯圖
bg = np.array([14, 13, 11], np.float32)
comp = np.broadcast_to(bg, (H, W, 3)).copy()
for t in (tex_body, tex_sign):
    a = t[:, :, 3:4].astype(np.float32) / 255
    comp = comp * (1 - a) + t[:, :, :3] * a
save(DBG + '/cutout.png', comp.astype(np.uint8))
bgc = np.array([27, 28, 29], np.float32)          # 網站的炭灰底
compl = np.broadcast_to(bgc, (H, W, 3)).copy()
for t in (line_body, line_sign):
    compl = compl + t.astype(np.float32) * 0.86      # 和網頁一樣用加色
save(DBG + '/line.png', np.clip(compl, 0, 255).astype(np.uint8))


def viz(d):
    return np.clip((2.3 - d) / 1.1, 0, 1)


def up(d):
    return np.repeat(np.repeat(d, 4, 0), 4, 1)


vb = viz(up(d_body)) * (a_body > 0.03); vs = viz(up(d_sign)) * (a_sign > 0.03)
dv = np.where(a_sign > 0.03, vs, vb)
save(DBG + '/depth.png', (dv * 255).astype(np.uint8))
print('RELIEF_OK', cols, rows, 'crops', crops)
