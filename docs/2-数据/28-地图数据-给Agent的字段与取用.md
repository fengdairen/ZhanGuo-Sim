# 28 · 地图数据：给 Agent 的字段与取用

> 状态：**2026-11-22 按实际文件盘点**。
> 用途：其他 agent 读 `data/map/` 时的**唯一入口**。本文只写“文件是什么、字段是什么、怎么 join、有什么坑”，不写渲染/编辑器操作史。
> 数据来源与工具：城邑/部族见 [21](21-地图-城邑与部族.md)，河网见 [25](25-河流描迹.md)/[26](26-河网定稿.md)，地块/国界见 [27](27-国界绘制.md)，总览见 [20](20-数据总览.md)。

---

## 0. 先记住五条

1. **坐标统一是 `9101 × 8509` 画布像素，左上角原点，x 向右，y 向下**。不是经纬度，不是米。
2. **城邑/部族/人口的数量单位是「万」**；`economy.csv` 用「千人」算产值，`pop × 10`。
3. **城名不唯一**：1040 座城只有 936 个不同名字，85 组重名。**所有 join 用 `id`，不要用 `name`**。
4. **`ownership.csv` 当前 1040 行全空**；城池归属不可从这张表得到任何国家。`faces.json` 的 `nation` 是“地块归属”，不是“城邑归属”，不要混用。
5. **`faces.json` 没有持久 id**；Godot 烘焙里的 face 1–289 是数组顺序，不是稳定业务 id。需要面时用 `borders.json.claims` 的种子点做 point-in-polygon。

---

## 1. 权威 / 派生 / 不要用

### 1.1 权威（改动只走工具）

| 文件 | 规模 | 内容 |
|---|---:|---|
| `data/map/nodes.csv` | 1040 行 | 城邑：id/name/kind/x/y/pop/source |
| `data/map/regions.csv` | 54 行 | 部族：id/name/x/y/pop/source/note |
| `data/map/populations.csv` | 1094 行 | 人口条目：id/city_id/group/amount/note |
| `data/map/ownership.csv` | 1040 行 | 城邑归属：city_id/owner/faction/note（**目前全空**） |
| `data/map/economy.csv` | 1040 行 | 城邑经济：city_id/development/base/household/note |
| `data/map/groups.csv` | 1 行 | 人群库：name/note（目前只有「无认同人口」） |
| `data/map/group_anchor.csv` | 61 行 | 人群→城锚点；**anchor_city 全空，暂不可用** |
| `data/map/nations.json` | 29 国 | id/name/state/color |
| `data/map/borders.json` | 272 边 + 289 claim | 地块几何与归属的唯一来源 |
| `data/map/rivers/river_segments.json` | 182 段 + 31 湖 + 3 岸 | 河网/湖泽/海岸的唯一来源 |

### 1.2 派生（可重建，不要拿它当“原始记录”）

| 文件 | 规模 | 从哪来 |
|---|---:|---|
| `data/map/faces.json` | 289 面 | `borders.json` + 水系，平面划分（arrangement）的一次快照 |
| `data/map/vector/rivers_w.json` | 182 条 | `river_segments.json` → 带线宽的折线 |
| `data/map/vector/rivers.json` | 182 条 | 同上，不带 width |
| `data/map/vector/rivers_meta.json` | 179 河 / 182 段 | 河名/等级/长度/水量 |
| `data/map/vector/river_labels.json` | 179 条 | 河名锚点 |
| `data/map/vector/lakes_drawn.json` | 31 个 | 湖泽多边形（扁平点列） |
| `data/map/vector/coast_drawn.json` | 3 条 | 海岸线（扁平点列） |
| `data/map/vector/sea_from_coast.json` | 1 个面 | 由海岸线推导的海面 |
| `data/map/vector/mount.webp` | 4550×4254 | 美术山地叠层，不是地理数据 |

