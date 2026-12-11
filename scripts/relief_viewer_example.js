/* 青森農科實驗室｜入口睡魔的「照片投影浮雕」
   ねぶたの家 ワ・ラッセ入口那座舉著「歓迎」招牌的睡魔（說明牌：勧進帳 弁慶）。
   做法：團員拍的正面照片去背成兩層（身體、招牌），每一層是一張依深度起伏的網格，貼圖投在上面。
   背面沒有照片，只能左右擺動，不能轉一整圈。
   畫法（使用者 2026-12-09 選定線稿，和其他站的線框同一套）：
     line   暖白線稿：照片裡的墨線轉成暖白線，只有招牌的「歓迎」和英文那行是蘋果紅。預設。
     color  彩色照片貼圖（點亮的燈籠）。保留著比較用，網址加 ?neb=color 才會載。
   資料由 .impeccable/mocks/m3d/warasse-photo/build.sh 產生，放在 assets/models/：
     nebuta-relief.json  尺寸、焦距、每層的貼圖檔名與裁切範圍
     nebuta-relief.bin   每層一個 uint16 深度陣列（cols × rows；0＝沒有這個格點）
     nebuta-*-line.webp  線稿；nebuta-*-mask.webp 輪廓遮罩（小張，只用透明度）；nebuta-body.webp、nebuta-sign.webp 彩色照片
   tour3d.js 用 prefetch()、textures()、parts()；demo 頁（.impeccable/mocks/m3d/warasse-photo/）用 load()、buildLayers()。 */

// 擺動範圍（弧度，0＝拍照時的正面）。負的一側有其他人拍的照片可以對照前後關係，所以擺得比較多；
// 正的一側沒有參考、照片左緣又被裁掉，只擺一點。
export const SWING = { from: -0.5, to: 0.26 };
// 組裝：骨架線先落下，LIT.at 毫秒後貼圖開始顯出來，LIT.ms 毫秒後顯完，骨架線同時退掉。
// 整段要和其他站的組裝（約 0.6 秒）差不多長：原本設 720＋900，使用者覺得「滑到了卻沒有馬上出現」。
export const LIT = { at: 120, ms: 440 };

const DEFAULT_STYLE = 'line';
export const STYLE = (() => {
  try { const s = new URLSearchParams(location.search).get('neb'); return ['line', 'color'].includes(s) ? s : DEFAULT_STYLE; } catch (e) { return DEFAULT_STYLE; }
})();
try { document.documentElement.dataset.neb = STYLE; } catch (e) {} // tour3d.css：只有彩色畫法加暖色光暈

// 預載：不需要 Three.js，頁面一開始就可以先抓（設定、深度資料、貼圖）
export async function prefetch(base = 'assets/models/') {
  const r = await fetch(base + 'nebuta-relief.json', { cache: 'no-cache' });
  if (!r.ok) throw new Error('relief json');
  const meta = await r.json();
  const v = '?v=' + meta.v;
  // 貼圖先解碼成 ImageBitmap：之後上傳到顯示卡不用再解一次（用 <img> 的話，第一次畫的那一格會卡一下）。
  // ImageBitmap 不吃貼圖的 flipY 設定，所以在這裡就先上下翻好。
  const image = async url => {
    const res = await fetch(url);
    if (!res.ok) throw new Error('relief image');
    const blob = await res.blob();
    if (typeof createImageBitmap === 'function') {
      try { return await createImageBitmap(blob, { imageOrientation: 'flipY', premultiplyAlpha: 'none' }); } catch (e) { /* 舊瀏覽器不吃選項：退回 <img> */ }
    }
    const im = new Image();
    im.decoding = 'async'; im.src = URL.createObjectURL(blob);
    await im.decode();
    return im;
  };
  const style = STYLE === 'line' && meta.layers.every(L => L.line && L.mask) ? 'line' : 'color';
  const n = meta.layers.length;
  // 線稿：每層一張線稿＋一張輪廓遮罩。彩色：每層一張照片（它自己的透明度就是輪廓）。
  const files = style === 'line' ? [...meta.layers.map(L => L.line), ...meta.layers.map(L => L.mask)] : meta.layers.map(L => L.tex);
  const [buf, ...ims] = await Promise.all([
    fetch(base + meta.bin + v).then(b => { if (!b.ok) throw new Error('relief bin'); return b.arrayBuffer(); }),
    ...files.map(f => image(base + f + v)),
  ]);
  const u16 = new Uint16Array(buf);
  if (meta.fmt !== 2 || u16.length < meta.cols * meta.rows * n) throw new Error('relief bin format');
  return { meta, u16, style, images: ims.slice(0, n), maskImages: style === 'line' ? ims.slice(n) : null };
}
// 預載好的資料配上貼圖物件，得到 buildLayers()／parts() 要的 data
export function textures(T, pre, anisotropy = 8) {
  const tex = im => {
    const t = new T.Texture(im);
    t.colorSpace = T.SRGBColorSpace; t.anisotropy = anisotropy;
    t.flipY = !(typeof ImageBitmap !== 'undefined' && im instanceof ImageBitmap); // ImageBitmap 已經翻過
    t.userData.keep = true; // 換站時不要釋放：回到這一站不用重新上傳（tour3d.js 的 dispose() 會看這個）
    t.needsUpdate = true;
    return t;
  };
  const maps = pre.images.map(tex);
  try { document.documentElement.dataset.nebReady = '1'; } catch (e) {} // 給截圖與檢查腳本等待用
  return { meta: pre.meta, u16: pre.u16, style: pre.style, maps, maskMaps: pre.maskImages ? pre.maskImages.map(tex) : maps };
}
export async function load(T, base = 'assets/models/', anisotropy = 8) {
  return textures(T, await prefetch(base), anisotropy);
}

