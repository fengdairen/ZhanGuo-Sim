# 30 · Godot 舆图阅览器性能优化存档（可复用技术方案）

> 背景：2026-11-21/22 有一轮专门的性能优化，把连续缩放的 **25.34 ms → 5.26 ms（p95）**，并修掉了 native OOM 崩溃。
> 现在决定按 P 社方案重写渲染层（见 [../01-路线/11-P社方案-渲染与数据模型.md](../01-路线/11-P社方案-渲染与数据模型.md)），
> 这些工作会大面积重写。本文把**技术本身**留存下来：哪些做法、为什么有效、代码在哪、换架构时怎么带走。
>
> 结论标记沿用：`[已证实]` 本机实测 / `[判读]` 分析意见。

---

## 0. 一句话

**这轮优化的本质只有一条：把"每帧重建几何"改成"建图时建一次，之后只改 uniform"。**
其余九条都是它的推论：屏幕恒定线宽用顶点位移、线宽/AA 在片元算、实例数据不动只改 shader 参数、
标签只改位置不换字、输入合帧、HUD 节流。

---

## 1. 结果基线（1600×900，RTX 4060 Laptop，Debug 程序集，关 VSync）

| 场景 | 改造前 p95 | 优化后 p95 | 优化后 p99 | >16.67 ms | Draw |
|---|---:|---:|---:|---:|---:|
| 全图静止 fit 0.09x | 6.42 | **4.64** | 5.93 | 0/600 | 623 |
| 1x 静止（全城名） | 7.76 | **4.81** | 6.28 | 0/600 | 880 |
| 1.5x 静止 | 6.85 | **5.17** | 7.39 | 0/600 | 711 |
| 1.5x 平移 | 8.13 | **5.40** | 7.36 | 2/600 | 672 |
| **连续缩放 zoom-sweep** | **25.34**¹ | **5.26** | 6.42 | 0/600 | 706 |
| 滚轮平滑缩放 | 24.32¹ | **4.85** | 5.47 | 0/600 | 728 |

¹ 缩放两行是"几何已改静态、水系仍逐帧重建"时的读数；**真正的原版在这两个场景直接 native OOM 退出，测不出百分位**，
所以 25.34 是能测到的最坏值，不是初始值。`[已证实]`

- VRAM 全程 **≈286 MB**；3600 帧里 2 帧平移尖峰，最大 32.99 ms，**归因未定，不宣称绝对稳 60**；
- 60 fps 预算 16.67 ms，最差场景（1.5x 平移 5.40 ms）余量 **3.1×**；
- 数据：[docs/3-工程/40](../../docs/3-工程/40-舆图网页对齐改造.md) §7–§9。`[已证实：本机]`

> 优化前的关键证据不是"慢"，是**崩**：连续缩放时 `MapBorderMesh.SetZoom → Build → SurfaceTool.AddVertex`
> 触发原生 Out of memory 退出。**每帧重建几何 = 每帧分配/丢弃几十万个顶点**，这是性能方案的第一条禁线。

---

## 2. 十条技术（按可迁移价值排序）

### T1 静态网格 + 保持式几何（核心）

- **做法**：所有水系/海岸/湖泊/地块界在建图时三角化成 `ArrayMesh`，之后缩放只改 `Node2D.Scale`（相机）
  和共享 `ShaderMaterial` 的 `zoom` 参数，**不重建任何顶点**。
- **代码**：`MapView.cs:1643 MapGeometryCache`（`_polygons` / `_strokes` 两个字典按 `Vector2[]` 身份缓存网格）；
  `MapSeaLayer.Build()` 只跑一次。
- **收益**：连续缩放 25.34 → 5.26 ms；消除 OOM。
- **带走**：任何"缩放/平移会让几何变样"的表现（线宽、点大小、虚线段长、AA），都不该改几何，应改 uniform。

### T2 屏幕恒定线宽 = 顶点沿 UV 位移

