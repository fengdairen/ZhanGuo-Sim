using System.Text.Json;
using Godot;
using ZhanGuo.Game.Runtime;

namespace ZhanGuo.Game.UI;

/// <summary>地图阅览器。填色是一张 ID 位图 + 调色板；国界/水系/城邑是矢量。</summary>
public partial class MapView : Control
{
    private const float MaxZoom = 1.5f;
    private static readonly Color Paper = Palette.Bg;
    private static readonly Color SeaColor = Color.FromHtml("#b7cfd8");
    private static readonly Color LakeColor = Color.FromHtml("#a9c9d6");
    private static readonly Color LakeEdge = Color.FromHtml("#6f98a8");
    private static readonly Color BorderColor = Color.FromHtml("#3a2d20");
    private static readonly Color CityNameColor = Color.FromHtml("#3a2d20");
    private static readonly Color BlockColor = Color.FromHtml("#8a7a62");
    private static readonly Color RiverColor = Color.FromHtml("#6f9fb4");
    private static readonly Color CoastColor = Color.FromHtml("#4f6b73");
    // 水系名色：沿用 dist/舆图.html 的河名 #2d5d80 / 湖名 #2f6f8f
    private static readonly Color RiverNameColor = Color.FromHtml("#2d5d80");
    private static readonly Color LakeNameColor = Color.FromHtml("#2f6f8f");

    private const string FillShader = """
        shader_type canvas_item;
        render_mode unshaded;
        uniform sampler2D id_map : filter_nearest, repeat_disable;
        uniform sampler2D palette : filter_nearest;
        uniform sampler2D border_shade : filter_linear, repeat_disable;
        uniform sampler2D face_map : filter_nearest, repeat_disable;
        uniform sampler2D faction_palette : filter_nearest;
        uniform vec2 id_size = vec2(8192.0, 7660.0);
        uniform vec2 face_size = vec2(4096.0, 3830.0);
        uniform int selected_id = -1;
        uniform int hover_id = -1;
        uniform int selected_faction = 0;
        uniform float fill_alpha = 0.12;
        uniform float shade_strength = 0.30;

        vec4 nation_sample(vec2 uv, out float hit) {
            float id = texture(id_map, uv).r * 255.0;
            if (id < 0.5) { hit = 0.0; return vec4(0.0); }
            hit = 1.0;
            return texture(palette, vec2((id + 0.5) / 256.0, 0.5));
        }

        float face_id_at(vec2 uv) {
            vec4 f = texture(face_map, uv);
            return floor(f.r * 255.0 + 0.5) + floor(f.g * 255.0 + 0.5) * 256.0;
        }

        void fragment() {
            vec2 o = vec2(0.25) / id_size;
            float h0, h1, h2, h3;
            vec4 c0 = nation_sample(UV + vec2(-o.x, -o.y), h0);
            vec4 c1 = nation_sample(UV + vec2( o.x, -o.y), h1);
            vec4 c2 = nation_sample(UV + vec2(-o.x,  o.y), h2);
            vec4 c3 = nation_sample(UV + vec2( o.x,  o.y), h3);
            float w = h0 + h1 + h2 + h3;
            if (w < 0.5) discard;

            vec4 c = (c0 + c1 + c2 + c3) / w;
            vec3 rgb = c.rgb;
            float sh = smoothstep(0.0, 1.0, texture(border_shade, UV).r);
            float dark = 1.0 - sh;
            rgb = mix(rgb, vec3(0.22, 0.16, 0.11), dark * shade_strength);

            // 势力 tint：face_id -> 势力调色板（RGB = 国色相偏移色，A = 势力号/255）
            // 势力色同时提饱和度，避免相邻势力只差一点点色相而看不出来。
            float tintBoost = 0.0;
            float fid = face_id_at(UV);
            float mine = 0.0;
            if (fid > 0.5) {
                vec4 fc = texture(faction_palette, vec2((fid + 0.5) / 512.0, 0.5));
                if (fc.a > 0.003) {
                    mine = floor(fc.a * 255.0 + 0.5);
                    float hot = abs(mine - float(selected_faction)) < 0.5 ? 1.0 : 0.0;
                    float luma = dot(fc.rgb, vec3(0.299, 0.587, 0.114));
                    vec3 vivid = clamp(mix(vec3(luma), fc.rgb, 1.55), 0.0, 1.0);
                    rgb = mix(rgb, vivid, mix(0.26, 0.50, hot));
                    tintBoost = mix(0.075, 0.15, hot);
                }
            }

            // 选中势力：虚线轮廓由 MapFactionOutline 用势力轮廓几何绘制（见该类）。

            float center = texture(id_map, UV).r * 255.0;
            float sel = abs(center - float(selected_id)) < 0.5 ? 1.0 : 0.0;
            float alpha = fill_alpha * (w * 0.25) * c.a + dark * 0.16 + sel * 0.06 + tintBoost;
            if (abs(center - float(hover_id)) < 0.5) rgb = mix(rgb, vec3(1.0), 0.10);
            if (sel > 0.5) rgb = mix(rgb, vec3(1.0), 0.24);
            COLOR = vec4(rgb, clamp(alpha, 0.0, 0.5));
        }
        """;

    private readonly MapData _data;
    private readonly int _idSize;
    private readonly Node2D _world;
    private readonly CanvasLayer _uiLayer;
    private readonly MapSeaLayer _sea;
    private Sprite2D? _mountains;
    private bool _showMountains = true;
    private readonly Sprite2D _fill;
    private readonly ShaderMaterial _fillMat;
    private readonly MapVectorLayer _vectors;
    private readonly MapBorderMesh _borderMesh;
    private readonly MapCityLayer _cityMarkers;
    private readonly MapTribeLayer _tribes;
    private readonly MapFactionOutline _factionOutline;
    private readonly MapFrameLayer _frame;
    private readonly Control _labelLayer;
    private readonly List<(CityGeo City, Label Label, int Index)> _labels = new();
    // 每个标签绑定固定对象，镜头移动只改位置，不再反复换文字/重新排字。
    private readonly List<(CityGeo City, Label Label, int Index)> _yiLabels = new();
    private bool[] _cityShown = System.Array.Empty<bool>();
    private readonly List<(RiverLabel River, Label Label)> _riverNameLabels = new();
    private readonly List<Rect2> _placedLabels = new(320);
    private bool _transformDirty;
    private Vector2? _pendingHover;
    private readonly List<(LakeGeo Lake, Label Label)> _lakeNameLabels = new();
    private readonly List<(TribeGeo Tribe, Label Label)> _tribeText = new();
    private List<RiverLabel> _riversRanked = new();
    private bool _showRiverNames = true;
    private bool _showTribes;
    private readonly Image _hoverImage;
    private readonly Texture2D _borderShade;
    private readonly PanelContainer _hoverPanel;
    private readonly Label _hoverLabel;
    private readonly Dictionary<string, Button> _nationButtons = new();
    private readonly ButtonGroup _nationGroup = new();

    private Label _zoomLabel = null!;
    private Label _hud = null!;
    private Label _nationName = null!;
    private Label _nationState = null!;
    private Label _nationStats = null!;
    private Label _factionLabel = null!;
    private ColorRect _swatch = null!;
    private VBoxContainer _cityBox = null!;
    private Label _cityTitle = null!;
    private Label _cityMeta = null!;
    private Label _status = null!;

    private CityGeo? _hoverCity;
    private CityGeo? _selectedCity;
    private readonly Image _faceImage;
    private int _selectedFaction;
    private MapFlashLayer _flashLayer = null!;
    private LineEdit _search = null!;
    private readonly List<object> _hits = new();
    private int _hitIdx = -1;
    private string _hitKw = "";

    private Vector2 _pan;
    private float _zoom = 1;
    private float _minZoom = 0.1f;

    // 平滑缩放：滚轮只改目标值，_Process 每帧指数趋近（帧率无关），锚定光标处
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
    private int _hoverId = -1;
    private int _selectedId = -1;
    private float _hudTimer;
    private float _fps;
    private float _frameMs;

    private bool _bench;
    private int _benchStep = -1;
    private bool _benchPan;
    private int _benchFrame;
    private int _benchSampleCount = 240;
    private ulong _lastFrameUsec;
    private string _benchName = "";
    private double _transformMs, _borderMs, _labelsMs, _citiesMs;
    private ulong _benchBorderMeshId;
    private readonly List<double> _benchCpuSamples = new();
    private readonly List<double> _benchBorderSamples = new();
    private readonly List<double> _benchLabelSamples = new();
    private readonly List<double> _benchCitySamples = new();
    private readonly List<double> _benchSamples = new();
    private readonly List<string> _benchLines = new();

