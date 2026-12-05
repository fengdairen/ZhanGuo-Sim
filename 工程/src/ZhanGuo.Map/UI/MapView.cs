using Godot;
using ZhanGuo.Map.Runtime;

namespace ZhanGuo.Map.UI;

/// <summary>
/// P 社方案阅览器：位图只记地块号，归属是一张表，国界由 shader 用距离场现场算。
/// 层序（自下而上）：装裱 → 海 → 填色 quad → 山地 → 地块界/湖/河 → 国界 pass → 海岸 → 城邑 → 地名 → UI。
/// </summary>
public partial class MapView : Control
{
    private const float MaxZoom = 2.6f;
    private const int TopBar = 64;
    private const int RightPanel = 320;

    private static readonly Color Paper = Palette.Bg;
    private static readonly Color CityNameColor = Color.FromHtml("#3a2d20");
    private static readonly Color NationNameColor = Color.FromHtml("#2b2118");

    /// <summary>国名避让的候选位移（单位：一个标签步长），由近及远。</summary>
    private static readonly Vector2[] LabelOffsets =
    {
        Vector2.Zero,
        new(0, -1), new(0, 1), new(-1, 0), new(1, 0),
        new(-1, -1), new(1, -1), new(-1, 1), new(1, 1),
        new(0, -2), new(0, 2), new(-2, 0), new(2, 0),
        new(-1, -2), new(1, -2), new(-1, 2), new(1, 2),
    };
    private static readonly Color YiNameColor = Color.FromHtml("#5c4d3a");
    private static readonly Color RiverNameColor = Color.FromHtml("#2d5d80");
    private static readonly Color LakeNameColor = Color.FromHtml("#2f6f8f");

    private const string FillShader = """
        shader_type canvas_item;
        render_mode unshaded;

        uniform sampler2D parcel_map : filter_nearest, repeat_disable;
        uniform sampler2D parcel_dist : filter_linear, repeat_disable;
        uniform sampler2D owners : filter_nearest, repeat_disable;
        uniform sampler2D palette : filter_nearest, repeat_disable;
        uniform sampler2D faction_owners : filter_nearest, repeat_disable;
        uniform sampler2D faction_palette : filter_nearest, repeat_disable;
        uniform bool faction_mode = false;
        uniform sampler2D parcel_palette : filter_nearest, repeat_disable;
        uniform bool debug_parcels = false;
        uniform bool fast_fill = false;
        uniform int selected_parcel = 0;   // 二级选择：当前高亮的地块号（0 = 无）
        uniform int hl_level = 0;          // 当前层级：0 无 / 1 国 / 2 势力 / 3 地块
        uniform float faction_vis = 1.0;   // 势力色偏移可见度（拉远=0）
        uniform int selected_faction = 0;  // 地方势力：当前选中的势力 index（0 = 无）
        uniform vec2 map_size = vec2(8192.0, 7659.0);
        uniform float texel_world = 1.1109;
        uniform float dist_texel = 1.1109;
        uniform float fill_alpha = 0.12;
        uniform float flat_fill = 0.0;
        uniform float shade_strength = 0.55;
        uniform float shade_width = 7.0;
        uniform int selected_nation = -1;
        uniform int hover_nation = -1;

        int parcel_at(vec2 uv) {
            vec4 c = texture(parcel_map, uv);
            return int(c.r * 255.0 + 0.5) + int(c.g * 255.0 + 0.5) * 256;
        }

        int nation_of(int p) {
            if (p <= 0) return 0;
            return int(texture(owners, vec2((float(p) + 0.5) / 4096.0, 0.5)).r * 255.0 + 0.5);
        }

        int faction_of(int p) {
            if (p <= 0) return 0;
            return int(texture(faction_owners, vec2((float(p) + 0.5) / 4096.0, 0.5)).r * 255.0 + 0.5);
        }

        vec3 color_of(int p) {
            if (debug_parcels)
                return texture(parcel_palette, vec2((float(p) + 0.5) / 2048.0, 0.5)).rgb;
            int n = nation_of(p);
            if (n <= 0) return vec3(0.0);
            int f = faction_mode ? faction_of(p) : 0;
            if (f > 0)
                return texture(faction_palette, vec2((float(f) + 0.5) / 256.0, 0.5)).rgb;
            return texture(palette, vec2((float(n) + 0.5) / 256.0, 0.5)).rgb;
        }

        vec3 fill_at(vec2 uv) {
            int p = parcel_at(uv);
            if (p <= 0) return vec3(0.0);
            if (!debug_parcels && nation_of(p) <= 0) return vec3(0.0);
            return color_of(p);
        }

        void fragment() {
            vec3 rgb;
            float w;
            if (fast_fill) {
                // 高倍：1 texel ≈ 1.7 屏幕 px，阶梯会被 2.8 px 国界和内侧渐变盖住，单点采样即可。
                vec3 c = fill_at(UV);
                w = (c.r + c.g + c.b > 0.0) ? 4.0 : 0.0;   // 与 4 子采样口径一致（w*0.25 = 1）
                if (w < 0.5) discard;
                rgb = c;
            } else {
                // 4 子采样：只对颜色平均、对命中数归一，压填色边缘的位图阶梯。
                vec2 o = vec2(0.35) / map_size;
                vec3 c0 = fill_at(UV + vec2(-o.x, -o.y));
                vec3 c1 = fill_at(UV + vec2( o.x, -o.y));
                vec3 c2 = fill_at(UV + vec2(-o.x,  o.y));
                vec3 c3 = fill_at(UV + vec2( o.x,  o.y));
                w = (c0.r + c0.g + c0.b > 0.0 ? 1.0 : 0.0) + (c1.r + c1.g + c1.b > 0.0 ? 1.0 : 0.0)
                  + (c2.r + c2.g + c2.b > 0.0 ? 1.0 : 0.0) + (c3.r + c3.g + c3.b > 0.0 ? 1.0 : 0.0);
                if (w < 0.5) discard;
                rgb = (c0 + c1 + c2 + c3) / w;
            }

            // 内侧渐变：复用同一张地块边界距离场（地块不随易主变，这张图永远不用重烘）
            float r = texture(parcel_dist, UV).r;
            float d = 32.0 * r * r * dist_texel;
            float inner = 1.0 - clamp(d / max(shade_width, 0.5), 0.0, 1.0);

            int pc = parcel_at(UV);
            int fpc = faction_of(pc);
            int n0 = nation_of(pc);

            // 三级选中：国 / 地方势力 / 地块。整片提亮，并且**不再做旧**——
            // 否则每块地自己的边缘阴影会在高亮片里透出来，看着像蜂窝。
            // 只高亮"当前层级"：地块 > 势力 > 国，互不叠加（否则会出现
            // "选了 A 势力、点了别处的直辖地块，A 势力还亮着"的错乱）
            float hl = 0.0;
            if (hl_level == 1 && selected_nation > 0 && n0 == selected_nation) hl = 0.30;
            if (hl_level == 2 && selected_faction > 0 && fpc == selected_faction) hl = 0.52;
            // 地块级提亮在贴边处淡出：不然像素台阶会顶出色带（色带现在是平滑折线）
            if (hl_level == 3 && selected_parcel > 0 && pc == selected_parcel) hl = 0.85 * smoothstep(0.0, 6.0, d);

            rgb = mix(rgb, vec3(0.22, 0.16, 0.11),
                      inner * shade_strength * (1.0 - flat_fill) * (1.0 - hl));
            // 地方势力：颜色仍是国家的，只往该势力的色偏移一点点，隐约能看出归属
            if (fpc > 0) {
                vec3 fc = texture(faction_palette, vec2((float(fpc) + 0.5) / 256.0, 0.5)).rgb;
                rgb = mix(rgb, fc, 0.10 * (0.30 + 0.70 * faction_vis));   // 远看只剩 3% 色差，不再是拼贴
            }
            rgb = mix(rgb, vec3(1.0, 0.98, 0.92), hl);

            float hov = (n0 > 0 && n0 == hover_nation) ? 1.0 : 0.0;
            float base_alpha = debug_parcels ? 0.55 : fill_alpha;
            // flat_fill=1（拉远）：整块纯国色，不留内侧渐变与边缘阴影；
            // flat_fill=0（推近）：原来的"纸面填充 + 边缘做旧"。
            float alpha = mix(base_alpha * (w * 0.25), base_alpha, flat_fill)
                        + inner * 0.14 * (1.0 - flat_fill) * (1.0 - hl) + hov * 0.04;
            alpha = max(alpha, hl * 0.72);
            COLOR = vec4(rgb, clamp(alpha, 0.0, 0.92));
        }
        """;

    /// <summary>
    /// 地方势力边界：只画"两侧势力不同"的那条线（= 势力区域的**外轮廓**，内部地块不画），
    /// 长虚线、低不透明度。
    /// </summary>
    private const string FactionBoundaryShader = """
        shader_type canvas_item;
        render_mode unshaded;

        uniform sampler2D parcel_map : filter_nearest, repeat_disable;
        uniform sampler2D parcel_dist : filter_linear, repeat_disable;
        uniform sampler2D faction_owners : filter_nearest, repeat_disable;
        uniform vec2 map_size = vec2(8192.0, 7659.0);
        uniform float texel_world = 1.111;
        uniform float dist_texel = 1.111;
        uniform float zoom = 1.0;
        uniform float width_px = 1.5;
        uniform vec3 color = vec3(0.28, 0.22, 0.16);
        uniform float alpha = 0.42;
        uniform float dash_freq = 0.052;   // 屏幕像素⁻¹：约 19px 一个周期（≈9px 实 / 10px 断）
        uniform int hl_mode = 0;           // 1=国 2=势力 3=地块（高亮区内不画虚线）
        uniform int hl_id = 0;
        uniform sampler2D owners : filter_nearest, repeat_disable;
        uniform sampler2D water_id : filter_nearest, repeat_disable;
        bool is_lake_pid(int p) { return p >= 1500 && p <= 1530; }
        // 水面规则：湖面不画任何行政线（湖不是领土）；湖地块在探邻居时跳过，
        // 这样"领国内的湖"不会在湖岸被描一圈，也不会把全图每个湖都圈出来。
        bool is_lake_px(vec2 uv) {
            float w = texture(water_id, uv).r * 255.0;
            return w >= 183.0 && w <= 213.0;
        }

        int pid_at(vec2 uv) {
            vec4 c = texture(parcel_map, uv);
            return int(c.r * 255.0 + 0.5) + int(c.g * 255.0 + 0.5) * 256;
        }

        // 找"隔壁地块"：沿 ±x/±y 两级小半径采样，跳过 pid=0 的缝与湖地块。
        // 半径必须**小且有上限**：以前按 1/zoom 放大，拉远时一次能跨过一两个地块，
        // 于是国界会被画到地块内部（大片红/线），还会把内部线误判成国界。
        int find_neighbor(vec2 uv, int p0) {
            vec2 px = 1.0 / map_size;
            float r0 = clamp(2.0 / max(zoom, 0.02), 2.0, 5.0);
            for (int k = 0; k < 4; k++) {
                float t = r0 * float(k + 1);   // 4 圈：宁可多探几圈，也别把"内部边"误判成空地边
                int q = pid_at(uv + vec2(t * px.x, 0.0)); if (q > 0 && q != p0 && !is_lake_pid(q)) return q;
                q = pid_at(uv - vec2(t * px.x, 0.0));     if (q > 0 && q != p0 && !is_lake_pid(q)) return q;
                q = pid_at(uv + vec2(0.0, t * px.y));     if (q > 0 && q != p0 && !is_lake_pid(q)) return q;
                q = pid_at(uv - vec2(0.0, t * px.y));     if (q > 0 && q != p0 && !is_lake_pid(q)) return q;
            }
            return -1;
        }
        // 分类可信半径：超出它就不画（离边界太远的像素会拿远处地块做判断）
        bool beyond_probe(float d) { return d > 2.0 * clamp(2.0 / max(zoom, 0.02), 2.0, 5.0) * texel_world; }
        // 分类可信半径：超出它就不画（否则"离边界很远"的像素会拿远处的地块做判断）
        int fac_of(int p) {
            if (p <= 0) return 0;
            return int(texture(faction_owners, vec2((float(p) + 0.5) / 4096.0, 0.5)).r * 255.0 + 0.5);
        }
        int nation_of(int p) {
            if (p <= 0) return -1;
            return int(texture(owners, vec2((float(p) + 0.5) / 4096.0, 0.5)).r * 255.0 + 0.5);
        }
        bool in_hl(int p) {
            if (hl_mode <= 0 || p <= 0) return false;
            if (hl_mode == 1) return nation_of(p) == hl_id;
            if (hl_mode == 2) return fac_of(p) == hl_id;
            return p == hl_id;
        }

        void fragment() {
            float r = texture(parcel_dist, UV).r;
            float d = 32.0 * r * r * dist_texel;
            vec2 px = 1.0 / map_size;
            int p0 = pid_at(UV);
            int p1 = find_neighbor(UV, p0);
            int f0 = fac_of(p0);
            int f1 = fac_of(p1);
            if (f0 == f1) discard;                       // 两边同势力（含都无势力）→ 没有界线
            if (f0 == 0 && f1 == 0) discard;
            // 高亮区内部不再画势力虚线：整片看起来是一块
            if (in_hl(p0) && in_hl(p1)) discard;

            bool sel = false;
            float w = width_px;
            float halfw = w * 0.5 / max(zoom, 0.02);
            float aa = max(0.7 / max(zoom, 0.02), texel_world * 0.6);
            float core = 1.0 - smoothstep(halfw - aa, halfw + aa, d);
            // 长虚线：屏幕像素坐标做节奏，缩放时"虚线"的节距和线宽都不变
            vec2 spx = SCREEN_UV / SCREEN_PIXEL_SIZE;
            float dash = step(0.45, fract((spx.x + spx.y) * dash_freq));
            float a = core * alpha * dash;
            if (a <= 0.004) discard;
            COLOR = vec4(color, a);
        }
        """;

