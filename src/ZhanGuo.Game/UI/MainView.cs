using Godot;
using ZhanGuo.Core.Model;
using ZhanGuo.Core.Rules;
using ZhanGuo.Game.Runtime;

namespace ZhanGuo.Game.UI;

public partial class MainView : Control
{
    private static readonly string[] TabNames = { "概览", "财税", "人口", "军事", "制度", "时局", "地图" };

    private readonly GameData _data;
    private Nation _nation;
    private readonly Dictionary<string, Button> _nationButtons = new();
    private readonly List<VBoxContainer> _tabBodies = new();

    private OptionButton _nationOption = null!;
    private Label _treasuryValue = null!;
    private Label _balanceValue = null!;
    private Label _populationValue = null!;
    private Label _turnLabel = null!;
    private TabContainer _tabs = null!;
    private TextEdit _edict = null!;
    private Label _charCount = null!;
    private RichTextLabel _log = null!;
    private PanelContainer _toastPanel = null!;
    private Label _toastLabel = null!;
    private Label _status = null!;
    private bool _syncing;
    private int _toastSeq;

    public MainView(GameData data)
    {
        _data = data;
        _nation = data.State.Nations[0];
        SetAnchorsPreset(Control.LayoutPreset.FullRect);
        Theme = GameTheme.Build(GameTheme.LoadSerif());
        BuildShell();
        SelectNation(_nation.Id);
    }

    public void SelectTab(int index)
    {
        if (_tabs == null) return;
        _tabs.CurrentTab = Math.Clamp(index, 0, _tabBodies.Count - 1);
    }

    private void BuildShell()
    {
        var bg = new ColorRect
        {
            Color = Palette.Bg,
            MouseFilter = Control.MouseFilterEnum.Ignore,
        };
        bg.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        AddChild(bg);

        var margin = new MarginContainer();
        margin.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        margin.AddThemeConstantOverride("margin_left", 18);
        margin.AddThemeConstantOverride("margin_top", 16);
        margin.AddThemeConstantOverride("margin_right", 18);
        margin.AddThemeConstantOverride("margin_bottom", 12);
        AddChild(margin);

        var root = Ui.VBox(10);
        margin.AddChild(root);

        root.AddChild(BuildTopBar());

        var main = new HBoxContainer { SizeFlagsVertical = Control.SizeFlags.ExpandFill };
        main.AddThemeConstantOverride("separation", 12);
        root.AddChild(main);

        main.AddChild(BuildLeftRail());

        _tabs = new TabContainer
        {
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
        };
        main.AddChild(_tabs);
        BuildTabFrames();

        main.AddChild(BuildRightPanel());
        root.AddChild(BuildStatusBar());

        BuildToast();
        UpdateStatus();
    }

    private Control BuildTopBar()
    {
        var h = Ui.HBox(16);

        var title = Ui.VBox(0);
        title.AddChild(Ui.H1("战国演义"));
        _turnLabel = Ui.Muted("第 0 回合", 12);
        title.AddChild(_turnLabel);
        h.AddChild(title);

        h.AddChild(new VSeparator());

        var nationBox = Ui.VBox(2);
        nationBox.AddChild(Ui.Muted("国君", 12));
        _nationOption = new OptionButton { CustomMinimumSize = new Vector2(140, 36) };
        foreach (var n in _data.State.Nations) _nationOption.AddItem(n.Name);
        _nationOption.ItemSelected += OnNationPicked;
        nationBox.AddChild(_nationOption);
        h.AddChild(nationBox);

        h.AddChild(Ui.Spacer(0, expandX: true));

        var stats = Ui.HBox(26);
        stats.AddChild(MakeTopStat("国库", out _treasuryValue));
        stats.AddChild(MakeTopStat("结余", out _balanceValue));
        stats.AddChild(MakeTopStat("人口", out _populationValue));
        h.AddChild(stats);

        var panel = Ui.Panel(h);
        panel.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        return panel;
    }