    public MapView(MapData data, int idSize = 8192)
    {
        _data = data;
        _idSize = idSize;
        SetAnchorsPreset(Control.LayoutPreset.FullRect);
        ClipContents = true;
        MouseFilter = Control.MouseFilterEnum.Stop;
        Theme = GameTheme.Build(GameTheme.LoadSerif());

        var bg = new ColorRect
        {
            Color = Color.FromHtml("#54483a"),   // 深棕页面底色，让装裱像挂起来的画
            MouseFilter = Control.MouseFilterEnum.Ignore,
        };
        bg.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        AddChild(bg);

        _world = new Node2D();
        AddChild(_world);

        // 装裱（绫边/投影/纸面）必须是 _world 的第一个子节点：ZIndex 在同层全局排序，
        // 负值会被 bg ColorRect（Z=0）盖住；同 Z 时按树序绘制，故放最前。
        _frame = new MapFrameLayer { Canvas = _data.Meta.Canvas, Zoom = 1 };
        _world.AddChild(_frame);

        _sea = new MapSeaLayer { Data = _data };
        _world.AddChild(_sea);

        var idTexture = _data.LoadIdTexture(_idSize);
        _borderShade = _data.LoadBorderShade();
        _fillMat = new ShaderMaterial { Shader = new Shader { Code = FillShader } };
        _fillMat.SetShaderParameter("id_map", idTexture);
        _fillMat.SetShaderParameter("palette", _data.LoadPaletteTexture());
        _fillMat.SetShaderParameter("id_size", new Vector2(idTexture.GetWidth(), idTexture.GetHeight()));
        _fillMat.SetShaderParameter("border_shade", _borderShade);
        _fillMat.SetShaderParameter("fill_alpha", 0.09f);
        _fillMat.SetShaderParameter("shade_strength", 0.55f);
        _fillMat.SetShaderParameter("selected_id", -1);
        _fillMat.SetShaderParameter("hover_id", -1);
        _fillMat.SetShaderParameter("selected_faction", 0);
        var faceTexture = _data.LoadFaceTexture();
        _fillMat.SetShaderParameter("face_map", faceTexture);
        _fillMat.SetShaderParameter("face_size",
            new Vector2(faceTexture.GetWidth(), faceTexture.GetHeight()));
        _fillMat.SetShaderParameter("faction_palette", _data.LoadFactionPaletteTexture());

        _fill = new Sprite2D
        {
            Texture = idTexture,
            Centered = false,
            TextureFilter = CanvasItem.TextureFilterEnum.Nearest,
            TextureRepeat = CanvasItem.TextureRepeatEnum.Disabled,
            Material = _fillMat,
            Scale = new Vector2(_data.Meta.Canvas.X / idTexture.GetWidth(),
                _data.Meta.Canvas.Y / idTexture.GetHeight()),
        };
        _world.AddChild(_fill);

        var mountTexture = _data.LoadMountains();
        if (mountTexture != null)
        {
            _mountains = new Sprite2D
            {
                Texture = mountTexture,
                Centered = false,
                TextureFilter = CanvasItem.TextureFilterEnum.Linear,
                Modulate = new Color(1, 1, 1, 0.28f),
                Scale = new Vector2(_data.Meta.Canvas.X / mountTexture.GetWidth(),
                    _data.Meta.Canvas.Y / mountTexture.GetHeight()),
            };
            _world.AddChild(_mountains);
        }

        _vectors = new MapVectorLayer { Data = _data };
        _world.AddChild(_vectors);

        // 国界画在水系之下（湖泊之后、河流之前）：沿河而行的国界会被河道自然盖住，
        // 不会在河面上露出一截截断线。注意不能用负 ZIndex——同 CanvasLayer 内全局排序，
        // 负值会沉到页面底色之下（整个国界消失）。
        _borderMesh = new MapBorderMesh { Lines = _data.NationBorders, Data = _data };
        _borderMesh.SetZoom(1);
        _vectors.AddBorderLayer(_borderMesh);

        _cityMarkers = new MapCityLayer(_data) { ZIndex = 2 };
        _world.AddChild(_cityMarkers);

        // 势力虚线轮廓：画在水系之上、城邑之下，只在该势力被选中时构建。
        _factionOutline = new MapFactionOutline { Data = _data };
        _world.AddChild(_factionOutline);

        _tribes = new MapTribeLayer(_data) { Zoom = 1, Visible = false, ZIndex = 2 };
        _world.AddChild(_tribes);

        _flashLayer = new MapFlashLayer { Zoom = 1, ZIndex = 4 };
        _world.AddChild(_flashLayer);

        _labelLayer = new Control { MouseFilter = Control.MouseFilterEnum.Ignore, ZIndex = 5 };
        _labelLayer.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        AddChild(_labelLayer);
        BuildLabels();

        _uiLayer = new CanvasLayer { Layer = 10 };
        AddChild(_uiLayer);

        _hoverLabel = Ui.Label("", 14, Colors.White);
        _hoverPanel = new PanelContainer
        {
            Visible = false,
            MouseFilter = Control.MouseFilterEnum.Ignore,
            ZIndex = 100,
        };
        _hoverPanel.AddThemeStyleboxOverride("panel",
            GameTheme.PanelStyle(new Color(0.14f, 0.11f, 0.08f, 0.92f), BorderColor, 0, 4, 8));
        _hoverPanel.AddChild(_hoverLabel);
        AddChild(_hoverPanel);

        _hoverImage = _data.LoadHoverImage(_data.Meta.HoverSize.X);
        _faceImage = _data.LoadFaceHoverImage();

        BuildUi();
        Resized += OnResized;
        MouseExited += OnMouseExited;
    }