    /// <summary>
    /// 三级选中高亮：选中区域（国 / 势力 / 地块）**最外围**画一条由外向内渐隐的色带。
    /// 颜色 = 该层级实体自己的颜色，不是固定朱红；带子只画在选中区内部。
    /// </summary>
    private const string HighlightShader = """
        shader_type canvas_item;
        render_mode unshaded;

        uniform sampler2D parcel_map : filter_nearest, repeat_disable;
        uniform sampler2D parcel_dist : filter_linear, repeat_disable;
        uniform sampler2D owners : filter_nearest, repeat_disable;
        uniform sampler2D faction_owners : filter_nearest, repeat_disable;
        uniform sampler2D water_id : filter_nearest, repeat_disable;
        uniform vec2 map_size = vec2(8192.0, 7659.0);
        uniform float texel_world = 1.111;
        uniform float dist_texel = 1.111;
        uniform float zoom = 1.0;
        uniform int hl_mode = 0;       // 1=国 2=地方势力 3=地块
        uniform int hl_id = 0;
        uniform vec3 color = vec3(0.80, 0.20, 0.10);   // 由 C# 按层级设成实体自己的颜色
        uniform float band_px = 10.0;                  // 色带宽度（屏幕像素）
        uniform float strength = 0.92;                 // 边界处的不透明度

        bool is_lake_pid(int p) { return p >= 1500 && p <= 1530; }
        // 湖面不描边：湖不是领土的一部分，无论它在国内还是国界上
        bool is_lake_px(vec2 uv) {
            float w = texture(water_id, uv).r * 255.0;
            return w >= 183.0 && w <= 213.0;
        }

        int pid_at(vec2 uv) {
            vec4 c = texture(parcel_map, uv);
            return int(c.r * 255.0 + 0.5) + int(c.g * 255.0 + 0.5) * 256;
        }

        int nation_of(int p) {
            if (p <= 0) return 0;
            return int(texture(owners, vec2((float(p) + 0.5) / 4096.0, 0.5)).r * 255.0 + 0.5);
        }
        int fac_of(int p) {
            if (p <= 0) return 0;
            return int(texture(faction_owners, vec2((float(p) + 0.5) / 4096.0, 0.5)).r * 255.0 + 0.5);
        }

        // 1 = 选中区内；0 = 区外；-1 = 缝 / 湖（既不算内也不算外，射线穿过它继续走）
        int zone_at(vec2 uv) {
            int p = pid_at(uv);
            if (p <= 0 || is_lake_pid(p)) return -1;
            if (hl_mode == 1) return nation_of(p) == hl_id ? 1 : 0;
            if (hl_mode == 2) return fac_of(p) == hl_id ? 1 : 0;
            return p == hl_id ? 1 : 0;
        }

        // 一条射线：返回"第一次出选区"的距离（band 内没出去就返回 band）。
        // 粗走 10 步找到方向，再二分 4 次把距离细化到 1/160 带宽，渐变不会出梯。
        // 注意：UV 是 fragment 的内建量，辅助函数里必须由参数传进来。
        float ray_dist(vec2 uv, vec2 dir, float band, vec2 px) {
            float ds = band / 10.0;
            for (int k = 1; k <= 10; k++) {
                float t = ds * float(k);
                if (zone_at(uv + dir * t * px) == 0) {
                    float lo = t - ds;
                    float hi = t;
                    for (int j = 0; j < 4; j++) {
                        float mid = (lo + hi) * 0.5;
                        if (zone_at(uv + dir * mid * px) == 0) hi = mid; else lo = mid;
                    }
                    return hi;
                }
            }
            return band;
        }

        void fragment() {
            if (hl_mode == 0) discard;
            if (is_lake_px(UV)) discard;
            if (zone_at(UV) != 1) discard;          // 带子只画在选中区内部：由外向内

            // 距离场上限 32 texel；拉远时别让带子跨过好几个地块
            float band = min(band_px / max(zoom, 0.02), 30.0 * texel_world);
            // 先便宜地排掉"离任何地块界都超过带宽"的像素：这些像素必然不在区域边界带里
            float r = texture(parcel_dist, UV).r;
            float d_edge = 32.0 * r * r * dist_texel;
            if (d_edge > band + texel_world) discard;

            vec2 px = 1.0 / map_size;
            // 四条轴向射线取最近的出界距离 = 到区域边界的距离。
            // 必须用"区域成员"判，不能用地块距离场：否则选中区内部的地块界
            // 会在色带里冒出一条条等距的亮线（就是以前势力虚线的蜂窝）。
            float d = ray_dist(UV, vec2( 1.0,  0.0), band, px);
            d = min(d, ray_dist(UV, vec2(-1.0,  0.0), band, px));
            d = min(d, ray_dist(UV, vec2( 0.0,  1.0), band, px));
            d = min(d, ray_dist(UV, vec2( 0.0, -1.0), band, px));
            if (d >= band) discard;

            float t01 = clamp(d / band, 0.0, 1.0);
            // 外沿柔化按屏幕像素给（d/band 本身也是屏幕口径）：世界口径的宽羽化会把整条带子吃掉。
            float aa = 0.85 / max(zoom, 0.02);
            float a = strength * smoothstep(0.0, aa, d) * pow(1.0 - t01, 1.5);
            if (a <= 0.004) discard;
            // 往纸色里收 10%：纯色压在纸面上会发"霓虹"，收一点才像绢上的印
            vec3 ink = mix(color, vec3(0.95, 0.90, 0.80), 0.10);
            COLOR = vec4(ink, a);
        }
        """;

    /// <summary>
    /// 纸面颗粒（2026-12-05）：推近时纸不是纯色。按地表类别给强度（山地粗、平原细、湖海不叠），
    /// 世界坐标的 2 层值噪声，乘法压在纸底上——填色只有 0.24 alpha，细节必须落在纸上才看得见。
    /// </summary>
    private const string SurfaceGrainShader = """
        shader_type canvas_item;
        render_mode unshaded, blend_mul;

        uniform sampler2D surface : filter_nearest, repeat_disable;
        uniform vec2 canvas_size = vec2(9101.0, 8509.0);
        uniform float zoom = 1.0;
        uniform float grain = 0.09;

        float hash21(vec2 p) {
            p = fract(p * vec2(123.34, 456.21));
            p += dot(p, p + 45.32);
            return fract(p.x * p.y);
        }
        float vnoise(vec2 p) {
            vec2 i = floor(p);
            vec2 f = fract(p);
            f = f * f * (3.0 - 2.0 * f);
            float a = hash21(i);
            float b = hash21(i + vec2(1.0, 0.0));
            float c = hash21(i + vec2(0.0, 1.0));
            float d = hash21(i + vec2(1.0, 1.0));
            return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
        }

        void fragment() {
            float vis = smoothstep(0.8, 1.8, zoom);   // 远看纸是平的，1.3× 只出一半
            if (vis <= 0.001) discard;
            int cls = int(texture(surface, UV).r * 255.0 + 0.5);
            float g = (cls == 1) ? grain : ((cls == 2 || cls == 3) ? 0.0 : grain * 0.45);
            if (g <= 0.0) discard;
            vec2 w = UV * canvas_size;
            float n = vnoise(w / 6.0) * 0.55 + vnoise(w / 19.0) * 0.45;
            float k = (n - 0.5) * 2.0 * g * vis;
            COLOR = vec4(vec3(1.0 + k), 1.0);
        }
        """;

    private const string HatchShader = """
        shader_type canvas_item;
        render_mode unshaded, blend_mul;

        // 山地斜线：**乘**到底下的颜色上，只把亮度压下去，不盖一层黑。
        // 贴图只存"哪些像素是山地"；条纹按**世界坐标**现算，周期固定（84 / 42 两个网格）。
        // 注意：周期不能随 zoom 连续变——一变，图案就会在世界里滑动，缩放时看着像闪动。
        // 推近时只是把 42 世界 px 那套的权重淡进来（84 是它的两倍，网格对齐），只变密度、不滑动。
        uniform sampler2D terrain_mask : filter_linear, repeat_disable;
        uniform vec2 canvas_size = vec2(9101.0, 8509.0);
        uniform float zoom = 1.0;
        uniform float strength = 0.11;      // 压暗幅度（用户口径 11%）
        uniform float period_world = 84.0;  // 世界 px，固定

        void fragment() {
            float m = texture(terrain_mask, UV).r;
            if (m < 0.5) discard;
            float mod_a = COLOR.a;                       // sprite.modulate.a 控制淡入
            vec2 w = UV * canvas_size;
            float ws = w.x + w.y;
            float f84 = step(mod(ws, period_world) / period_world, 0.5);
            float f42 = step(mod(ws, period_world * 0.5) / (period_world * 0.5), 0.5);
            float t = smoothstep(1.35, 2.3, zoom);
            float stripe = mix(f84, f42, t);
            float k = strength * stripe * mod_a;
            if (k <= 0.001) discard;
            COLOR = vec4(vec3(1.0 - k), 1.0);
        }
        """;

    /// <summary>河流像素渲染：距离场画带子，宽度来自 256×1 LUT，线宽按屏幕像素恒定。</summary>
    private const string RiverPixelShader = """
        shader_type canvas_item;
        render_mode unshaded;

        // 纯色色带：只填色，不描边（2026-12-05 按用户口径改）
        uniform sampler2D river_dist : filter_linear, repeat_disable;
        uniform sampler2D river_nearest : filter_nearest, repeat_disable;
        uniform sampler2D river_width : filter_nearest, repeat_disable;
        uniform sampler2D river_taper : filter_linear, repeat_disable;
        uniform sampler2D river_cap : filter_nearest, repeat_disable;
        uniform float texel_world = 1.111;
        uniform float dist_texel = 1.111;
        uniform float zoom = 1.0;
        uniform vec3 fill_color = vec3(0.243, 0.486, 0.651);
        uniform float alpha = 0.95;

        void fragment() {
            float nid = floor(texture(river_nearest, UV).r * 255.0 + 0.5);
            if (nid < 1.0 || nid > 182.0) discard;
            if (texture(river_cap, UV).r < 0.5) discard;          // 端点前方切平，不做圆头
            float wpx = texture(river_width, vec2((nid + 0.5) / 256.0, 0.5)).r * 255.0 / 16.0;
            float taper = texture(river_taper, UV).r;             // 源头收细（蝌蚪尾），河口/汇流满宽
            float halfw = wpx * 0.5 * taper;
            // 屏幕最细 1.1 px（拉远也要看得见），但尖端跟着 taper 一起收掉
            halfw = max(halfw, (0.55 / zoom) * smoothstep(0.02, 0.25, taper));
            float e = texture(river_dist, UV).r;
            float d = e * e * 32.0 * dist_texel;                  // 世界 px
            float aa = max(0.7 / zoom, texel_world * 0.7);
            float a = 1.0 - smoothstep(halfw - aa, halfw + aa, d);
            a *= smoothstep(0.0, 0.12, taper);                     // 尖端整体淡出，别留一个点
            if (a <= 0.004) discard;
            COLOR = vec4(fill_color, alpha * a);
        }
        """;

    private const string LakePixelShader = """
        shader_type canvas_item;
        render_mode unshaded;

        // 湖面来自 water_id 的像素（183..213），lake_dist 是到湖岸的距离场（平方根编码）。
        // 距离场只用来做抗锯齿和描边，形状本身 100% 由像素决定。
        uniform sampler2D water_id : filter_nearest, repeat_disable;
        uniform sampler2D lake_dist : filter_linear, repeat_disable;
        uniform float texel_world = 1.111;
        uniform float dist_texel = 1.111;
        uniform float zoom = 1.0;
        uniform vec3 fill_color = vec3(0.557, 0.765, 0.847);   // #8ec3d8
        uniform vec3 edge_color = vec3(0.243, 0.486, 0.651);   // #3e7ca6
        uniform float stroke_px = 2.2;                          // 世界 px，与旧矢量描边一致
        uniform float alpha = 0.95;
        uniform float lake_lo = 183.0;
        uniform float lake_hi = 213.0;

        void fragment() {
            float wid = texture(water_id, UV).r * 255.0;
            float inside = (wid > lake_lo - 0.5 && wid < lake_hi + 0.5) ? 1.0 : 0.0;
            float e = texture(lake_dist, UV).r;
            float d = e * e * 32.0 * dist_texel;               // 世界 px，到湖岸
            float sd = inside > 0.5 ? d : -d;                   // 正 = 湖内
            float halfw = max(stroke_px * 0.5, 0.55 / zoom);   // 世界上 px；屏幕上最细约 1.1 px
            float aa = max(0.5 / zoom, texel_world * 0.75);     // 约半个 texel 的柔化
            float body = smoothstep(-aa, aa, sd + halfw);       // 整体外扩半个描边
            if (body <= 0.002) discard;
            // 描边画在**湖内侧**（sd 0→halfw）：不依赖国界层，parcel_dist 换分辨率也不会把湖圈弄丢
            float stroke = 1.0 - smoothstep(halfw * 0.35, halfw, max(sd, 0.0));
            vec3 col = mix(fill_color, edge_color, stroke);
            COLOR = vec4(col, alpha * body);
        }
        """;