重建命令：`启动数据台.cmd` / `重建地图.cmd` 会跑 `sync_river_editor.py → rivers_from_editor.py → build_sea_from_coast.py`；地块会跑 `arrangement/faces`。`data/map/vector/rivers.json`、`rivers_src.json`、`coast.json`、`lakes.json` 都是旧版/兼容产物，**优先用 `rivers_w/meta` 与 `*_drawn`**。

### 1.3 不要当权威读

`map_edited.csv`（编辑器导出）、`names_all_done.csv` / `names_all_v2.csv`（地名勘误中间导出）、`review.csv` / `review_todo*.csv`（OCR 审核）、`clusters.csv` / `regions_candidates.csv` / `regions_filled.csv`（部族识别中间产物）、`_editor/`、`_backup/`、`_archive/`。

> 这些文件保留用于复查/回滚；要城市名请读 `nodes.csv`，要河请读 `river_segments.json`，要地块请读 `borders.json`。

---

## 2. 坐标、单位、编码

| 项 | 约定 |
|---|---|
| 画布 | `[9101, 8509]`，`borders.json.canvas` / `river_segments.json.canvas` 也是这个 |
| 坐标 | 画布像素，浮点；x 右、y 下；不是经纬度 |
| 边界容差 | 海岸线会画到 `x=9106`，略超画布是刻意的，不要 clamp |
| `nodes.pop` / `regions.pop` / `populations.amount` | **万** |
| `economy` 公式 | `产值 = 人口×10(千人) × development × base × √household` |
| `water` | 1–5 的序数，不是体积；决定宽度 |
| `rank` | 1/2/3 = 支流级，4 = 运河；不是粗细 |
| `width` | 画布像素（`rivers_w` 里每条第 0 个数） |
| `area` | 画布平方像素 |
| 编码 | UTF-8；CSV 可能带 BOM，用 `utf-8-sig` 读 |

---

## 3. 城邑/部族/人口/经济

### 3.1 `nodes.csv`（城邑）

列：`id,name,kind,x,y,pop,source`。

- `id`：`n0000`–`n1039`，**唯一**；编辑器新增节点可能不是这个号段，但仍以 `id` 为准。
- `kind`：`都` 30 / `城` 61 / `邑` 949。
- `name`：**不唯一**。重名 85 组、额外 104 行；例：`平阴` 3 座、`安阳` 3 座、`安平` 3 座。按名查城必须返回列表。
- `pop`：万；1040 行合计 **2234.7 万**。
- `source`：人口初值来源标记（`默认值 ×0.75 ×0.8` 等），不是业务分类。
- 坐标范围实测 `x 640–8902`、`y 878–7240`。

### 3.2 `regions.csv`（部族）

列：`id,name,x,y,pop,source,note`。

- 54 行，`rg000` 起；`pop` 万，合计 **31.49 万**。
- `x,y` 是**文字标签中心点**，不是部族几何中心；**没有多边形**。不能用来判断“某城是否在部族内”。
- `note` 多数为空；1 条「手工补充（切分漏掉）」。

### 3.3 `populations.csv`（人口条目）

列：`id,city_id,group,amount,note`。

- 1094 行 = 1040 城 + 54 部族；目前每个实体 1 条。
- `city_id` **可指向 `nodes.csv.id`，也可指向 `regions.csv.id`**；用前缀 `n` / `rg` 判断实体类型。
- `group` 目前全部是 `无认同人口`（`groups.csv` 唯一一行）。
- `amount` 万；合计 **2266.19 万** = 城 2234.7 + 部族 31.49。
- `note='部族'` 的 54 行对应 `regions.csv`。
- 城的**总人口是派生值**：`sum(amount where city_id == city.id)`；不要另存。

### 3.4 `ownership.csv`（城邑归属）

列：`city_id,owner,faction,note`。

- 1040 行，**owner/faction/note 目前全空**。
- `owner` 应写 `nations.json.id`（九国是 `lu/qi/song/wei/han/zhao/qin/yue/chu`；地图政权是 `Nm...`）。
- `faction` 空 = 中央直辖；当前也全空。
- **不要用 `faces.json.nation` 填充 city owner**：一个是面归属，一个是城归属，当前两套没有对齐。
- 只包含城邑，不包含 54 部族。