    public override void _Ready()
    {
        CallDeferred(nameof(InitializeView));
        SetProcess(true);
    }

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
        _benchBorderMeshId = _borderMesh.Mesh.GetInstanceId();
        _benchStep = -1;
        DisplayServer.WindowSetVsyncMode(DisplayServer.VSyncMode.Disabled);
        Engine.MaxFps = 0;
        GD.Print($"BENCH_ENV viewport={GetViewportRect().Size} build={typeof(MapView).Assembly.ManifestModule.ModuleVersionId}");
        NextBenchStep();
    }

    public void SetZoomForShot(float zoom)
    {
        if (!_initialized)
        {
            CallDeferred(nameof(SetZoomForShot), zoom);
            return;
        }
        _zoomAnimating = false;
        _zoom = Mathf.Clamp(zoom, _minZoom, MaxZoom);
        _targetZoom = _zoom;
        var view = ViewRect();
        _pan = view.Position + (view.Size - _data.Meta.Canvas * _zoom) / 2;
        ClampPan();
        ApplyTransform();
    }

    public void PickAtScreen(float x, float y)
    {
        if (!_initialized)
        {
            CallDeferred(nameof(PickAtScreen), x, y);
            return;
        }
        SelectAt(new Vector2(x, y));
    }

    public void HoverAtScreen(float x, float y)
    {
        if (!_initialized)
        {
            CallDeferred(nameof(HoverAtScreen), x, y);
            return;
        }
        HoverAt(new Vector2(x, y));
        GD.Print($"MAP_HOVER screen=({x},{y}) id={_hoverId} city={_hoverCity?.Name ?? "-"}");
    }

    private Rect2 ViewRect()
    {
        var w = Mathf.Max(320, Size.X - 338);
        var h = Mathf.Max(240, Size.Y - 88);
        return new Rect2(new Vector2(0, 76), new Vector2(w, h));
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

    private void InitializeView()
    {
        if (Size.X < 10 || Size.Y < 10)
        {
            CallDeferred(nameof(InitializeView));
            return;
        }
        FitToScreen();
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

    private void OnMouseExited()
    {
        _pendingHover = null;
        _hoverPanel.Visible = false;
        _hoverCity = null;
        if (_hoverId != -1)
        {
            _hoverId = -1;
            _fillMat.SetShaderParameter("hover_id", -1);
        }
    }

    public void ZoomToSelected()
    {
        if (_selectedId <= 0 || !_data.ByIndex.TryGetValue(_selectedId, out var n)) return;
        var b = n.Bounds;
        if (b.Size.X <= 0 || b.Size.Y <= 0) return;
        var view = ViewRect();
        var z = Mathf.Min(view.Size.X / b.Size.X, view.Size.Y / b.Size.Y) * 0.82f;
        _zoom = Mathf.Clamp(z, _minZoom, MaxZoom);
        _zoomAnimating = false;
        _targetZoom = _zoom;
        _pan = view.Position + view.Size / 2 - b.GetCenter() * _zoom;
        ClampPan();
        ApplyTransform();
        GD.Print($"MAP_ZOOM_NATION id={n.Id} zoom={_zoom:0.00} bounds={b}");
    }

    /// <summary>调试定位：把世界坐标放到视野中心（--center=x,y[,zoom]）。</summary>
    public void CenterOn(Vector2 world, float zoom)
    {
        if (!_initialized)
        {
            CallDeferred(nameof(CenterOn), world, zoom);
            return;
        }
        if (zoom > 0) _zoom = Mathf.Clamp(zoom, _minZoom, MaxZoom);
        _zoomAnimating = false;
        _targetZoom = _zoom;
        var view = ViewRect();
        _pan = view.GetCenter() - world * _zoom;
        ClampPan();
        ApplyTransform();
    }

    private void BuildLabels()
    {
        _cityShown = new bool[_data.Cities.Count];
        for (var i = 0; i < _data.Cities.Count; i++)
        {
            var city = _data.Cities[i];
            if (city.Kind != "都" && city.Kind != "城") continue;
            // 都名不再单独一套样式：与"城"同级（16 号、同色、同避让、同缩放时机），
            // 只靠下面的排序让它先占位，避免"大梁/新郑"孤零零地跳出来。
            var label = MakeLabel(city.Name, 16, CityNameColor);
            _labels.Add((city, label, i));
        }
        _labels.Sort((a, b) =>
        {
            var priority = (a.City.Kind == "都" ? 0 : 1).CompareTo(b.City.Kind == "都" ? 0 : 1);
            return priority != 0 ? priority : a.City.Pos.Y.CompareTo(b.City.Pos.Y);
        });
        for (var i = 0; i < _data.Cities.Count; i++)
            if (_data.Cities[i].Kind == "邑")
                _yiLabels.Add((_data.Cities[i], MakeLabel(_data.Cities[i].Name, 14, Color.FromHtml("#5c4d3a")), i));

        // 排序/文字布局只做一次；仍保持最多 120 个可见河名。
        _riversRanked = _data.RiverLabels
            .OrderByDescending(r => r.Water).ThenByDescending(r => r.Len).ToList();
        // 河名/湖名：字号 13，与网页版一致
        foreach (var river in _riversRanked)
            _riverNameLabels.Add((river, MakeLabel(river.Name, 13, RiverNameColor)));

        // 湖名
        foreach (var lake in _data.Lakes)
        {
            if (string.IsNullOrEmpty(lake.Name)) continue;
            _lakeNameLabels.Add((lake, MakeLabel(lake.Name, 13, LakeNameColor)));
        }

        // 部族名
        foreach (var tribe in _data.Tribes)
            _tribeText.Add((tribe, MakeLabel(tribe.Name, 12, new Color(0.47f, 0.26f, 0.17f, 0.85f))));
    }

    private Label MakeLabel(string text, int size, Color color)
    {
        var label = new Label
        {
            Text = text,
            MouseFilter = Control.MouseFilterEnum.Ignore,
            Visible = false,
        };
        label.AddThemeFontSizeOverride("font_size", size);
        label.AddThemeColorOverride("font_color", color);
        label.AddThemeColorOverride("font_outline_color", Paper);
        label.AddThemeConstantOverride("outline_size", 4);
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

        // 优先顺序已在加载时排好，复用碰撞缓冲。
        foreach (var (city, label, index) in _labels)
        {
            var screen = WorldToScreen(city.Pos);
            var visible = view.HasPoint(screen);
            if (city.Kind != "邑") visible &= _zoom >= 0.24f;   // 城与都同一时机出现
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
            SyncCity(city, index, visible);
        }

        var yiShown = 0;
        var showYi = _zoom >= 0.45f;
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
            SyncCity(city, index, visible);
        }

        // 湖名（跟随湖泊图层开关）；与城名同一缩放时机，避免全图时只剩几个水名孤零零飘着
        var showLakeNames = _vectors.ShowLakes && _zoom >= 0.24f;
        foreach (var (lake, label) in _lakeNameLabels)
        {
            var visible = showLakeNames && view.HasPoint(WorldToScreen(lake.Center));
            label.Visible = visible;
            if (visible && !TryPlaceCentered(label, WorldToScreen(lake.Center), placed, 3f))
                label.Visible = false;
        }

        // 河名 LOD：低缩放只显示大河名（对齐舆图.html 的 16/40/90/999 分档）
        var showCount = _zoom >= 0.6f ? _riversRanked.Count
            : _zoom >= 0.35f ? 90
            : _zoom >= 0.2f ? 40
            : _zoom >= 0.12f ? 16 : 0;
        if (!_showRiverNames) showCount = 0;
        var riverShown = 0;
        foreach (var (river, label) in _riverNameLabels)
        {
            var screen = WorldToScreen(river.Pos);
            var visible = riverShown < showCount && riverShown < 120 && view.HasPoint(screen)
                && TryPlaceCentered(label, screen, placed, 4f);
            if (label.Visible != visible) label.Visible = visible;
            if (visible) riverShown++;
        }

        // 部族：点在地图层（MapTribeLayer），名字画屏幕空间，不参与避让（对齐网页）
        foreach (var (tribe, label) in _tribeText)
        {
            var visible = _showTribes && view.HasPoint(WorldToScreen(tribe.Pos));
            label.Visible = visible;
            if (visible) label.Position = WorldToScreen(tribe.Pos) + new Vector2(7, -label.Size.Y / 2f + 1);
        }
    }

    /// <summary>城邑标点与城名同生同灭：名字没放下就不画点，避免"只有点没有名"。</summary>
    private void SyncCity(CityGeo city, int index, bool shown)
    {
        if (index < 0 || index >= _cityShown.Length || _cityShown[index] == shown) return;
        _cityShown[index] = shown;
        _cityMarkers.SetShown(index, shown);
    }

    /// <summary>居中放置一个标签；碰撞则返回 false（河名/湖名不做 8 方向候选）。</summary>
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
            var rect = new Rect2(pos, size).Grow(1);
            if (!IntersectsPlaced(placed, rect)) return pos;
        }
        return null;
    }

    private void BuildUi()
    {
        var headerBg = new ColorRect
        {
            Color = Paper,
            MouseFilter = Control.MouseFilterEnum.Ignore,
        };
        headerBg.SetAnchorsPreset(Control.LayoutPreset.TopWide);
        headerBg.OffsetBottom = 76;
        _uiLayer.AddChild(headerBg);

        var top = new PanelContainer { Theme = Theme };
        top.SetAnchorsPreset(Control.LayoutPreset.TopWide);
        top.OffsetLeft = 12;
        top.OffsetRight = -12;
        top.OffsetTop = 10;
        top.OffsetBottom = 62;

        var topRow = Ui.HBox(12);
        var title = Ui.VBox(0);
        title.AddChild(Ui.Label("战国演义 · 舆图", 21, Palette.Ink));
        title.AddChild(Ui.Muted("9101×8509 · 289 面 / 272 边 / 1040 城", 11));
        topRow.AddChild(title);
        topRow.AddChild(Ui.Spacer(0, expandX: true));

        _zoomLabel = Ui.Label("", 14, Palette.Muted);
        topRow.AddChild(_zoomLabel);
        _search = new LineEdit { PlaceholderText = "搜地名，回车定位", CustomMinimumSize = new Vector2(168, 0) };
        _search.AddThemeFontSizeOverride("font_size", 13);
        _search.TextSubmitted += OnSearchSubmit;
        topRow.AddChild(_search);
        topRow.AddChild(Ui.Button("全图", FitToScreen));
        topRow.AddChild(Ui.Button("−", () => ZoomAtCenter(1 / 1.25f)));
        topRow.AddChild(Ui.Button("+", () => ZoomAtCenter(1.25f)));
        top.AddChild(topRow);
        _uiLayer.AddChild(top);

        var side = new PanelContainer { Theme = Theme };
        side.AnchorLeft = 1;
        side.AnchorRight = 1;
        side.AnchorTop = 0;
        side.AnchorBottom = 1;
        side.OffsetLeft = -326;
        side.OffsetRight = -12;
        side.OffsetTop = 74;
        side.OffsetBottom = -12;

        var v = Ui.VBox(8);
        v.AddChild(Ui.H2("国家"));

        var head = Ui.HBox(8);
        _swatch = new ColorRect { CustomMinimumSize = new Vector2(20, 20), Color = Palette.Faint };
        _swatch.SizeFlagsVertical = Control.SizeFlags.ShrinkCenter;
        head.AddChild(_swatch);
        var names = Ui.VBox(0);
        _nationName = Ui.Label("未选择", 17, Palette.Ink);
        _nationState = Ui.Muted("点击地图上的国家", 11);
        names.AddChild(_nationName);
        names.AddChild(_nationState);
        head.AddChild(names);
        v.AddChild(head);

        _nationStats = Ui.Wrap("", 13, Palette.Muted);
        v.AddChild(_nationStats);
        _factionLabel = Ui.Wrap("", 12, Palette.Accent);
        _factionLabel.Visible = false;
        v.AddChild(_factionLabel);

        _cityBox = Ui.VBox(2);
        _cityBox.Visible = false;
        _cityTitle = Ui.Label("", 18, Palette.Accent);
        _cityMeta = Ui.Wrap("", 12, Palette.Muted);
        _cityBox.AddChild(_cityTitle);
        _cityBox.AddChild(_cityMeta);
        v.AddChild(_cityBox);

        v.AddChild(Ui.Sep());

        var listHead = Ui.HBox(8);
        listHead.AddChild(Ui.Label("国家列表", 17, Palette.Accent));
        listHead.AddChild(Ui.Spacer(0, expandX: true));
        listHead.AddChild(Ui.Button("定位", ZoomToSelected));
        v.AddChild(listHead);

        var listGrid = Ui.Grid(2, 6, 4);
        foreach (var n in _data.Nations)
        {
            var b = new Button
            {
                Text = n.Name,
                ToggleMode = true,
                ButtonGroup = _nationGroup,
                CustomMinimumSize = new Vector2(0, 28),
            };
            b.AddThemeFontSizeOverride("font_size", 13);
            b.AddThemeColorOverride("font_color", Palette.Ink);
            b.AddThemeColorOverride("font_pressed_color", Palette.Accent);
            b.AddThemeStyleboxOverride("normal",
                GameTheme.PanelStyle(new Color(n.Color, 0.16f), Palette.Border, 1, 3, 4));
            b.AddThemeStyleboxOverride("hover",
                GameTheme.PanelStyle(new Color(n.Color, 0.30f), Palette.BorderStrong, 1, 3, 4));
            b.AddThemeStyleboxOverride("pressed",
                GameTheme.PanelStyle(new Color(n.Color, 0.42f), Palette.Accent, 2, 3, 4));
            b.AddThemeStyleboxOverride("focus",
                GameTheme.PanelStyle(new Color(0, 0, 0, 0), Palette.Accent, 1, 3, 4));
            b.Pressed += () => SelectNationById(n.Id);
            _nationButtons[n.Id] = b;
            listGrid.AddChild(b);
        }
        v.AddChild(listGrid);
        v.AddChild(Ui.Sep());

        v.AddChild(Ui.H2("图层"));
        AddToggle(v, "国界", true, on => _borderMesh.Visible = on);
        AddToggle(v, "山地", true, on =>
        {
            _showMountains = on;
            if (_mountains != null) _mountains.Visible = on;
        });
        AddToggle(v, "地块界", false, on => { _vectors.ShowBlocks = on; _vectors.RefreshVisibility(); });
        AddToggle(v, "河流", true, on => { _vectors.ShowRivers = on; _vectors.RefreshVisibility(); });
        AddToggle(v, "湖泊", true, on => { _vectors.ShowLakes = on; _vectors.RefreshVisibility(); UpdateLabels(); });
        AddToggle(v, "海岸", true, on => { _vectors.ShowCoasts = on; _vectors.RefreshVisibility(); });
        AddToggle(v, "城邑", true, on => _cityMarkers.Visible = on);
        AddToggle(v, "地名", true, on => _labelLayer.Visible = on);
        AddToggle(v, "河名", true, on => { _showRiverNames = on; UpdateLabels(); });
        AddToggle(v, "部族", false, on => { _showTribes = on; _tribes.Visible = on; UpdateLabels(); });

        // 帧率上限：像游戏画质档一样给几档选择；默认不限（跟随垂直同步）
        v.AddChild(Ui.H2("性能"));
        var fpsRow = Ui.HBox(8);
        fpsRow.AddChild(Ui.Muted("帧率上限", 13));
        var fpsBox = new OptionButton();
        int[] fpsValues = [30, 60, 120, 240, 0];
        string[] fpsNames = ["30 帧", "60 帧", "120 帧", "240 帧", "不限"];
        for (var i = 0; i < fpsNames.Length; i++) fpsBox.AddItem(fpsNames[i]);
        fpsBox.Select(fpsNames.Length - 1);
        fpsBox.AddThemeFontSizeOverride("font_size", 13);
        fpsBox.ItemSelected += idx => Engine.MaxFps = idx < 0 || idx >= fpsValues.Length ? 0 : fpsValues[idx];
        fpsRow.AddChild(fpsBox);
        v.AddChild(fpsRow);

        var legend = Ui.HBox(4);
        void LegendDot(string dot, string text, Color color)
        {
            legend.AddChild(Ui.Label(dot, 11, color));
            legend.AddChild(Ui.Muted(text, 12));
        }
        LegendDot("●", "都", Color.FromHtml("#8b2e1e"));
        LegendDot("●", "城", Color.FromHtml("#6b4a2f"));
        LegendDot("●", "邑", Color.FromHtml("#7a6248"));
        v.AddChild(legend);

        v.AddChild(Ui.Sep());
        v.AddChild(Ui.H2("性能"));
        _hud = Ui.Wrap("", 12, Palette.Muted);
        v.AddChild(_hud);
        v.AddChild(Ui.Spacer(0, expandY: true));
        v.AddChild(Ui.Muted("拖拽平移 · 滚轮缩放 · 双击放大 · 点击选国/城邑\nF 全图 · Esc 取消 · B 地块界 · 最大 1.5x", 11));
        side.AddChild(Ui.Scroll(v));
        _uiLayer.AddChild(side);

        _status = Ui.Label("", 11, Palette.Muted);
        _status.SetAnchorsPreset(Control.LayoutPreset.BottomLeft);
        _status.OffsetLeft = 16;
        _status.OffsetRight = 640;
        _status.OffsetTop = -28;
        _status.OffsetBottom = -8;
        AddChild(_status);
        _status.Text = $"数据 {_data.Meta.GeneratedAt} · 源 {_data.Meta.SourceSha} · 国界段 "
                       + $"{_data.Meta.NationalSegments} / 内部 {_data.Meta.InternalSegments}"
                       + $" · 河 {_data.Rivers.Count} · 湖 {_data.Lakes.Count} · 部族 {_data.Tribes.Count}";
    }

    /// <summary>搜索：回车在重名结果之间循环定位（对齐舆图.html）。</summary>
    private void OnSearchSubmit(string text)
    {
        var kw = text.Trim();
        if (kw.Length == 0)
        {
            _hits.Clear();
            _hitIdx = -1;
            _hitKw = "";
            return;
        }
        if (kw != _hitKw)
        {
            _hitKw = kw;
            _hitIdx = -1;
            _hits.Clear();
            foreach (var c in _data.Cities)
                if (c.Name.Contains(kw)) _hits.Add(c);
            foreach (var t in _data.Tribes)
                if (t.Name.Contains(kw)) _hits.Add(t);
        }
        if (_hits.Count == 0)
        {
            _status.Text = $"无匹配：{kw}";
            return;
        }
        _hitIdx = (_hitIdx + 1) % _hits.Count;
        Vector2 pos;
        string name, kind;
        if (_hits[_hitIdx] is CityGeo city) { pos = city.Pos; name = city.Name; kind = city.Kind; }
        else { var t = (TribeGeo)_hits[_hitIdx]!; pos = t.Pos; name = t.Name; kind = "部族"; }
        FlyTo(pos);
        _status.Text = $"第 {_hitIdx + 1}/{_hits.Count}：{name} · {kind}";
    }

    /// <summary>定位到世界坐标：至少 0.5x 居中，并打一个扩散波纹。</summary>
    private void FlyTo(Vector2 world)
    {
        var view = ViewRect();
        _zoom = Mathf.Clamp(Mathf.Max(_zoom, 0.5f), _minZoom, MaxZoom);
        _zoomAnimating = false;
        _targetZoom = _zoom;
        _pan = view.GetCenter() - world * _zoom;
        ClampPan();
        ApplyTransform();
        _flashLayer.Fire(world);
    }

    private static void AddToggle(VBoxContainer parent, string text, bool on, Action<bool> changed)
    {
        var check = new CheckBox { Text = text, ButtonPressed = on };
        check.AddThemeFontSizeOverride("font_size", 14);
        check.Toggled += pressed => changed(pressed);
        parent.AddChild(check);
    }

    private void ZoomAtCenter(float factor) => SmoothZoomAt(ViewRect().GetCenter(), factor);

    /// <summary>平滑缩放：只推进目标值并更新锚点，实际缩放在 _Process 逐帧插值。</summary>
    private void SmoothZoomAt(Vector2 screen, float factor)
    {
        // 直接定位/全图后，以当前镜头为起点，不能沿用上一次动画目标。
        if (!_zoomAnimating) _targetZoom = _zoom;
        // 每次滚轮都重新锚定在光标处：动画中途的连续滚轮不会跳变
        _zoomAnchorWorld = ScreenToWorld(screen);
        _zoomAnchorScreen = screen;
        _targetZoom = Mathf.Clamp(_targetZoom * factor, _minZoom, MaxZoom);
        _zoomAnimating = Mathf.Abs(_targetZoom - _zoom) > 0.0005f;
    }

    private void ZoomAt(Vector2 screen, float factor)
    {
        var old = _zoom;
        var next = Mathf.Clamp(old * factor, _minZoom, MaxZoom);
        if (Mathf.IsEqualApprox(next, old)) return;
        var world = ScreenToWorld(screen);
        _zoom = next;
        _pan = screen - world * _zoom;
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
            _tribes.Zoom = _zoom;
            _tribes.QueueRedraw();
            _flashLayer.Zoom = _zoom;
            var t = _bench ? Time.GetTicksUsec() : 0;
            _borderMesh.SetZoom(_zoom);
            if (_bench) _borderMs += (Time.GetTicksUsec() - t) / 1000.0;
            t = _bench ? Time.GetTicksUsec() : 0;
            _cityMarkers.SetZoom(_zoom);
            if (_bench) _citiesMs += (Time.GetTicksUsec() - t) / 1000.0;
            _frame.Zoom = _zoom;
            _frame.QueueRedraw();
            _factionOutline.SetZoom(_zoom);
        }
        if (_zoomLabel != null) _zoomLabel.Text = $"{_zoom:0.00}x";
        if (_mountains != null)
        {
            var alpha = _zoom <= 1.0f ? 0.28f : Mathf.Max(0f, 0.28f * (1.4f - _zoom) / 0.4f);
            _mountains.Modulate = new Color(1, 1, 1, alpha);
            _mountains.Visible = _showMountains && alpha > 0.01f;
        }
        var labelStarted = _bench ? Time.GetTicksUsec() : 0;
        UpdateLabels();
        if (_bench) _labelsMs += (Time.GetTicksUsec() - labelStarted) / 1000.0;
        // HUD 已按 0.25 秒刷新，镜头变换不再强制重排整块性能文字。
        if (_bench) _transformMs += (Time.GetTicksUsec() - started) / 1000.0;
    }

    private Vector2 ScreenToWorld(Vector2 screen) => (screen - _pan) / _zoom;
    private Vector2 WorldToScreen(Vector2 world) => _pan + world * _zoom;

    private int SampleNation(Vector2 world)
    {
        var w = _hoverImage.GetWidth();
        var h = _hoverImage.GetHeight();
        var px = Mathf.Clamp((int)Mathf.Round(world.X / _data.Meta.Canvas.X * w), 0, w - 1);
        var py = Mathf.Clamp((int)Mathf.Round(world.Y / _data.Meta.Canvas.Y * h), 0, h - 1);
        return _hoverImage.GetPixel(px, py).R8;
    }

    /// <summary>读面号图取面 id（R = 低字节，G = 高字节）。</summary>
    private int SampleFace(Vector2 world)
    {
        var w = _faceImage.GetWidth();
        var h = _faceImage.GetHeight();
        var px = Mathf.Clamp((int)Mathf.Round(world.X / _data.Meta.Canvas.X * w), 0, w - 1);
        var py = Mathf.Clamp((int)Mathf.Round(world.Y / _data.Meta.Canvas.Y * h), 0, h - 1);
        var p = _faceImage.GetPixel(px, py);
        return (int)Mathf.Round(p.R * 255f) + (int)Mathf.Round(p.G * 255f) * 256;
    }

    private void HoverAt(Vector2 screen)
    {
        var city = FindCityAt(screen);
        if (city != null)
        {
            _hoverCity = city;
            var cid = SampleNation(city.Pos);
            if (cid != _hoverId)
            {
                _hoverId = cid;
                _fillMat.SetShaderParameter("hover_id", cid);
            }
            var cn = cid > 0 && _data.ByIndex.TryGetValue(cid, out var cstat) ? cstat : null;
            var cf = _data.FactionOfFace(SampleFace(city.Pos));
            _hoverLabel.Text = $"{city.Name} · {city.Kind}" + (cn != null ? $" · {cn.Name}" : "")
                               + (cf > 0 ? $" · {_data.Factions[cf - 1]}" : "");
            ShowHoverPanel(screen);
            return;
        }

        _hoverCity = null;
        var world = ScreenToWorld(screen);
        var id = SampleNation(world);
        if (id != _hoverId)
        {
            _hoverId = id;
            _fillMat.SetShaderParameter("hover_id", id);
        }
        if (id > 0 && _data.ByIndex.TryGetValue(id, out var n))
        {
            var nf = _data.FactionOfFace(SampleFace(world));
            _hoverLabel.Text = string.IsNullOrEmpty(n.State) ? n.Name : $"{n.Name} · {n.State}";
            if (nf > 0) _hoverLabel.Text += $"\n{_data.Factions[nf - 1]}";
            ShowHoverPanel(screen);
        }
        else
        {
            _hoverPanel.Visible = false;
        }
    }

    private void ShowHoverPanel(Vector2 screen)
    {
        _hoverPanel.Visible = true;
        _hoverPanel.ResetSize();
        var pos = screen + new Vector2(16, 16);
        pos.X = Mathf.Min(pos.X, Size.X - _hoverPanel.Size.X - 8);
        pos.Y = Mathf.Min(pos.Y, Size.Y - _hoverPanel.Size.Y - 8);
        _hoverPanel.Position = pos;
    }

    private bool CityShownAt(int index)
        => index >= 0 && index < _cityShown.Length && _cityShown[index];

    private static float CityHitRadius(string kind) => kind switch
    {
        "都" => 10f,
        "城" => 8f,
        _ => 6f,
    };

    private CityGeo? FindCityAt(Vector2 screen)
    {
        if (!_cityMarkers.Visible) return null;

        // 地名也可点：Label 本身 MouseFilter=Ignore，这里用它的屏幕矩形做命中。
        foreach (var (city, label, _) in _labels)
        {
            if (label.Visible && label.GetGlobalRect().HasPoint(screen)) return city;
        }

        CityGeo? best = null;
        var bestDist = float.MaxValue;
        for (var i = 0; i < _data.Cities.Count; i++)
        {
            if (!CityShownAt(i)) continue;
            var city = _data.Cities[i];
            var dist = WorldToScreen(city.Pos).DistanceTo(screen);
            if (dist > CityHitRadius(city.Kind) || dist >= bestDist) continue;
            best = city;
            bestDist = dist;
        }
        return best;
    }

    private void SelectAt(Vector2 screen)
    {
        var city = FindCityAt(screen);
        if (city != null)
        {
            SelectCity(city);
            return;
        }

        var nearest = _data.Cities
            .Select(c => (City: c, Dist: WorldToScreen(c.Pos).DistanceTo(screen)))
            .OrderBy(x => x.Dist)
            .First();
        GD.Print($"MAP_NEAREST city={nearest.City.Name} kind={nearest.City.Kind} "
                 + $"dist={nearest.Dist:0.0} screen={WorldToScreen(nearest.City.Pos)} zoom={_zoom:0.000}");

        var id = SampleNation(ScreenToWorld(screen));
        var stat = id > 0 && _data.ByIndex.TryGetValue(id, out var n) ? n : null;
        GD.Print($"MAP_PICK screen={screen} id={id} name={(stat?.Name ?? "<none>")}");

        // 势力选择：同国已选中时，点带势力的面切换到势力视图（对齐舆图.html 的交互）
        var fidx = _data.FactionOfFace(SampleFace(ScreenToWorld(screen)));
        var newFac = stat != null && stat.Index > 0 && _selectedId == stat.Index && fidx > 0 && _selectedFaction != fidx
            ? fidx : 0;
        ApplyNationSelection(stat, factionIdx: newFac);
    }

    private void SelectCity(CityGeo city)
    {
        var nid = SampleNation(city.Pos);
        var stat = nid > 0 && _data.ByIndex.TryGetValue(nid, out var n) ? n : null;
        ApplyNationSelection(stat, city);
        GD.Print($"MAP_PICK_CITY id={city.Id} name={city.Name} kind={city.Kind} "
                 + $"nation={(stat?.Name ?? "<none>")} pop={city.Pop:0.#}");
    }

    public void SelectNationById(string id)
    {
        var n = _data.Nations.FirstOrDefault(x => x.Id == id);
        if (n != null) ApplyNationSelection(n);
    }

    /// <summary>调试/截图用：同时选中某国下的第 n 号势力，直接看虚线边框。</summary>
    public void SelectNationFaction(string id, int faction)
    {
        var n = _data.Nations.FirstOrDefault(x => x.Id == id);
        ApplyNationSelection(n, factionIdx: faction);
    }

    public void ProbeCity(string name)
    {
        var city = _data.Cities.FirstOrDefault(x => x.Name == name);
        if (city == null)
        {
            GD.Print($"CITY_PROBE name={name} not found");
            return;
        }
        GD.Print($"CITY_PROBE name={city.Name} kind={city.Kind} world={city.Pos} "
                 + $"screen={WorldToScreen(city.Pos)} zoom={_zoom:0.000}");
    }

    private void ApplyNationSelection(NationStat? n, CityGeo? city = null, int factionIdx = 0)
    {
        _selectedId = n?.Index ?? -1;
        _fillMat.SetShaderParameter("selected_id", _selectedId);
        _borderMesh.SetHighlight(_selectedId);   // 选中国的边界加粗加深
        SetSelectedFaction(factionIdx);
        ShowNation(n);
        _selectedCity = city;
        if (city != null) ShowCity(city, n);
        else _cityBox.Visible = false;
        foreach (var (id, button) in _nationButtons)
            button.SetPressedNoSignal(n != null && id == n.Id);
    }

    private void SetSelectedFaction(int factionIdx)
    {
        _selectedFaction = factionIdx;
        _fillMat.SetShaderParameter("selected_faction", factionIdx);
        _factionOutline.Select(factionIdx);
        if (factionIdx > 0 && factionIdx <= _data.Factions.Count)
        {
            var cnt = 0;
            foreach (var v in _data.FaceFaction) if (v == factionIdx) cnt++;
            _factionLabel.Text = $"势力 {_data.Factions[factionIdx - 1]} · {cnt} 面（再点同国地块切回全国）";
            _factionLabel.Visible = true;
        }
        else
        {
            _factionLabel.Visible = false;
        }
    }

    private void ShowNation(NationStat? n)
    {
        if (n == null)
        {
            _swatch.Color = Palette.Faint;
            _nationName.Text = "未选择";
            _nationState.Text = "点击地图上的国家，或从列表选择";
            _nationStats.Text = "";
            return;
        }
        _swatch.Color = n.Color;
        _nationName.Text = n.Name;
        _nationState.Text = string.IsNullOrEmpty(n.State) ? "（国名来自 nations.json）" : n.State;
        _nationStats.Text = $"面 {n.Faces} · 面积 {n.Area:N0}（图幅单位²）\n"
                            + $"城邑 {n.Cities}（都 {n.Du} / 城 {n.Cheng} / 邑 {n.Yi}）\n"
                            + $"调色板索引 {n.Index}";
    }

    private void ShowCity(CityGeo city, NationStat? n)
    {
        _cityBox.Visible = true;
        _cityTitle.Text = city.Name;
        _cityMeta.Text = $"{city.Kind} · 人口 {city.Pop:0.#} 万\n"
                         + $"坐标 ({city.Pos.X:0}, {city.Pos.Y:0}) · {n?.Name ?? "无归属"}";
    }

    public override void _UnhandledKeyInput(InputEvent @event)
    {
        if (@event is not InputEventKey key || !key.Pressed || key.Echo) return;
        switch (key.Keycode)
        {
            case Key.F:
                FitToScreen();
                break;
            case Key.Escape:
                ApplyNationSelection(null);
                break;
            case Key.Equal:
                ZoomAtCenter(1.25f);
                break;
            case Key.Minus:
                ZoomAtCenter(0.8f);
                break;
            case Key.B:
                _vectors.ShowBlocks = !_vectors.ShowBlocks;
                _vectors.RefreshVisibility();
                break;
            default:
                return;
        }
        GetViewport().SetInputAsHandled();
    }

    private void UpdateHud()
    {
        if (_hud == null) return;
        var vram = Performance.GetMonitor(Performance.Monitor.RenderVideoMemUsed) / (1024.0 * 1024.0);
        var draws = Performance.GetMonitor(Performance.Monitor.RenderTotalDrawCallsInFrame);
        _hud.Text = $"FPS {_fps:0} · 帧 {_frameMs:0.00} ms · VRAM {vram:0} MB · Draw {draws:0}\n"
                    + $"缩放 {_zoom:0.00}x · 悬停 {_hoverId} · 城 {_hoverCity?.Name ?? "-"}\n"
                    + $"选中 {_selectedId} · 城 {_selectedCity?.Name ?? "-"}";
    }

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
        }

        // 平滑缩放：指数趋近目标值（k 与帧率无关），保持锚点世界坐标不动
        if (_zoomAnimating)
        {
            if (_dragging)   // 拖拽优先，立即终止动画避免互相覆盖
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

        // 合并同一帧的鼠标事件；高回报率鼠标不会一帧触发多次完整标签布局。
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
            // 固定逐帧轨迹，修改前后覆盖完全相同的缩放/LOD，不依赖运行快慢。
            var u = (1f - Mathf.Cos(Mathf.Tau * _benchFrame / 120f)) * 0.5f;
            _zoom = Mathf.Exp(Mathf.Lerp(Mathf.Log(_minZoom), Mathf.Log(MaxZoom), u));
            _pan = ViewRect().GetCenter() - new Vector2(4182.4f, 4577.3f) * _zoom;
            ClampPan();
            ApplyTransform();
        }
        else if (_benchName == "wheel-zoom" && _benchFrame % 8 == 0)
        {
            SmoothZoomAt(ViewRect().GetCenter(), (_benchFrame / 80) % 2 == 0 ? 1.2f : 1f / 1.2f);
        }
        if (_benchSamples.Count >= _benchSampleCount) FinishBenchStep();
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
        var avg = sorted.Average();
        var vram = Performance.GetMonitor(Performance.Monitor.RenderVideoMemUsed) / (1024.0 * 1024.0);
        var draws = Performance.GetMonitor(Performance.Monitor.RenderTotalDrawCallsInFrame);
        var p99 = sorted[Math.Min(sorted.Count - 1, (int)(sorted.Count * 0.99))];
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
        var staticMesh = _benchBorderMeshId == _borderMesh.Mesh.GetInstanceId();
        GD.Print($"BENCH_INVARIANT border_mesh_reused={staticMesh}");
        var path = ProjectSettings.GlobalizePath($"user://map_bench_{_idSize}.txt");
        System.IO.File.WriteAllText(path, string.Join("\n", _benchLines) + "\n");
        GD.Print($"BENCH_DONE {path}");
        GetTree().Quit(staticMesh ? 0 : 2);
    }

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
                    _dragging = false;              // 双击放大，不当作拖拽/点选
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
                if (mb.ButtonIndex == MouseButton.Left && _dragDistance < 6)
                    SelectAt(mb.Position);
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
}