    private const string BorderShader = """
        shader_type canvas_item;
        render_mode unshaded;

        // 三通道：R 地块线、G 国界(细)、B 国界(远看加宽)。HOI4 规则：省界随缩放淡出，国界一直在。
        uniform sampler2D border_mask : filter_linear, repeat_disable;
        uniform sampler2D border_color_tex : filter_linear, repeat_disable;
        // P 社式：不烘边界位图，直接在 shader 里用"地块距离场 + 归属"算线（dist_borders=1 时启用）
        uniform sampler2D parcel_map : filter_nearest, repeat_disable;
        uniform sampler2D parcel_dist : filter_linear, repeat_disable;
        uniform sampler2D owners : filter_nearest, repeat_disable;
        uniform sampler2D faction_owners : filter_nearest, repeat_disable;
        uniform sampler2D palette : filter_nearest, repeat_disable;
        uniform sampler2D water_id : filter_nearest, repeat_disable;
        uniform vec2 map_size = vec2(8192.0, 7659.0);
        uniform float texel_world = 1.1109;
        uniform float dist_texel = 1.1109;
        uniform float zoom = 1.0;
        uniform float dist_borders = 0.0;
        uniform int hl_mode = 0;   // 1=国 2=势力 3=地块（高亮区内不画细线）
        uniform float frontier_on = 1.0;   // 0 = 不画"国境 vs 未划地块的空地"（A/B 用）
        uniform int hl_id = 0;
        uniform float width_px = 2.8;
        uniform float internal_width_px = 1.2;
        uniform float internal_vis = 1.0;
        uniform float internal_alpha = 0.20;   // 地块细线的中心不透明度（用户口径 20%）
        uniform float selection_only = 0.0;    // 保留给"旧选中层"的兼容开关，现已不用
        uniform float national_vis = 1.0;
        uniform float national_wide = 0.0;
        uniform vec3 border_color = vec3(0.20, 0.15, 0.10);

        bool is_lake_pid(int p) { return p >= 1500 && p <= 1530; }
        int pid_at(vec2 uv) {
            vec4 c = texture(parcel_map, uv);
            return int(c.r * 255.0 + 0.5) + int(c.g * 255.0 + 0.5) * 256;
        }

        // 找"隔壁地块"：沿 ±x/±y 两级半径采样，跳过 pid=0 的缝和湖地块。
        // 返回 -1 = 附近没有别的地块 —— 也就是**与没划地块的空地接壤**，
        // 这种情况正是国家最外围的国界，必须画出来（见 use 处）。
        // 半径必须**小且有上限**：以前按 1/zoom 放大，拉远时一次能跨过一两个地块，
        // 国界就会被画到地块内部（大片红），内部线也会被误判成国界。
        int find_neighbor(vec2 uv, int p0) {
            vec2 px = 1.0 / map_size;
            float r0 = clamp(2.0 / max(zoom, 0.02), 2.0, 5.0);
            for (int k = 0; k < 4; k++) {
                float t = r0 * float(k + 1);   // 4 圈：宁可多探几圈，也别把"内部边"误判成空地边
                int q = pid_at(uv + vec2(t * px.x, 0.0)); if (q > 0 && q != p0 && !is_lake_pid(q)) return q;
                q = pid_at(uv - vec2(t * px.x, 0.0));     if (q > 0 && q != p0 && !is_lake_pid(q)) return q;
                q = pid_at(uv + vec2(0.0, t * px.y));     if (q > 0 && q != p0 && !is_lake_pid(q)) return q;
                q = pid_at(uv - vec2(0.0, t * px.y));     if (q > 0 && q != p0 && !is_lake_pid(q)) return q;
            }
            return -1;
        }
        // 分类可信半径：超出它就不画（离边界太远的像素会拿远处地块做判断）
        bool beyond_probe(float d) { return d > 2.0 * clamp(2.0 / max(zoom, 0.02), 2.0, 5.0) * texel_world; }
        vec3 nat_color(int n) {
            if (n <= 0) return vec3(0.0);
            return texture(palette, vec2((float(n) + 0.5) / 256.0, 0.5)).rgb;
        }
        // 国界色 = 两侧国色的混合，再往墨色收 72%（P 社：颜色由归属算，不烘纹理）。
        // 只"各半再压暗"会和填色几乎同色，近看等于没画（2026-12-05 用户反馈"看不见国界"）；
        // 往墨色收之后任何浅色填上都读得出来，还留一点归属色相。
        vec3 border_color_for(int n0, int n1) {
            if (n0 <= 0 || n1 <= 0) return border_color;
            vec3 c = mix(mix(nat_color(n0), nat_color(n1), 0.5), border_color, 0.85) * 0.88;
            if (c.r + c.g + c.b < 0.04) return border_color;
            return c;
        }

        int nat_of(int p) {
            if (p <= 0) return -1;
            return int(texture(owners, vec2((float(p) + 0.5) / 4096.0, 0.5)).r * 255.0 + 0.5);
        }
        int fac_of(int p) {
            if (p <= 0) return 0;
            return int(texture(faction_owners, vec2((float(p) + 0.5) / 4096.0, 0.5)).r * 255.0 + 0.5);
        }
        // 高亮区域（国 / 势力 / 地块）内部不画地块细线：整片看起来是一块
        bool in_hl(int p) {
            if (hl_mode <= 0 || p <= 0) return false;
            if (hl_mode == 1) return nat_of(p) == hl_id;
            if (hl_mode == 2) return fac_of(p) == hl_id;
            return p == hl_id;
        }

        // 湖是水体，岸线由 water_id 的像素湖层画（MapView.LakePixelShader）。
        // 地块图里的湖号 1500..1530 是另一套形状（与 water_id 的湖 IoU 只有 0.97），
        // 要是让边界 pass 也画一遍，湖岸就会double：一条来自像素湖、一条来自湖地块 —— 看起来就"没按像素图生成"。

        void fragment() {
            // COL / ALPHA：两条路径各自算，最后统一 discard（Godot 的 fragment 里不能 return）
            vec3 col = vec3(0.0);
            float alpha = 0.0;

            if (dist_borders > 0.5) {
                // P 社式：距最近地块边界的距离（世界 px），线宽按屏幕像素
                float r = texture(parcel_dist, UV).r;
                float d = 32.0 * r * r * dist_texel;
                if (beyond_probe(d)) { discard; }
                vec2 px = 1.0 / map_size;
                int p0 = pid_at(UV);
                if (p0 <= 0) { discard; }     // 空地自己不成线：线只由有地块的一侧画
                int p1 = find_neighbor(UV, p0);
                // 与"没划地块的空地"接壤（p1 < 0）：这是国家最外围的国界，必须画。
                // 但海/湖/河面交给海岸与湖层，这里不重复画。
                bool frontier = p1 < 0;
                if (frontier) {
                    if (frontier_on < 0.5) { discard; }                         // A/B：关掉"国境 vs 空地"
                    if (texture(water_id, UV).r * 255.0 >= 1.0) { discard; }
                }
                // 普通边界不画湖岸（交给像素湖层）；但"选中轮廓"那层要画满整圈
                if (selection_only < 0.5 && (is_lake_pid(p0) || (p1 > 0 && is_lake_pid(p1)))) { discard; }
                int n0 = nat_of(p0);
                int n1 = p1 > 0 ? nat_of(p1) : -1;
                bool owned0 = n0 > 0;
                bool owned1 = n1 > 0;
                // 同一条界线只让"有主"的一侧画：无主地块一侧不重复画，避免两次叠加变粗
                if (!frontier && !owned0 && owned1) { discard; }
                bool national = frontier ? owned0 : ((n0 != n1) && (owned0 || owned1));
                float halfw = (national ? width_px : internal_width_px) * 0.5 / max(zoom, 0.02);
                float aa = max(0.7 / max(zoom, 0.02), texel_world * 0.6);
                float core = 1.0 - smoothstep(halfw - aa, halfw + aa, d);
                // 远看国界要有一圈淡晕（原来靠掩码的 B 通道）
                float halo = 0.0;
                if (national) {
                    float wide = halfw * 2.2;
                    float halo_amt = smoothstep(0.55, 0.18, zoom) * 0.34;   // 只在拉远时加晕
                    halo = (1.0 - smoothstep(wide - aa * 2.0, wide + aa * 2.0, d)) * halo_amt;
                }
                float a_core = core * (national ? 0.98 : internal_alpha);
                alpha = max(a_core, halo) * (national ? national_vis : internal_vis);
                col = national ? border_color_for(n0, n1) : border_color;
                // 高亮区内部的地块细线不画：选中的国/势力整体看是一块
                if (!national && in_hl(p0) && in_hl(p1)) { alpha = 0.0; }
            } else {
                vec3 m = texture(border_mask, UV).rgb;
                alpha = m.r * internal_vis + m.g * national_vis + m.b * national_wide * 0.85;
                col = texture(border_color_tex, UV).rgb;
                if (col.r + col.g + col.b < 0.02) col = border_color;
            }

            if (alpha <= 0.004) discard;
            COLOR = vec4(col, alpha);
        }
        """;

    private readonly MapData _data;
    private readonly Node2D _world;
    private readonly CanvasLayer _uiLayer;
    private readonly MapSeaLayer _sea;
    private readonly Sprite2D _fill;
    /// <summary>true 时边界不走烘焙掩码，直接用距离场+归属在 shader 里算（P 社式；--dist-borders）。</summary>
    public static bool UseDistBorders = true;   // P 社式默认；--mask-borders 退回烘好的掩码
    /// <summary>启动时是否显示河流（--no-rivers 关掉；图层开关默认与它一致）。</summary>
    public static bool ShowRiversOnStart = true;
    private Sprite2D? _lakePixels;
    private ShaderMaterial? _lakePixelMat;
    private bool _showPixelLakes = true;
    private bool _showCoast = true;
    private MapRiverLayer _riverLayer = null!;
    /// <summary>当前选择层级：显式三态，保证"选了什么就只亮什么"。</summary>
    private enum SelLevel { None, Nation, Faction, Parcel }

    private SelLevel _selLevel = SelLevel.None;
    /// <summary>水图（R8）：湖面 183..213。势力虚线与高亮层用它判断"湖面不画线"。</summary>
    private Texture2D? _waterIdTex;
    /// <summary>三级选中高亮层（画在河流之上）。</summary>
    private Sprite2D _hlOutline = null!;
    private MapHighlightLayer? _hlBand;
    private Color _hlColor = Palette.Accent;
    private float _hlBandPx = 9f;
    private ShaderMaterial _hlMat = null!;
    /// <summary>地方势力虚线边界层（画在河流之上、选中轮廓之下）。</summary>
    private Sprite2D _factionLayer = null!;
    private ShaderMaterial _factionMat = null!;
    /// <summary>二级选择：当前选中的地方势力 index（0 = 无）。</summary>
    private int _selectedFaction;
    private readonly ShaderMaterial _fillMat;
    private Sprite2D? _mountains;
    private Sprite2D? _hatch;
    private ShaderMaterial? _hatchMat;
    private bool _showHatch = true;
    private Sprite2D? _silk;
    private ShaderMaterial? _surfMat;
    private Sprite2D? _surfGrain;
    private bool _showMountains = true;
    private readonly MapVectorLayer _vectors;
    private readonly MapCoastLayer _coastLayer;
    private readonly Sprite2D _borders;
    private MapLineMeshLayer? _nationalLines;
    private MapLineMeshLayer? _internalLines;
    private MapLineMeshLayer? _lakeLines;
    private MapLineMeshLayer? _coastLines;
    private readonly ShaderMaterial _borderMat;
    private readonly MapCityLayer _cities;
    private readonly MapFrameLayer _frame;
    private readonly Control _labelLayer;
    private readonly Image _pick;
    private readonly byte[] _pickOwners;
    private Texture2D _paletteTexture = null!;

    private readonly List<(CityGeo City, Label Label, int Index)> _labels = new();
    private readonly List<(CityGeo City, Label Label, int Index)> _yiLabels = new();
    private readonly List<(Vector2 Center, string Name, float Area, Label Label)> _nationLabels = new();
    private float _maxPartArea = 1f;
    private bool _factionMode;
    private bool _showNationNames = true;
    private bool[] _cityShown = System.Array.Empty<bool>();
    private readonly List<(RiverLabel River, Label Label)> _riverNameLabels = new();
    private readonly List<(LakeGeo Lake, Label Label)> _lakeNameLabels = new();
    private List<RiverLabel> _riversRanked = new();
    private readonly List<Rect2> _placedLabels = new(320);

    private Label _zoomLabel = null!;
    private Label _hud = null!;
    private Label _status = null!;
    private Label _nationTitle = null!;
    private Label _nationState = null!;
    private Label _nationStats = null!;
    private Label _parcelState = null!;
    private Label _factionState = null!;
    private PanelContainer _hoverPanel = null!;
    private Label _hoverLabel = null!;

    private bool _showNames = true;
    private bool _showRiverNames = true;
    private bool _debugParcels;
    private float _internalAlpha = 0.20f;
    /// <summary>二级选择：当前选中的地块号（0 = 没选）。点了国之后再点地块才有值。</summary>
    private int _selectedParcel;
    /// <summary>每座城邑落在哪个地块（用拾取图算一次）。城邑点/地名只显示选中地块里的。</summary>
    private int[] _cityParcel = System.Array.Empty<int>();
    private bool _showInternal = true;
    private float _widthOverride;

    private int _hoverParcel;
    private int _hoverNation;
    private int _selectedNation;
    private int _hoverCityIndex = -1;

    private Vector2 _pan;
    private float _zoom = 1;
    private float _minZoom = 0.1f;
    private float _targetZoom = 1;
    private Vector2 _zoomAnchorScreen;
    private Vector2 _zoomAnchorWorld;
    private bool _zoomAnimating;
    private bool _initialized;
    private bool _dragging;
    private MouseButton _dragButton;
    private Vector2 _lastMouse;
    private Vector2 _pressPos;
    private float _dragDistance;
    private bool _transformDirty;
    private Vector2? _pendingHover;
    private float _hudTimer;
    private float _fps;
    private float _frameMs;

    private bool _bench;
    private int _benchStep = -1;
    private bool _benchPan;
    private int _benchFrame;
    private int _benchSampleCount = 600;
    private ulong _lastFrameUsec;
    private string _benchName = "";
    private double _transformMs, _borderMs, _labelsMs, _citiesMs;
    private ulong _fillTextureId;
    private readonly List<double> _benchSamples = new();
    private readonly List<double> _benchCpuSamples = new();
    private readonly List<double> _benchBorderSamples = new();
    private readonly List<double> _benchLabelSamples = new();
    private readonly List<double> _benchCitySamples = new();
    private readonly List<string> _benchLines = new();