### 3.5 `economy.csv`（城邑经济）

列：`city_id,development,base,household,note`。

- 1040 行；`development` 0.65/0.70/0.75（邑/城/都），`base` 全 12.0，`household` 0.60/0.65/0.75。
- 产值：`pop × 10 × development × base × sqrt(household)`。
- `note` 全部「初始按类型给值」。

### 3.6 `groups.csv` / `group_anchor.csv`

- `groups.csv`：`name,note`；目前只有「无认同人口」。新增人群必须走人群库工具。
- `group_anchor.csv`：61 行、58 个不同 group；`anchor_city(待填)` **0 行有值**；`coreCity` 只有 5 行有值。**当前不要拿它做人口分摊**；这是待补数据。

---

## 4. 地块：`borders.json` 与 `faces.json`

### 4.1 `borders.json`（权威几何）

```json
{
  "version": 2,
  "canvas": [9101, 8509],
  "edges": [
    {
      "id": "b001",
      "pts": [[5205.6, 3549.9], [5212.2, 3523.4]],
      "ends": [
        {"kind": "river", "id": "r92", "idx": 64, "x": 5205.6, "y": 3549.9, "ok": true},
        {"kind": "edge", "id": "b003", "idx": 4, "x": 5335.5, "y": 4282.1, "ok": true}
      ]
    }
  ],
  "claims": [
    {"seed": [5297.8, 3526.8], "nation": "qi", "faction": "", "note": ""}
  ]
}
```

- `edges`：272 条手绘/吸附边界；`ends.kind` 实测有 `river` 436、`edge` 75、`lake` 16、`coast` 9（有 kind 的 536 端；其余 8 端缺 kind）。
- `claims`：289 个地块种子点；`nation` 用 `nations.json.id`，`faction` 可空。
- 有 `claims`、没有面多边形；面由 arrangement 从 `edges + 水系` 重算。
- **地块 = 面；claim 只存种子点 + 归属**。种子点落在哪个面，哪块地就是那个面。

### 4.2 `faces.json`（派生快照）

```json
{
  "updated": "2026-11-15T15:39:08.416Z",
  "faces": [
    {
      "nation": "qi",
      "faction": "",
      "note": "",
      "area": 38236,
      "ring": [[5212.2, 3523.4], "..."],
      "holes": []
    }
  ]
}
```

- 289 面；75 个面带洞，共 187 个洞；`area` 合计 22 062 476 平方画布像素。
- `ring` 闭合（首尾相同）；`holes` 是洞环数组；`area` 平方像素。
- **没有 `id` 字段**。Godot 烘焙的 `face_id_4096` 用数组顺序 1–289；这是派生索引，不是稳定 id。业务侧要面时：用 `claims.seed` 做 point-in-polygon，或用 `nation/faction/area` 匹配。
- `faction` 非空 85 面（如屈氏、中山将军、田氏）；空 = 无地方势力。
- `faces.json` 是快照；`borders.json` 改了要重生成，**不要手改 faces**。

### 4.3 城邑 vs 地块

| 问题 | 用哪个 |
|---|---|
| 这座城属于哪个国家？ | `ownership.csv.owner`；**当前为空，无法回答** |
| 这块地在哪个国家？ | `faces.json.nation` / `borders.claims.nation` |
| 某城在哪个面？ | 用 `nodes.x/y` 做点在 `faces.ring` 内判定；不要用面 id |
| 某面里有哪些城？ | 同上反向空间查询；`borders.json` 没有城列表 |

---

## 5. 河网：`river_segments.json`（权威）