    private static VBoxContainer MakeTopStat(string key, out Label value)
    {
        var v = Ui.VBox(1);
        v.AddChild(Ui.Muted(key, 12));
        value = Ui.Label("…", 18);
        v.AddChild(value);
        return v;
    }

    private Control BuildLeftRail()
    {
        var v = Ui.VBox(6);
        v.AddChild(Ui.H2("九国"));
        v.AddChild(Ui.Muted("点选切换", 12));

        var group = new ButtonGroup();
        foreach (var n in _data.State.Nations)
        {
            var b = new Button
            {
                Text = $"{n.Name}    {Fmt.Num(n.Treasury)}",
                ToggleMode = true,
                ButtonGroup = group,
                Alignment = HorizontalAlignment.Left,
                CustomMinimumSize = new Vector2(168, 38),
            };
            b.Pressed += () => SelectNation(n.Id);
            _nationButtons[n.Id] = b;
            v.AddChild(b);
        }

        v.AddChild(Ui.Spacer(0, expandY: true));
        v.AddChild(Ui.Muted("运行期只读\n编辑走 WPF 数据台", 11));

        var p = Ui.Panel(v);
        p.CustomMinimumSize = new Vector2(190, 0);
        p.SizeFlagsVertical = Control.SizeFlags.ExpandFill;
        return p;
    }

    private void BuildTabFrames()
    {
        foreach (var name in TabNames)
        {
            var body = Ui.VBox(10);
            var scroll = Ui.Scroll(body);
            scroll.Name = name;
            _tabs.AddChild(scroll);
            _tabBodies.Add(body);
        }
    }

    private Control BuildRightPanel()
    {
        var v = Ui.VBox(8);
        v.AddChild(Ui.H2("拟诏"));
        v.AddChild(Ui.Muted("M1 前只留档：不解析、不结算。", 12));

        _edict = new TextEdit
        {
            PlaceholderText = "例：今岁山东饥，着开仓赈之，遣御史监…",
            CustomMinimumSize = new Vector2(0, 190),
            WrapMode = TextEdit.LineWrappingMode.Boundary,
        };
        _edict.TextChanged += UpdateCharCount;
        v.AddChild(_edict);

        var buttons = Ui.HBox(8);
        buttons.AddChild(Ui.AccentButton("提交国策", SubmitEdict));
        buttons.AddChild(Ui.Button("清空", () => { _edict.Text = ""; UpdateCharCount(); }));
        buttons.AddChild(Ui.Spacer(0, expandX: true));
        v.AddChild(buttons);

        _charCount = Ui.Muted("0 / 2000", 12);
        _charCount.HorizontalAlignment = HorizontalAlignment.Right;
        v.AddChild(_charCount);

        v.AddChild(Ui.Sep());
        v.AddChild(Ui.H2("起居注"));

        _log = new RichTextLabel
        {
            BbcodeEnabled = true,
            CustomMinimumSize = new Vector2(0, 220),
            ScrollFollowing = true,
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
        };
        _log.AppendText("[color=#756450]第 0 回合 · 朝堂已开。[/color]\n");
        v.AddChild(_log);
        v.AddChild(Ui.Muted("输入法测试：微软拼音 / 搜狗；注意候选窗、全角标点。", 11));

        var p = Ui.Panel(v);
        p.CustomMinimumSize = new Vector2(380, 0);
        p.SizeFlagsVertical = Control.SizeFlags.ExpandFill;
        return p;
    }

    private Control BuildStatusBar()
    {
        _status = Ui.Muted("", 12);
        _status.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        var h = Ui.HBox(8);
        h.AddChild(_status);
        h.AddChild(Ui.Label("只读", 11, Palette.Accent));
        return Ui.Panel(h);
    }

    private void BuildToast()
    {
        _toastLabel = Ui.Label("", 15, Colors.White);
        _toastLabel.HorizontalAlignment = HorizontalAlignment.Center;

        _toastPanel = new PanelContainer
        {
            Visible = false,
            MouseFilter = Control.MouseFilterEnum.Ignore,
        };
        _toastPanel.AddThemeStyleboxOverride("panel", GameTheme.PanelStyle(Palette.Ink, Palette.Ink, 0, 4, 10));
        _toastPanel.AddChild(_toastLabel);
        _toastPanel.SetAnchorsPreset(Control.LayoutPreset.CenterBottom);
        _toastPanel.OffsetLeft = -230;
        _toastPanel.OffsetRight = 230;
        _toastPanel.OffsetTop = -78;
        _toastPanel.OffsetBottom = -34;
        AddChild(_toastPanel);
    }

