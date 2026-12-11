# blender-3d-skill

讓 AI 代理（Claude Code、Codex）用 Blender 以程式做 3D 的一個 Agent Skill。代理讀 `SKILL.md` 學流程與踩過的坑，`scripts/` 是可複製改寫的範例腳本。Blender 以背景模式執行，不開視窗。

**為 Windows 寫的**：路徑以 `C:\Program Files\Blender Foundation\Blender 5.3\blender.exe` 為例，請照自己的環境調整。

## 四種用途

| 用途 | 什麼時候用 | 產出 |
| --- | --- | --- |
| **建模** | 要有曲面、有臉、有造型的模型（人物、燈籠、雕塑、產品外形），網頁 Three.js 堆基本形狀會太抽象時 | 給 Three.js 的 JSON（只留「籠子」的邊，線框疏疏的像骨架），或用 Blender 內建匯出 GLB／STL |
| **照片投影浮雕** | 有實物的正面照片，而且要「長得像實物」（辨識度來自彩繪、花紋、文字的東西） | 去背、分層、帶深度的網格＋貼圖，網頁上可左右轉約 25°～30°，有真的前後視差 |
| **照片建模與 AI 圖轉 3D** | 要「真的 3D、可轉一整圈」的實物模型，手上有一圈照片或單張圖 | 先用別的工具產生網格（Meshroom／COLMAP／RealityScan，或 TripoSR／Stable Fast 3D／Hunyuan3D），再用 Blender 清理、減面、擺正、匯出 GLB |
| **影片鏡頭** | 需要真實光影、金屬玻璃材質、反射、景深的幾秒重點鏡頭（立體標題、產品轉盤） | Cycles 算圖的 mp4 |

2D 字卡、圖表、流程圖不要用這個，改用 HyperFrames 等工具：Blender 一格要十秒。

## 內容

| 檔案 | 用途 |
| --- | --- |
| `SKILL.md` | 完整流程、決策規則、已驗證與沒驗證的範圍 |
| `scripts/model_nebuta_example.py` | 建模範例：四邊形籠子＋細分曲面＋標記籠子的邊＋匯出 JSON＋預覽圖（睡魔燈籠，約 660 行） |
| `scripts/grid_tiles.sh` | 把照片切成帶座標格線的放大圖，用來讀輪廓點座標 |
| `scripts/relief_build_example.py` | 浮雕：去背、分層、設定深度、限制坡度、輸出貼圖與深度資料 |
| `scripts/relief_build_example.sh` | 浮雕一鍵重建：縮圖 → 上面的腳本 → 轉 WebP |
| `scripts/relief_viewer_example.js` | 浮雕的網頁端（Three.js，不需其他載入器） |
| `scripts/relief_demo_example.html` | 可拖曳轉動的浮雕 demo 頁 |
| `scripts/mesh_cleanup_example.py` | 整理掃描或 AI 生成的網格：去碎片、擺正、置中、縮放、減面、匯出 GLB、出四視角預覽 |
| `scripts/title_scene.py` | 影片鏡頭範本：立體中文標題、金屬材質、地面倒影、景深、鏡頭環繞 |

範例腳本是照著某個實際專案寫的，路徑與參數要改成你自己的；新作品複製一份再改，不要直接改範例。

## 安裝

把整個資料夾放進代理讀得到的 skills 目錄，資料夾名稱用 `blender-3d`：

```powershell
git clone https://github.com/John-owo/blender-3d-skill "$env:USERPROFILE\.claude\skills\blender-3d"
```

Codex 或其他支援 `SKILL.md` 的代理，放到它的 skills 目錄即可。裝好後開新的工作階段才會載入。

## 用法範例

建模，先出預覽圖再匯出：

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" -b --factory-startup -P model.py -- --json out.json --prev preview --tag v1 --render 1
```

整理掃描或 AI 生成的網格：

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" -b --factory-startup -P mesh_cleanup_example.py -- --in scan.ply --out out\model.glb --prev out --height 2.7 --faces 20000 --up Y
```

影片鏡頭，先算一張靜態影格看樣子，再算整段：

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" -b --factory-startup -P shot.py -- --out shot.mp4 --still 30
```

## 環境

- Blender 5.3（背景模式）。浮雕流程只用 Blender 內建 Python 的 numpy 與 OpenImageIO，不用另外安裝套件。
- 影片鏡頭另需 ffmpeg（把 PNG 序列編成 mp4）；Cycles 用 GPU 時順序是 OptiX → CUDA → HIP → oneAPI。
- 網頁端用 Three.js；匯出 JSON 不需要 GLTFLoader，改用 GLB 才要。

## 限制

- 浮雕只能從拍照角度左右各轉約 25°～30°，照片沒拍到的背面與側面不存在。
- 影片鏡頭很慢：RTX 4050 筆電上 1080p、48 取樣約 8.7 秒一格，5 秒 30 fps 約 22 分鐘。
- 照片建模與 AI 圖轉 3D：**只驗證了整理腳本**（用合成的掃描網格測試）。Meshroom、COLMAP、RealityScan、TripoSR、Stable Fast 3D、Hunyuan3D、TRELLIS 都沒在實機跑過，`SKILL.md` 裡的 VRAM 與授權資訊是網路資料整理，使用前請核對各專案說明。
- 已驗證：睡魔燈籠建模、入口睡魔的照片浮雕、立體標題的靜態影格與 2 秒動畫。沒測過：GLB 接 GLTFLoader、3D 列印用 STL、貼圖與 UV、直式畫面、EEVEE、模型匯入鏡頭，細節見 `SKILL.md` 的「已驗證範圍」。
- 照片貼圖只用自己拍的照片；人像要取得同意。

## 授權

本 repo 的內容以 [MIT](LICENSE) 授權。