/// <summary>定位波纹：1 秒扩散圆环，画在世界坐标（半径随缩放折算屏幕像素）。</summary>
public partial class MapFlashLayer : Node2D
{
    public float Zoom = 1;
    private Vector2? _point;
    private ulong _t0;

    public void Fire(Vector2 world)
    {
        _point = world;
        _t0 = Time.GetTicksMsec();
        SetProcess(true);
        QueueRedraw();
    }

    public override void _Process(double delta)
    {
        if (_point == null)
        {
            SetProcess(false);
            return;
        }
        if (Time.GetTicksMsec() - _t0 > 1000) _point = null;
        QueueRedraw();
    }

    public override void _Draw()
    {
        if (_point == null) return;
        var t = (Time.GetTicksMsec() - _t0) / 1000f;
        if (t >= 1f) return;
        var z = Mathf.Max(Zoom, 0.0001f);
        DrawArc(_point.Value, (10f + 30f * t) / z, 0, Mathf.Tau, 48,
            new Color(0.545f, 0.18f, 0.12f, 0.8f * (1f - t)), 2f / z, true);
    }
}

/// <summary>部族点：屏幕恒定半径的半透明圆点，名字在标签层。</summary>
public partial class MapTribeLayer : Node2D
{
    public MapData Data = null!;
    public float Zoom = 1;