> 片段省略了 `uniform/varying` 声明，完整可编译版见 `MapBorderMesh.cs:22-29`。

```glsl
uniform float zoom = 1.0;
void vertex() { VERTEX += UV * (1.0 / zoom - 1.0); }   // UV 里存的是"屏幕像素偏移"
```

- **做法**：建网格时把偏移量写进 `UV`，顶点坐标按 zoom=1 的真实位置写；着色器按当前 zoom 放大偏移。
- **代码**：`MapBorderMesh.cs:22-29`、`MapFactionOutline.cs:24-32`、`MapGeometryCache.StrokeShader`（更完整，见 T3）。
- **坑**：CPU 看不到着色器位移，**必须手动放大 `CustomAabb`**，否则最小缩放时整层被视锥裁掉
  （`MapBorderMesh.cs:112-113`、`MapFactionOutline.cs:121-122`）。
- **带走**：Godot 里是 `canvas_item` 顶点着色器；Unity 等价物是 `MaterialPropertyBlock` + 顶点色/UV 通道。
  **P 社方案里这条降级**：国界不再用几何，改用距离场 + 屏幕宽度；但水系描线仍然用它。

### T3 线宽与 AA 在片元里算（一套描线材质打天下）

```glsl
void vertex() {
    float half_world = 0.5 * max(world_width, min_screen / zoom);
    VERTEX += UV * (half_world + 1.0 / zoom - 1.0);
    stroke_side = COLOR.r * 2.0 - 1.0;       // 0/1 → ±1（顶点色是 UNORM，存不了 -1）
}
void fragment() {
    float half_screen = 0.5 * max(world_width * zoom, min_screen);
    float d = abs(stroke_side) * (half_screen + 1.0);
    float aa = max(fwidth(stroke_side) * (half_screen + 1.0), 0.0001);
    COLOR = vec4(stroke_color.rgb, stroke_color.a * clamp((half_screen - d) / aa + 0.5, 0.0, 1.0));
}
```

- **做法**：几何只存中心线两侧的两个顶点 + 限长斜接（`MiterLimit = 4`），线宽和边缘 AA 全在 GPU；
  材质按 `(worldWidth, minScreen, color)` 去重，`SetZoom` 只遍历材质改一个参数。
- **代码**：`MapView.cs:1648-1670`（shader）、`1715-1743`（AddStroke）、`1745-1848`（BuildStroke 斜接）。
- **坑**：半透明描边的接头会叠色；`BuildStroke` 让相邻段共享补角顶点来消除接缝（`1807` 注释）。
- **带走**：这是本项目最通用的一段代码，P 社方案继续用（河流/湖/海岸/地块界全靠它）。

### T4 一个网格 = 一个 draw call（顶点色 + 圆角连接）

- **做法**：184 条国界拼成一个三角网格，颜色写顶点色；每段一个四边形，转角/端点补 8 边圆盘（`AddDisc`）；
  只在**首次**和**选中变化**时重建（`SetHighlight` 里 `Build()`，`SetZoom` 里只在未建时建）。
- **代码**：`MapBorderMesh.cs:82-119`。
- **收益**：国界从多次 `DrawPolyline` 变成 1 draw call；选中加粗只是顶点色变化。
- **补充**：选中用"任一侧国号命中即加粗"，避免 `min(NatA,NatB)` 造成的单侧视角不对称（`66-80`）。
- **带走**：P 社方案里国界变成 1 个全屏 quad，draw call 仍是 1——**"1 次"这个约束不变，实现方式变**。

### T5 1040 个城邑 = 1 个 MultiMesh + custom data

> 片段省略了 `uniform/varying` 声明，完整版见 `MapCityLayer.cs:13-46`。

```glsl
void vertex() {
    vdata = INSTANCE_CUSTOM;                 // r: 0都/1城/2邑，+4=当前不显示
    float hidden = step(3.5, vdata.r);
    VERTEX *= (1.0 - hidden) / zoom;         // 屏幕恒定半径
}
```