    private void SelectNation(string id)
    {
        var nation = _data.State.Find(id) ?? _data.State.Nations.FirstOrDefault();
        if (nation == null) return;
        _nation = nation;

        _syncing = true;
        var index = _data.State.Nations.FindIndex(n => n.Id == nation.Id);
        if (index >= 0) _nationOption.Selected = index;
        _syncing = false;

        foreach (var (nid, button) in _nationButtons)
            button.SetPressedNoSignal(nid == nation.Id);

        UpdateHeader();
        RebuildTabs();
    }

    private void OnNationPicked(long index)
    {
        if (_syncing) return;
        if (index >= 0 && index < _data.State.Nations.Count)
            SelectNation(_data.State.Nations[(int)index].Id);
    }

    private void UpdateHeader()
    {
        var t = Economy.Totals(_nation);
        _treasuryValue.Text = Fmt.Num(t.Treasury);
        _balanceValue.Text = Fmt.Dec(t.Balance);
        _balanceValue.AddThemeColorOverride("font_color", t.Balance >= 0 ? Palette.Good : Palette.Bad);
        _populationValue.Text = Fmt.Pop(t.Population);
        _turnLabel.Text = $"第 {_data.State.Turn} 回合 · {Fmt.Season(_data.State.Season)} · {Fmt.Year(_data.State.Year)}";
    }

    private void UpdateStatus()
    {
        _status.Text = $"{_data.State.Nations.Count} 国 · {_data.Cities.Count} 城 · {_data.Regions.Count} 部族 · "
                       + $"{_data.Map.Faces} 面 / {_data.Map.Edges} 边 / {_data.Map.Claims} 认领 · 数据 {_data.GeneratedAt}";
    }

    private void RebuildTabs()
    {
        var current = _tabs.CurrentTab;
        foreach (var body in _tabBodies) Ui.Clear(body);

        BuildOverview(_tabBodies[0]);
        BuildTax(_tabBodies[1]);
        BuildPopulation(_tabBodies[2]);
        BuildMilitary(_tabBodies[3]);
        BuildInstitutions(_tabBodies[4]);
        BuildSituations(_tabBodies[5]);
        BuildMapPlaceholder(_tabBodies[6]);

        _tabs.CurrentTab = Math.Clamp(current, 0, _tabBodies.Count - 1);
    }

    private void BuildOverview(VBoxContainer v)
    {
        var t = Economy.Totals(_nation);
        var totalPop = _data.State.Nations.Sum(n => Economy.Totals(n).Population);

        var head = Ui.HBox(12);
        head.AddChild(Ui.H2($"{_nation.Name} · 国情"));
        head.AddChild(Ui.Muted(_nation.Id, 12));
        head.AddChild(Ui.Spacer(0, expandX: true));
        v.AddChild(head);
        v.AddChild(Ui.Sep());

        var row1 = Ui.HBox(12);
        row1.AddChild(Ui.StatCard("人口", Fmt.Pop(t.Population), $"九国合计 {Fmt.Pop(totalPop)}"));
        row1.AddChild(Ui.StatCard("总税收", Fmt.Dec(t.TotalTax), "税基 × 效率", Palette.Gold));
        row1.AddChild(Ui.StatCard("结余", Fmt.Dec(t.Balance), t.Balance >= 0 ? "盈余" : "赤字",
            t.Balance >= 0 ? Palette.Good : Palette.Bad));
        v.AddChild(row1);

        var row2 = Ui.HBox(12);
        row2.AddChild(Ui.StatCard("军费", Fmt.Dec(t.MilitaryExpense), "维护费合计"));
        row2.AddChild(Ui.StatCard("行政", Fmt.Dec(t.AdminExpense), "都/城/邑 + 人口"));
        row2.AddChild(Ui.StatCard("国库", Fmt.Num(t.Treasury), "存量", Palette.Accent));
        v.AddChild(row2);

        AddTaxSection(v, "税种", showExpenses: false);
        AddArmySection(v, compact: true);
        AddInstitutionCompact(v);
    }