    private static readonly Color TribeDot = new(0.47f, 0.26f, 0.17f, 0.75f);  // #a2543a 调暗

    public MapTribeLayer(MapData data) => Data = data;

    public override void _Draw()
    {
        var z = Mathf.Max(Zoom, 0.0001f);
        foreach (var tribe in Data.Tribes)
            DrawCircle(tribe.Pos, 3.0f / z, TribeDot);
    }
}

/// <summary>海面及描线只构建一次；缩放由描线材质折算屏幕线宽。</summary>
public partial class MapSeaLayer : Node2D
{
    public MapData Data = null!;
    public float Zoom { get; private set; } = 1;

    private static readonly Color Sea = Color.FromHtml("#b8c6cc");
    private static readonly Color SeaEdge = Color.FromHtml("#8ca0aa");
    private readonly MapGeometryCache _geometry = new();
    private bool _built;

    public override void _Ready() => Build();

    public void SetZoom(float zoom)
    {
        Zoom = Mathf.Max(zoom, MapGeometryCache.MinimumZoom);
        _geometry.SetZoom(Zoom);
        Build();
    }

    private void Build()
    {
        if (_built || Data == null) return;
        foreach (var ring in Data.Sea)
        {
            if (ring.Length < 3) continue;
            _geometry.AddPolygon(this, ring, Sea);
            _geometry.AddStroke(this, ring, SeaEdge, 0, 1.2f, closed: true);
        }
        _built = true;
    }