```json
{
  "version": 5,
  "canvas": [9101, 8509],
  "coasts": [{"id": "c001", "closed": false, "pts": [[9106, 2983.4], "..."]}],
  "lakes": [
    {
      "id": "l001", "name": "大野泽",
      "pieces": [{"kind": "free", "pts": [[5276.9, 4110.2], "..."]},
                 {"kind": "river", "from": {"seg": "r048", "idx": 103},
                  "to": {"seg": "r048", "idx": 88}, "path": [[...]]}],
      "arc": {"kind": "river", "from": {"seg": "r048", "idx": 103},
              "to": {"seg": "r048", "idx": 88}, "path": [[...]]},
      "pts": [[5276.9, 4110.2], "..."],
      "onRivers": [{"at": 0, "seg": "r048", "idx": 88}]
    }
  ],
  "segments": [
    {
      "id": "r001", "river": "R_r001", "rank": 1, "name": "江水",
      "section": "", "water": 5, "nature": "natural",
      "kind": "main", "level": 0, "label": "干流", "flow": -1,
      "links": [{"at": 0, "kind": "sea", "coast": "c001", "idx": 1653}],
      "parent": null,
      "pts": [[6669.7, 5510.4], "..."],
      "joins": []
    }
  ]
}
```

### 5.1 规模（实测）

| 项 | 数量 |
|---|---:|
| `segments` | **182 段** |
| 不同 `river` | **179 条**（淮水、漳水各 2 段） |
| `lakes` | **31**（全部闭合、全部命名） |
| `coasts` | **3**（c001 开放 2353 点；c002/c003 闭合岛屿） |
| 总长 | **166 292 画布 px** |
| 已命名段/湖 | 182/182、31/31 |

### 5.2 `segments[]` 字段

| 字段 | 含义 |
|---|---|
| `id` | 段 id `r001`…，**唯一**；`rivers_meta.sections.id` 与它对齐 |
| `river` | 整条河的 id（`R_r001`/`R002`…）；**和 `id` 不是同一个东西** |
| `rank` | 1/2/3 支流级，4 运河 |
| `name` | 河名（整条河共用） |
| `section` | 段名，可空 |
| `water` | 水量 1–5（唯一决定宽度） |
| `nature` | `natural` / `artificial` |
| `kind` | `main/trib/dist/canal/channel` |
| `level` | 0–3（有时 null） |
| `label` | 中文标签：干流/一级支流/二级支流/三级支流/岔流/运河/天然水道 |
| `flow` | 1 或 -1；`mouthIndex = flow==1 ? 末点 : 首点` |
| `links` | 端点连接表；见下 |
| `parent` | 对象或 null；不是字符串 |
| `pts` | `[[x,y], ...]` 河段折线 |
| `joins` | 几何吸附痕迹（调试用） |

实测分布：`rank` 1:101 / 2:38 / 3:25 / 4:18；`nature` natural:175 / artificial:7；`label` 干流 28、一级 68、二级 47、三级 12、岔流 14、运河 7、天然水道 6。

### 5.3 `links` / `parent`

- `links[].kind`：`mouth`（河口端接河）、`branch`（源头端接河）、`sea`（接海岸）。
- 看目标字段：有 `river` 是河、有 `lake` 是湖、有 `coast` 是海岸。
- 河目标形如 `{"at":40,"kind":"mouth","river":"R_r001","seg":"r001","idx":16}`。
- `parent` 形如 `{"river":"R_r001","seg":"r001","idx":16}` 或 `null`；**不是 `"R_r001"` 字符串**。
- `parent` 非空 147 段；`links.kind` 计数 mouth 152 / sea 27 / branch 27。
- 运河 `parent=null`，不进入支流树。

### 5.4 `lakes[]` / `coasts[]`

- 湖：`pieces` 是环的分段（`free` 手绘 / `river` 沿河），`arc` 是沿河闭合段，`pts` 是**派生的完整闭合环**；`onRivers` 记录接河位置。日常取多边形直接用 `pts`。
- 海岸：`{id, closed, pts}`；`closed=true` 按岛屿；`c001` 开放岸线用于推导海面。
- **`lakes.json`（30 个）是旧位图提取，不是权威**；用 `lakes_drawn.json`（31）或 `river_segments.lakes`。