    public MapView(MapData data)
    {
        _data = data;
        SetAnchorsPreset(Control.LayoutPreset.FullRect);
        ClipContents = true;
        MouseFilter = Control.MouseFilterEnum.Stop;
        Theme = GameTheme.Build(GameTheme.LoadSerif());

        var bg = new ColorRect
        {
            Color = Color.FromHtml("#54483a"),
            MouseFilter = Control.MouseFilterEnum.Ignore,
        };
        bg.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        AddChild(bg);

        _world = new Node2D();
        AddChild(_world);

        // 不设 ZIndex：靠子节点顺序（bg → _world[frame 最先]）保证装裱在所有内容之下。
        // 设成 -10 会连 bg 都盖不住，纸面直接消失（2026-11-29 踩过）。
        _frame = new MapFrameLayer { Canvas = _data.Meta.Canvas, Zoom = 1 };
        _world.AddChild(_frame);

        // 绢纹：乘法混合的可平铺纹理，只压暗 3~6%，让纸底不那么"塑料"。
        // 用 Image.Load 直接读盘：这个 png 是烘焙产物，不走 Godot 的导入管线。
        Texture2D? silkTex = null;
        var silkImage = new Image();
        if (silkImage.Load("res://assets/map/silk_512.png") == Error.Ok)
            silkTex = ImageTexture.CreateFromImage(silkImage);
        if (silkTex != null)
        {
            const float silkScale = 0.375f;       // 8 texel 织纹 ≈ 3 世界像素
            _silk = new Sprite2D
            {
                Texture = silkTex,
                Centered = false,
                TextureRepeat = CanvasItem.TextureRepeatEnum.Enabled,
                RegionEnabled = true,
                RegionRect = new Rect2(0, 0, _data.Meta.Canvas.X / silkScale, _data.Meta.Canvas.Y / silkScale),
                Scale = new Vector2(silkScale, silkScale),
                Material = new CanvasItemMaterial { BlendMode = CanvasItemMaterial.BlendModeEnum.Mul },
            };
            _world.AddChild(_silk);
        }

        // 纸面颗粒：压在山地与平原上，湖海不叠（各自有自己的层）
        var surfaceTex = _data.LoadSurfaceTexture();
        if (surfaceTex != null)
        {
            _surfMat = new ShaderMaterial { Shader = new Shader { Code = SurfaceGrainShader } };
            _surfMat.SetShaderParameter("surface", surfaceTex);
            _surfMat.SetShaderParameter("canvas_size", _data.Meta.Canvas);
            _surfMat.SetShaderParameter("zoom", 1.0f);
            _surfGrain = new Sprite2D
            {
                Texture = MakeWhiteTexture(),
                Centered = false,
                Scale = _data.Meta.Canvas,
                Material = _surfMat,
            };
            _world.AddChild(_surfGrain);
        }

        _sea = new MapSeaLayer { Data = _data };
        _world.AddChild(_sea);

        var parcelTexture = _data.LoadParcelTexture();
        var distTexture = _data.LoadDistTexture();
        var ownersTexture = _data.LoadOwnersTexture();

        _fillMat = new ShaderMaterial { Shader = new Shader { Code = FillShader } };
        _fillMat.SetShaderParameter("parcel_map", parcelTexture);
        _fillMat.SetShaderParameter("parcel_dist", distTexture);
        _fillMat.SetShaderParameter("dist_texel", _data.Meta.Canvas.X / distTexture.GetWidth());
        _fillMat.SetShaderParameter("owners", ownersTexture);
        _paletteTexture = _data.LoadPaletteTexture();
        _fillMat.SetShaderParameter("palette", _paletteTexture);
        _fillMat.SetShaderParameter("faction_owners", _data.LoadFactionOwnersTexture());
        _fillMat.SetShaderParameter("faction_palette", _data.LoadFactionPaletteTexture());
        _fillMat.SetShaderParameter("parcel_palette", LoadParcelPalette());
        _fillMat.SetShaderParameter("map_size", new Vector2(parcelTexture.GetWidth(), parcelTexture.GetHeight()));
        _fillMat.SetShaderParameter("texel_world", _data.Meta.TexelWorld);
        _fillMat.SetShaderParameter("fill_alpha", 0.12f);
        _fillMat.SetShaderParameter("shade_strength", 0.55f);
        _fillMat.SetShaderParameter("shade_width", 7.0f);
        _fillMat.SetShaderParameter("selected_nation", -1);
        _fillMat.SetShaderParameter("hover_nation", -1);
        _fillMat.SetShaderParameter("debug_parcels", false);
        _fillMat.SetShaderParameter("fast_fill", false);

        _fill = new Sprite2D
        {
            Texture = parcelTexture,
            Centered = false,
            TextureFilter = CanvasItem.TextureFilterEnum.Nearest,
            TextureRepeat = CanvasItem.TextureRepeatEnum.Disabled,
            Material = _fillMat,
            Scale = new Vector2(_data.Meta.Canvas.X / parcelTexture.GetWidth(),
                _data.Meta.Canvas.Y / parcelTexture.GetHeight()),
        };
        _world.AddChild(_fill);
        _fillTextureId = parcelTexture.GetInstanceId();

        // 湖泊：从 water_id 的像素派生（矢量湖已废弃 —— data/map/vector/lakes_drawn 只是 11-29 的手绘垃圾，
        // 湖的真实形状以 water_id 183..213 为准，地块图里 1500..1530 的湖号只用于点击拾取）。
        // 顺序在填色之后、河流之前：湖面上盖河，河不会被湖吃掉。
        {
            var (waterIdTex, lakeDistTex) = _data.LoadLakePixelTextures();
            _waterIdTex = waterIdTex;        // 势力虚线 / 高亮层也要用它判断"湖面不画"
            if (waterIdTex != null && lakeDistTex != null)
            {
                _lakePixelMat = new ShaderMaterial { Shader = new Shader { Code = LakePixelShader } };
                _lakePixelMat.SetShaderParameter("water_id", waterIdTex);
                _lakePixelMat.SetShaderParameter("lake_dist", lakeDistTex);
                _lakePixelMat.SetShaderParameter("dist_texel", _data.Meta.Canvas.X / lakeDistTex.GetWidth());
                _lakePixelMat.SetShaderParameter("texel_world", _data.Meta.TexelWorld);
                _lakePixelMat.SetShaderParameter("zoom", 1.0f);
                _lakePixels = new Sprite2D
                {
                    Texture = MakeWhiteTexture(),
                    Centered = false,
                    TextureFilter = CanvasItem.TextureFilterEnum.Linear,
                    TextureRepeat = CanvasItem.TextureRepeatEnum.Disabled,
                    Material = _lakePixelMat,
                    Scale = _data.Meta.Canvas,
                };
                _world.AddChild(_lakePixels);
            }
        }

        // 湖岸线网络（放大时盖住湖面像素边）：和国界同一套折线，颜色沿用湖的描边色
        if (_data.LineSets.TryGetValue("lake", out var lakeSet) && lakeSet.Chains.Length > 0)
        {
            _lakeLines = new MapLineMeshLayer { Visible = false };
            _world.AddChild(_lakeLines);
            _lakeLines.Build(lakeSet.Chains, lakeSet.Junctions, new Color(0.243f, 0.486f, 0.651f, 1f), 3.0f);
        }

        // 河流图层在"边界之后"才挂（见下面 _borders 插入点）：边界照常画满，河流盖在上面。

        var mountTexture = _data.LoadMountains();
        if (mountTexture != null)
        {
            var hatchTex = _data.LoadTerrainMaskTexture();
        if (hatchTex != null)
        {
            _hatchMat = new ShaderMaterial { Shader = new Shader { Code = HatchShader } };
            _hatchMat.SetShaderParameter("terrain_mask", hatchTex);
            _hatchMat.SetShaderParameter("canvas_size", _data.Meta.Canvas);
            _hatchMat.SetShaderParameter("zoom", 1.0f);
            _hatch = new Sprite2D
            {
                Texture = MakeWhiteTexture(),
                Centered = false,
                TextureFilter = CanvasItem.TextureFilterEnum.Linear,
                Material = _hatchMat,
                Scale = _data.Meta.Canvas,
                Visible = true,
            };
            _world.AddChild(_hatch);
        }

        _mountains = new Sprite2D
            {
                Texture = mountTexture,
                Centered = false,
                TextureFilter = CanvasItem.TextureFilterEnum.Linear,
                Modulate = new Color(1, 1, 1, 0.26f),
                Scale = new Vector2(_data.Meta.Canvas.X / mountTexture.GetWidth(),
                    _data.Meta.Canvas.Y / mountTexture.GetHeight()),
            };
            _world.AddChild(_mountains);
        }

        _vectors = new MapVectorLayer { Data = _data };
        _world.AddChild(_vectors);
        _vectors.RefreshVisibility();   // 先建子层，国界 pass 才插得进去

        var waterTex = _waterIdTex ?? MakeWhiteTexture();   // 没湖也绑一张白图，采样安全

        _borderMat = new ShaderMaterial { Shader = new Shader { Code = BorderShader } };
        _borderMat.SetShaderParameter("parcel_map", parcelTexture);
        _borderMat.SetShaderParameter("parcel_dist", distTexture);
        _borderMat.SetShaderParameter("dist_texel", _data.Meta.Canvas.X / distTexture.GetWidth());
        _borderMat.SetShaderParameter("owners", ownersTexture);
        _borderMat.SetShaderParameter("palette", _paletteTexture);
        _borderMat.SetShaderParameter("faction_owners", _data.LoadFactionOwnersTexture());
        _borderMat.SetShaderParameter("water_id", waterTex);
        _borderMat.SetShaderParameter("faction_palette", _data.LoadFactionPaletteTexture());
        _borderMat.SetShaderParameter("canvas_size", _data.Meta.Canvas);
        _borderMat.SetShaderParameter("texel_world", _data.Meta.TexelWorld);
        _borderMat.SetShaderParameter("width_px", 2.8f);
        _borderMat.SetShaderParameter("internal_alpha", _internalAlpha);
        _borderMat.SetShaderParameter("palette", _paletteTexture);
        if (UseDistBorders)
        {
            // P 社式：边界全部由 距离场 + 归属 现算，不再需要烘出来的掩码/颜色图（省 ~140 MB 显存）
            _borderMat.SetShaderParameter("border_mask", MakeWhiteTexture());
            _borderMat.SetShaderParameter("border_color_tex", MakeWhiteTexture());
        }
        else
        {
            _borderMat.SetShaderParameter("border_mask", _data.LoadBorderMaskTexture());
            _borderMat.SetShaderParameter("border_color_tex", _data.LoadBorderColorTexture());
        }
        _borderMat.SetShaderParameter("owners", ownersTexture);
        _borderMat.SetShaderParameter("map_size", new Vector2(parcelTexture.GetWidth(), parcelTexture.GetHeight()));
        _borderMat.SetShaderParameter("dist_borders", UseDistBorders ? 1f : 0f);
        _borderMat.SetShaderParameter("selected_nation", -1);
        _borderMat.SetShaderParameter("zoom", 1.0f);

        _borders = new Sprite2D
        {
            Texture = MakeWhiteTexture(),
            Centered = false,
            // 关键：边界精灵必须线性过滤，否则 parcel_dist 被 nearest 采样，
            // 等值线会碎成"串珠/台阶"（这就是放大看着有像素感的真正原因）。
            TextureFilter = CanvasItem.TextureFilterEnum.Linear,
            TextureRepeat = CanvasItem.TextureRepeatEnum.Disabled,
            Material = _borderMat,
            Scale = _data.Meta.Canvas,
        };
        _vectors.AddChild(_borders);
        // 边界放在水系之下：河湖压在界线上，不会出现"界线把河盖没"
        _vectors.MoveChild(_borders, 0);

        // 线网络层（国界 + 地块细线）：一条链一条三角带，shader 按屏幕 px 扩宽
        // 国界 / 地块线都从同一套带 tag 的 land 链里筛（这样选中色带和线严格共几何）
        var natChains = new List<Vector2[]>();
        var intChains = new List<Vector2[]>();
        foreach (var c in _data.LandChains)
            (c.NatA != c.NatB ? natChains : intChains).Add(c.Points);

        if (natChains.Count > 0)
        {
            _nationalLines = new MapLineMeshLayer { Visible = false };
            _vectors.AddChild(_nationalLines);
            _nationalLines.Build(natChains, MapLineMeshLayer.JunctionsFor(natChains, _data.LandJunctions),
                new Color(0.20f, 0.15f, 0.10f, 1f), 3.5f);
        }
        if (intChains.Count > 0)
        {
            _internalLines = new MapLineMeshLayer { Visible = false };
            _vectors.AddChild(_internalLines);
            _internalLines.Build(intChains, MapLineMeshLayer.JunctionsFor(intChains, _data.LandJunctions),
                new Color(0.20f, 0.15f, 0.10f, _internalAlpha), 1.0f);
        }

        // 河流必须在边界**之后**挂：边界是完整的一层（河沿线也不许挖洞），
        // 河流只是盖在它上面的新图层。之前靠 shader 把水体像素 discard 掉，
        // 一关河流就露出缺口 —— 地块边界不该因为水系而变形。
        // 选中色带挂在河流**之前**：色带现在会沿河走，画在河上面会把蓝色染绿
        if (_data.LandChains.Count > 0)
        {
            _hlBand = new MapHighlightLayer();
            _world.AddChild(_hlBand);
        }

        _riverLayer = new MapRiverLayer { Data = _data };
        _riverLayer.Visible = ShowRiversOnStart;
        _world.AddChild(_riverLayer);

        // 地方势力的虚线边界：画在河流之上（沿河的界线也要看得见），选中轮廓之下
        _factionMat = new ShaderMaterial { Shader = new Shader { Code = FactionBoundaryShader } };
        _factionMat.SetShaderParameter("parcel_map", parcelTexture);
        _factionMat.SetShaderParameter("parcel_dist", distTexture);
        _factionMat.SetShaderParameter("dist_texel", _data.Meta.Canvas.X / distTexture.GetWidth());
        _factionMat.SetShaderParameter("faction_owners", _data.LoadFactionOwnersTexture());
        _factionMat.SetShaderParameter("owners", ownersTexture);
        _factionMat.SetShaderParameter("water_id", waterTex);
        _factionMat.SetShaderParameter("map_size", new Vector2(parcelTexture.GetWidth(), parcelTexture.GetHeight()));
        _factionMat.SetShaderParameter("texel_world", _data.Meta.TexelWorld);
        _factionMat.SetShaderParameter("zoom", 1.0f);
        _factionLayer = new Sprite2D
        {
            Texture = MakeWhiteTexture(),
            Centered = false,
            TextureFilter = CanvasItem.TextureFilterEnum.Linear,
            TextureRepeat = CanvasItem.TextureRepeatEnum.Disabled,
            Material = _factionMat,
            Scale = _data.Meta.Canvas,
        };
        _world.AddChild(_factionLayer);

        // 三级选中高亮：只画选中区（国 / 势力 / 地块）的最外一圈，画在河流之上
        _hlMat = new ShaderMaterial { Shader = new Shader { Code = HighlightShader } };
        _hlMat.SetShaderParameter("parcel_map", parcelTexture);
        _hlMat.SetShaderParameter("parcel_dist", distTexture);
        _hlMat.SetShaderParameter("dist_texel", _data.Meta.Canvas.X / distTexture.GetWidth());
        _hlMat.SetShaderParameter("owners", ownersTexture);
        _hlMat.SetShaderParameter("faction_owners", _data.LoadFactionOwnersTexture());
        _hlMat.SetShaderParameter("water_id", waterTex);
        _hlMat.SetShaderParameter("map_size", new Vector2(parcelTexture.GetWidth(), parcelTexture.GetHeight()));
        _hlMat.SetShaderParameter("texel_world", _data.Meta.TexelWorld);
        _hlMat.SetShaderParameter("zoom", 1.0f);
        _hlOutline = new Sprite2D
        {
            Texture = MakeWhiteTexture(),
            Centered = false,
            TextureFilter = CanvasItem.TextureFilterEnum.Linear,
            TextureRepeat = CanvasItem.TextureRepeatEnum.Disabled,
            Material = _hlMat,
            Scale = _data.Meta.Canvas,
            Visible = false,
        };
        _world.AddChild(_hlOutline);

        // 海岸线：像素驱动（coast_dist），压在国界之上
        _coastLayer = new MapCoastLayer { Data = _data };
        _world.AddChild(_coastLayer);

        // 海岸线网络（同一条管线，颜色沿用海岸的深蓝绿）
        if (_data.LineSets.TryGetValue("coast", out var coastSet) && coastSet.Chains.Length > 0)
        {
            _coastLines = new MapLineMeshLayer { Visible = false };
            _world.AddChild(_coastLines);
            _coastLines.Build(coastSet.Chains, coastSet.Junctions, new Color(0.251f, 0.376f, 0.435f, 1f), 4.5f);
        }


        // 放大用的矢量地块边界（在 shader 边界之上，避免位图阶梯）

        _cities = new MapCityLayer(_data) { ZIndex = 2 };
        _world.AddChild(_cities);

        _labelLayer = new Control { MouseFilter = Control.MouseFilterEnum.Ignore, ZIndex = 5 };
        _labelLayer.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        AddChild(_labelLayer);
        BuildLabels();

        _pick = _data.LoadPickImage();
        _cityParcel = new int[_data.Cities.Count];
        for (var i = 0; i < _data.Cities.Count; i++) _cityParcel[i] = ParcelAtWorld(_data.Cities[i].Pos);
        _pickOwners = _data.Owners;

        _uiLayer = new CanvasLayer { Layer = 10 };
        AddChild(_uiLayer);
        BuildUi();

        _hoverPanel = new PanelContainer { Visible = false, ZIndex = 6, MouseFilter = Control.MouseFilterEnum.Ignore };
        _hoverPanel.AddThemeStyleboxOverride("panel", GameTheme.PanelStyle(Palette.Paper, Palette.Border, 1, 4, 8));
        _hoverLabel = Ui.Label("", 14, Palette.Ink);
        _hoverPanel.AddChild(_hoverLabel);
        AddChild(_hoverPanel);
    }