    public override void _Notification(int what)
    {
        if (what == NotificationPredelete) _geometry.Dispose();
    }
}

/// <summary>地块界、湖泊、河流、海岸保持式网格；逐河描边→填色的顺序不变。
/// 缩放只更新共享材质，蝌蚪尾只在 w*z=2 的阈值处切换预建网格。</summary>
public partial class MapVectorLayer : Node2D
{
    public MapData Data = null!;
    public float Zoom { get; private set; } = 1;
    public bool ShowBlocks;
    public bool ShowRivers = true;
    public bool ShowLakes = true;
    public bool ShowCoasts = true;

    private static readonly Color BlockColor = Color.FromHtml("#8a7a62");
    private static readonly Color LakeFill = Color.FromHtml("#8ec3d8");
    private static readonly Color LakeEdge = Color.FromHtml("#3e7ca6");
    private static readonly Color RiverFill = Color.FromHtml("#3e7ca6");
    private static readonly Color RiverCase = new(0.478f, 0.353f, 0.227f, 0.55f);  // rgba(122,90,58,.55)
    private static readonly Color CoastColor = Color.FromHtml("#40606f");
    private readonly MapGeometryCache _geometry = new();
    private readonly List<(float Width, Node2D Full, Node2D Tapered)> _tailLods = new();
    private Node2D _blocks = null!;
    private Node2D _lakes = null!;
    private Node2D _rivers = null!;
    private Node2D _coasts = null!;
    private bool _built;