    private void AddTaxSection(VBoxContainer v, string title, bool showExpenses)
    {
        v.AddChild(Ui.H2(title));
        var g = Ui.Grid(5);
        Ui.TableHeader(g, "税种", "税基", "税额", "效率", "上税");
        foreach (var tax in _nation.Taxes)
        {
            Ui.TableRow(g, new[] { false, true, true, true, true },
                tax.Name,
                Fmt.Num(Economy.TaxBase(_nation, tax)),
                Fmt.Dec(tax.Amount),
                Fmt.Pct(tax.Efficiency),
                Fmt.Dec(Economy.TaxPaid(tax)));
        }
        v.AddChild(g);

        if (!showExpenses) return;

        v.AddChild(Ui.Sep());
        v.AddChild(Ui.H2("支出"));
        var e = Ui.Grid(4);
        Ui.TableHeader(e, "项目", "类别", "金额", "事由");
        foreach (var item in _nation.Expenses)
        {
            Ui.TableRow(e, new[] { false, false, true, false },
                item.Name,
                item.Kind == ExpenseKind.Project ? "工程" : "判定修正",
                Fmt.Dec(item.Amount),
                item.Memo ?? "");
        }
        v.AddChild(e);
    }

    private void AddArmySection(VBoxContainer v, bool compact)
    {
        v.AddChild(Ui.H2("军备"));
        var g = compact ? Ui.Grid(5) : Ui.Grid(9);
        if (compact)
        {
            Ui.TableHeader(g, "部队", "兵力（万）", "训练", "战备", "维护费");
            foreach (var a in _nation.Armies)
            {
                Ui.TableRow(g, new[] { false, true, true, true, true },
                    a.Name,
                    Fmt.Num(a.Infantry + a.Elite + a.Cavalry + a.Chariots),
                    $"{a.Training:N0}%",
                    Fmt.Dec2(a.Readiness),
                    Fmt.Dec(Economy.Upkeep(a)));
            }
        }
        else
        {
            Ui.TableHeader(g, "部队", "步", "甲", "骑", "车", "训练", "战备", "补给", "维护费");
            foreach (var a in _nation.Armies)
            {
                Ui.TableRow(g, new[] { false, true, true, true, true, true, true, true, true },
                    a.Name,
                    Fmt.Num(a.Infantry), Fmt.Num(a.Elite), Fmt.Num(a.Cavalry), Fmt.Num(a.Chariots),
                    $"{a.Training:N0}%", Fmt.Dec2(a.Readiness), Fmt.Dec2(a.Supply),
                    Fmt.Dec(Economy.Upkeep(a)));
            }
        }
        v.AddChild(g);
    }

    private void AddInstitutionCompact(VBoxContainer v)
    {
        v.AddChild(Ui.H2("制度"));
        v.AddChild(Ui.Muted($"共 {_nation.Institutions.Count} 项；一局只能把 4–6 项推到头（设计 §10.4）。", 12));
        var g = Ui.Grid(4, 22, 4);
        foreach (var inst in _nation.Institutions)
        {
            g.AddChild(Ui.Label(inst.Name, 14));
            var lv = Ui.Label(Fmt.Level(inst.Level), 14, Palette.Accent);
            lv.HorizontalAlignment = HorizontalAlignment.Right;
            g.AddChild(lv);
        }
        v.AddChild(g);
    }

