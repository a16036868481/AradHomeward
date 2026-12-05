// Copyright (c) 2026 eirros. All rights reserved.
// Custom contributions; see the project LICENSE.txt and retained third-party notices.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace Dnf60Desktop
{
    internal sealed partial class AdminPanel
    {
        private async Task BuildRewards()
        {
            var settings=J.O(await Get("/api/schedules"));var registration=J.O(await Get("/api/rewards/registration"));var scroll=AdminUi.Scroll();var p=new FormSheet();var r=new FormSheet();var m=new FormSheet();
            p.Switch("pointsEnabled",TrainerLanguage.T("启用在线泡点"),J.B(settings,"pointsEnabled"));p.Number("pointsAmount","每次点券",0,2147483647,AdminUi.Dec(settings,"pointsAmount"),0);p.Number("pointsIntervalMinutes","间隔（分钟）",1,1440,AdminUi.Dec(settings,"pointsIntervalMinutes"),0);
            r.Switch("enabled",TrainerLanguage.T("启用初始奖励"),J.B(registration,"enabled"));r.Number("cera","新账号初始点券",0,2147483647,AdminUi.Dec(registration,"cera"),0);r.Number("gold","首角色金币",0,2147483647,AdminUi.Dec(registration,"gold"),0);r.Number("revivalCoins","首角色复活币",0,2147483647,AdminUi.Dec(registration,"revivalCoins"),0);r.Number("winPoints","首角色胜点",0,2147483647,AdminUi.Dec(registration,"winPoints"),0);
            m.Switch("mailEnabled",TrainerLanguage.T("启用定时邮件"),J.B(settings,"mailEnabled"));m.TextField("mailSender",TrainerLanguage.T("发件人"),J.S(settings,"mailSender"),64,false);m.TextField("mailSubject",TrainerLanguage.T("邮件主题"),J.S(settings,"mailSubject"),200,false);m.TextField("mailBody",TrainerLanguage.T("邮件正文"),J.S(settings,"mailBody"),4000,true);m.Number("mailItem","物品编号",0,2147483647,AdminUi.Dec(settings,"mailItem"),0);m.Number("mailCount","物品数量",0,9999,AdminUi.Dec(settings,"mailCount"),0);m.Number("mailEnhance","强化等级",0,31,AdminUi.Dec(settings,"mailEnhance"),0);m.Number("mailIntervalMinutes","间隔（分钟）",1,1440,AdminUi.Dec(settings,"mailIntervalMinutes"),0);
            isDirty=()=>p.Dirty||r.Dirty||m.Dirty;
            Func<FormSheet,string,Task> save=async(form,path)=>{await Post(path,form.Values());form.Accept();};
            AdminUi.Stack(scroll,AdminUi.Note(TrainerLanguage.T("在线泡点 · 同账号多个在线角色只领取一次，离线暂停累计。当前在线账号：")+J.S(settings,"onlineAccounts")),p,AdminUi.Bar(Button("保存泡点设置",async()=>await save(p,"/api/schedules/points"),true)),AdminUi.Note(TrainerLanguage.T("新账号初始奖励 · 仅影响保存后新注册的账号，已有账号不补发；首个角色奖励不能删号重领。")),r,AdminUi.Bar(Button("保存初始奖励",async()=>await save(r,"/api/rewards/registration"),true)),AdminUi.Note(TrainerLanguage.T("定时邮件 · 只发给当前在线真人角色，离线不补发。三组设置分别保存。")),m,AdminUi.Bar(Button("选择奖励物品",async()=>{var i=await PickItem();if(i!=null)m.Set("mailItem",J.N(i,"id"));},false),Button("保存定时邮件",async()=>await save(m,"/api/schedules/mail"),true)));content.Controls.Add(scroll);
        }
        private async Task BuildEvents()
        {
            var activities = ActivityEffect.Common.Select(activity => new Choice(activity.Id, activity.Name))
                .Concat(new[] { new Choice(0, "按活动编号配置…") });
            var grid = AdminUi.Grid("活动列表", "活动", "配置效果", "开始时间", "结束时间");
            grid.Columns[0].Width = 190;
            grid.Columns[1].Width = 250;
            var records = new Dictionary<int,Dictionary<string,object>>();
            Action renderList = () =>
            {
                grid.Rows.Clear();
                foreach (var entry in records.OrderBy(record => record.Key))
                {
                    var activity = ActivityEffect.For(entry.Key);
                    var record = entry.Value;
                    int row = grid.Rows.Add(activity.Title, activity.Summary(J.N(record, "parameter1")),
                        AdminUi.Time(record["start_time"]), AdminUi.Time(record["end_time"]));
                    grid.Rows[row].Tag = entry.Key;
                }
                grid.ClearSelection();
            };
            Func<Task> reload = async () =>
            {
                var rows = J.Rows(await Get("/api/events"));
                records.Clear();
                foreach (var row in rows) records[J.N(row, "event_type")] = row;
                renderList();
            };
            await reload();

            var form = new FormSheet();
            var common = form.ChoiceField("common", "常用活动", activities, 1);
            var eventId = form.Number("eventId", "活动编号（可自定义）", 1, 65535, 1, 0);
            var preset = form.ChoiceField("effect", "活动效果", new Choice[0], 0);
            var multiplier = form.Number("effectMultiplier", "自定义倍率（倍）", 0, UInt16.MaxValue, 1, 2);
            var percentage = form.Number("effectPercentage", "自定义百分比（%）", 0, UInt16.MaxValue, 0, 2);
            foreach (string key in new[] { "start", "end" })
            {
                var date = new DateTimePicker { Format=DateTimePickerFormat.Custom, CustomFormat="yyyy-MM-dd HH:mm:ss", ShowCheckBox=true, Checked=false, Width=260 };
                form.Add(key, key == "start" ? "开始时间（不勾选为不限）" : "结束时间（当前版本请留空）", date);
            }

            var effect = ActivityEffect.For(1);
            int storedSetting = ActivityEffect.DefaultSetting, storedSecondSetting = 0;
            bool bindingEvent = false;
            var preview = AdminUi.Note("");
            Button enableButton = null, disableButton = null;
            Func<NumericUpDown> customAmount = () => effect.UsesMultiplier ? multiplier : percentage;
            Func<int?> selectedEffect = () =>
            {
                if (!effect.HasOptions) return effect.DefaultValue;
                var choice = preset.SelectedItem as Choice;
                if (choice == null) return null;
                return choice.Id == ActivityEffect.CustomOption ? effect.ValueFromAmount(customAmount().Value) : choice.Id;
            };
            Action<int?> loadOptions = selection =>
            {
                preset.BeginUpdate();
                try
                {
                    preset.Items.Clear();
                    foreach (int value in effect.Presets)
                        preset.Items.Add(new Choice(value, effect.OptionCaption(value)));
                    if (effect.HasOptions)
                        preset.Items.Add(new Choice(ActivityEffect.CustomOption, effect.UsesMultiplier ? "自定义倍率…" : "自定义百分比…"));
                    if (selection.HasValue) form.Set("effect", selection.Value);
                }
                finally { preset.EndUpdate(); }
            };
            Action updateEditor = () =>
            {
                var choice = common.SelectedItem as Choice;
                var selectedOption = preset.SelectedItem as Choice;
                bool custom = selectedOption != null && selectedOption.Id == ActivityEffect.CustomOption;
                form.SuspendLayout();
                form.SetFieldVisible("eventId", choice != null && choice.Id == 0);
                form.SetFieldVisible("effect", effect.HasOptions);
                form.SetFieldVisible("effectMultiplier", custom && effect.UsesMultiplier);
                form.SetFieldVisible("effectPercentage", custom && !effect.UsesMultiplier);
                form.SetFieldCaption("end", effect.Id == ActivityEffect.KagonExchange
                    ? "结束时间（不勾选为不限）" : "结束时间（当前版本请留空）");
                form.ResumeLayout(true);
                var value = selectedEffect();
                preview.Text = effect.Describe(value);
                enableButton.Enabled = effect.CanEnable && value.HasValue;
                disableButton.Enabled = records.ContainsKey(effect.Id);
            };
            Action<int,bool> selectEvent = (id, syncChoice) =>
            {
                effect = ActivityEffect.For(id);
                bindingEvent = true;
                try
                {
                    eventId.Value = id;
                    if (syncChoice) form.Set("common", ActivityEffect.Common.Any(activity => activity.Id == id) ? id : 0);
                    Dictionary<string,object> saved;
                    records.TryGetValue(id, out saved);
                    storedSetting = saved == null ? ActivityEffect.DefaultSetting : J.N(saved, "parameter1");
                    storedSecondSetting = saved == null ? 0 : J.N(saved, "parameter2");
                    int value = effect.EffectiveValue(storedSetting);
                    bool valid = effect.IsValid(value);
                    if (effect.HasOptions)
                    {
                        var amount = customAmount();
                        amount.Minimum = effect.DisplayAmount(0);
                        amount.Maximum = effect.DisplayAmount(effect.Maximum);
                        amount.DecimalPlaces = effect.DecimalPlaces;
                        amount.Increment = effect.DecimalPlaces == 0 ? 1m : 0.01m;
                        amount.Value = effect.DisplayAmount(valid ? value : effect.DefaultValue);
                    }
                    loadOptions(valid && effect.HasOptions
                        ? (int?)(effect.Presets.Contains(value) ? value : ActivityEffect.CustomOption)
                        : null);
                    foreach (string key in new[] { "start", "end" })
                    {
                        long seconds = saved == null ? 0 : Convert.ToInt64(saved[key + "_time"], CultureInfo.InvariantCulture);
                        var date = (DateTimePicker)form.Fields[key];
                        date.Value = seconds == 0 ? DateTime.Now : new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc).AddSeconds(seconds).ToLocalTime();
                        date.Checked = seconds != 0;
                    }
                }
                finally { bindingEvent = false; }
                updateEditor();
                form.Accept();
            };

            Func<bool,Task> save = async enabled =>
            {
                int id = effect.Id;
                var value = selectedEffect();
                if (enabled && (!effect.CanEnable || !value.HasValue)) return;
                if (!enabled && !Confirm(TrainerLanguage.F("关闭活动「{0}」？", effect.Title))) return;
                var payload = J.D("eventId", id, "enabled", enabled);
                if (enabled)
                {
                    payload["parameter1"] = effect.ValueForSave(storedSetting, value.Value);
                    payload["parameter2"] = storedSecondSetting;
                    payload["start"] = form.Value("start");
                    payload["end"] = form.Value("end");
                }
                await Post("/api/events/set", payload);
                await reload();
                selectEvent(id, false);
            };
            enableButton = Button("保存并开启活动", () => save(true), true);
            disableButton = Button("关闭此活动", () => save(false), false);
            common.SelectedIndexChanged += (s,e) =>
            {
                var choice = common.SelectedItem as Choice;
                if (bindingEvent || choice == null) return;
                if (choice.Id == 0 || choice.Id == effect.Id) updateEditor();
                else selectEvent(choice.Id, false);
            };
            eventId.ValueChanged += (s,e) => { if (!bindingEvent) selectEvent((int)eventId.Value, false); };
            preset.SelectedIndexChanged += (s,e) => { if (!bindingEvent) updateEditor(); };
            multiplier.ValueChanged += (s,e) => { if (!bindingEvent) updateEditor(); };
            percentage.ValueChanged += (s,e) => { if (!bindingEvent) updateEditor(); };
            grid.CellClick += (s,e) => { if (e.RowIndex >= 0) selectEvent((int)grid.Rows[e.RowIndex].Tag, true); };
            TrainerDisplay.FollowLanguage(form, () =>
            {
                var choice = preset.SelectedItem as Choice;
                bindingEvent = true;
                try { loadOptions(choice == null ? (int?)null : choice.Id); }
                finally { bindingEvent = false; }
                renderList();
                updateEditor();
            });
            var bottom = new Panel { Dock=DockStyle.Bottom, Height=350, AutoScroll=true };
            AdminUi.Stack(bottom, form, preview, AdminUi.Bar(enableButton, disableButton));
            content.Controls.Add(grid);
            content.Controls.Add(bottom);
            selectEvent(1, true);
            isDirty = () => form.Dirty;
        }
        private async Task BuildDifficulty()
        {
            var d=J.O(await Get("/api/monsters/difficulty"));var f=new FormSheet();f.ChoiceField("mode",TrainerLanguage.T("新副本的怪物模式"),new[]{new Choice(0,"新版简单 · 当前怪物配置"),new Choice(1,"老版高难 · 原包战斗与机制")},J.S(d,"mode")=="legacy"?1:0);var scroll=AdminUi.Scroll();isDirty=()=>f.Dirty;AdminUi.Stack(scroll,AdminUi.Note(TrainerLanguage.T("对新进入的副本生效；进行中的副本沿用进入时的模式。老版高难需要队员使用配套资源。当前版本：")+J.S(d,"revision")),f,AdminUi.Bar(Button("保存怪物难度",async()=>{await Post("/api/monsters/difficulty",J.D("mode",Convert.ToInt32(f.Value("mode"))==1?"legacy":"simple","revision",J.N(d,"revision")));await LoadPage(11);},true)));content.Controls.Add(scroll);
        }
        private async Task BuildConfigs()
        {
            var catalog=J.O(await Get("/api/config/catalog"));var tabs=new ModernTabs();var quickTab=new TabPage("常用设置") {BackColor=Theme.Bg};var iniTab=new TabPage("全部参数") {BackColor=Theme.Bg};var tableTab=new TabPage("摆摊区域、商品与位置表") {BackColor=Theme.Bg};tabs.TabPages.Add(quickTab);tabs.TabPages.Add(iniTab);tabs.TabPages.Add(tableTab);content.Controls.Add(tabs);
            var merchantsTab=new TabPage("商人位置查询") {BackColor=Theme.Bg};tabs.TabPages.Add(merchantsTab);
            // Optional merchant controls load on entry. A busy/offline market
            // must not prevent players from opening the existing config tabs.
            bool merchantsReady=false;merchantsTab.Enter+=async(s,e)=>{if(merchantsReady)return;await Run(async()=>{await BuildMerchantDirectory(merchantsTab);merchantsReady=true;},TrainerLanguage.T("正在查询商人位置…"));};
            var data=new Dictionary<string,List<Dictionary<string,object>>>();foreach(string file in new[]{"features.ini","ai_companions.ini","fake_market.ini"})data[file]=J.Rows(J.O(await Get("/api/config/ini?file="+file))["entries"]);
            var quick=new FormSheet();var quickSpecs=new Dictionary<string,List<string[]>>();
            string[][] switches={new[]{"master","功能总开关","features.ini","features","Enabled"},new[]{"companions","组队与街道假人","ai_companions.ini","companions","Enabled","features.ini","companions","Enabled"},new[]{"pvp","假人决斗","ai_companions.ini","pvp","Enabled","features.ini","pvp","Enabled"},new[]{"pvpApc","决斗 APC 替换","ai_companions.ini","pvp","ApcReplacementEnabled"},new[]{"scammer","骗子活动","fake_market.ini","scammer_event","Enabled","features.ini","market","ScammerEvent"}};
            foreach(var spec in switches){var targets=new List<string[]>();for(int i=2;i<spec.Length;i+=3)targets.Add(new[]{spec[i],spec[i+1],spec[i+2]});quickSpecs[spec[0]]=targets;bool enabled=targets.All(t=>ConfigValue(data[t[0]],t[1],t[2])=="1");quick.Switch(spec[0],spec[1],enabled);}
            string[][] numbers={
                new[]{"town","城镇每区域假人数","ai_companions.ini","companions","TownBotsPerArea","7","25"},
                new[]{"entrance","副本入口假人数","ai_companions.ini","companions","EntranceBotsPerArea","7","25"},
                new[]{"marketBots","每张地图摆摊假人数","fake_market.ini","market","BotsPerRegion","0","20","4"},
                new[]{"hp","决斗假人生命（%）","ai_companions.ini","pvp","BotHpPercent","5","100"},
                new[]{"damage","玩家对假人伤害倍率（%）","ai_companions.ini","pvp","HumanDamagePercent","1","1000","100"},
                new[]{"crowd","骗子活动围观人数","fake_market.ini","scammer_event","CrowdCount","6","48"},
            };
            foreach(var spec in numbers)
            {
                quickSpecs[spec[0]]=new List<string[]>{new[]{spec[2],spec[3],spec[4]}};
                string fallback=spec.Length==8?spec[7]:"0";
                decimal value;
                if(!Decimal.TryParse(ConfigValue(data[spec[2]],spec[3],spec[4],fallback),
                    NumberStyles.Any,CultureInfo.InvariantCulture,out value))
                    value=Decimal.Parse(fallback,CultureInfo.InvariantCulture);
                quick.Number(spec[0],spec[1],Decimal.Parse(spec[5]),Decimal.Parse(spec[6]),value,0);
            }
            var scroll=AdminUi.Scroll();
            var marketNote=AdminUi.Note(TrainerLanguage.T("每张有常驻摊位的地图按填写的总人数生成，包含材料、药剂和晶体摊。填 0 关闭常驻摊位，拍卖供货照常运行。"));
            var reloadNote=AdminUi.Note(TrainerLanguage.T("保存后服务端会重建摊位或假人，已组队的假人可能短暂离队。"));
            AdminUi.Stack(scroll,marketNote,reloadNote,quick,AdminUi.Bar(Button("保存常用设置",async()=>{var groups=new Dictionary<string,List<Dictionary<string,object>>>();foreach(var change in quick.Changes())foreach(var t in quickSpecs[change.Key]){if(!groups.ContainsKey(t[0]))groups[t[0]]=new List<Dictionary<string,object>>();groups[t[0]].Add(J.D("section",t[1],"key",t[2],"value",change.Value is bool?((bool)change.Value?"1":"0"):Convert.ToString(change.Value,CultureInfo.InvariantCulture)));}foreach(var g in groups)await Post("/api/config/ini",J.D("file",g.Key,"changes",g.Value));quick.Accept();},true)));quickTab.Controls.Add(scroll);
            var files=Theme.Combo("配置分组",290);var groupsData=J.Rows(catalog["groups"]);for(int i=0;i<groupsData.Count;i++)files.Items.Add(new Choice(i,J.S(groupsData[i],"title")));var filter=Theme.TextBox("搜索参数或说明","");filter.Width=190;var changedOnly=new CheckBox {Text=TrainerLanguage.T("只看修改"),AutoSize=true};var ini=Theme.Grid("玩法参数");ini.RowTemplate.Height=42;Theme.TextColumn(ini,"section",TrainerLanguage.T("分组"),110,false,false);Theme.TextColumn(ini,"key",TrainerLanguage.T("原始字段"),185,false,false);Theme.TextColumn(ini,"value",TrainerLanguage.T("设置值"),145,false,true);Theme.TextColumn(ini,"note",TrainerLanguage.T("说明"),230,true,false);int fileIndex=-1;bool loadingFile=false;
            Func<bool> iniDirty=()=>ini.Rows.Cast<DataGridViewRow>().Any(row=>ConfigEdited(row));
            Action applyFilter=()=>{ini.CurrentCell=null;foreach(DataGridViewRow row in ini.Rows){var e=J.O(row.Tag);string value=J.S(e,"section")+" "+J.S(e,"key")+" "+J.S(e,"note")+" "+TrainerLanguage.Content(J.S(e,"note"));row.Visible=(!changedOnly.Checked||ConfigEdited(row))&&(String.IsNullOrEmpty(filter.Text)||value.IndexOf(filter.Text,StringComparison.OrdinalIgnoreCase)>=0);}};
            filter.TextChanged+=(s,e)=>applyFilter();changedOnly.CheckedChanged+=(s,e)=>applyFilter();
            Func<int,Task> loadIni=async index=>
            {
                string file=J.S(groupsData[index],"file");
                var config=J.O(await Get("/api/config/ini?file="+Uri.EscapeDataString(file)));
                ini.Rows.Clear();
                foreach(var entry in J.Rows(config["entries"]))
                {
                    string section=J.S(entry,"section"), key=J.S(entry,"key"), value=J.S(entry,"value");
                    string note=J.S(entry,"note");
                    if(file=="fake_market.ini" && section=="market" && key=="BotsPerRegion")
                        note=TrainerLanguage.T("每张地图的常驻假人摊位数量为 0～20，包含材料、药剂及晶体摊。设为 0 关闭。");
                    bool locked=J.B(entry,"locked");
                    var row=ini.Rows[ini.Rows.Add(section,key,value,note+(locked?" [原包锁定]":""))];
                    row.Tag=entry;
                    if(J.S(entry,"type")=="switch")
                    {
                        var cell=new DataGridViewCheckBoxCell {TrueValue="1",FalseValue="0",ValueType=typeof(string)};
                        row.Cells["value"]=cell;
                        cell.Value=value;
                    }
                    row.Cells["value"].ReadOnly=locked;
                }
                fileIndex=index;
                applyFilter();
            };
            files.SelectedIndexChanged+=async(s,e)=>{if(loadingFile||files.SelectedIndex<0||files.SelectedIndex==fileIndex)return;int next=files.SelectedIndex;if(iniDirty()&&!Confirm(TrainerLanguage.T("此配置组有未保存修改，是否放弃并切换？"))){loadingFile=true;files.SelectedIndex=fileIndex;loadingFile=false;return;}await Run(()=>loadIni(next),TrainerLanguage.T("正在读取配置…"));};
            iniTab.Controls.Add(ini);iniTab.Controls.Add(AdminUi.Bar(files,filter,changedOnly,Button("保存本组修改",async()=>{ini.EndEdit();if(fileIndex<0)return;var changes=ini.Rows.Cast<DataGridViewRow>().Where(ConfigEdited).Select(row=>{var e=J.O(row.Tag);return J.D("section",J.S(e,"section"),"key",J.S(e,"key"),"value",Convert.ToString(row.Cells["value"].Value,CultureInfo.InvariantCulture));}).ToArray();if(changes.Length==0){status(TrainerLanguage.T("本组没有未保存修改。"),false);return;}await Post("/api/config/ini",J.D("file",J.S(groupsData[fileIndex],"file"),"changes",changes));await loadIni(fileIndex);},true)));
            loadingFile=true;files.SelectedIndex=0;loadingFile=false;await loadIni(0);
            var tableFiles=Theme.Combo("摆摊数据表",350);foreach(object name in AdminUi.Array(catalog["tables"]))tableFiles.Items.Add(Convert.ToString(name));tableFiles.SelectedIndex=0;var tableText=AdminUi.ReadText("");tableText.ReadOnly=false;tableText.AcceptsTab=true;tableText.Font=new Font("Consolas",10);string loadedTable=null,originalText="";
            Func<Task> loadTable=async()=>{if(tableText.Text!=originalText&&!Confirm(TrainerLanguage.T("表格有未保存修改，是否放弃？")))return;string name=Convert.ToString(tableFiles.SelectedItem);var d=J.O(await Get("/api/config/table?file="+Uri.EscapeDataString(name)));loadedTable=name;originalText=J.S(d,"text");tableText.Text=originalText;};
            tableTab.Controls.Add(tableText);tableTab.Controls.Add(AdminUi.Bar(tableFiles,Button("打开表格",loadTable,false),Button("保存表格",async()=>{if(loadedTable==null)throw new InvalidOperationException(TrainerLanguage.T("请先打开表格。"));if(!Confirm(TrainerLanguage.T("保存 ")+loadedTable+TrainerLanguage.T(" 并重建对应摆摊假人？")))return;await Post("/api/config/table",J.D("file",loadedTable,"text",tableText.Text));originalText=tableText.Text;},true)));
            isDirty=()=>quick.Dirty||iniDirty()||tableText.Text!=originalText;
        }
        private static string ConfigValue(List<Dictionary<string,object>> entries,string section,string key,string fallback="0"){var e=entries.FirstOrDefault(x=>J.S(x,"section")==section&&J.S(x,"key")==key);return e==null?fallback:J.S(e,"value");}
        private async Task BuildMerchantDirectory(TabPage tab)
        {
            var search=Theme.TextBox("搜索商品、编号、商人或地图","");search.Width=260;
            var category=Theme.Combo("商人分类",170);category.Items.Add(new Choice(0,"全部分类"));
            string[] keys={"","potion","bead","material","cube","puppet","special"};
            string[] names={"药剂投掷","附魔宝珠","地区材料","晶体材料","人偶","特殊补给"};
            for(int i=0;i<names.Length;i++)category.Items.Add(new Choice(i+1,names[i]));category.SelectedIndex=0;
            var preferences=J.O(await Get("/api/market/visibility"));var selected=AdminUi.Array(preferences["categories"]).Select(Convert.ToString).ToArray();
            var visible=new List<CheckBox>();for(int i=0;i<names.Length;i++)visible.Add(new CheckBox {Text=TrainerLanguage.T(names[i]),Tag=keys[i+1],Checked=selected.Contains(keys[i+1]),AutoSize=true,Margin=new Padding(5,9,8,0)});
            var visibility=AdminUi.Bar(visible.Cast<Control>().Concat(new[]{Button("应用商人显示",async()=>{await Post("/api/market/visibility",J.D("categories",visible.Where(c=>c.Checked).Select(c=>Convert.ToString(c.Tag)).ToArray()));status(TrainerLanguage.T("商人显示已保存，仅调整本机画面；约 2 秒后生效。"),false);},true)}).ToArray());
            var grid=AdminUi.Grid("商人及其位置","商人","分类","所在地图","坐标","出售商品");
            grid.ReadOnly=true;grid.MultiSelect=false;int generation=0;
            var note=AdminUi.Note("查询当前服务的常驻假人摊位，支持按商品名称或编号查找。重建摊位后请刷新；未启动服务时没有在售摊位。双击查看该摊商品。");
            Func<Task> reload=async()=>{
                int version=++generation;
                var data=J.O(await Get("/api/market/directory?q="+Uri.EscapeDataString(search.Text.Trim())+"&category="+keys[category.SelectedIndex]));
                if(version!=generation||tab.IsDisposed)return;grid.Rows.Clear();
                foreach(var merchant in J.Rows(data["items"])){
                    var goods=J.Rows(merchant["goods"]);
                    int index=grid.Rows.Add(J.S(merchant,"name"),J.S(merchant,"title")==""?J.S(merchant,"categoryText"):J.S(merchant,"title"),J.S(merchant,"location"),J.S(merchant,"x")+", "+J.S(merchant,"y"),String.Join("、",goods.Select(g=>J.S(g,"name")).ToArray()));
                    grid.Rows[index].Tag=merchant;
                }
                note.Text=TrainerLanguage.F("当前查询找到 {0} 个常驻摊位。双击可看全部商品、库存和价格；按商品名称或编号也能搜索。",J.N(data,"total"));
            };
            grid.CellDoubleClick+=(s,e)=>{if(e.RowIndex<0)return;var merchant=J.O(grid.Rows[e.RowIndex].Tag);AdminUi.Dialog(this,TrainerLanguage.T("摊位商品"),J.S(merchant,"location")+" ("+J.S(merchant,"x")+", "+J.S(merchant,"y")+")\r\n\r\n"+String.Join("\r\n",J.Rows(merchant["goods"]).Select(g=>J.S(g,"id")+"  "+J.S(g,"name")+"  ×"+J.S(g,"count")+"  "+J.S(g,"price")+TrainerLanguage.T(" 金币")).ToArray()));};
            await reload();
            tab.Controls.Add(grid);tab.Controls.Add(note);tab.Controls.Add(AdminUi.Bar(search,category,Button("查询商人",reload,true)));tab.Controls.Add(visibility);
            // TabPage.Enter also fires when an action re-enables its child
            // controls. Querying there re-enters Run while focus is restored
            // and can freeze the Forms message loop after the first save.
            // Initial load, Query Merchants and Refresh Page already reload.
            await Task.FromResult(0);
        }
        private static bool ConfigEdited(DataGridViewRow row){var e=J.O(row.Tag);return !J.B(e,"locked")&&Convert.ToString(row.Cells["value"].Value,CultureInfo.InvariantCulture)!=J.S(e,"value");}
        private async Task BuildBackups()
        {
            var names=AdminUi.Array(await Get("/api/backups")).Select(Convert.ToString).ToArray();var grid=AdminUi.Grid("存档备份列表","完整数据库备份");foreach(var name in names)grid.Rows.Add(name);grid.MultiSelect=false;var description=AdminUi.Note(TrainerLanguage.T("创建完整存档副本，可导出保存，也可恢复单个角色或整个存档。\n恢复前先停止游戏服务并等待至少 10 秒，修改器保持打开。恢复前会自动保存安全备份。"));
            Func<string> chosen=()=>{if(grid.SelectedRows.Count!=1)throw new InvalidOperationException(TrainerLanguage.T("请选择一份备份。"));return Convert.ToString(grid.SelectedRows[0].Cells[0].Value);};
            content.Controls.Add(grid);content.Controls.Add(description);content.Controls.Add(AdminUi.Bar(Button("立即创建完整备份",async()=>{await Post("/api/backups/create",J.D());await LoadPage(12);},true),Button("另存为…",async()=>{string name=chosen();using(var f=new SaveFileDialog {Title=TrainerLanguage.T("导出数据库备份"),FileName=name,Filter=TrainerLanguage.T("SQLite 数据库|*.sqlite;*.db|所有文件|*.*"),OverwritePrompt=true}){if(TrainerDisplay.ShowDialog(f,this)!=DialogResult.OK)return;string dest=f.FileName;await Task.Run(()=>{byte[] bytes=api.Download("/api/admin/download?name="+Uri.EscapeDataString(name));using(var stream=new FileStream(dest,FileMode.Create,FileAccess.Write,FileShare.None)){stream.Write(bytes,0,bytes.Length);stream.Flush(true);}});status(TrainerLanguage.T("备份已导出：")+dest,false);}},false),Button("打开自动安全备份",()=>{Process.Start(new ProcessStartInfo(Path.Combine(Program.Root,"backups")){UseShellExecute=true});return Task.FromResult(0);},false)));
            var restoreBar=AdminUi.Bar(Button("预览当前角色备份",async()=>{int id=RoleId();if(id<=0)throw new InvalidOperationException(TrainerLanguage.T("请先点击右上角选择角色。"));var d=J.O(await Get("/api/backups/character?name="+Uri.EscapeDataString(chosen())+"&id="+id));AdminUi.Dialog(this,TrainerLanguage.T("备份中的角色"),BackupSummary(d));},false),Button("恢复当前角色…",async()=>{int id=RoleId();if(id<=0)throw new InvalidOperationException(TrainerLanguage.T("请先点击右上角选择角色。"));string name=chosen();var preview=J.O(await Get("/api/backups/character?name="+Uri.EscapeDataString(name)+"&id="+id));if(!Confirm(TrainerLanguage.T("从 ")+name+TrainerLanguage.T(" 恢复角色 ")+id+"？\n"+BackupSummary(preview)+TrainerLanguage.T("\n将覆盖此角色现有属性、背包和任务等记录。")))return;await RequireGameStopped();await Post("/api/backups/character-restore",J.D("name",name,"id",id));await refreshRole();},false),Button("恢复整个数据库…",async()=>{string name=chosen();await RequireGameStopped();using(var dialog=new Form {Text=TrainerLanguage.T("确认恢复整个数据库"),Size=new Size(600,230),StartPosition=FormStartPosition.CenterParent,BackColor=Theme.Bg,ForeColor=Theme.Text,Font=Font}){var input=Theme.TextBox("输入 恢复","");var note=AdminUi.Note(TrainerLanguage.T("将用 ")+name+TrainerLanguage.T(" 覆盖全部账号和角色。\n请输入“恢复”确认，恢复前会保留当前数据库的安全快照。"));var go=Theme.Button("恢复整个数据库",(s,e)=>{if(input.Text==TrainerLanguage.T("恢复")||input.Text=="恢复")dialog.DialogResult=DialogResult.OK;},false);AdminUi.Stack(dialog,note,input,AdminUi.Bar(go));if(TrainerDisplay.ShowDialog(dialog,this)!=DialogResult.OK)return;}await Post("/api/backups/restore",J.D("name",name));await ControlAction("management-restart");await refreshRole();},false));restoreBar.Dock=DockStyle.Bottom;content.Controls.Add(restoreBar);
        }
        private static string BackupSummary(Dictionary<string,object> data)
        {var r=J.O(data["role"]);return TrainerLanguage.T("角色：")+J.S(r,"name")+Environment.NewLine+TrainerLanguage.T("角色编号：")+J.S(r,"character_id")+Environment.NewLine+TrainerLanguage.T("等级：")+J.S(r,"level")+Environment.NewLine+TrainerLanguage.T("金币：")+J.S(r,"gold")+Environment.NewLine+TrainerLanguage.T("背包物品：")+J.S(data,"items")+TrainerLanguage.T(" 件")+Environment.NewLine+TrainerLanguage.T("已完成任务：")+J.S(data,"quests")+TrainerLanguage.T(" 个")+Environment.NewLine+TrainerLanguage.T("邮件：")+J.S(data,"mail")+TrainerLanguage.T(" 封");}
        private async Task RequireGameStopped(){var runtime=J.O(await Task.Run(()=>api.Get("/api/admin/runtime")));if(J.B(runtime,"gameRunning"))throw new InvalidOperationException(TrainerLanguage.T("请先在“运行状态与日志”停止游戏服务，并等待至少 10 秒。"));}
    }
}