    public override void _Ready() => Build();

    public void SetZoom(float zoom)
    {
        zoom = Mathf.Max(zoom, MapGeometryCache.MinimumZoom);
        var previous = Zoom;
        Zoom = zoom;
        _geometry.SetZoom(zoom);
        Build();
        if (previous == zoom) return;
        foreach (var lod in _tailLods)
        {
            var tapered = lod.Width * zoom >= 2.0f;
            if (tapered == (lod.Width * previous >= 2.0f)) continue;
            lod.Full.Visible = !tapered;
            lod.Tapered.Visible = tapered;
        }
    }

    /// <summary>国界插在河流之后、海岸之前：河道不再压掉国界线，
    /// 沿河国界会以"两岸各一条线、中间夹河道"的形式完整显示。</summary>
    public void AddBorderLayer(Node2D border)
    {
        Build();
        AddChild(border);
        border.ZIndex = 0;
        if (_rivers != null) MoveChild(border, _rivers.GetIndex() + 1);
    }

    public void RefreshVisibility()
    {
        Build();
        if (!_built) return;
        _blocks.Visible = ShowBlocks;
        _lakes.Visible = ShowLakes;
        _rivers.Visible = ShowRivers;
        _coasts.Visible = ShowCoasts;
    }

    private void Build()
    {
        if (_built || Data == null) return;
        _blocks = new Node2D { Name = "Blocks", Visible = ShowBlocks };
        _lakes = new Node2D { Name = "Lakes", Visible = ShowLakes };
        _rivers = new Node2D { Name = "Rivers", Visible = ShowRivers };
        _coasts = new Node2D { Name = "Coasts", Visible = ShowCoasts };
        AddChild(_blocks);
        AddChild(_lakes);
        AddChild(_rivers);
        AddChild(_coasts);

        foreach (var line in Data.BlockBorders)
            _geometry.AddStroke(_blocks, line.Points, new Color(BlockColor, 0.45f), 0, 0.9f);

        foreach (var lake in Data.Lakes)
        {
            _geometry.AddPolygon(_lakes, lake.Points, LakeFill);
            _geometry.AddStroke(_lakes, lake.Points, LakeEdge, 2.2f, 0.9f, closed: true);
        }

        foreach (var river in Data.Rivers)
        {
            var full = new Node2D();
            _rivers.AddChild(full);
            _geometry.AddStroke(full, river.Points, RiverCase, river.Width + 1.5f, 1.0f);
            _geometry.AddStroke(full, river.Points, RiverFill, river.Width, 0.8f);
            if (river.Tails == null) continue;

            var tapered = new Node2D();
            _rivers.AddChild(tapered);
            _geometry.AddStroke(tapered, river.BodyPoints, RiverCase, river.Width + 1.5f, 1.0f);
            foreach (var tail in river.Tails)
                _geometry.AddPolygon(tapered, tail.CaseRibbon, RiverCase);
            _geometry.AddStroke(tapered, river.BodyPoints, RiverFill, river.Width, 0.8f);
            foreach (var tail in river.Tails)
                _geometry.AddPolygon(tapered, tail.FillRibbon, RiverFill);

            var showTail = river.Width * Zoom >= 2.0f;
            full.Visible = !showTail;
            tapered.Visible = showTail;
            _tailLods.Add((river.Width, full, tapered));
        }

        foreach (var coast in Data.Coasts)
            _geometry.AddStroke(_coasts, coast.Points, CoastColor, 5.5f, 1.0f, coast.Closed);
        _built = true;
    }

    public override void _Notification(int what)
    {
        if (what == NotificationPredelete) _geometry.Dispose();
    }
}

/// <summary>只在建图时三角化；描线中心线和限长接头静态驻留，线宽与抗锯齿由 GPU 计算。</summary>
internal sealed class MapGeometryCache : IDisposable
{
    public const float MinimumZoom = 0.0001f;
    private const float MiterLimit = 4.0f;
    private const float Fringe = 1.0f;
    private const string StrokeShader = """
        shader_type canvas_item;
        render_mode unshaded;
        uniform float zoom = 1.0;
        uniform float world_width = 1.0;
        uniform float min_screen = 1.0;
        uniform vec4 stroke_color : source_color;
        varying float stroke_side;

        void vertex() {
            float half_world = 0.5 * max(world_width, min_screen / zoom);
            VERTEX += UV * (half_world + 1.0 / zoom - 1.0);
            stroke_side = COLOR.r * 2.0 - 1.0;
        }

        void fragment() {
            float half_screen = 0.5 * max(world_width * zoom, min_screen);
            float distance_to_center = abs(stroke_side) * (half_screen + 1.0);
            float aa = max(fwidth(stroke_side) * (half_screen + 1.0), 0.0001);
            float coverage = clamp((half_screen - distance_to_center) / aa + 0.5, 0.0, 1.0);
            COLOR = vec4(stroke_color.rgb, stroke_color.a * coverage);
        }
        """;