    private void BuildTax(VBoxContainer v)
    {
        var t = Economy.Totals(_nation);
        var head = Ui.HBox(12);
        head.AddChild(Ui.H2($"{_nation.Name} · 财税"));
        head.AddChild(Ui.Spacer(0, expandX: true));
        head.AddChild(Ui.Muted($"总税收 {Fmt.Dec(t.TotalTax)}", 13));
        v.AddChild(head);
        v.AddChild(Ui.Sep());

        AddTaxSection(v, "税种", showExpenses: true);

        v.AddChild(Ui.Sep());
        var s = Ui.HBox(24);
        s.AddChild(Ui.KeyValue("总税收", Fmt.Dec(t.TotalTax), 18));
        s.AddChild(Ui.KeyValue("军费", Fmt.Dec(t.MilitaryExpense), 18));
        s.AddChild(Ui.KeyValue("行政", Fmt.Dec(t.AdminExpense), 18));
        s.AddChild(Ui.KeyValue("结余", Fmt.Dec(t.Balance), 18, t.Balance >= 0 ? Palette.Good : Palette.Bad));
        v.AddChild(s);
    }

    private void BuildPopulation(VBoxContainer v)
    {
        var head = Ui.HBox(12);
        head.AddChild(Ui.H2($"{_nation.Name} · 人口"));
        head.AddChild(Ui.Spacer(0, expandX: true));
        var totalPop = _nation.PopulationGroups.Sum(g => Economy.Population(_nation, g));
        head.AddChild(Ui.Muted($"合计 {Fmt.Pop(totalPop)}", 13));
        v.AddChild(head);
        v.AddChild(Ui.Sep());

        var g = Ui.Grid(11);
        Ui.TableHeader(g, "人群", "都", "城", "邑", "野", "邑权重", "开发", "基数", "户口", "人口", "产值");
        foreach (var group in _nation.PopulationGroups)
        {
            Ui.TableRow(g, new[] { false, true, true, true, true, true, true, true, true, true, true },
                group.Name,
                Fmt.Num(group.Du), Fmt.Num(group.Cheng), Fmt.Num(group.Yi), Fmt.Num(group.Wild),
                Fmt.Num(group.WeightYi),
                Fmt.Dec2(group.Development), Fmt.Dec2(group.Base), Fmt.Dec2(group.Household),
                Fmt.Pop(Economy.Population(_nation, group)),
                Fmt.Num(Economy.Output(_nation, group)));
        }
        v.AddChild(g);
        v.AddChild(Ui.Muted("人口单位：千人（界面显示万人）；产值按 economy 公式逐行计算。", 11));
    }

    private void BuildMilitary(VBoxContainer v)
    {
        var head = Ui.HBox(12);
        head.AddChild(Ui.H2($"{_nation.Name} · 军事"));
        head.AddChild(Ui.Spacer(0, expandX: true));
        var upkeep = _nation.Armies.Sum(a => Economy.Upkeep(a));
        head.AddChild(Ui.Muted($"维护费合计 {Fmt.Dec(upkeep)}", 13));
        v.AddChild(head);
        v.AddChild(Ui.Sep());

        AddArmySection(v, compact: false);

        v.AddChild(Ui.Sep());
        var t = Economy.Totals(_nation);
        v.AddChild(Ui.Muted($"军费（经济口径）{Fmt.Dec(t.MilitaryExpense)}；差额由军治清明/补给系数解释。", 12));
    }

    private void BuildInstitutions(VBoxContainer v)
    {
        var head = Ui.HBox(12);
        head.AddChild(Ui.H2($"{_nation.Name} · 制度"));
        head.AddChild(Ui.Spacer(0, expandX: true));
        head.AddChild(Ui.Muted("17 项 × I–IV；改革点规则待 M4", 12));
        v.AddChild(head);
        v.AddChild(Ui.Sep());

        foreach (var inst in _nation.Institutions)
        {
            var row = Ui.HBox(12);
            var name = Ui.Label(inst.Name, 16);
            name.CustomMinimumSize = new Vector2(150, 0);
            row.AddChild(name);

            var level = Ui.Label(Fmt.Level(inst.Level), 18, Palette.Accent);
            level.CustomMinimumSize = new Vector2(60, 0);
            row.AddChild(level);

            row.AddChild(Ui.Wrap(inst.Description ?? "（原表未填）", 14, Palette.Muted));

            var rp = Ui.Label(inst.ReformPoint ?? "", 12, Palette.Faint);
            rp.CustomMinimumSize = new Vector2(110, 0);
            rp.HorizontalAlignment = HorizontalAlignment.Right;
            row.AddChild(rp);

            v.AddChild(Ui.Panel(row));
        }
    }