    public override void _Ready()
    {
        CallDeferred(nameof(InitializeView));
        SetProcess(true);
        Resized += OnResized;
    }

    private static Texture2D MakeWhiteTexture()
    {
        var image = Image.CreateEmpty(1, 1, false, Image.Format.Rgba8);
        image.SetPixel(0, 0, Colors.White);
        return ImageTexture.CreateFromImage(image);
    }

    private Texture2D LoadParcelPalette()
    {
        var image = new Image();
        var err = image.LoadPngFromBuffer(
            Godot.FileAccess.GetFileAsBytes("res://assets/map/parcel_palette_2048.txt"));
        if (err != Error.Ok) return MakeWhiteTexture();
        if (image.GetFormat() != Image.Format.Rgba8) image.Convert(Image.Format.Rgba8);
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }

    // ---------------- 相机 ----------------

    private Rect2 ViewRect()
    {
        var w = Mathf.Max(320, Size.X - RightPanel);
        var h = Mathf.Max(240, Size.Y - TopBar);
        return new Rect2(new Vector2(0, TopBar), new Vector2(w, h));
    }

    private void InitializeView()
    {
        if (Size.X < 10 || Size.Y < 10)
        {
            CallDeferred(nameof(InitializeView));
            return;
        }
        FitToScreen();
    }

    public void FitToScreen()
    {
        if (Size.X < 10 || Size.Y < 10) return;
        var view = ViewRect();
        _minZoom = Mathf.Min(view.Size.X / _data.Meta.Canvas.X, view.Size.Y / _data.Meta.Canvas.Y) * 0.98f;
        _zoom = _minZoom;
        _zoomAnimating = false;
        _targetZoom = _zoom;
        _pan = view.Position + (view.Size - _data.Meta.Canvas * _zoom) / 2;
        _initialized = true;
        ApplyTransform();
    }

    private void OnResized()
    {
        if (!_initialized || Size.X < 10 || Size.Y < 10) return;
        var view = ViewRect();
        _minZoom = Mathf.Min(view.Size.X / _data.Meta.Canvas.X, view.Size.Y / _data.Meta.Canvas.Y) * 0.98f;
        _zoom = Mathf.Clamp(_zoom, _minZoom, MaxZoom);
        _zoomAnimating = false;
        _targetZoom = _zoom;
        ClampPan();
        ApplyTransform();
    }

    public void SetZoomForShot(float zoom)
    {
        if (!_initialized) { CallDeferred(nameof(SetZoomForShot), zoom); return; }
        _zoomAnimating = false;
        _zoom = Mathf.Clamp(zoom, _minZoom, MaxZoom);
        _targetZoom = _zoom;
        var view = ViewRect();
        _pan = view.Position + (view.Size - _data.Meta.Canvas * _zoom) / 2;
        ClampPan();
        ApplyTransform();
    }

    public void CenterOn(Vector2 world, float zoom)
    {
        if (!_initialized) { CallDeferred(nameof(CenterOn), world, zoom); return; }
        if (zoom > 0) _zoom = Mathf.Clamp(zoom, _minZoom, MaxZoom);
        _zoomAnimating = false;
        _targetZoom = _zoom;
        var view = ViewRect();
        _pan = view.GetCenter() - world * _zoom;
        ClampPan();
        ApplyTransform();
    }

    private void ClampPan()
    {
        var view = ViewRect();
        var mapSize = _data.Meta.Canvas * _zoom;
        if (mapSize.X <= view.Size.X)
            _pan.X = view.Position.X + (view.Size.X - mapSize.X) / 2;
        else
            _pan.X = Mathf.Clamp(_pan.X, view.Position.X + view.Size.X - mapSize.X, view.Position.X);
        if (mapSize.Y <= view.Size.Y)
            _pan.Y = view.Position.Y + (view.Size.Y - mapSize.Y) / 2;
        else
            _pan.Y = Mathf.Clamp(_pan.Y, view.Position.Y + view.Size.Y - mapSize.Y, view.Position.Y);
    }

    private void SmoothZoomAt(Vector2 screen, float factor)
    {
        if (!_zoomAnimating) _targetZoom = _zoom;
        _zoomAnchorWorld = ScreenToWorld(screen);
        _zoomAnchorScreen = screen;
        _targetZoom = Mathf.Clamp(_targetZoom * factor, _minZoom, MaxZoom);
        _zoomAnimating = Mathf.Abs(_targetZoom - _zoom) > 0.0005f;
    }

    /// <summary>
    /// 0..1 的平滑闸门（zoom 落在 [from, to] 之间时从 0 渐变到 1）。
    /// 注意：Godot 的 Mathf.SmoothStep(from, to, weight) 返回的是 from..to 之间的**值**，
    /// 不是 0..1 的权重 —— 以前误用它，导致 zoom=0.10 时 innerVis ≈ 0.33，
    /// 地块细线在最远视角也画了一层（"水印"就是这么来的）。
    /// </summary>
    private static float Gate(float from, float to, float x)
    {
        var t = Mathf.Clamp((x - from) / (to - from), 0f, 1f);
        return t * t * (3f - 2f * t);
    }

    private Vector2 ScreenToWorld(Vector2 screen) => (screen - _pan) / _zoom;
    private Vector2 WorldToScreen(Vector2 world) => _pan + world * _zoom;

    private void ApplyTransform(bool redrawVectors = true)
    {
        var started = _bench ? Time.GetTicksUsec() : 0;
        _transformDirty = false;
        _world.Position = _pan;
        _world.Scale = new Vector2(_zoom, _zoom);

        if (redrawVectors && !Mathf.IsEqualApprox(_vectors.Zoom, _zoom))
        {
            _vectors.SetZoom(_zoom);
            _sea.SetZoom(_zoom);
            _coastLayer.SetZoom(_zoom);
        if (_lakeLines != null)
        {
            _lakeLines.Visible = _showPixelLakes && _zoom > 0.9f;
            if (_lakeLines.Visible) _lakeLines.SetStyle(_zoom, 3.0f, new Color(0.243f, 0.486f, 0.651f, 1f));
        }
        if (_coastLines != null)
        {
            _coastLines.Visible = _showCoast && _zoom > 0.9f;
            if (_coastLines.Visible) _coastLines.SetStyle(_zoom, 4.5f, new Color(0.251f, 0.376f, 0.435f, 1f));
        }
            _cityMarkersZoom();
            _frame.Zoom = _zoom;
            _frame.QueueRedraw();
            var t = _bench ? Time.GetTicksUsec() : 0;
            _borderMat.SetShaderParameter("zoom", Mathf.Max(_zoom, MapGeometryCache.MinimumZoom));
            _factionMat.SetShaderParameter("zoom", Mathf.Max(_zoom, MapGeometryCache.MinimumZoom));
            _hlMat.SetShaderParameter("zoom", Mathf.Max(_zoom, MapGeometryCache.MinimumZoom));
            if (_bench) _borderMs += (Time.GetTicksUsec() - t) / 1000.0;
        }

        if (_lakePixelMat != null) _lakePixelMat.SetShaderParameter("zoom", Mathf.Max(_zoom, 0.05f));
        if (_zoomLabel != null) _zoomLabel.Text = $"{_zoom:0.00}x";
        _fillMat.SetShaderParameter("fast_fill", _zoom >= 0.6f);

        // 缩放分级：t=0 远（纯国色块），t=1 近（地形 + 地块界线）
        var lod = Gate(0.22f, 0.85f, _zoom);
        _fillMat.SetShaderParameter("flat_fill", 1f - lod);
        // 推近时把地块色压得更淡，让纸底与绢纹透上来（0.80 远 → 0.24 近；内部实际 α ≈ base*0.25）
        _fillMat.SetShaderParameter("fill_alpha", Mathf.Lerp(0.80f, 0.24f, lod));
        // 势力色偏移只在推近时出现（远看要的是干净的国家色块，不是拼贴）
        _fillMat.SetShaderParameter("faction_vis", Gate(0.30f, 0.75f, _zoom));
        // 势力虚线：拉远彻底淡出（否则虚线沿地块边排成蜂窝/水印），推近才出现
        _factionMat.SetShaderParameter("alpha", 0.42f * Gate(0.34f, 0.72f, _zoom));
        _fillMat.SetShaderParameter("shade_strength", 0.15f * lod);
        var innerVis = Gate(0.32f, 0.78f, _zoom);   // 远看：地块线彻底不画
        // 推近到 0.95x 以上改由矢量层画（shader 线跟着位图阶梯走，放大会露齿）
        _borderMat.SetShaderParameter("national_wide", 1f);
        _borderMat.SetShaderParameter("internal_width_px",
            UseDistBorders ? Mathf.Lerp(0.85f, 1.0f, lod) : Mathf.Lerp(0.8f, 1.6f, lod));
        var nationalW = _widthOverride > 0f ? _widthOverride
            : (UseDistBorders ? Mathf.Lerp(1.5f, 4.0f, lod) : Mathf.Lerp(2.2f, 2.8f, lod));
        _borderMat.SetShaderParameter("width_px", nationalW);
        // 0.9× 以上国界交给线网络（平滑、端点钉在三叉点）；更远处仍用 shader 的国界（带淡晕更耐看）
        var useLines = _zoom > 0.9f && _nationalLines != null;
        _borderMat.SetShaderParameter("national_vis", useLines ? 0f : 1f);
        if (_nationalLines != null)
        {
            _nationalLines.Visible = useLines;
            if (useLines) _nationalLines.SetStyle(_zoom, nationalW, new Color(0.20f, 0.15f, 0.10f, 1f));
        }

        // 地块细线：有网格就用网格（平滑），没有才退回 shader
        var innerGate = Gate(0.32f, 0.78f, _zoom);
        if (_internalLines != null)
        {
            _internalLines.Visible = _showInternal && innerGate > 0.01f;
            if (_internalLines.Visible)
                _internalLines.SetStyle(_zoom, Mathf.Lerp(0.9f, 1.4f, lod),
                    new Color(0.20f, 0.15f, 0.10f, _internalAlpha * innerGate));
        }
        _borderMat.SetShaderParameter("internal_vis",
            _internalLines != null ? 0f : (_showInternal ? innerVis : 0f));

        if (_hatch != null)
        {
            // 远看不要斜线：0.55 起淡入，1.45 才全亮
            var hatchVis = Gate(0.55f, 1.45f, _zoom);
            _hatch.Visible = _showHatch && hatchVis > 0.005f;
            _hatch.Modulate = new Color(1, 1, 1, hatchVis);
            _hatchMat?.SetShaderParameter("zoom", Mathf.Max(_zoom, 0.02f));
        }
        _surfMat?.SetShaderParameter("zoom", _zoom);
        _hlBand?.SetStyle(_zoom, _hlColor, _hlBandPx);

        if (_mountains != null)
        {
            var alpha = Mathf.Lerp(0.04f, 0.26f, lod) * (_zoom <= 1.0f ? 1f : Mathf.Max(0f, (1.4f - _zoom) / 0.4f));
            _mountains.Modulate = new Color(1, 1, 1, alpha);
            _mountains.Visible = _showMountains && alpha > 0.01f;
        }

        var labelStarted = _bench ? Time.GetTicksUsec() : 0;
        UpdateLabels();
        if (_bench) _labelsMs += (Time.GetTicksUsec() - labelStarted) / 1000.0;
        if (_bench) _transformMs += (Time.GetTicksUsec() - started) / 1000.0;
    }

    private void _cityMarkersZoom()
    {
        var t = _bench ? Time.GetTicksUsec() : 0;
        _cities.SetZoom(_zoom);
        if (_bench) _citiesMs += (Time.GetTicksUsec() - t) / 1000.0;
    }

    // ---------------- 地名 ----------------