/* 每層回傳 { geo, bands, map, mask }：
   geo    貼圖用的三角網格（position、uv）；x 右、y 上、z 朝鏡頭，原點在轉軸上
   bands  骨架線，由下往上分成幾段（和 geo 共用頂點），組裝時一段一段落下
   map    要畫出來的貼圖（線稿或彩色照片）；mask：透明度是輪廓的貼圖，用來擋住後面的線
   pitch  舞台鏡頭往下看的角度：把浮雕往後仰同樣的角度，擺到正面時就和照片一樣
   slope  表面比這個坡度（深度差÷橫向距離）還陡就不連面。深度資料在建置時已經把坡度壓到 1.1 左右
          （陡面在照片裡幾乎是側面，轉動時會把貼圖拉成長條），這裡只是最後一道保險。 */
export function buildLayers(T, data, { pitch = 0, slope = 6, wireEvery = 3, bands = 5 } = {}) {
  const { meta, u16, maps, maskMaps } = data;
  const { W, H, step, cols, rows, f, unit, pivot } = meta;
  const N = cols * rows, cp = Math.cos(pitch), sp = Math.sin(pitch);
  return meta.layers.map((L, k) => {
    const depth = u16.subarray(k * N, (k + 1) * N), valid = depth; // 深度 0＝沒有這個格點
    const [cx, cy, cw, ch] = L.crop || [0, 0, W, H];
    const flat = (a, b) => Math.abs(depth[a] - depth[b]) * unit <= slope * step / f * (depth[a] + depth[b]) * 0.5 * unit;
    const steep = (a, b) => !flat(a, b);
    // 面：四個角都有效，而且四邊都不太陡
    const remap = new Int32Array(N).fill(-1);
    const quads = [];
    for (let j = 0; j < rows - 1; j++) for (let i = 0; i < cols - 1; i++) {
      const a = j * cols + i, b = a + 1, c = a + cols, e = c + 1;
      if (!(valid[a] && valid[b] && valid[c] && valid[e])) continue;
      if (steep(a, b) || steep(c, e) || steep(a, c) || steep(b, e)) continue;
      quads.push(a, b, c, e);
    }
    let n = 0;
    for (const q of quads) if (remap[q] < 0) remap[q] = n++;
    const pos = new Float32Array(n * 3), uv = new Float32Array(n * 2);
    for (let g = 0; g < N; g++) {
      const r = remap[g];
      if (r < 0) continue;
      const i = g % cols, j = (g / cols) | 0, d = depth[g] * unit, u = Math.min(i * step, W), v = Math.min(j * step, H);
      const y = -(v - H / 2) / f * d, z = pivot - d;
      pos[r * 3] = (u - W / 2) / f * d;
      pos[r * 3 + 1] = y * cp + z * sp;
      pos[r * 3 + 2] = z * cp - y * sp;
      uv[r * 2] = (u - cx) / cw; uv[r * 2 + 1] = 1 - (v - cy) / ch;
    }
    const idx = [];
    for (let q = 0; q < quads.length; q += 4) {
      const a = remap[quads[q]], b = remap[quads[q + 1]], c = remap[quads[q + 2]], e = remap[quads[q + 3]];
      idx.push(a, c, b, b, c, e);
    }
    const at = new T.BufferAttribute(pos, 3);
    const geo = new T.BufferGeometry();
    geo.setAttribute('position', at);
    geo.setAttribute('uv', new T.BufferAttribute(uv, 2));
    geo.setIndex(idx);
    // 骨架線：每隔幾格一條經線、緯線，沿著浮雕表面走
    const segs = Array.from({ length: bands }, () => []);
    const bandOf = j => Math.min(bands - 1, Math.floor((rows - 1 - j) / rows * bands));
    const link = (a, b, j) => { if (remap[a] >= 0 && remap[b] >= 0 && flat(a, b)) segs[bandOf(j)].push(remap[a], remap[b]); };
    for (let j = 0; j < rows; j += wireEvery) for (let i = 0; i < cols - 1; i++) link(j * cols + i, j * cols + i + 1, j);
    for (let i = 0; i < cols; i += wireEvery) for (let j = 0; j < rows - 1; j++) link(j * cols + i, (j + 1) * cols + i, j);
    const lineGeos = segs.map(s => {
      const g = new T.BufferGeometry();
      g.setAttribute('position', at); // 和面共用頂點：外面把 geo 轉、縮一次，線就跟著走
      g.setIndex(s);
      return g;
    });
    return { name: L.name, geo, bands: lineGeos, map: maps[k], mask: maskMaps[k] };
  });
}