    private static readonly StringName ZoomParameter = "zoom";
    private readonly Dictionary<Vector2[], ArrayMesh?> _polygons = new();
    private readonly Dictionary<(Vector2[] Points, bool Closed), ArrayMesh?> _strokes = new();
    private readonly Dictionary<(float Width, float MinimumScreen, Color Color), ShaderMaterial> _materials = new();
    private Shader? _strokeShader;
    private float _zoom = 1;

    public void SetZoom(float zoom)
    {
        if (_zoom == zoom) return;
        _zoom = zoom;
        foreach (var material in _materials.Values)
            material.SetShaderParameter(ZoomParameter, zoom);
    }

    public void AddPolygon(Node2D parent, Vector2[] points, Color color)
    {
        if (points.Length < 3) return;
        if (!_polygons.TryGetValue(points, out var mesh))
        {
            var indices = Geometry2D.TriangulatePolygon(points);
            if (indices.Length > 0)
            {
                var vertices = new Vector3[points.Length];
                for (var i = 0; i < points.Length; i++)
                    vertices[i] = new Vector3(points[i].X, points[i].Y, 0);
                using var arrays = new Godot.Collections.Array();
                arrays.Resize((int)Mesh.ArrayType.Max);
                arrays[(int)Mesh.ArrayType.Vertex] = vertices;
                arrays[(int)Mesh.ArrayType.Index] = indices;
                mesh = new ArrayMesh();
                mesh.AddSurfaceFromArrays(Mesh.PrimitiveType.Triangles, arrays);
            }
            else
            {
                GD.PushWarning($"水系多边形三角化失败：{points.Length} 个顶点。");
            }
            _polygons.Add(points, mesh);
        }
        if (mesh != null)
            parent.AddChild(new MeshInstance2D { Mesh = mesh, Modulate = color });
    }

    public void AddStroke(Node2D parent, Vector2[] points, Color color, float worldWidth,
        float minimumScreen, bool closed = false)
    {
        if (points.Length < 2) return;
        var key = (points, closed);
        if (!_strokes.TryGetValue(key, out var mesh))
        {
            mesh = BuildStroke(points, closed);
            _strokes.Add(key, mesh);
        }
        if (mesh == null) return;

        var style = (worldWidth, minimumScreen, color);
        if (!_materials.TryGetValue(style, out var material))
        {
            _strokeShader ??= new Shader { Code = StrokeShader };
            material = new ShaderMaterial { Shader = _strokeShader };
            material.SetShaderParameter(ZoomParameter, _zoom);
            material.SetShaderParameter("world_width", worldWidth);
            material.SetShaderParameter("min_screen", minimumScreen);
            material.SetShaderParameter("stroke_color", color);
            _materials.Add(style, material);
        }
        // CPU 不知道着色器位移；包围盒覆盖最小合法缩放，case/fill 共用网格时取并集。
        var padding = MiterLimit * (0.5f * Mathf.Max(worldWidth, minimumScreen / MinimumZoom)
                                    + Fringe / MinimumZoom);
        mesh.CustomAabb = mesh.CustomAabb.Merge(mesh.GetAabb().Grow(padding));
        parent.AddChild(new MeshInstance2D { Mesh = mesh, Material = material });
    }

    private static ArrayMesh? BuildStroke(Vector2[] points, bool closed)
    {
        // 仅去掉零长度边；所有有效采样点原样保留，不简化长河。
        var path = new List<Vector2>(points.Length);
        foreach (var point in points)
            if (path.Count == 0 || path[^1] != point) path.Add(point);
        if (closed && path.Count > 1 && path[0] == path[^1]) path.RemoveAt(path.Count - 1);
        if (path.Count < 2) return null;

        var vertices = new List<Vector3>(path.Count * 2);
        var offsets = new List<Vector2>(path.Count * 2);
        var sides = new List<Color>(path.Count * 2);
        var indices = new List<int>(path.Count * 6);
        var incoming = new (int Left, int Right)[path.Count];
        var outgoing = new (int Left, int Right)[path.Count];

        int AddVertex(Vector2 center, Vector2 offset, bool left)
        {
            var index = vertices.Count;
            vertices.Add(new Vector3(center.X + offset.X, center.Y + offset.Y, 0));
            offsets.Add(offset);
            // 网格顶点色可能按 UNORM 打包，不能直接存 -1；shader 将 0/1 还原为 ±1。
            sides.Add(new Color(left ? 1 : 0, 0, 0, 1));
            return index;
        }

        void AddTriangle(int a, int b, int c)
        {
            indices.Add(a);
            indices.Add(b);
            indices.Add(c);
        }

        for (var i = 0; i < path.Count; i++)
        {
            var point = path[i];
            var before = i > 0 ? point - path[i - 1]
                : closed ? point - path[^1] : path[1] - point;
            var after = i + 1 < path.Count ? path[i + 1] - point
                : closed ? path[0] - point : point - path[i - 1];
            before = before.Normalized();
            after = after.Normalized();
            var n0 = new Vector2(-before.Y, before.X);
            var n1 = new Vector2(-after.Y, after.X);
            var denominator = 1.0f + n0.Dot(n1);
            if (denominator <= 0.000001f)
            {
                // 原路折返：两段各自平头结束，不能归一化零向量或生成无限尖刺。
                incoming[i] = (AddVertex(point, n0, true), AddVertex(point, -n0, false));
                outgoing[i] = (AddVertex(point, n1, true), AddVertex(point, -n1, false));
                continue;
            }

            var miter = (n0 + n1) / denominator;
            var length = miter.Length();
            if (length <= MiterLimit)
            {
                var pair = (AddVertex(point, miter, true), AddVertex(point, -miter, false));
                incoming[i] = outgoing[i] = pair;
                continue;
            }

            // 尖角外侧改斜接，内侧限长；相邻段与补角共享顶点，半透明描边不会叠缝。
            miter *= MiterLimit / length;
            if (before.Cross(after) > 0)
            {
                var inner = AddVertex(point, miter, true);
                var outerBefore = AddVertex(point, -n0, false);
                var outerAfter = AddVertex(point, -n1, false);
                incoming[i] = (inner, outerBefore);
                outgoing[i] = (inner, outerAfter);
                AddTriangle(inner, outerBefore, outerAfter);
            }
            else
            {
                var inner = AddVertex(point, -miter, false);
                var outerBefore = AddVertex(point, n0, true);
                var outerAfter = AddVertex(point, n1, true);
                incoming[i] = (outerBefore, inner);
                outgoing[i] = (outerAfter, inner);
                AddTriangle(outerBefore, inner, outerAfter);
            }
        }

        var segmentCount = closed ? path.Count : path.Count - 1;
        for (var i = 0; i < segmentCount; i++)
        {
            var a = outgoing[i];
            var b = incoming[(i + 1) % path.Count];
            AddTriangle(a.Left, a.Right, b.Right);
            AddTriangle(a.Left, b.Right, b.Left);
        }

        using var arrays = new Godot.Collections.Array();
        arrays.Resize((int)Mesh.ArrayType.Max);
        arrays[(int)Mesh.ArrayType.Vertex] = vertices.ToArray();
        arrays[(int)Mesh.ArrayType.TexUV] = offsets.ToArray();
        arrays[(int)Mesh.ArrayType.Color] = sides.ToArray();
        arrays[(int)Mesh.ArrayType.Index] = indices.ToArray();
        var mesh = new ArrayMesh();
        mesh.AddSurfaceFromArrays(Mesh.PrimitiveType.Triangles, arrays);
        mesh.CustomAabb = mesh.GetAabb();
        return mesh;
    }

    public void Dispose()
    {
        foreach (var mesh in _polygons.Values) mesh?.Dispose();
        foreach (var mesh in _strokes.Values) mesh?.Dispose();
        foreach (var material in _materials.Values) material.Dispose();
        _polygons.Clear();
        _strokes.Clear();
        _materials.Clear();
        _strokeShader?.Dispose();
        _strokeShader = null;
    }
}