    private void BuildLabels()
    {
        _cityShown = new bool[_data.Cities.Count];
        for (var i = 0; i < _data.Cities.Count; i++)
        {
            var city = _data.Cities[i];
            if (city.Kind != "都" && city.Kind != "城") continue;
            _labels.Add((city, MakeLabel(city.Name, 16, CityNameColor), i));
        }
        _labels.Sort((a, b) =>
        {
            var p = (a.City.Kind == "都" ? 0 : 1).CompareTo(b.City.Kind == "都" ? 0 : 1);
            return p != 0 ? p : a.City.Pos.Y.CompareTo(b.City.Pos.Y);
        });
        for (var i = 0; i < _data.Cities.Count; i++)
            if (_data.Cities[i].Kind == "邑")
                _yiLabels.Add((_data.Cities[i], MakeLabel(_data.Cities[i].Name, 14, YiNameColor), i));

        _riversRanked = _data.RiverLabels.OrderByDescending(r => r.Water).ThenByDescending(r => r.Len).ToList();
        foreach (var river in _riversRanked)
            _riverNameLabels.Add((river, MakeLabel(river.Name, 13, RiverNameColor)));
        foreach (var lake in _data.Lakes)
            if (!string.IsNullOrEmpty(lake.Name))
                _lakeNameLabels.Add((lake, MakeLabel(lake.Name, 13, LakeNameColor)));

        // 国名：隶书大字，字号按领土面积开方缩放（大国名大、小国名小）
        BuildModeLabels();
    }

    /// <summary>国家层 / 势力层：切换填充与边界的取色来源，并重建地名。</summary>
    public void SetFactionMode(bool on)
    {
        if (_factionMode == on) return;
        _factionMode = on;
        foreach (var m in new[] { _fillMat, _borderMat })
        {
            if (m == null) continue;
            m.SetShaderParameter("faction_mode", on);
        }
        BuildModeLabels();
        UpdateLabels();
        QueueRedraw();
    }

    private void BuildModeLabels()
    {
        foreach (var (_, _, _, label) in _nationLabels) label.QueueFree();
        _nationLabels.Clear();
        var lishu = GameTheme.LoadLishu();
        if (_factionMode)
        {
            var maxA = 1f;
            foreach (var f in _data.Factions) maxA = Mathf.Max(maxA, f.Area);
            foreach (var f in _data.Factions)
            {
                if (f.Center == Vector2.Zero) continue;
                var k = Mathf.Sqrt(Mathf.Max(f.Area, 1f) / maxA);
                var size = Mathf.RoundToInt(Mathf.Lerp(13f, 34f, k));
                _nationLabels.Add((f.Center, f.Name, f.Area, MakeLabel(f.Name, size, NationNameColor, lishu)));
            }
        }
        else
        {
            if (_data.NationParts.Count > 0)
            {
                var maxA = 1f;
                foreach (var p2 in _data.NationParts) maxA = Mathf.Max(maxA, p2.Area);
                _maxPartArea = Mathf.Max(maxA, 1f);
                foreach (var p2 in _data.NationParts)
                {
                    // 对数缩放：大小国差距不要那么夸张（之前 sqrt 让小的太小）
                    var lk = Mathf.Log(Mathf.Max(p2.Area, 1000f) / 1000f) /
                             Mathf.Log(Mathf.Max(maxA, 1000f) / 1000f);
                    var size = Mathf.Lerp(16f, 40f, Mathf.Clamp(lk, 0f, 1f));
                    // 但字仍要塞进领土：字宽 ≤ 2r
                    var r = Mathf.Sqrt(Mathf.Max(p2.Area, 1f) / Mathf.Pi);
                    var fit = 2f * r * 0.9f / Mathf.Max(1, p2.Name.Length);
                    size = Mathf.Clamp(Mathf.Min(size, fit), 11f, 40f);
                    _nationLabels.Add((p2.Center, p2.Name, p2.Area, MakeLabel(p2.Name, Mathf.RoundToInt(size), NationNameColor, lishu)));
                }
            }
            else
            {
                var maxA = 1f;
                foreach (var s2 in _data.NationSpots) maxA = Mathf.Max(maxA, s2.Area);
                foreach (var s2 in _data.NationSpots)
                {
                    var k = Mathf.Sqrt(Mathf.Max(s2.Area, 1f) / maxA);
                    var size = Mathf.RoundToInt(Mathf.Lerp(15f, 46f, k));
                    _nationLabels.Add((s2.Center, s2.Name, s2.Area, MakeLabel(s2.Name, size, NationNameColor, lishu)));
                }
            }
        }
    }

    private Label MakeLabel(string text, int size, Color color, Font? font = null)
    {
        var label = new Label { Text = text, MouseFilter = Control.MouseFilterEnum.Ignore, Visible = false };
        label.AddThemeFontSizeOverride("font_size", size);
        label.AddThemeColorOverride("font_color", color);
        label.AddThemeColorOverride("font_outline_color", Paper);
        label.AddThemeConstantOverride("outline_size", 4);
        if (font != null) label.AddThemeFontOverride("font", font);
        label.ResetSize();
        _labelLayer.AddChild(label);
        return label;
    }

    private void UpdateLabels()
    {
        if (!_initialized) return;
        var view = ViewRect();
        var placed = _placedLabels;
        placed.Clear();

        // 国名先放：远看它最重要，城邑名要绕开它。
        // 缩放分级：z≈0.10 全显；到 0.55 开始淡出，1.0 完全让位给城邑名。
        // 小国挨在一起时会重叠，按面积从大到小放，放不下就上下左右挪。
        // 只有一条曲线：远看实、推近逐渐让位给城邑名（实 → 虚）
        var nationAlpha = 1f - Gate(0.45f, 0.62f, _zoom);
        foreach (var (center, _, area, label) in _nationLabels.OrderByDescending(x => x.Area))
        {
            var screen = WorldToScreen(center);
            // 小片的"出现门槛"是硬门槛（不是第二条 alpha 曲线），
            // 否则会出现 虚→实→虚 的怪现象。门槛也压低：小飞地 0.42x 就出现。
            const float RefArea = 250000f;
            var k = Mathf.Clamp(Mathf.Sqrt(Mathf.Max(area, 1f) / RefArea), 0f, 1f);
            var minZ = Mathf.Lerp(0.42f, 0f, k);
            var visible = _showNationNames && _zoom >= minZ && nationAlpha > 0.03f && view.HasPoint(screen);
            if (visible)
            {
                label.Modulate = new Color(1, 1, 1, nationAlpha);
                var size = label.GetCombinedMinimumSize();
                var step = new Vector2(size.X * 0.55f + 6f, size.Y + 6f);
                var pos = (Vector2?)null;
                foreach (var off in LabelOffsets)
                {
                    var cand = screen - size * 0.5f + off * step;
                    var rect = new Rect2(cand, size).Grow(2);
                    if (!placed.Any(r => r.Intersects(rect)))
                    {
                        pos = cand;
                        break;
                    }
                }
                visible = pos != null;
                if (pos != null)
                {
                    label.Position = pos.Value;
                    placed.Add(new Rect2(pos.Value, size).Grow(2));
                }
            }
            if (label.Visible != visible) label.Visible = visible;
        }

        foreach (var (city, label, index) in _labels)
        {
            var screen = WorldToScreen(city.Pos);
            // 城邑点/名只在"选中的地块"里显示（平时不展示）
            var inParcel = _selectedParcel > 0 && index < _cityParcel.Length
                           && _cityParcel[index] == _selectedParcel;
            var visible = inParcel && _showNames && view.HasPoint(screen) && _zoom >= 0.42f;
            if (visible)
            {
                var pos = FindLabelPos(label, screen, placed);
                visible = pos != null;
                if (pos != null)
                {
                    label.Position = pos.Value;
                    placed.Add(new Rect2(pos.Value, label.Size).Grow(1));
                }
            }
            if (label.Visible != visible) label.Visible = visible;
            SyncCity(index, visible);
        }

        var yiShown = 0;
        var showYi = _showNames && _zoom >= 0.78f;
        foreach (var (city, label, index) in _yiLabels)
        {
            var screen = WorldToScreen(city.Pos);
            var inParcel = _selectedParcel > 0 && index < _cityParcel.Length
                           && _cityParcel[index] == _selectedParcel;
            var visible = inParcel && showYi && yiShown < 120 && view.HasPoint(screen);
            if (visible)
            {
                var pos = FindLabelPos(label, screen, placed);
                visible = pos != null;
                if (pos != null)
                {
                    label.Position = pos.Value;
                    placed.Add(new Rect2(pos.Value, label.Size).Grow(1));
                    yiShown++;
                }
            }
            if (label.Visible != visible) label.Visible = visible;
            SyncCity(index, visible);
        }

        var lakesVisible = _lakePixels != null && _showPixelLakes;
        var showLakeNames = _showNames && lakesVisible && _zoom >= 0.42f;
        foreach (var (lake, label) in _lakeNameLabels)
        {
            var visible = showLakeNames && view.HasPoint(WorldToScreen(lake.Center));
            label.Visible = visible && TryPlaceCentered(label, WorldToScreen(lake.Center), placed, 3f);
        }

        var showCount = _zoom >= 0.6f ? _riversRanked.Count
            : _zoom >= 0.35f ? 90
            : _zoom >= 0.2f ? 40
            : _zoom >= 0.12f ? 16 : 0;
        if (!_showNames || !_showRiverNames) showCount = 0;
        var riverShown = 0;
        foreach (var (river, label) in _riverNameLabels)
        {
            var screen = WorldToScreen(river.Pos);
            var visible = riverShown < showCount && riverShown < 120 && view.HasPoint(screen)
                && TryPlaceCentered(label, screen, placed, 4f);
            if (label.Visible != visible) label.Visible = visible;
            if (visible) riverShown++;
        }
    }

    private void SyncCity(int index, bool shown)
    {
        if (index < 0 || index >= _cityShown.Length || _cityShown[index] == shown) return;
        _cityShown[index] = shown;
        _cities.SetShown(index, shown);
    }

    private bool TryPlaceCentered(Label label, Vector2 screen, List<Rect2> placed, float pad)
    {
        var pos = new Vector2(screen.X - label.Size.X / 2, screen.Y - label.Size.Y / 2);
        var rect = new Rect2(pos, label.Size).Grow(pad);
        if (IntersectsPlaced(placed, rect)) return false;
        label.Position = pos;
        placed.Add(rect);
        return true;
    }

    private static bool IntersectsPlaced(List<Rect2> placed, Rect2 rect)
    {
        for (var i = 0; i < placed.Count; i++)
            if (placed[i].Intersects(rect)) return true;
        return false;
    }

    private static Vector2? FindLabelPos(Label label, Vector2 screen, List<Rect2> placed)
    {
        var size = label.Size;
        var w = size.X;
        var h = size.Y;
        ReadOnlySpan<Vector2> offsets = stackalloc Vector2[]
        {
            new Vector2(8, -20),
            new Vector2(-w - 8, -20),
            new Vector2(8, 6),
            new Vector2(-w - 8, 6),
            new Vector2(8, -h / 2),
            new Vector2(-w - 8, -h / 2),
            new Vector2(-w / 2, -h - 22),
            new Vector2(-w / 2, 10),
        };
        foreach (var off in offsets)
        {
            var pos = screen + off;
            if (!IntersectsPlaced(placed, new Rect2(pos, size).Grow(1))) return pos;
        }
        return null;
    }

    // ---------------- 拾取 ----------------

    private int ParcelAtWorld(Vector2 world)
    {
        var w = _pick.GetWidth();
        var h = _pick.GetHeight();
        var px = Mathf.Clamp((int)(world.X / _data.Meta.Canvas.X * w), 0, w - 1);
        var py = Mathf.Clamp((int)(world.Y / _data.Meta.Canvas.Y * h), 0, h - 1);
        var c = _pick.GetPixel(px, py);
        return (int)Mathf.Round(c.R * 255f) + (int)Mathf.Round(c.G * 255f) * 256;
    }

    private int OwnerOfParcel(int pid)
    {
        if (pid <= 0 || pid >= _pickOwners.Length) return 0;
        return _pickOwners[pid];
    }

    private NationInfo? NationOf(int index) => index > 0 && _data.ByIndex.TryGetValue(index, out var n) ? n : null;

    private int FindCityAt(Vector2 screen)
    {
        if (!_cities.Visible) return -1;
        for (var i = 0; i < _labels.Count; i++)
            if (_labels[i].Label.Visible && _labels[i].Label.GetGlobalRect().HasPoint(screen))
                return _labels[i].Index;
        for (var i = 0; i < _yiLabels.Count; i++)
            if (_yiLabels[i].Label.Visible && _yiLabels[i].Label.GetGlobalRect().HasPoint(screen))
                return _yiLabels[i].Index;

        for (var i = 0; i < _data.Cities.Count; i++)
        {
            if (!_cityShown[i]) continue;
            var s = WorldToScreen(_data.Cities[i].Pos);
            var r = _data.Cities[i].Kind switch { "都" => 10f, "城" => 8f, _ => 6f };
            if (s.DistanceTo(screen) <= r) return i;
        }
        return -1;
    }

    private void HoverAt(Vector2 screen)
    {
        _hoverCityIndex = FindCityAt(screen);
        var world = ScreenToWorld(screen);
        var pid = ParcelAtWorld(world);
        var nation = OwnerOfParcel(pid);
        if (pid != _hoverParcel || nation != _hoverNation)
        {
            _hoverParcel = pid;
            _hoverNation = nation;
            _fillMat.SetShaderParameter("hover_nation", nation > 0 ? nation : -1);
        }

        var name = _data.ParcelNames.TryGetValue(pid, out var pn) ? pn : "";
        var ni = NationOf(nation);
        string text;
        if (_hoverCityIndex >= 0)
        {
            var city = _data.Cities[_hoverCityIndex];
            text = $"{city.Name} · {city.Kind}" + (ni != null ? $" · {ni.Name}" : "");
            if (!string.IsNullOrEmpty(name)) text += $"\n地块 {name}";
        }
        else if (ni != null)
        {
            text = $"{ni.Name} · {ni.State}";
            if (!string.IsNullOrEmpty(name)) text += $"\n地块 {name}";
        }
        else if (!string.IsNullOrEmpty(name))
        {
            text = $"地块 {name}（无主）";
        }
        else
        {
            _hoverPanel.Visible = false;
            return;
        }

        _hoverLabel.Text = text;
        _hoverPanel.Visible = true;
        _hoverPanel.ResetSize();
        var pos = screen + new Vector2(16, 16);
        pos.X = Mathf.Min(pos.X, Size.X - _hoverPanel.Size.X - 8);
        pos.Y = Mathf.Min(pos.Y, Size.Y - _hoverPanel.Size.Y - 8);
        _hoverPanel.Position = pos;
    }

    public void HoverAtScreen(float x, float y)
    {
        if (!_initialized) { CallDeferred(nameof(HoverAtScreen), x, y); return; }
        HoverAt(new Vector2(x, y));
        GD.Print($"MAP_HOVER pid={_hoverParcel} nation={_hoverNation}");
    }