- **做法**：实例变换只初始化一次；半径/显隐/颜色由 `INSTANCE_CUSTOM` 和 `zoom` 决定；
  显隐由 CPU 按"名字是否排下"逐城写（`SetShown`），点与名同生同灭。
- **代码**：`MapCityLayer.cs:10-125`。
- **带走**：完全保留。P 社方案只换底图，城邑层不动。

### T6 预计算多边形（河流"蝌蚪尾"）

- **做法**：加载时把每条河的源头段生成两条变宽条带（case/fill）+ 圆头帽，缓存成 `Vector2[]`；
  渲染时每尾 2 次 `DrawColoredPolygon`；只在 `w·z < 2 px` 的阈值处切换"全宽/剪尾"两个预建节点。
- **代码**：`Runtime/MapData.cs:476 BuildRiverTails`、`495 BuildTail`、`562 BuildRibbon`；
  `MapView.cs:1541 _tailLods`、`1558-1564` 切换逻辑。
- **反面教材**：试过 AA 分段折线（draw 3100、p95 16.7 ms 超预算）与 `DrawMesh` 烘焙（画不出来，原因未查明），
  最后是"预计算多边形"赢。
- **带走**：保留。教训是**别在每帧算几何细节，能预计算就预计算**。

### T7 标签对象池：只改位置，不换字

- **做法**：启动时一次性创建全部 `Label` 并排好序（都优先、城其次、邑最后）；
  每帧只改 `Position` / `Visible`；避让缓冲 `_placedLabels` 复用（`Clear()` 不重建）；碰撞只看屏幕矩形。
- **代码**：`MapView.cs:464 BuildLabels`、`521 UpdateLabels`、`605 SyncCity`。
- **收益**：去掉逐帧 `OrderBy`、去掉换字触发的 `ResetSize`，标签阶段 CPU 可忽略（bench 里 `labels=` 分项）。
- **坑**：标签池依赖"文字不变"；一旦按索引预填文字而放置顺序会变（河名那次的 bug），
  必须**在放置前重绑 `label.Text`**——这是 `40 §6.1` 的恶性 bug 的根因。
- **带走**：保留。P 社方案不影响文字层。

### T8 输入合帧 + HUD 节流

- **做法**：拖拽/悬停事件只记 `_transformDirty` / `_pendingHover`，在 `_Process` 里合并处理一次；
  HUD 每 0.25 s 刷新一次，镜头变换不强制重排整块性能文字。
- **代码**：`MapView.cs:1280-1286`（合帧）、`1245-1250`（HUD 节流）。
- **收益**：高回报率鼠标（1000 Hz）不会一帧触发多次完整标签布局。
- **带走**：保留。

### T9 相机：帧率无关的平滑缩放

```csharp
var k = 1f - Mathf.Exp(-14f * (float)delta);      // 指数趋近，与帧率无关
_zoom = Mathf.Lerp(_zoom, _targetZoom, k);
_pan  = _zoomAnchorScreen - _zoomAnchorWorld * _zoom;   // 光标处世界坐标不动
```

- **做法**：滚轮/双击/± 按钮只推进 `_targetZoom` 并记录锚点；每帧指数趋近；拖拽立即终止动画。
- **代码**：`MapView.cs:1252-1278`、`888 SmoothZoomAt`。
- **坑**：`Mathf.Lerp` 的固定系数会让高/低帧率手感不同，必须用 `1-exp(-k·dt)`。
- **带走**：保留（这是手感，不是性能）。

### T10 填色：ID 查表 + 4 子采样

```glsl
uniform sampler2D id_map : filter_nearest, repeat_disable;   // 8192 R8
uniform sampler2D palette : filter_nearest;                  // 256×1
// 4 角各采一次，取命中者平均：压边缘锯齿，又不把国号插值成 3.5
```