---

## 6. 派生矢量格式（Godot/网页消费）

### 6.1 `vector/rivers_w.json`

```json
[
  [10.0, 6669.7, 5510.4, 6662.4, 5507.4, "..."],
  [5.2, "..."]
]
```

- 数组的数组；每条 `[width, x0,y0, x1,y1, ...]`。
- 第 0 个数是**画布像素宽度**，不是屏幕宽度；运行时再乘 zoom。
- 182 条；宽度分布 2.4/3.6/5.2/7.4/10.0。
- 适合“只要折线 + 宽度”的消费；要河名/上下级请用 `rivers_meta`。

### 6.2 `vector/rivers_meta.json`

```json
{
  "rivers": {"R_r001": {"name":"江水","rank":1,"sections":1,"len":12031.1}},
  "sections": [{"id":"r001","river":"R_r001","name":"江水","section":"",
                "rank":1,"water":5,"width":10.0,"len":12031,
                "kind":"main","level":0,"label":"干流","flow":-1,"parent":null}]
}
```

- `rivers` 179 个（整条河）；`sections` 182 个（段）。
- `len` 画布 px。
- `parent` 这里也是对象或 null。

### 6.3 湖/海岸/海/河名

| 文件 | 格式 |
|---|---|
| `lakes_drawn.json` | `[{"id":"l001","name":"大野泽","cx":5358.0,"cy":4068.7,"pts":[x,y,x,y,...]}]`，31 个 |
| `coast_drawn.json` | `[{"id":"c001","closed":false,"pts":[x,y,x,y,...]}]`，3 条 |
| `sea_from_coast.json` | `[[[x,y],[x,y],...]]`，1 个海面多边形 |
| `river_labels.json` | `[{"name":"河水","x":3601.9,"y":2265.1,"rank":1,"water":5,"len":12894}]`，179 条 |

`lakes_drawn` / `coast_drawn` 的 `pts` 是**扁平坐标**，不是 `[[x,y]]`；`sea_from_coast` 是 `[[x,y]]`。这是最容易读错的一处。

---

## 7. 关系图

```text
nodes.csv ──id──< populations.csv.city_id >── regions.csv
   │                    │
   │                    └── group ──> groups.csv.name
   ├──id──< ownership.csv.city_id >── nations.json.id
   ├──id──< economy.csv.city_id
   └──x/y──> faces.json.ring（点在多边形内；faces 无 id）

borders.json.claims.seed + .nation
   └──arrangement──> faces.json（289 面，快照）
borders.json.edges.ends ──> river_segments.segments.id / 其他 edge

river_segments.json（权威）
   ├── segments.id ──> rivers_meta.sections.id
   ├── segments.river ──> rivers_meta.rivers key
   ├── links.river/seg ──> segments.id
   ├── parent.river/seg ──> segments.id
   ├── lakes.pieces/onRivers ──> segments.id
   └── coasts.id ──> links.coast

派生：
river_segments → rivers_w.json / rivers.json / rivers_meta.json / river_labels.json
river_segments → lakes_drawn.json / coast_drawn.json
coast_drawn → sea_from_coast.json（开放岸线贴图幅边闭合）
borders.json + 水系 → faces.json
```

---

## 8. Agent 取数配方

### 8.1 读表

```python
import csv, json
from pathlib import Path

def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))
```

### 8.2 一座城的完整视图

```python
nodes = {r["id"]: r for r in read_csv("data/map/nodes.csv")}
pop = {}
for r in read_csv("data/map/populations.csv"):
    pop[r["city_id"]] = pop.get(r["city_id"], 0.0) + float(r["amount"])

owner = {r["city_id"]: r["owner"] for r in read_csv("data/map/ownership.csv")}
econ = {r["city_id"]: r for r in read_csv("data/map/economy.csv")}

city = nodes["n0236"]
print(city["name"], city["kind"], city["x"], city["y"], pop.get(city["id"], 0.0), owner.get(city["id"], ""))
```

