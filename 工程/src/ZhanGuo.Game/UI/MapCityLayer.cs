using Godot;
using ZhanGuo.Game.Runtime;

namespace ZhanGuo.Game.UI;

/// <summary>
/// 1040 个城邑标记合并成 1 个 MultiMesh（1 个 draw call）。
/// 都 = 朱砂圈，城/邑 = 实心点；外围有纸色光晕，避免在填色上刺眼。
/// </summary>
public partial class MapCityLayer : MultiMeshInstance2D
{
    private const float MinimumZoom = 0.0001f;
    private const string CityShader = """
        shader_type canvas_item;
        uniform float zoom = 1.0;
        uniform vec4 paper : source_color = vec4(0.95, 0.91, 0.82, 1.0);
        varying vec4 vdata;

        void vertex() {
            vdata = INSTANCE_CUSTOM;
            // r 编码：0 都 / 1 城 / 2 邑，+4 = 该城当前不显示（名字没放下）。
            // 显示与否由 CPU 按"名字是否真的出现"逐城决定，点与名永远同时出现。
            float hidden = step(3.5, vdata.r);
            VERTEX *= (1.0 - hidden) / zoom;
        }

        void fragment() {
            vec2 p = UV * 2.0 - 1.0;
            float r = length(p);
            float aa = max(fwidth(r), 0.002);
            float halo = 1.0 - smoothstep(0.95 - aa, 0.95 + aa, r);
            float mark = 1.0 - smoothstep(0.78 - aa, 0.78 + aa, r);
            float hole = 1.0 - smoothstep(0.44 - aa, 0.44 + aa, r);
            vec3 col = vdata.gba;
            float kind = vdata.r - step(3.5, vdata.r) * 4.0;

            vec4 c = vec4(0.0);
            c = mix(c, paper, halo * 0.92);
            if (kind < 0.5) {
                c = mix(c, vec4(col, 1.0), clamp(mark - hole, 0.0, 1.0));
            } else {
                c = mix(c, vec4(col, 1.0), mark);
            }
            COLOR = c;
        }
        """;

    private static readonly StringName ZoomParameter = "zoom";
    private readonly ShaderMaterial _material;
    private float _zoom = 1;
    private bool[] _shown = Array.Empty<bool>();
    private readonly List<float> _kinds = new();
    private readonly List<Color> _colors = new();
    private readonly Color _du = Color.FromHtml("#7f2b2b");
    private readonly Color _cheng = Color.FromHtml("#3f3225");
    private readonly Color _yi = Color.FromHtml("#6b5a43");

    public MapCityLayer(MapData data)
    {
        _material = new ShaderMaterial { Shader = new Shader { Code = CityShader } };
        _material.SetShaderParameter("paper", Palette.Paper);
        Material = _material;
        Texture = MakeWhiteTexture();
        TextureFilter = CanvasItem.TextureFilterEnum.Linear;

        var mesh = new MultiMesh
        {
            TransformFormat = MultiMesh.TransformFormatEnum.Transform2D,
            UseCustomData = true,
            Mesh = new QuadMesh { Size = new Vector2(1, 1) },
            InstanceCount = data.Cities.Count,
        };
        for (var i = 0; i < data.Cities.Count; i++)
        {
            var city = data.Cities[i];
            var radius = city.Kind switch { "都" => 7.5f, "城" => 5.5f, _ => 3.8f };
            var s = 2.0f * radius;
            mesh.SetInstanceTransform2D(i, new Transform2D(0, new Vector2(s, s), 0, city.Pos));

            var color = city.Kind switch
            {
                "都" => _du,
                "城" => _cheng,
                _ => _yi,
            };
            var kind = city.Kind switch { "都" => 0f, "城" => 1f, _ => 2f };
            _colors.Add(color);
            _kinds.Add(kind);
            // 初始一律不显示，等第一帧标签布局决定谁有名字。
            mesh.SetInstanceCustomData(i, new Color(kind + 4f, color.R, color.G, color.B));
        }
        _shown = new bool[data.Cities.Count];
        // 实例变换固定后，包围盒须覆盖 shader 在最小缩放下扩大的标记。
        mesh.CustomAabb = new Aabb(Vector3.Zero, new Vector3(data.Meta.Canvas.X, data.Meta.Canvas.Y, 0))
            .Grow(7.5f / MinimumZoom);
        Multimesh = mesh;
    }

    public void SetZoom(float zoom)
    {
        zoom = Mathf.Max(zoom, MinimumZoom);
        if (_zoom == zoom) return;
        _zoom = zoom;
        _material.SetShaderParameter(ZoomParameter, _zoom);
    }

    /// <summary>逐城同步"名字是否显示"：点随名走，两者永远同时出现、同时消失。</summary>
    public void SetShown(int index, bool shown)
    {
        if (index < 0 || index >= _shown.Length || _shown[index] == shown) return;
        _shown[index] = shown;
        var custom = new Color(_kinds[index] + (shown ? 0f : 4f),
            _colors[index].R, _colors[index].G, _colors[index].B);
        Multimesh.SetInstanceCustomData(index, custom);
    }

    private static Texture2D MakeWhiteTexture()
    {
        var image = Image.CreateEmpty(1, 1, false, Image.Format.Rgba8);
        image.SetPixel(0, 0, Colors.White);
        var texture = ImageTexture.CreateFromImage(image);
        image.Dispose();
        return texture;
    }
}