- **代码**：`MapView.cs:24-94 FillShader`。
- **要点**：ID 图必须 `nearest`；4 子采样只对**颜色**平均、对**命中数**归一（`w = h0+h1+h2+h3`）。
- **带走**：P 社方案改的是它上面多一个 border pass，填色部分基本不变（渐变改用新距离场）。

### T11 资源生命周期

- `SurfaceTool` 用 `using`；替换 `Mesh` 时 `previous?.Dispose()`；`NotificationPredelete` 里 `Dispose()` 缓存。
- **代码**：`MapBorderMesh.cs:110-117`、`MapGeometryCache.Dispose`（`1850-1860`）。
- **不做的后果**：连续缩放时旧网格/材质堆积 → native OOM（本轮实测踩到）。

---

## 3. 基准方法学（这段比代码重要）

**骗人的指标**：`performance.now()`/CPU 提交时间。光栅化是异步的，计数器永远漂亮（`35` 号复盘的原始教训）。

现在的 `--map-bench` 做法：

| 项 | 做法 |
|---|---|
| 场景 | **6 个**：fit / 1x / 1.5x / 1.5x 平移 / **连续缩放 zoom-sweep** / **滚轮平滑缩放** |
| 采样 | 预热 30 帧后采 **600 帧**；至少 2 个场景必须是"交互"而非"静止" |
| 时间源 | 相邻两次 `_Process` 的 `Time.GetTicksUsec()`（真实帧间隔），不是绘制提交时间 |
| 轨迹 | zoom-sweep 用固定余弦轨迹 `u = (1-cos(2π·frame/120))/2`，改前改后覆盖完全相同的缩放/LOD |
| 统计 | p50 / p95 / p99 / avg / min / max / **over60 帧数** |
| 分项 | `cpu=`（镜头更新）/ `border=` / `labels=` / `cities=`，直接定位是哪一层慢 |
| 资源 | VRAM（`RenderVideoMemUsed`）、draw call（`RenderTotalDrawCallsInFrame`） |
| 不变量 | `BENCH_INVARIANT border_mesh_reused=true`——防止"偷偷每帧重建"又回潮 |
| 产物 | 写 `user://map_bench_8192.txt`，退出码 2 = 不变量不满足 |

固定视口截图（给用户看 + 做像素 diff）：

```powershell
Godot_v4.7.2-stable_mono_win64_console.exe --path src\ZhanGuo.Game -- --map-shot --center=4182,4577,1.5
Godot_v4.7.2-stable_mono_win64_console.exe --path src\ZhanGuo.Game -- --map-shot --zoom=1.0 --select=qi --locate
```

- `--center=x,y[,zoom]`、`--select=<国 id>`、`--faction=`、`--pick=x,y`、`--probe=`、`--hover=`；
- **坑**：`FitToScreen`（`OnResized`）晚于 `_Ready` 的 `CenterOn`，截图前必须**重新落一次定位**
  （`MapViewerRoot.cs:97-115`），否则所有 `--center/--zoom` 静默失效；
- 沙箱里要 `$env:APPDATA = .cache\appdata`，否则 `user://` 写不进去。

---

## 4. 踩坑清单（每条都真实踩过）

| 坑 | 现象 | 正确做法 |
|---|---|---|
| **Debug/Release 程序集分裂** | 改了代码，四轮截图逐字节相同 | Godot 运行时加载 `.godot/mono/temp/bin/Debug`；跑阅览器前 `dotnet build -c Debug` |
| 着色器位移对 CPU 不可见 | 缩小后整层消失/被裁 | 手动 `CustomAabb` 覆盖全图并 Grow(最大线宽/最小缩放) |
| 顶点色是 UNORM | 存 `-1` 变成 255 白 | 用 0/1 编码，shader 里 `*2-1` |
| `ZIndex` 负数 | 国界整层消失 | 同 CanvasLayer 内全局排序，负值会沉到页面底色下；用 `MoveChild` 调次序 |
| 每帧重建几何 | 连续缩放 OOM 退出 | 见 T1；`SurfaceTool` 必须 `using`/`Dispose` |
| 静态帧率当交互帧率 | "p95 达标"但用户说卡 | 基准必须含 zoom-sweep / wheel |
| 指标只看数量 | "线数 392→184 就是修好了" | 几何/像素断言（见 `v1122/03-门禁`） |
| `fwidth` 精度 | 细线闪烁 | `max(fwidth(x), 0.0001)` |
| 直接 `Fold`/`OrderBy` 每帧 | 分配抖动 | 启动时排序一次，运行期只读 |