### 8.3 按名查城（会返回多座）

```python
from collections import defaultdict
by_name = defaultdict(list)
for r in nodes.values():
    by_name[r["name"]].append(r)
print(by_name["平阴"])   # 3 座，必须按 id 再确认
```

### 8.4 取某国的城

```python
# 当前 ownership 全空，此查询会得到 0 行；这是数据现状，不是 bug
cities_of_qi = [r for r in nodes.values() if owner.get(r["id"]) == "qi"]
```

### 8.5 点在面内（不用 face id）

```python
def point_in_ring(x, y, ring):
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y):
            xin = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < xin:
                inside = not inside
    return inside
```

`faces` 有洞：点在外环内且不在任何 `holes` 环内。

### 8.6 河网拓扑

```python
rs = read_json("data/map/rivers/river_segments.json")
seg = {s["id"]: s for s in rs["segments"]}
r = seg["r001"]
print(r["name"], r["river"], r["water"], r["parent"])
# 下游：沿 parent.seg 走；上游：反向查 parent.seg == 当前 id
```

---

## 9. 事实与坑（给后续 agent）

| # | 事实 | 影响 |
|---|---|---|
| 1 | `ownership.csv` 1040 行 owner 全空 | 不能回答“城属于哪国” |
| 2 | `faces.json` 289 面，但**无 id** | 不能按 id join；用 seed/几何 |
| 3 | `nodes.csv` 936 个名字 / 1040 行 | 重名 85 组；按名查询必须返回列表 |
| 4 | `faces` 面归属 vs `ownership` 城归属 | 两套未对齐；不要互相填充 |
| 5 | `group_anchor.csv` anchor 全空 | 人群→城的人口分摊不可用 |
| 6 | `regions.csv` 只有中心点 | 无法判断某城在部族内 |
| 7 | 河道 182 段/179 河，文档旧稿写 181 | 以本文件与 `river_segments` 为准 |
| 8 | `lakes.json` 30 个是旧位图 | 用 `lakes_drawn` 31 或 `river_segments.lakes` |
| 9 | `rivers_w` 宽度是画布 px | 渲染时要乘 zoom，不是屏幕 px |
| 10 | `coast` x 可到 9106 | 超出画布是刻意的，不要 clamp |
| 11 | `state.json` 9 国、62 个人群组；`nations.json` 29 国 | 两套国家表，职责不同 |
| 12 | CSV 可能带 BOM | 用 `utf-8-sig` |

---

## 10. 快速校验

```powershell
python tools\pipeline\audit_map_data.py       # 河网/湖/岸线结构
python tools\pipeline\bake_map.py             # ID 图 + 国界 + 距离场
python tools\pipeline\check_docs.py           # 文档链接
```

代码侧：

```powershell
dotnet build src\ZhanGuo.Game -c Debug
Godot..._console.exe --headless --path src\ZhanGuo.Game -- --map-smoke
```

最新一次 smoke：`faces=289 borders=392 sea=1 lakes=31 rivers=182 coast=3 cities=1040 nations=29 riverLabels=179 tribes=54 factions=59`。

> smoke 里的 `borders=392` 是 **bake 后的国界折线数**，不是 `borders.json` 的 272 条边 / 289 个 claim。

---

## 11. 相关文档

- [20-数据总览](20-数据总览.md)：全部数据的地图
- [21-地图-城邑与部族](21-地图-城邑与部族.md)：城邑/部族字段与工具
- [24-控制台与地图对接](24-控制台与地图对接.md)：ownership 写入契约
- [25-河流描迹](25-河流描迹.md)：河网数据 v5 与画法
- [26-河网定稿](26-河网定稿.md)：规模/类型/存档
- [27-国界绘制](27-国界绘制.md)：borders/faces/nations
- [36-地图位图方案](../3-工程/36-地图位图方案.md)：烘焙与渲染
- [37-舆图视觉生成链路](../3-工程/37-舆图视觉生成链路.md)：视觉链路