    public void PickAtScreen(float x, float y)
    {
        if (!_initialized) { CallDeferred(nameof(PickAtScreen), x, y); return; }
        var world = ScreenToWorld(new Vector2(x, y));
        var pid = ParcelAtWorld(world);
        var nation = OwnerOfParcel(pid);
        var name = _data.ParcelNames.TryGetValue(pid, out var pn) ? pn : "";
        var ni = NationOf(nation);
        GD.Print($"MAP_PICK pid=p{pid:0000} name={name} nation={ni?.Id ?? "-"} world=({world.X:0},{world.Y:0})");
        SelectAt(new Vector2(x, y));   // 和真实点击走同一条"先国后地块"的路径
    }

    private void SelectAt(Vector2 screen)
    {
        var world = ScreenToWorld(screen);
        var pid = ParcelAtWorld(world);
        if (pid <= 0) return;                       // 点海/空白：不改变选择
        var owner = OwnerOfParcel(pid);

        // 一级：点了**别的国家**的地（或还没选国）→ 切到那个国家的层级
        if (_selectedNation == 0 || (owner > 0 && owner != _selectedNation))
        {
            SelectNation(owner);
            return;
        }
        // 点了无主地：退出国家层级，直接看这块地
        if (owner <= 0)
        {
            SelectNation(0);
            SetSelectedParcel(pid);
            return;
        }

        // 二级：这块地有地方势力，且不是当前选中的那个 → 进势力层
        var fac = _data.FactionOfParcel(pid);
        if (fac > 0 && fac != _selectedFaction)
        {
            SelectFaction(fac);
            return;
        }
        // 三级：同一势力（或直属国家的地块）里再点 → 选地块；同一块再点 = 取消
        SetSelectedParcel(_selectedParcel == pid ? 0 : pid);
    }

    /// <summary>取消选择：国 / 势力 / 地块一起清空（右键、Esc 都走这里）。</summary>
    public void ClearSelection() => SelectNation(0);

    /// <summary>二级选择：选中一个地方势力（0 = 取消）。它的地块会整体提亮，虚线边界加粗。</summary>
    public void SelectFaction(int fac)
    {
        _selectedFaction = fac;
        _selectedParcel = 0;
        _selLevel = fac > 0 ? SelLevel.Faction : (_selectedNation > 0 ? SelLevel.Nation : SelLevel.None);
        _fillMat.SetShaderParameter("selected_faction", fac);
        _fillMat.SetShaderParameter("selected_parcel", 0);
        ApplyHighlight();
        UpdateFactionPanel();
        UpdateParcelPanel();
        UpdateLabels();
    }

    private void UpdateFactionPanel()
    {
        if (_factionState == null) return;
        if (_selectedFaction <= 0)
        {
            _factionState.Text = "";
            return;
        }
        var f = _data.Factions.FirstOrDefault(x => x.Index == _selectedFaction);
        var count = 0;
        for (var pid = 1; pid < MapData.OwnershipSize; pid++)
            if (_data.FactionOfParcel(pid) == _selectedFaction) count++;
        _factionState.Text = f == null
            ? $"势力 #{_selectedFaction} · 地块 {count}"
            : $"势力 {f.Name} · 地块 {count}";
    }

    /// <summary>二级选择：高亮某个地块（0 = 取消）。只显示这个地块里的城邑点与地名。</summary>
    public void SetSelectedParcel(int pid)
    {
        _selectedParcel = pid;
        // 地块层级：势力只作为"上下文"（面板显示），不再参与高亮
        _selectedFaction = pid > 0 ? _data.FactionOfParcel(pid) : 0;
        _selLevel = pid > 0 ? SelLevel.Parcel : (_selectedFaction > 0 ? SelLevel.Faction
                                                 : _selectedNation > 0 ? SelLevel.Nation : SelLevel.None);
        _fillMat.SetShaderParameter("selected_parcel", pid);
        _fillMat.SetShaderParameter("selected_faction", _selectedFaction);
        ApplyHighlight();
        UpdateFactionPanel();
        UpdateParcelPanel();
        UpdateLabels();
    }

    /// <summary>只高亮当前层级：国 / 势力 / 地块，互不叠加。</summary>
    private void ApplyHighlight()
    {
        var mode = (int)_selLevel;                       // 与 shader 的 hl_mode 一一对应
        var id = _selLevel switch
        {
            SelLevel.Parcel => _selectedParcel,
            SelLevel.Faction => _selectedFaction,
            SelLevel.Nation => _selectedNation,
            _ => 0,
        };
        _fillMat.SetShaderParameter("hl_level", mode);
        _hlMat.SetShaderParameter("hl_mode", mode);
        _hlMat.SetShaderParameter("hl_id", id);
        // 色带用实体自己的颜色：国色 / 势力色 / 地块所属势力的色（无势力则国色，无主则墨色）
        var hl = HighlightColor(mode);
        var bandPx = mode switch { 1 => 12f, 2 => 10f, _ => 9f };
        _hlColor = hl;
        _hlBandPx = bandPx;
        _hlMat.SetShaderParameter("color", new Vector3(hl.R, hl.G, hl.B));
        _hlMat.SetShaderParameter("band_px", bandPx);
        // 有折线网格就用网格画带子（平滑），否则退回 shader 的等值线
        if (_hlBand != null)
        {
            _hlOutline.Visible = false;
            _hlBand.Build(_data, mode, id, hl, bandPx, _zoom);
        }
        else
        {
            _hlOutline.Visible = mode > 0;
        }
        // 高亮区内部不画地块细线 / 势力虚线：整片看起来是一块
        _borderMat.SetShaderParameter("hl_mode", mode);
        _borderMat.SetShaderParameter("hl_id", id);
        _factionMat.SetShaderParameter("hl_mode", mode);
        _factionMat.SetShaderParameter("hl_id", id);
    }

    /// <summary>当前层级实体的颜色（与填色层用同一份数据，保证带子和地面是同一个色）。</summary>
    private Color HighlightColor(int mode)
    {
        if (mode == 1)
            return NationOf(_selectedNation)?.Color ?? Palette.Accent;
        if (mode == 2)
            return _data.Factions.FirstOrDefault(f => f.Index == _selectedFaction)?.Color ?? Palette.Accent;
        if (mode == 3)
        {
            var fac = _data.FactionOfParcel(_selectedParcel);
            if (fac > 0)
            {
                var f = _data.Factions.FirstOrDefault(x => x.Index == fac);
                if (f != null) return f.Color;
            }
            var n = NationOf(OwnerOfParcel(_selectedParcel));
            return n?.Color ?? Palette.Ink;
        }
        return Palette.Accent;
    }

    private void UpdateParcelPanel()
    {
        if (_parcelState == null) return;          // 面板还没建（初始化早期调用）
        if (_selectedParcel <= 0)
        {
            _parcelState.Text = "";
            return;
        }
        var name = _data.ParcelNames.TryGetValue(_selectedParcel, out var n) ? n : "";
        var owner = NationOf(OwnerOfParcel(_selectedParcel));
        var cities = 0;
        for (var i = 0; i < _cityParcel.Length; i++) if (_cityParcel[i] == _selectedParcel) cities++;
        _parcelState.Text = $"地块 p{_selectedParcel:0000}  {name}"
                            + (owner != null ? $"  · {owner.Name}" : "  · 无主")
                            + (cities > 0 ? $"  · 城邑 {cities}" : "");
    }

    /// <summary>一地一色（调试）：直接按地块号取调色板，验证 ID 图与边界。</summary>
    public void SetDebugParcels(bool on)
    {
        _debugParcels = on;
        _fillMat.SetShaderParameter("debug_parcels", on);
    }

    public void SetFrontierBorders(bool on) => _borderMat.SetShaderParameter("frontier_on", on ? 1f : 0f);
    public void DebugHideFill() => _fill.Visible = false;

    public void DebugHideSilk() { if (_silk != null) _silk.Visible = false; if (_surfGrain != null) _surfGrain.Visible = false; }

    public void SetBorderWidth(float width)
    {
        _widthOverride = width;
        _borderMat.SetShaderParameter("width_px", width);
    }

    public void SetInternalAlpha(float alpha)
    {
        // 0 = 关掉内部地块线；非 0 时用它当线中心的不透明度（默认 0.20），
        // 远看仍由缩放分级（internal_vis）淡出。见 ApplyTransform。
        _showInternal = alpha > 0.01f;
        _internalAlpha = alpha > 0.01f ? alpha : 0.20f;
        _borderMat.SetShaderParameter("internal_alpha", _showInternal ? _internalAlpha : 0f);
        ApplyTransform();   // 折线层的可见度也在 ApplyTransform 里
    }

    public void SelectNationById(string id)
    {
        var n = _data.Nations.FirstOrDefault(x => x.Id == id);
        if (n == null)
        {
            GD.PushWarning($"未知国 id：{id}");
            return;
        }
        SelectNation(n.Index);
    }

    public void SelectNation(int index)
    {
        _selectedNation = index;
        _fillMat.SetShaderParameter("selected_nation", index > 0 ? index : -1);
        _borderMat.SetShaderParameter("selected_nation", index > 0 ? index : -1);
        _selectedFaction = 0;
        _selectedParcel = 0;
        _selLevel = index > 0 ? SelLevel.Nation : SelLevel.None;
        _fillMat.SetShaderParameter("selected_faction", 0);
        _fillMat.SetShaderParameter("selected_parcel", 0);
        ApplyHighlight();
        UpdateNationPanel();
        UpdateFactionPanel();
        UpdateParcelPanel();
        UpdateStatus();
    }

    private void UpdateNationPanel()
    {
        var n = NationOf(_selectedNation);
        if (n == null)
        {
            _nationTitle.Text = "未选择";
            _nationState.Text = "点地图上的地块，或按 Esc 清除";
            _nationStats.Text = "";
            return;
        }
        var count = 0;
        foreach (var o in _pickOwners) if (o == n.Index) count++;
        _nationTitle.Text = n.Name;
        _nationState.Text = string.IsNullOrEmpty(n.State) ? n.Id : n.State;
        _nationStats.Text = $"地块 {count} · 国号 {n.Index}";
    }

    /// <summary>把镜头移到选中势力的地块包围盒（--select=qi --locate）。</summary>
    public void ZoomToSelected()
    {
        var n = NationOf(_selectedNation);
        if (n == null) return;
        var data = _pick.GetData();
        var w = _pick.GetWidth();
        var h = _pick.GetHeight();
        int x0 = int.MaxValue, y0 = int.MaxValue, x1 = int.MinValue, y1 = int.MinValue;
        for (var y = 0; y < h; y++)
        {
            var row = y * w;
            for (var x = 0; x < w; x++)
            {
                var i = (row + x) * 2;
                var pid = data[i] + data[i + 1] * 256;
                if (pid <= 0 || pid >= _pickOwners.Length || _pickOwners[pid] != n.Index) continue;
                if (x < x0) x0 = x;
                if (x > x1) x1 = x;
                if (y < y0) y0 = y;
                if (y > y1) y1 = y;
            }
        }
        if (x0 > x1) return;
        var scale = _data.Meta.Canvas.X / w;
        var bounds = new Rect2(x0 * scale, y0 * scale, (x1 - x0 + 1) * scale, (y1 - y0 + 1) * scale);
        var view = ViewRect();
        _zoom = Mathf.Clamp(Mathf.Min(view.Size.X / bounds.Size.X, view.Size.Y / bounds.Size.Y) * 0.82f,
            _minZoom, MaxZoom);
        _zoomAnimating = false;
        _targetZoom = _zoom;
        _pan = view.Position + view.Size / 2 - bounds.GetCenter() * _zoom;
        ClampPan();
        ApplyTransform();
        GD.Print($"MAP_ZOOM_NATION id={n.Id} zoom={_zoom:0.00} bounds={bounds}");
    }

    // ---------------- UI ----------------

