// Copyright (c) 2026 eirros. All rights reserved.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace Dnf60Desktop
{
    // One selection per role/page instance. The native completion API accepts
    // at most 100 quests, including any picks made on other pages.
    internal sealed class QuestSelection
    {
        internal const int Limit=100;
        private readonly Dictionary<int,int> rewards=new Dictionary<int,int>();
        private readonly Dictionary<int,Dictionary<string,object>> active=new Dictionary<int,Dictionary<string,object>>();
        internal int Count {get{return rewards.Count;}}
        internal Dictionary<string,object>[] ActiveItems(){return active.OrderBy(p=>p.Key).Select(p=>p.Value).ToArray();}

        internal void Restore(DataGridViewRow row,bool completed,int choiceCount)
        {
            int id=Convert.ToInt32(row.Cells["id"].Value),choice;
            Dictionary<string,object> previous;
            if(completed||(active.TryGetValue(id,out previous)&&
                J.S(previous,"deleteToken")!=J.S(J.O(row.Tag),"deleteToken")))
            {rewards.Remove(id);active.Remove(id);}
            bool picked=rewards.TryGetValue(id,out choice);
            if(picked)rewards[id]=choice=Math.Min(choice,choiceCount-1);
            row.Cells["choice"].Value=choice;
            row.Cells["pick"].ReadOnly=completed;
            row.Cells["pick"].Value=picked;
        }

        internal void Set(DataGridViewRow row,bool pick)
        {
            int id=Convert.ToInt32(row.Cells["id"].Value);
            var cell=row.Cells["pick"];
            bool accept=pick&&!cell.ReadOnly&&(Count<Limit||rewards.ContainsKey(id));
            if(accept)rewards[id]=Convert.ToInt32(row.Cells["choice"].Value);
            else rewards.Remove(id);
            var quest=row.Tag as Dictionary<string,object>;
            if(accept&&quest!=null&&J.S(quest,"status")=="active"&&J.S(quest,"deleteToken").Length!=0)
                active[id]=quest;
            else active.Remove(id);
            if(Convert.ToBoolean(cell.Value)!=accept)cell.Value=accept;
        }

        internal void SetPage(DataGridView grid,bool pick)
        {
            if(!pick){rewards.Clear();active.Clear();}
            foreach(DataGridViewRow row in grid.Rows)Set(row,pick);
        }

        internal Dictionary<string,object>[] RequestItems()
        {
            return rewards.Select(pair=>J.D("questId",pair.Key,"choice",pair.Value)).ToArray();
        }
    }

    internal sealed partial class AdminPanel
    {
        private async Task BuildQuests()
        {
            int id=NeedRole(),page=0,pages=1,total=0,generation=0;
            var selected=new QuestSelection();
            var query=Theme.TextBox("搜索任务名称或编号","");query.Width=185;
            var state=Theme.Combo("任务状态",155);
            state.Items.AddRange(new object[]{new Choice(0,"全部任务"),new Choice(1,"可接任务"),new Choice(2,"进行中"),new Choice(3,"已完成")});state.SelectedIndex=0;
            var group=Theme.Combo("任务分组",160);
            group.Items.AddRange(new object[]{new Choice(0,"常规任务"),new Choice(1,"重复任务"),new Choice(2,"全部任务")});group.SelectedIndex=0;
            var sort=Theme.Combo("任务排序",180);
            sort.Items.AddRange(new object[]{new Choice(0,"等级从低到高"),new Choice(1,"等级从高到低"),new Choice(2,"编号从小到大"),new Choice(3,"名称正序")});sort.SelectedIndex=0;
            var size=Theme.Combo("每页任务数",75);size.Items.AddRange(new object[]{50,100,200});size.SelectedIndex=1;
            var minimum=Theme.Number("最低等级",0,999,0,65);
            var maximum=Theme.Number("最高等级",0,999,99,65);
            var grid=Theme.Grid("任务列表");Theme.CheckColumn(grid,"pick");
            Theme.TextColumn(grid,"id",TrainerLanguage.T("任务编号"),78,false,false);
            Theme.TextColumn(grid,"name",TrainerLanguage.T("任务名称"),200,true,false);
            Theme.TextColumn(grid,"group",TrainerLanguage.T("任务分组"),90,false,false);
            Theme.TextColumn(grid,"level",TrainerLanguage.T("等级"),75,false,false);
            Theme.TextColumn(grid,"status",TrainerLanguage.T("状态"),80,false,false);
            grid.Columns.Add(new DataGridViewComboBoxColumn {Name="choice",HeaderText=TrainerLanguage.T("可选奖励"),Width=205,DisplayStyle=DataGridViewComboBoxDisplayStyle.DropDownButton,FlatStyle=FlatStyle.Flat,SortMode=DataGridViewColumnSortMode.NotSortable});
            var details=AdminUi.ReadText("选择任务查看条件和奖励");details.Dock=DockStyle.Bottom;details.Height=112;
            var info=AdminUi.Note("");info.Dock=DockStyle.Bottom;
            bool binding=false;Dictionary<string,object> retry=null;
            var selectPage=Theme.Button("全选本页",null,false);
            var clear=Theme.Button("清空选择",null,false);
            Action updateInfo=()=>
            {
                int visible=0,remaining=0;
                foreach(DataGridViewRow row in grid.Rows)
                {
                    var cell=row.Cells["pick"];
                    if(Convert.ToBoolean(cell.Value))visible++;
                    else if(!cell.ReadOnly)remaining++;
                }
                selectPage.Enabled=remaining>0&&selected.Count<QuestSelection.Limit;
                clear.Enabled=selected.Count>0;
                string text=TrainerLanguage.F("共 {0:N0} 项     第 {1} / {2} 页",total,page+1,pages)
                    +" · "+TrainerLanguage.F("已选 {0} / {1} 项",selected.Count,QuestSelection.Limit);
                if(visible<selected.Count)text+=" · "+TrainerLanguage.F("其中 {0} 项不在本页",selected.Count-visible);
                if(remaining>0&&selected.Count==QuestSelection.Limit)text+=" · "+TrainerLanguage.T("本批已满，剩余任务请分批选择。");
                info.Text=text;
            };
            // Cancel before the checkbox editor paints a tentative extra check.
            grid.CellBeginEdit+=(s,e)=>
            {
                if(e.RowIndex>=0&&e.ColumnIndex==grid.Columns["pick"].Index&&selected.Count>=QuestSelection.Limit
                    &&!Convert.ToBoolean(grid.Rows[e.RowIndex].Cells["pick"].Value))e.Cancel=true;
            };
            grid.CellValueChanged+=(s,e)=>
            {
                if(binding||e.RowIndex<0||e.ColumnIndex<0)return;
                var row=grid.Rows[e.RowIndex];
                binding=true;
                try {selected.Set(row,Convert.ToBoolean(row.Cells["pick"].Value));}
                finally {binding=false;}
                updateInfo();
            };
            Action<bool> setPage=pick=>
            {
                grid.EndEdit();
                binding=true;
                try {selected.SetPage(grid,pick);}
                finally {binding=false;}
                updateInfo();
            };
            selectPage.Click+=(s,e)=>setPage(true);
            clear.Click+=(s,e)=>setPage(false);
            Action updateDetails=()=>
            {
                if(grid.CurrentCell==null||grid.CurrentCell.RowIndex<0)
                {
                    details.Text=TrainerLanguage.T("选择任务查看条件和奖励");
                    return;
                }
                var quest=grid.Rows[grid.CurrentCell.RowIndex].Tag as Dictionary<string,object>;if(quest==null)return;
                details.Text=TrainerLanguage.Content(J.S(quest,"name"))+"\r\n"+TrainerLanguage.Content(J.S(quest,"description"))+
                    TrainerLanguage.T("\r\n完成条件：")+TrainerLanguage.Content(J.S(quest,"condition"))+TrainerLanguage.T("\r\n材料：")+RewardNames(quest["materials"])+
                    TrainerLanguage.T("\r\n奖励：")+RewardNames(quest["rewards"])+TrainerLanguage.T("\r\n可选奖励：")+RewardNames(quest["choices"]);
            };
            Func<Task> load=async()=>
            {
                NeedRole();grid.EndEdit();int version=++generation;
                string[] states={"all","available","active","completed"},groups={"regular","repeatable","all"},sorts={"level","level","id","name"};
                string path="/api/quests?id="+id+"&page="+page+"&pageSize="+size.SelectedItem+"&q="+Uri.EscapeDataString(query.Text)+
                    "&state="+states[state.SelectedIndex]+"&group="+groups[group.SelectedIndex]+"&sort="+sorts[sort.SelectedIndex]+
                    "&direction="+(sort.SelectedIndex==1?"desc":"asc")+"&minLevel="+minimum.Value+"&maxLevel="+maximum.Value;
                var data=J.O(await Get(path));if(IsDisposed||version!=generation)return;
                total=J.N(data,"total");page=J.N(data,"page");pages=J.N(data,"pages");binding=true;
                try
                {
                    grid.Rows.Clear();
                    foreach(var quest in J.Rows(data["items"]))
                    {
                        int key=J.N(quest,"id");var levels=AdminUi.Array(J.V(quest,"levels"));
                        string range=levels.Length==0?"—":String.Join("–",levels.Select(v=>Convert.ToString(v)));
                        string status=J.S(quest,"status");
                        int index=grid.Rows.Add(false,key,TrainerLanguage.Content(J.S(quest,"name")),TrainerLanguage.T(J.B(quest,"repeatable")?"重复任务":"常规任务"),range,TrainerLanguage.T(status=="completed"?"已完成":status=="active"?"进行中":"可接"),null);
                        var row=grid.Rows[index];row.Tag=quest;
                        var choices=J.Rows(quest["choices"]).Select((choice,i)=>new QuestChoice {Value=i,Text=TrainerLanguage.Content(J.S(choice,"name"))+" × "+J.S(choice,"count")}).ToList();
                        if(choices.Count==0)choices.Add(new QuestChoice {Value=0,Text=TrainerLanguage.T("固定奖励")});
                        var cell=new DataGridViewComboBoxCell {ValueType=typeof(int),DisplayMember="Text",ValueMember="Value",FlatStyle=FlatStyle.Flat,DataSource=choices};
                        row.Cells["choice"]=cell;
                        selected.Restore(row,status=="completed",choices.Count);
                    }
                }
                finally {binding=false;}
                updateInfo();
                updateDetails();
            };
            grid.SelectionChanged+=(s,e)=>{if(!binding)updateDetails();};
            TrainerDisplay.FollowLanguage(details,updateDetails);TrainerDisplay.FollowLanguage(info,updateInfo);
            Func<Dictionary<string,object>,Task> complete=async request=>
            {
                NeedRole();retry=request;var result=await Post("/api/quests/complete-batch",request);var rows=J.Rows(result["items"]);
                for(int attempt=0;attempt<125&&rows.Any(row=>J.N(row,"status")==0);attempt++)
                {
                    await Task.Delay(1000);var pending=rows.Where(row=>J.N(row,"status")==0).Select(row=>J.S(row,"requestId")).ToArray();
                    var polled=J.O(await Get("/api/quests/requests?id="+id+"&requests="+Uri.EscapeDataString(String.Join(",",pending))));
                    foreach(var row in J.Rows(polled["items"])){int old=rows.FindIndex(item=>J.S(item,"requestId")==J.S(row,"requestId"));if(old>=0)rows[old]=row;}
                    status(TrainerLanguage.T("任务批次处理中：")+rows.Count(row=>J.N(row,"status")!=0)+" / "+rows.Count,false);
                }
                if(rows.All(row=>J.N(row,"status")!=0))retry=null;
                setPage(false);await load();await refreshRole();
                AdminUi.Dialog(this,TrainerLanguage.T("任务处理结果"),String.Join("\r\n",rows.Select(row=>J.S(row,"questId")+" · "+TrainerLanguage.T(J.S(row,"message"))))+
                    (retry==null?"":TrainerLanguage.T("\r\n仍有任务处理中，可使用“重试原批次”查询结果。")));
            };
            var search=Button("查询",async()=>{page=0;await load();},true);
            query.KeyDown+=(s,e)=>{if(e.KeyCode==Keys.Enter){e.SuppressKeyPress=true;search.PerformClick();}};
            var filters=AdminUi.Bar(query,group,state,sort);
            var levelsBar=AdminUi.Bar(Theme.Label(TrainerLanguage.T("最低等级"),9,Theme.Muted),minimum,Theme.Label(TrainerLanguage.T("最高等级"),9,Theme.Muted),maximum,Theme.Label(TrainerLanguage.T("每页任务数"),9,Theme.Muted),size,search);
            group.SelectedIndexChanged+=(s,e)=>search.PerformClick();state.SelectedIndexChanged+=(s,e)=>search.PerformClick();sort.SelectedIndexChanged+=(s,e)=>search.PerformClick();size.SelectedIndexChanged+=(s,e)=>search.PerformClick();
            var actions=AdminUi.Bar(Button("上一页",async()=>{if(page>0){page--;await load();}},false),Button("下一页",async()=>{if(page+1<pages){page++;await load();}},false),
                Button("完成所选任务",async()=>
                {
                    NeedRole();grid.EndEdit();
                    if(selected.Count<1||selected.Count>QuestSelection.Limit)throw new InvalidOperationException(TrainerLanguage.T("请选择1～100个任务。"));
                    if(!Confirm(TrainerLanguage.F("为当前角色完成选中的 {0} 个任务并结算奖励？职业任务可能改变职业。",selected.Count)))return;
                    await complete(J.D("id",id,"batchId",Guid.NewGuid().ToString("N"),"items",selected.RequestItems()));
                },true),
                Button("重试原批次",async()=>{if(retry==null)throw new InvalidOperationException(TrainerLanguage.T("没有待重试批次。"));await complete(retry);},false),
                selectPage,clear,Button("删除所选任务",async()=>
                {
                    NeedRole();grid.EndEdit();
                    var rows=selected.ActiveItems();
                    if(!CleanupReview.Confirm(this,id,rows,true,selected.Count-rows.Length))
                    {status(TrainerLanguage.T("已取消删除，勾选已保留。"),false);return;}
                    NeedRole();
                    var result=await Post(CleanupReview.QuestPath,CleanupReview.Payload(id,rows,true));
                    setPage(false);await load();await refreshRole();
                    status(J.S(result,"message"),false);
                },false));
            actions.Dock=DockStyle.Bottom;
            content.Controls.Add(grid);content.Controls.Add(details);content.Controls.Add(info);content.Controls.Add(actions);content.Controls.Add(levelsBar);content.Controls.Add(filters);
            await load();
        }
    }
}
