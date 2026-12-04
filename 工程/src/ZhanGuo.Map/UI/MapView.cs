using Godot;
using ZhanGuo.Map.Runtime;

namespace ZhanGuo.Map.UI;

/// <summary>
/// P 社方案阅览器：位图只记地块号，归属是一张表，国界由 shader 用距离场现场算。
/// 层序（自下而上）：装裱 → 海 → 填色 quad → 山地 → 地块界/湖/河 → 国界 pass → 海岸 → 城邑 → 地名 → UI。
/// </summary>
public partial class MapView : Control
{
    private const float MaxZoom = 1.3f;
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
        uniform vec2 map_size = vec2(8192.0, 7659.0);
        uniform float texel_world = 1.1109;
        uniform float fill_alpha = 0.12;
        uniform float flat_fill = 0.0;
        uniform float shade_strength = 0.55;
        uniform float shade_width = 14.0;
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
            float d = 32.0 * r * r * texel_world;
            float inner = 1.0 - clamp(d / max(shade_width, 0.5), 0.0, 1.0);
            rgb = mix(rgb, vec3(0.22, 0.16, 0.11), inner * shade_strength * (1.0 - flat_fill));

            int pc = parcel_at(UV);
            int n0 = nation_of(pc);
            int f0 = faction_mode ? faction_of(pc) : 0;
            float sel = (n0 > 0 && n0 == selected_nation) ? 1.0 : 0.0;
            float hov = (n0 > 0 && n0 == hover_nation) ? 1.0 : 0.0;
            float base_alpha = debug_parcels ? 0.55 : fill_alpha;
            // flat_fill=1（拉远）：整块纯国色，不留内侧渐变与边缘阴影；
            // flat_fill=0（推近）：原来的"纸面填充 + 边缘做旧"。
            float alpha = mix(base_alpha * (w * 0.25), base_alpha, flat_fill)
                        + inner * 0.14 * (1.0 - flat_fill) + sel * 0.06 + hov * 0.04;
            COLOR = vec4(rgb, clamp(alpha, 0.0, 0.92));
        }
        """;

    private const string HatchShader = """
        shader_type canvas_item;
        render_mode unshaded;

        // 山地斜线：掩码在烘焙期画好（粗线 + 大间隙），这里只上色
        uniform sampler2D hatch_mask : filter_linear, repeat_disable;
        uniform vec4 ink = vec4(0.16, 0.12, 0.08, 0.48);

        void fragment() {
            // COLOR 是输入（含 sprite 的 modulate），覆盖前先把 alpha 存下来，
            // 否则 _hatch.Modulate 的淡入完全不生效（就是"瞬间出现"的原因）
            float mod_a = COLOR.a;
            float m = texture(hatch_mask, UV).r;
            if (m <= 0.004) discard;
            COLOR = vec4(ink.rgb, ink.a * m * mod_a);
        }
        """;

    /// <summary>河流像素渲染：距离场画带子，宽度来自 256×1 LUT，线宽按屏幕像素恒定。</summary>
    private const string RiverPixelShader = """
        shader_type canvas_item;
        render_mode unshaded;

        uniform sampler2D river_dist : filter_linear, repeat_disable;
        uniform sampler2D river_nearest : filter_nearest, repeat_disable;
        uniform sampler2D river_width : filter_nearest, repeat_disable;
        uniform float texel_world = 1.111;
        uniform float zoom = 1.0;
        uniform vec3 fill_color = vec3(0.243, 0.486, 0.651);
        uniform vec3 case_color = vec3(0.478, 0.353, 0.227);
        uniform float alpha = 0.95;

        void fragment() {
            float nid = floor(texture(river_nearest, UV).r * 255.0 + 0.5);
            if (nid < 1.0 || nid > 182.0) discard;
            float wpx = texture(river_width, vec2((nid + 0.5) / 256.0, 0.5)).r * 255.0 / 16.0;
            float e = texture(river_dist, UV).r;
            float d = e * e * 32.0 * texel_world;          // 世界 px
            float halfw = max(wpx * 0.5, 0.55 / zoom);     // 屏幕最细 ~1.1 px
            float aa = max(0.6 / zoom, texel_world * 0.8);
            float lod = smoothstep(0.30, 0.85, zoom);
            float case_px = mix(0.55, 1.5, lod);           // 远看描边几乎不收边
            float outer = halfw + case_px / zoom;
            if (d > outer + aa) discard;
            float t = smoothstep(halfw - aa * 0.6, halfw + aa * 0.6, d);
            vec3 col = mix(fill_color, case_color, t);
            float a = alpha * (1.0 - smoothstep(outer - aa, outer + aa * 0.2, d));
            COLOR = vec4(col, a);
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
        uniform sampler2D palette : filter_nearest, repeat_disable;
        uniform sampler2D water_map : filter_nearest, repeat_disable;
        uniform vec2 map_size = vec2(8192.0, 7659.0);
        uniform float texel_world = 1.1109;
        uniform float zoom = 1.0;
        uniform float dist_borders = 0.0;
        uniform float width_px = 2.8;
        uniform float internal_width_px = 1.2;
        uniform float internal_vis = 1.0;
        uniform float national_vis = 1.0;
        uniform float national_wide = 0.0;
        uniform vec3 border_color = vec3(0.20, 0.15, 0.10);

        int pid_at(vec2 uv) {
            vec4 c = texture(parcel_map, uv);
            return int(c.r * 255.0 + 0.5) + int(c.g * 255.0 + 0.5) * 256;
        }
        vec3 nat_color(int n) {
            if (n <= 0) return vec3(0.0);
            return texture(palette, vec2((float(n) + 0.5) / 256.0, 0.5)).rgb;
        }
        // 国界色 = 两侧国色各半再压暗（P 社：颜色由归属算，不烘纹理）
        vec3 border_color_for(int n0, int n1) {
            if (n0 <= 0 || n1 <= 0) return border_color;
            vec3 c = mix(nat_color(n0), nat_color(n1), 0.5) * 0.72;
            if (c.r + c.g + c.b < 0.04) return border_color;
            return c;
        }

        int nat_of(int p) {
            if (p <= 0) return -1;
            return int(texture(owners, vec2((float(p) + 0.5) / 4096.0, 0.5)).r * 255.0 + 0.5);
        }

        void fragment() {
            // COL / ALPHA：两条路径各自算，最后统一 discard（Godot 的 fragment 里不能 return）
            vec3 col = vec3(0.0);
            float alpha = 0.0;

            if (dist_borders > 0.5) {
                // P 社式：距最近地块边界的距离（世界 px），线宽按屏幕像素
                float r = texture(parcel_dist, UV).r;
                float d = 32.0 * r * r * texel_world;
                vec2 px = 1.0 / map_size;
                int p0 = pid_at(UV);
                int p1 = 0;
                int q = pid_at(UV - vec2(2.0 * px.x, 0.0)); if (q != p0) p1 = q;
                if (p1 == 0) { q = pid_at(UV + vec2(2.0 * px.x, 0.0)); if (q != p0) p1 = q; }
                if (p1 == 0) { q = pid_at(UV - vec2(0.0, 2.0 * px.y)); if (q != p0) p1 = q; }
                if (p1 == 0) { q = pid_at(UV + vec2(0.0, 2.0 * px.y)); if (q != p0) p1 = q; }
                int n0 = nat_of(p0);
                int n1 = nat_of(p1);
                bool national = (n0 != n1) && n0 >= 0 && n1 >= 0 && (n0 > 0 || n1 > 0);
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
                float a_core = core * (national ? 0.92 : 0.55);
                // 河上不画地块细线：河道自己就是分界，再压一条会变成"双描边"
                float wv = texture(water_map, UV).r * 255.0;
                bool on_water = (wv > 0.5);
                if (!on_water) {
                    vec2 pxw = 1.5 / map_size;
                    on_water = texture(water_map, UV + vec2(pxw.x, 0.0)).r * 255.0 > 0.5
                            || texture(water_map, UV - vec2(pxw.x, 0.0)).r * 255.0 > 0.5
                            || texture(water_map, UV + vec2(0.0, pxw.y)).r * 255.0 > 0.5
                            || texture(water_map, UV - vec2(0.0, pxw.y)).r * 255.0 > 0.5;
                }
                if (on_water && !national) alpha = 0.0;
                alpha = alpha * (national ? national_vis : internal_vis);
                col = national ? border_color_for(n0, n1) : border_color;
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
    /// <summary>false 时退回矢量河（A/B 对照用：--vector-rivers）。</summary>
    public static bool UsePixelRivers = true;
    /// <summary>true 时边界不走烘焙掩码，直接用距离场+归属在 shader 里算（P 社式；--dist-borders）。</summary>
    public static bool UseDistBorders = true;   // P 社式默认；--mask-borders 退回烘好的掩码
    private Sprite2D? _riverPixels;
    private ShaderMaterial? _riverPixelMat;
    private bool _showPixelRivers = true;
    private readonly ShaderMaterial _fillMat;
    private Sprite2D? _mountains;
    private Sprite2D? _hatch;
    private bool _showHatch = true;
    private Sprite2D? _silk;
    private bool _showMountains = true;
    private readonly MapVectorLayer _vectors;
    private readonly Sprite2D _borders;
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
    private PanelContainer _hoverPanel = null!;
    private Label _hoverLabel = null!;

    private bool _showNames = true;
    private bool _showRiverNames = true;
    private bool _debugParcels;
    private float _internalAlpha = 0.22f;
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

        _sea = new MapSeaLayer { Data = _data };
        _world.AddChild(_sea);

        var parcelTexture = _data.LoadParcelTexture();
        var distTexture = _data.LoadDistTexture();
        var ownersTexture = _data.LoadOwnersTexture();

        _fillMat = new ShaderMaterial { Shader = new Shader { Code = FillShader } };
        _fillMat.SetShaderParameter("parcel_map", parcelTexture);
        _fillMat.SetShaderParameter("parcel_dist", distTexture);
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
        _fillMat.SetShaderParameter("shade_width", 14.0f);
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

        var (riverIdTex, riverDistTex, riverNearTex, riverWidthTex) = _data.LoadRiverPixelTextures();
        if (UsePixelRivers && riverIdTex != null && riverDistTex != null && riverNearTex != null && riverWidthTex != null)
        {
            _riverPixelMat = new ShaderMaterial { Shader = new Shader { Code = RiverPixelShader } };
            _riverPixelMat.SetShaderParameter("river_dist", riverDistTex);
            _riverPixelMat.SetShaderParameter("river_nearest", riverNearTex);
            _riverPixelMat.SetShaderParameter("river_width", riverWidthTex);
            _riverPixelMat.SetShaderParameter("texel_world", _data.Meta.TexelWorld);
            _riverPixelMat.SetShaderParameter("zoom", 1.0f);
            _riverPixels = new Sprite2D
            {
                Texture = MakeWhiteTexture(),
                Centered = false,
                TextureFilter = CanvasItem.TextureFilterEnum.Nearest,
                TextureRepeat = CanvasItem.TextureRepeatEnum.Disabled,
                Material = _riverPixelMat,
                Scale = _data.Meta.Canvas,
            };
            _world.AddChild(_riverPixels);
        }

        var mountTexture = _data.LoadMountains();
        if (mountTexture != null)
        {
            var hatchTex = _data.LoadTerrainHatchTexture();
        if (hatchTex != null)
        {
            var hatchMat = new ShaderMaterial { Shader = new Shader { Code = HatchShader } };
            hatchMat.SetShaderParameter("hatch_mask", hatchTex);
            _hatch = new Sprite2D
            {
                Texture = MakeWhiteTexture(),
                Centered = false,
                TextureFilter = CanvasItem.TextureFilterEnum.Linear,
                Material = hatchMat,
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
        _vectors.RefreshVisibility();   // 先建子层，国界 pass 才能插在河与海岸之间
        if (_riverPixels != null) _vectors.ShowRivers = false;   // 已有像素河，别叠着画

        _borderMat = new ShaderMaterial { Shader = new Shader { Code = BorderShader } };
        _borderMat.SetShaderParameter("parcel_map", parcelTexture);
        _borderMat.SetShaderParameter("parcel_dist", distTexture);
        _borderMat.SetShaderParameter("owners", ownersTexture);
        _borderMat.SetShaderParameter("palette", _paletteTexture);
        _borderMat.SetShaderParameter("water_map", _data.LoadWaterIdTexture());
        _borderMat.SetShaderParameter("faction_owners", _data.LoadFactionOwnersTexture());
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


        // 放大用的矢量地块边界（在 shader 边界之上，避免位图阶梯）

        _cities = new MapCityLayer(_data) { ZIndex = 2 };
        _world.AddChild(_cities);

        _labelLayer = new Control { MouseFilter = Control.MouseFilterEnum.Ignore, ZIndex = 5 };
        _labelLayer.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        AddChild(_labelLayer);
        BuildLabels();

        _pick = _data.LoadPickImage();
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
            _cityMarkersZoom();
            _frame.Zoom = _zoom;
            _frame.QueueRedraw();
            var t = _bench ? Time.GetTicksUsec() : 0;
            _borderMat.SetShaderParameter("zoom", Mathf.Max(_zoom, MapGeometryCache.MinimumZoom));
            if (_bench) _borderMs += (Time.GetTicksUsec() - t) / 1000.0;
        }

        if (_riverPixelMat != null) _riverPixelMat.SetShaderParameter("zoom", Mathf.Max(_zoom, 0.05f));
        if (_zoomLabel != null) _zoomLabel.Text = $"{_zoom:0.00}x";
        _fillMat.SetShaderParameter("fast_fill", _zoom >= 0.6f);

        // 缩放分级：t=0 远（纯国色块），t=1 近（地形 + 地块界线）
        var lod = Mathf.SmoothStep(0.22f, 0.85f, _zoom);
        _fillMat.SetShaderParameter("flat_fill", 1f - lod);
        _fillMat.SetShaderParameter("fill_alpha", Mathf.Lerp(0.80f, 0.42f, lod));
        _fillMat.SetShaderParameter("shade_strength", 0.15f * lod);
        var innerVis = Mathf.SmoothStep(0.32f, 0.78f, _zoom);   // 远看：地块线彻底不画
        // 推近到 0.95x 以上改由矢量层画（shader 线跟着位图阶梯走，放大会露齿）
        _borderMat.SetShaderParameter("internal_vis", _showInternal ? innerVis : 0f);
        _borderMat.SetShaderParameter("national_vis", 1.0f);
        _borderMat.SetShaderParameter("national_wide", 1f);
        _borderMat.SetShaderParameter("internal_width_px",
            UseDistBorders ? Mathf.Lerp(0.85f, 1.0f, lod) : Mathf.Lerp(0.8f, 1.6f, lod));
        _borderMat.SetShaderParameter("width_px", _widthOverride > 0f ? _widthOverride
            : (UseDistBorders ? Mathf.Lerp(1.35f, 1.6f, lod) : Mathf.Lerp(2.2f, 2.8f, lod)));

        if (_hatch != null)
        {
            // 远看不要斜线：0.45x 以下完全隐藏，0.45→0.8 淡入
            var hatchVis = Mathf.SmoothStep(0.55f, 1.45f, _zoom);   // 长渐变：0.55 起淡入，1.45 才全亮
            _hatch.Visible = _showHatch && hatchVis > 0.005f;
            _hatch.Modulate = new Color(1, 1, 1, hatchVis);
        }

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
        var nationAlpha = 1f - Mathf.SmoothStep(0.45f, 0.62f, _zoom);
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
            var visible = _showNames && view.HasPoint(screen) && _zoom >= 0.42f;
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
            var visible = showYi && yiShown < 120 && view.HasPoint(screen);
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

        var showLakeNames = _showNames && _vectors.ShowLakes && _zoom >= 0.42f;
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
        if (ni != null) SelectNation(ni.Index);
    }

    private void SelectAt(Vector2 screen)
    {
        var world = ScreenToWorld(screen);
        var pid = ParcelAtWorld(world);
        var nation = OwnerOfParcel(pid);
        SelectNation(nation);
    }

    /// <summary>一地一色（调试）：直接按地块号取调色板，验证 ID 图与边界。</summary>
    public void SetDebugParcels(bool on)
    {
        _debugParcels = on;
        _fillMat.SetShaderParameter("debug_parcels", on);
    }

    public void DebugHideFill() => _fill.Visible = false;

    public void DebugHideSilk() { if (_silk != null) _silk.Visible = false; }

    public void SetBorderWidth(float width)
    {
        _widthOverride = width;
        _borderMat.SetShaderParameter("width_px", width);
    }

    public void SetInternalAlpha(float alpha)
    {
        // 0 = 关掉内部地块线；非 0 只是"打开"，实际透明度由缩放分级决定（见 ApplyTransform）。
        _showInternal = alpha > 0.01f;
        _internalAlpha = alpha;
        if (!_showInternal) _borderMat.SetShaderParameter("internal_alpha", 0f);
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
        UpdateNationPanel();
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
        _nationState = Ui.Label("点地图上的地块，或按 Esc 清除", 13, Palette.Muted);
        rv.AddChild(_nationState);
        _nationStats = Ui.Label("", 13, Palette.Muted);
        rv.AddChild(_nationStats);
        rv.AddChild(Ui.Sep());
        rv.AddChild(Ui.Label("图例", 13, Palette.Muted));
        rv.AddChild(Legend("都", Color.FromHtml("#7f2b2b")));
        rv.AddChild(Legend("城", Color.FromHtml("#3f3225")));
        rv.AddChild(Legend("邑", Color.FromHtml("#6b5a43")));
        rv.AddChild(Ui.Sep());
        rv.AddChild(Ui.Label("图层", 13, Palette.Muted));
        rv.AddChild(Toggle("河流", true, v => { _showPixelRivers = v; if (_riverPixels != null) _riverPixels.Visible = v; _vectors.ShowRivers = v && _riverPixels == null; _vectors.RefreshVisibility(); }));
        rv.AddChild(Toggle("湖泊", true, v => { _vectors.ShowLakes = v; _vectors.RefreshVisibility(); }));
        rv.AddChild(Toggle("海岸", true, v => { _vectors.ShowCoasts = v; _vectors.RefreshVisibility(); }));
        rv.AddChild(Toggle("城邑点", true, v => { _cities.Visible = v; }));
        rv.AddChild(Toggle("地名", true, v => { _showNames = v; UpdateLabels(); }));
        rv.AddChild(Toggle("国名", true, v => { _showNationNames = v; UpdateLabels(); }));
        rv.AddChild(Toggle("势力模式", false, v => SetFactionMode(v)));
        rv.AddChild(Toggle("内部地块线", true, v => SetInternalAlpha(v ? 0.22f : 0.0f)));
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
            case Key.B: SetInternalAlpha(_internalAlpha > 0.01f ? 0.0f : 0.22f); break;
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