---

## 5. 换 P 社方案时：保留 / 改造 / 删除

| 技术 | 处置 | 说明 |
|---|---|---|
| T1 静态网格 + 保持式几何 | **保留** | 水系/海岸/湖泊/城邑/尾巴全部照旧 |
| T2 顶点位移做屏幕线宽 | **降级保留** | 国界改距离场，不再需要；水系描线仍靠 T3 |
| T3 片元算线宽/AA + 共享材质 | **保留** | 河流/湖/海岸/地块界的全部依赖 |
| T4 单网格单 draw call | **改造** | 国界改为 1 个全屏 quad（仍 1 次），`MapBorderMesh` 删除 |
| T5 MultiMesh 城邑 | **保留** | 不动 |
| T6 预计算蝌蚪尾 | **保留** | 不动 |
| T7 标签池 | **保留** | 不动 |
| T8 输入合帧 / HUD 节流 | **保留** | 不动 |
| T9 平滑缩放相机 | **保留** | 不动 |
| T10 填色 ID 查表 + 4 子采样 | **保留**，渐变换新距离场 | 删除 `border_shade`，由 `border_dist_8192` 兼任 |
| T11 资源生命周期 | **保留** | 新 shader 的 `ShaderMaterial` 同样要 Dispose |
| `--map-bench` 6 场景基准 | **保留** | 新方案的 G5 验收直接复用 |
| `--map-shot --center` 截图 | **保留** | G4 视觉基线复用 |

**换句话说：这轮优化里只有"国界折线网格"这一件会被删，其余九件全部进入新渲染器。**
所以"另起炉灶"丢掉的不是性能，是折线；性能方案要原样搬过去。

---

## 6. 复用清单（按文件）

| 文件 | 行数 | 可复用什么 |
|---|---:|---|
| `UI/MapBorderMesh.cs` | 151 | ⚠️ 屏幕线宽顶点位移 + 单网格构建（P3 删除，构建手法可抄到别处） |
| `UI/MapCityLayer.cs` | 126 | ✅ MultiMesh + custom data + 屏幕恒定半径 |
| `UI/MapFactionOutline.cs` | 140 | ✅ 按世界弧长切虚线的几何做法 |
| `UI/MapFrameLayer.cs` | 93 | ✅ 装裱/做旧（扇形三角网，四角按极角插入） |
| `UI/MapView.cs` | 1862 | ✅ `MapGeometryCache`（描线材质）、标签池、相机、bench、输入合帧 |
| `Runtime/MapData.cs` | 760 | ✅ 河流尾巴预计算、位图加载、面/势力查表 |

> 行数按 `\n` 计。`MapView.cs` 1862 行是本轮实测，早先文档写的 1664 行是错的（PowerShell `Measure-Object -Line` 在混合换行下少数）。

---

## 7. 如果只记五条

1. **几何只建一次**；缩放改 uniform，不改顶点。
2. **线宽/AA 放片元**；几何只存中心线与两侧顶点。
3. **能预计算就预计算**（河流尾巴），别在每帧算细节。
4. **基准必须含交互场景**（连续缩放/滚轮），否则数字再好看也是假的。
5. **CPU 看不到着色器位移**——任何顶点位移都要手动扩包围盒，否则整层被裁没。