/* 給 tour3d.js 的零件清單。每個零件帶 make(group, items)：自己把物件加進 group、把要淡入淡出的材質登記進 items。
   材質登記的 k 是「顯現程度 0→1」對不透明度的倍率：貼圖跟著顯出來，骨架線跟著退掉。 */
export function parts(T, data, { pitch = 0, paper = 0xf3efe6 } = {}) {
  const layers = buildLayers(T, data, { pitch });
  const line = data.style === 'line';
  // 線稿：留一點點骨架線在底下，和其他站的線框接得上。彩色：骨架線整個退掉。
  const lit = L => L, unlit = line ? L => 1 - 0.86 * L : L => 1 - L;
  const off = { polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 };
  const P = layers.map(L => ({
    geo: L.geo,
    make(group, items) {
      const g = new T.Group(), mats = [];
      // 只寫深度、照輪廓挖空：擋住後面的線（招牌也靠它蓋住後面身體的線），底色照樣透出來
      g.add(new T.Mesh(L.geo, new T.MeshBasicMaterial({ map: L.mask, alphaTest: 0.5, colorWrite: false, side: T.DoubleSide, ...off })));
      if (line) {
        // 線稿是黑底的 RGB 圖，用加色混合：黑的地方等於沒畫，線的濃淡就是它的亮度。
        // 只加顏色、不動畫布的透明度（內建的 AdditiveBlending 會把透明度也加上去，人偶內部會變成一塊比頁面底色更黑的底）。
        const ink = new T.Mesh(L.geo, new T.MeshBasicMaterial({
          map: L.map, transparent: true, depthWrite: false, side: T.FrontSide, ...off,
          blending: T.CustomBlending, blendSrc: T.SrcAlphaFactor, blendDst: T.OneFactor, blendSrcAlpha: T.ZeroFactor, blendDstAlpha: T.OneFactor,
        }));
        ink.renderOrder = 1;
        g.add(ink);
        mats.push({ m: ink.material, base: 0.86, k: lit });
      } else {
        const front = new T.Mesh(L.geo, new T.MeshBasicMaterial({ map: L.map, transparent: true, alphaTest: 0.02, side: T.FrontSide, ...off }));
        // 轉到看得見背面的小地方：沒有資料，只留暗暗的紙色
        const back = new T.Mesh(L.geo, new T.MeshBasicMaterial({ map: L.map, transparent: true, alphaTest: 0.02, side: T.BackSide, color: 0x1e1814, ...off }));
        front.renderOrder = back.renderOrder = 1;
        g.add(back, front);
        mats.push({ m: front.material, base: 1, k: lit }, { m: back.material, base: 1, k: lit });
      }
      group.add(g);
      items.push({ obj: g, mats, drop: false });
    },
  }));
  P.push({
    geo: new T.BufferGeometry(), // 空的：線和上面兩層共用頂點，不用再算一次大小
    make(group, items) {
      const nb = layers[0].bands.length;
      for (let b = 0; b < nb; b++) {
        const g = new T.Group();
        const lm = new T.LineBasicMaterial({ color: paper, transparent: true, opacity: 1, depthWrite: false });
        layers.forEach(L => { const ls = new T.LineSegments(L.bands[b], lm); ls.renderOrder = 2; g.add(ls); });
        group.add(g);
        items.push({ obj: g, mats: [{ m: lm, base: 0.62, k: unlit }], drop: true });
      }
    },
  });
  return P;
}