    private void BuildUi()
    {
        var root = new Control { MouseFilter = Control.MouseFilterEnum.Ignore };
        root.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        _uiLayer.AddChild(root);

        var top = new PanelContainer();
        top.AddThemeStyleboxOverride("panel",
            GameTheme.PanelStyle(new Color(Palette.Paper, 0.94f), Palette.Border, 0, 0, 0));
        top.SetAnchorsPreset(Control.LayoutPreset.TopWide);
        top.OffsetBottom = TopBar;
        top.MouseFilter = Control.MouseFilterEnum.Stop;
        root.AddChild(top);

        var bar = new HBoxContainer();
        bar.AddThemeConstantOverride("separation", 10);
        var inner = Ui.Margin(barIn(), 16, 10, RightPanel + 16, 10);
        inner.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        bar.AddChild(inner);
        top.AddChild(bar);

        HBoxContainer barIn()
        {
            var h = new HBoxContainer();
            h.AddThemeConstantOverride("separation", 10);
            h.AddChild(Ui.Label("战国演义 · 舆图", 20, Palette.Ink));
            h.AddChild(Ui.Label("P 社方案：地块号位图 + 归属表", 12, Palette.Muted));
            h.AddChild(Ui.Spacer(0, expandX: true));
            _zoomLabel = Ui.Label("1.00x", 15, Palette.Muted);
            h.AddChild(_zoomLabel);
            h.AddChild(Ui.Button("−", () => SmoothZoomAt(ViewRect().GetCenter(), 1 / 1.25f)));
            h.AddChild(Ui.Button("+", () => SmoothZoomAt(ViewRect().GetCenter(), 1.25f)));
            h.AddChild(Ui.Button("全图", FitToScreen));
            return h;
        }

        var right = new PanelContainer();
        right.AddThemeStyleboxOverride("panel",
            GameTheme.PanelStyle(new Color(Palette.Paper, 0.95f), Palette.Border, 0, 0, 0));
        right.SetAnchorsPreset(Control.LayoutPreset.RightWide);
        right.OffsetLeft = -RightPanel;
        right.OffsetRight = 0;
        right.OffsetTop = TopBar;
        right.MouseFilter = Control.MouseFilterEnum.Stop;
        root.AddChild(right);

        var rv = Ui.VBox(10);
        right.AddChild(Ui.Margin(rv, 16, 14, 16, 16));
        rv.AddChild(Ui.Label("势力", 13, Palette.Muted));
        _nationTitle = Ui.Label("未选择", 24, Palette.Ink);
        rv.AddChild(_nationTitle);
        _nationState = Ui.Label("点一下选国，再点一块地看详情；Esc 清除", 13, Palette.Muted);
        _parcelState = Ui.Label("", 13, Palette.Muted);
        _factionState = Ui.Label("", 13, Palette.Muted);
        rv.AddChild(_nationState);
        rv.AddChild(_factionState);
        rv.AddChild(_parcelState);
        _nationStats = Ui.Label("", 13, Palette.Muted);
        rv.AddChild(_nationStats);
        rv.AddChild(Ui.Sep());
        rv.AddChild(Ui.Label("图例", 13, Palette.Muted));
        rv.AddChild(Legend("都", Color.FromHtml("#7f2b2b")));
        rv.AddChild(Legend("城", Color.FromHtml("#3f3225")));
        rv.AddChild(Legend("邑", Color.FromHtml("#6b5a43")));
        rv.AddChild(Ui.Sep());
        rv.AddChild(Ui.Label("图层", 13, Palette.Muted));
        rv.AddChild(Toggle("河流", true, v => { _riverLayer.Visible = v; }));
        rv.AddChild(Toggle("湖泊", true, v =>
        {
            _showPixelLakes = v;
            if (_lakePixels != null) _lakePixels.Visible = v;
            ApplyTransform();
        }));
        rv.AddChild(Toggle("海岸", true, v => { _showCoast = v; _coastLayer.Visible = v; ApplyTransform(); }));
        rv.AddChild(Toggle("城邑点", true, v => { _cities.Visible = v; }));
        rv.AddChild(Toggle("地名", true, v => { _showNames = v; UpdateLabels(); }));
        rv.AddChild(Toggle("国名", true, v => { _showNationNames = v; UpdateLabels(); }));
        rv.AddChild(Toggle("势力模式", false, v => SetFactionMode(v)));
        rv.AddChild(Toggle("内部地块线", true, v => SetInternalAlpha(v ? 0.20f : 0.0f)));
        rv.AddChild(Toggle("山地", true, v => { _showMountains = v; ApplyTransform(); }));
        rv.AddChild(Toggle("山地斜线", true, v =>
        {
            _showHatch = v;
            if (_hatch != null) _hatch.Visible = v;
        }));
        rv.AddChild(Toggle("一地一色", false, SetDebugParcels));
        rv.AddChild(Ui.Sep());
        rv.AddChild(Ui.Wrap(
            "国界 = 相邻地块归属不同；归属只改 parcel_owners.csv，不重烘地图。\n"
            + "缩放分级：拉远 → 国色块 + 国名；推近 → 地块配色 + 地块线（受此处缩放出图）。", 12, Palette.Muted));
        rv.AddChild(Ui.Spacer(0, expandY: true));

        var bottom = new MarginContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
        bottom.SetAnchorsPreset(Control.LayoutPreset.BottomLeft);
        bottom.OffsetLeft = 12;
        bottom.OffsetTop = -86;
        bottom.OffsetRight = 820;
        bottom.OffsetBottom = -8;
        var bv = Ui.VBox(2);
        bottom.AddChild(bv);
        _hud = Ui.Label("", 12, new Color(Palette.Ink, 0.85f));
        _hud.AddThemeColorOverride("font_outline_color", Palette.Paper);
        _hud.AddThemeConstantOverride("outline_size", 3);
        bv.AddChild(_hud);
        _status = Ui.Label("", 12, Palette.Muted);
        _status.AddThemeColorOverride("font_outline_color", Palette.Paper);
        _status.AddThemeConstantOverride("outline_size", 3);
        bv.AddChild(_status);
        root.AddChild(bottom);

        UpdateStatus();
        UpdateHud();
    }

    private Control Legend(string kind, Color color)
    {
        var h = Ui.HBox(8);
        var dot = new ColorRect
        {
            Color = color,
            CustomMinimumSize = new Vector2(10, 10),
            MouseFilter = Control.MouseFilterEnum.Ignore,
        };
        h.AddChild(dot);
        h.AddChild(Ui.Label(kind, 13, Palette.Muted));
        return h;
    }

    private Button Toggle(string text, bool on, Action<bool> changed)
    {
        var b = new Button { Text = text, ToggleMode = true, ButtonPressed = on };
        b.AddThemeFontSizeOverride("font_size", 13);
        b.Toggled += v => changed(v);
        return b;
    }

    private void UpdateStatus()
    {
        if (_status == null) return;
        var n = NationOf(_selectedNation);
        var hover = _hoverParcel > 0 && _data.ParcelNames.TryGetValue(_hoverParcel, out var pn) ? pn : "";
        _status.Text = $"缩放 {_zoom:0.00}x · 悬停 p{_hoverParcel:0000} {hover} · "
                       + $"归属 {NationOf(_hoverNation)?.Name ?? "-"} · 选中 {n?.Name ?? "-"}";
    }

    private void UpdateHud()
    {
        if (_hud == null) return;
        var vram = Performance.GetMonitor(Performance.Monitor.RenderVideoMemUsed) / (1024.0 * 1024.0);
        var draws = Performance.GetMonitor(Performance.Monitor.RenderTotalDrawCallsInFrame);
        _hud.Text = $"FPS {_fps:0} · 帧 {_frameMs:0.00} ms · VRAM {vram:0} MB · Draw {draws:0}";
    }

    // ---------------- 输入 ----------------

    public override void _GuiInput(InputEvent @event)
    {
        if (@event is InputEventMouseButton mb)
        {
            if (mb.Pressed)
            {
                if (mb.ButtonIndex == MouseButton.WheelUp) { SmoothZoomAt(mb.Position, 1.2f); AcceptEvent(); return; }
                if (mb.ButtonIndex == MouseButton.WheelDown) { SmoothZoomAt(mb.Position, 1 / 1.2f); AcceptEvent(); return; }
                if (mb.ButtonIndex == MouseButton.Left && mb.DoubleClick)
                {
                    _dragging = false;
                    SmoothZoomAt(mb.Position, 1.7f);
                    AcceptEvent();
                    return;
                }
                if (mb.ButtonIndex is MouseButton.Left or MouseButton.Middle or MouseButton.Right)
                {
                    _dragging = true;
                    _dragButton = mb.ButtonIndex;
                    _lastMouse = mb.Position;
                    _pressPos = mb.Position;
                    _dragDistance = 0;
                    _hoverPanel.Visible = false;
                    AcceptEvent();
                }
                return;
            }

            if (_dragging && mb.ButtonIndex == _dragButton)
            {
                _dragging = false;
                if (_transformDirty) ApplyTransform(false);
                if (mb.ButtonIndex == MouseButton.Left && _dragDistance < 6) SelectAt(mb.Position);
                // 右键（没拖动）= 取消选择，三个层级一起清空
                if (mb.ButtonIndex == MouseButton.Right && _dragDistance < 6) ClearSelection();
                AcceptEvent();
            }
            return;
        }

        if (@event is InputEventMouseMotion mm)
        {
            if (_dragging)
            {
                _pan += mm.Relative;
                _dragDistance += mm.Relative.Length();
                ClampPan();
                _transformDirty = true;
            }
            else
            {
                _pendingHover = mm.Position;
            }
            AcceptEvent();
        }
    }

    public override void _UnhandledKeyInput(InputEvent @event)
    {
        if (@event is not InputEventKey key || !key.Pressed || key.Echo) return;
        switch (key.Keycode)
        {
            case Key.F: FitToScreen(); break;
            case Key.Escape: SelectNation(0); break;
            case Key.Equal: SmoothZoomAt(ViewRect().GetCenter(), 1.25f); break;
            case Key.Minus: SmoothZoomAt(ViewRect().GetCenter(), 1 / 1.25f); break;
            case Key.B: SetInternalAlpha(_internalAlpha > 0.01f ? 0.0f : 0.20f); break;
            case Key.P: SetDebugParcels(!_debugParcels); break;
            case Key.L: _showNames = !_showNames; UpdateLabels(); break;
            default: return;
        }
        GetViewport().SetInputAsHandled();
    }

    // ---------------- 帧循环 ----------------

    public override void _Process(double delta)
    {
        var now = Time.GetTicksUsec();
        _frameMs = _lastFrameUsec == 0 ? (float)(delta * 1000.0) : (now - _lastFrameUsec) / 1000f;
        _lastFrameUsec = now;

        if (_bench)
        {
            if (_benchFrame >= 30)
            {
                _benchSamples.Add(_frameMs);
                _benchCpuSamples.Add(_transformMs);
                _benchBorderSamples.Add(_borderMs);
                _benchLabelSamples.Add(_labelsMs);
                _benchCitySamples.Add(_citiesMs);
            }
            _transformMs = _borderMs = _labelsMs = _citiesMs = 0;
        }

        var instant = _frameMs > 0 ? 1000f / _frameMs : 0;
        _fps = Mathf.Lerp(_fps, instant, 0.1f);
        _hudTimer += (float)delta;
        if (_hudTimer >= 0.25f)
        {
            _hudTimer = 0;
            UpdateHud();
            UpdateStatus();
        }

        if (_zoomAnimating)
        {
            if (_dragging)
            {
                _zoomAnimating = false;
                _targetZoom = _zoom;
            }
            else
            {
                var k = 1f - Mathf.Exp(-14f * (float)delta);
                var next = Mathf.Lerp(_zoom, _targetZoom, k);
                if (Mathf.Abs(next - _targetZoom) < 0.002f)
                {
                    next = _targetZoom;
                    _zoomAnimating = false;
                }
                _zoom = Mathf.Clamp(next, _minZoom, MaxZoom);
                _pan = _zoomAnchorScreen - _zoomAnchorWorld * _zoom;
                ClampPan();
                ApplyTransform();
            }
        }
        else
        {
            _targetZoom = _zoom;
        }

        if (_transformDirty) ApplyTransform(false);
        if (_pendingHover is { } hover)
        {
            _pendingHover = null;
            if (!_dragging) HoverAt(hover);
        }

        if (!_bench) return;
        _benchFrame++;
        if (_benchPan)
        {
            _pan.X += 2.0f;
            ApplyTransform(false);
        }
        else if (_benchName == "zoom-sweep")
        {
            var u = (1f - Mathf.Cos(Mathf.Tau * _benchFrame / 120f)) * 0.5f;
            _zoom = Mathf.Exp(Mathf.Lerp(Mathf.Log(_minZoom), Mathf.Log(MaxZoom), u));
            _pan = ViewRect().GetCenter() - new Vector2(4182.4f, 4577.3f) * _zoom;
            ClampPan();
            ApplyTransform();
        }
        else if (_benchName == "wheel-zoom" && _benchFrame % 8 == 0)
        {
            SmoothZoomAt(ViewRect().GetCenter(), (_benchFrame / 80) % 2 == 0 ? 1.2f : 1 / 1.2f);
        }
        if (_benchSamples.Count >= _benchSampleCount) FinishBenchStep();
    }

    // ---------------- 基准 ----------------

    public void StartBench()
    {
        if (!_initialized)
        {
            CallDeferred(nameof(StartBench));
            return;
        }
        foreach (var arg in OS.GetCmdlineUserArgs())
            if (arg.StartsWith("--bench-frames=") && int.TryParse(arg[15..], out var frames))
                _benchSampleCount = Mathf.Clamp(frames, 120, 10000);
        _bench = true;
        _benchStep = -1;
        DisplayServer.WindowSetVsyncMode(DisplayServer.VSyncMode.Disabled);
        Engine.MaxFps = 0;
        GD.Print($"BENCH_ENV viewport={GetViewportRect().Size} build={typeof(MapView).Assembly.ManifestModule.ModuleVersionId}");
        NextBenchStep();
    }

    private void NextBenchStep()
    {
        _benchStep++;
        var steps = new (string Name, float Zoom, bool Pan)[]
        {
            ("fit", -1, false),
            ("1x", 1, false),
            ("1.5x", 1.5f, false),
            ("1.5x-pan", 1.5f, true),
            ("zoom-sweep", -1, false),
            ("wheel-zoom", 0.35f, false),
        };
        if (_benchStep >= steps.Length)
        {
            FinishBench();
            return;
        }
        var (name, zoom, pan) = steps[_benchStep];
        _zoom = zoom < 0 ? _minZoom : zoom;
        _pan = (Size - _data.Meta.Canvas * _zoom) / 2;
        _benchPan = pan;
        _benchName = name;
        _benchFrame = 0;
        _zoomAnimating = false;
        _targetZoom = _zoom;
        _benchSamples.Clear();
        _benchCpuSamples.Clear();
        _benchBorderSamples.Clear();
        _benchLabelSamples.Clear();
        _benchCitySamples.Clear();
        ApplyTransform();
        GD.Print($"BENCH_START {name} zoom={_zoom:0.00}");
    }

    private void FinishBenchStep()
    {
        var sorted = _benchSamples.OrderBy(x => x).ToList();
        var p50 = sorted[(int)(sorted.Count * 0.50)];
        var p95 = sorted[Math.Min(sorted.Count - 1, (int)(sorted.Count * 0.95))];
        var p99 = sorted[Math.Min(sorted.Count - 1, (int)(sorted.Count * 0.99))];
        var avg = sorted.Average();
        var vram = Performance.GetMonitor(Performance.Monitor.RenderVideoMemUsed) / (1024.0 * 1024.0);
        var draws = Performance.GetMonitor(Performance.Monitor.RenderTotalDrawCallsInFrame);
        var line = $"{_benchName} p50={p50:0.00} p95={p95:0.00} p99={p99:0.00} avg={avg:0.00} min={sorted[0]:0.00} "
                   + $"max={sorted[^1]:0.00} over60={sorted.Count(x => x > 1000.0 / 60)}/{sorted.Count} "
                   + $"cpu={_benchCpuSamples.Average():0.00} border={_benchBorderSamples.Average():0.00} "
                   + $"labels={_benchLabelSamples.Average():0.00} cities={_benchCitySamples.Average():0.00} "
                   + $"vram={vram:0}MB draw={draws:0}";
        _benchLines.Add(line);
        GD.Print("BENCH " + line);
        NextBenchStep();
    }

    private void FinishBench()
    {
        var reused = _fillTextureId == _fill.Texture.GetInstanceId();
        GD.Print($"BENCH_INVARIANT parcel_texture_reused={reused}");
        var path = ProjectSettings.GlobalizePath("user://map_bench_parcel.txt");
        System.IO.File.WriteAllText(path, string.Join("\n", _benchLines) + "\n");
        GD.Print($"BENCH_DONE {path}");
        GetTree().Quit(reused ? 0 : 2);
    }
}