    private void BuildSituations(VBoxContainer v)
    {
        var head = Ui.HBox(12);
        head.AddChild(Ui.H2($"{_nation.Name} · 时局"));
        head.AddChild(Ui.Spacer(0, expandX: true));
        head.AddChild(Ui.Muted($"{_nation.Situations.Count} 条", 12));
        v.AddChild(head);
        v.AddChild(Ui.Sep());

        if (_nation.Situations.Count == 0)
        {
            v.AddChild(Ui.Muted("暂无时局条目。M2 事件发生器接入后在此呈现。", 14));
            return;
        }

        foreach (var s in _nation.Situations)
        {
            var box = Ui.VBox(4);
            box.AddChild(Ui.Label(s.Name, 17, Palette.Accent));
            box.AddChild(Ui.Wrap(s.Description ?? "", 14, Palette.Muted));
            v.AddChild(Ui.Panel(box));
        }
    }

    private void BuildMapPlaceholder(VBoxContainer v)
    {
        var head = Ui.HBox(12);
        head.AddChild(Ui.H2("舆图"));
        head.AddChild(Ui.Spacer(0, expandX: true));
        head.AddChild(Ui.Muted("G1 接入", 12));
        v.AddChild(head);
        v.AddChild(Ui.Sep());

        var stats = Ui.HBox(16);
        stats.AddChild(Ui.StatCard("面", _data.Map.Faces.ToString(), "政治地块"));
        stats.AddChild(Ui.StatCard("边", _data.Map.Edges.ToString(), "边界线"));
        stats.AddChild(Ui.StatCard("认领", _data.Map.Claims.ToString(), "地块归属"));
        stats.AddChild(Ui.StatCard("河", _data.Map.Rivers.ToString(), "河段"));
        stats.AddChild(Ui.StatCard("湖", _data.Map.Lakes.ToString(), "湖泽"));
        v.AddChild(stats);

        var box = Ui.VBox(6);
        box.AddChild(Ui.Label("地图渲染将在 G1 阶段接入", 18, Palette.Accent));
        box.AddChild(Ui.Wrap(
            "数据已经同步到 res://data/map/。G1 的做法：把 289 个面烘成 ID 贴图 + 调色板，" +
            "改归属只换调色板；城邑与地名做覆盖层。不逐帧重算面，避免重演 35 号文档的性能坑。",
            14, Palette.Muted));
        v.AddChild(Ui.Panel(box, card: true));
    }

    private void UpdateCharCount()
    {
        var n = _edict.Text.Length;
        _charCount.Text = $"{n} / 2000";
        _charCount.AddThemeColorOverride("font_color", n > 2000 ? Palette.Bad : Palette.Muted);
    }

    private void SubmitEdict()
    {
        var text = _edict.Text.Trim();
        if (text.Length == 0)
        {
            ShowToast("先写点国策再提交。");
            return;
        }

        var safe = text.Replace("[", "[lb]");
        _log.AppendText($"[color=#8b2e2e]拟诏留档（未解析）[/color]\n{safe}\n\n");
        ShowToast("已留档；M1 尚未接入结算。");
    }

    private async void ShowToast(string message)
    {
        var seq = ++_toastSeq;
        _toastLabel.Text = message;
        _toastPanel.Visible = true;
        _toastPanel.Modulate = Colors.White;

        await ToSignal(GetTree().CreateTimer(2.2), SceneTreeTimer.SignalName.Timeout);
        if (seq != _toastSeq) return;

        var tween = CreateTween();
        tween.TweenProperty(_toastPanel, "modulate:a", 0.0, 0.3);
        await ToSignal(tween, Tween.SignalName.Finished);
        if (seq == _toastSeq) _toastPanel.Visible = false;
    }
}
