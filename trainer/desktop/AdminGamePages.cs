// Copyright (c) 2026 eirros. All rights reserved.
// Custom contributions; see the project LICENSE.txt and retained third-party notices.
using System;
using System.Collections;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace Dnf60Desktop
{
    internal sealed partial class AdminPanel
    {
        private async Task LoadIcons(DataGridView grid,IEnumerable<int> requested)
        {
            var ids=requested.Distinct().Where(id=>!icons.ContainsKey(id)).ToArray();var found=new ConcurrentDictionary<int,Bitmap>();
            await Task.Run(()=>Parallel.ForEach(ids,new ParallelOptions {MaxDegreeOfParallelism=5},id=>{try{byte[] b=api.Icon(id);if(b!=null)using(var s=new MemoryStream(b))using(var im=Image.FromStream(s))found[id]=new Bitmap(im);}catch{}}));
            if(IsDisposed){foreach(var b in found.Values)b.Dispose();return;}foreach(var p in found){if(icons.ContainsKey(p.Key))p.Value.Dispose();else icons[p.Key]=p.Value;}
            if(grid.IsDisposed)return;foreach(DataGridViewRow row in grid.Rows){int id=Convert.ToInt32(row.Cells["id"].Value);Bitmap b;if(icons.TryGetValue(id,out b))row.Cells["icon"].Value=b;}
        }
        private Task<Dictionary<string,object>> PickItem()
        {
            using(var dialog=new ItemPicker(api,itemHover))return Task.FromResult(TrainerDisplay.ShowDialog(dialog,this)==DialogResult.OK?dialog.Selected:null);
        }
        private async Task BuildMail()
        {
            int id=RoleId();var list=id>0?J.Rows(await Get("/api/mail?id="+id)):new List<Dictionary<string,object>>();
            var nested=new ModernTabs();var sendPage=new TabPage("发送邮件") {BackColor=Theme.Bg};var listPage=new TabPage(TrainerLanguage.T("角色邮箱 · ")+list.Count) {BackColor=Theme.Bg};nested.TabPages.Add(sendPage);nested.TabPages.Add(listPage);TrainerDisplay.FollowLanguage(listPage,()=>listPage.Text=TrainerLanguage.T("角色邮箱 · ")+list.Count);content.Controls.Add(nested);
            var form=new FormSheet();form.TextField("sender",TrainerLanguage.T("发件人"),"GM",64,false);form.TextField("subject",TrainerLanguage.T("邮件主题"),TrainerLanguage.T("修改器奖励"),200,false);form.TextField("body",TrainerLanguage.T("邮件正文"),"",4000,true);form.Number("gold","金币",0,2147483647,0,0);form.Number("item","附件物品编号",0,2147483647,0,0);form.Number("count","物品数量",0,1000000,1,0);form.Number("durability","耐久",0,65535,0,0);form.ChoiceField("enhanceType",TrainerLanguage.T("装备增幅属性"),new[]{new Choice(0,"无增幅"),new Choice(1,"生命"),new Choice(2,"魔力"),new Choice(3,"力量"),new Choice(4,"智力")},0);form.Number("enhance","增幅属性数值",0,65535,0,0);form.Number("attr","强化或增幅等级",0,31,0,0);
            var attachment=Theme.Label(TrainerLanguage.T("未选择附件"),10,Theme.Gold);isDirty=()=>form.Dirty;
            Func<Dictionary<string,object>> payload=()=>{var p=form.Values();if(id>0)p["id"]=id;if(Convert.ToInt32(p["enhanceType"])==0)p["enhance"]=0;return p;};
            var sendCurrentRole = Button("发送给当前角色", async () =>
            {
                NeedRole();
                var result = await Post("/api/mail/send", payload());
                form.Accept();
                await LoadPage(3);
                string message = J.S(result, "message");
                if (!String.IsNullOrEmpty(message))
                    status(message, J.B(result, "partial"));
            }, true);
            var scroll=AdminUi.Scroll();AdminUi.Stack(scroll,AdminUi.Bar(Button("浏览物品图标与名称",async()=>{var item=await PickItem();if(item==null)return;if(J.S(item,"category")=="avatar")throw new InvalidOperationException(TrainerLanguage.T("带可选属性的时装请使用“时装发送”页。"));form.Set("item",J.N(item,"id"));attachment.Text=TrainerLanguage.Content(J.S(item,"name"))+" · "+J.S(item,"id");var detail=J.O(await Get("/api/items/detail?id="+J.N(item,"id")));if(J.V(detail,"durability")!=null)form.Set("durability",J.V(detail,"durability"));},false),attachment),form,AdminUi.Bar(sendCurrentRole,Button("向全部真人角色群发…",async()=>{var request=payload();request.Remove("id");var preview=await Post("/api/mail/preview-all",request);string text=TrainerLanguage.T("群发预览\n收件角色：")+J.S(preview,"recipients")+TrainerLanguage.T("\n账号数：")+J.S(preview,"accounts")+TrainerLanguage.T("\n范围：")+TrainerLanguage.T(J.S(preview,"scope"))+TrainerLanguage.T("\n物品：")+TrainerLanguage.Content(J.S(preview,"itemName"))+TrainerLanguage.T("\n内容：")+form.Value("subject")+TrainerLanguage.T("\n金币：")+form.Value("gold")+TrainerLanguage.T("\n数量：")+form.Value("count")+TrainerLanguage.T("\n\n将按此预览发送，是否确认？");if(!Confirm(text))return;await Post("/api/mail/send-all",J.D("token",J.S(preview,"token")));form.Accept();await LoadPage(3);},false)));
            sendPage.Controls.Add(scroll);
            var grid=AdminUi.Grid("当前角色邮箱","邮件编号","发件人","主题","金币","附件","领取状态");foreach(var m in list){int position=grid.Rows.Add(J.V(m,"id"),J.V(m,"sender"),J.V(m,"subject"),J.V(m,"gold"),J.S(m,"item")+" × "+J.S(m,"count"),J.B(m,"claimed")?"已领取":"未领取");grid.Rows[position].Tag=m;}
            itemHover.Attach(grid,r=>ItemTipTarget.Mail(r.Tag as Dictionary<string,object>));
            grid.CellDoubleClick+=(s,e)=>{if(e.RowIndex>=0)AdminUi.Dialog(this,TrainerLanguage.T("邮件详情"),AdminUi.Display(list[e.RowIndex]));};listPage.Controls.Add(grid);listPage.Controls.Add(AdminUi.Bar(Button("清空当前角色邮箱",async()=>{if(!Confirm(TrainerLanguage.T("清空角色 ")+NeedRole()+TrainerLanguage.T(" 的全部邮件，包括未领取附件？")))return;await Post("/api/mail/clear",J.D("id",id));await LoadPage(3);},false)));
        }
        private async Task BuildAvatars()
        {
            NeedRole();var query=Theme.TextBox("搜索时装名称或编号","");query.Width=180;var job=Theme.Combo("时装职业",130);var slot=Theme.Combo("时装部位",110);var rarity=Theme.Combo("时装稀有度",110);job.Items.Add(new Choice(-1,"全部职业"));slot.Items.Add(new Choice(-1,"全部部位"));rarity.Items.Add(new Choice(-1,"全部稀有度"));for(int i=0;i<Theme.Rarities.Length;i++)rarity.Items.Add(new Choice(i,Theme.Rarities[i]));rarity.SelectedIndex=0;
            var grid=Theme.Grid("时装列表");Theme.IconColumn(grid);Theme.TextColumn(grid,"id",TrainerLanguage.T("编号"),75,false,false);Theme.TextColumn(grid,"name",TrainerLanguage.T("名称"),170,true,false);Theme.TextColumn(grid,"slot",TrainerLanguage.T("部位"),80,false,false);Theme.TextColumn(grid,"jobs",TrainerLanguage.T("职业"),105,false,false);itemHover.Attach(grid,r=>ItemTipTarget.Catalogue(r.Tag as Dictionary<string,object>));
            var options=Theme.Combo("时装可选属性",270);var optionQuery=Theme.TextBox("筛选时装属性或技能","");optionQuery.Width=150;var pageSize=Theme.Combo("每页时装数",95);pageSize.Items.AddRange(new object[]{20,50,100});pageSize.SelectedIndex=0;string sender=TrainerLanguage.T("本机修改器"),subject=TrainerLanguage.T("时装发放"),mailBody=TrainerLanguage.T("为你准备了一件时装，请在邮箱领取。");var detail=AdminUi.Note(TrainerLanguage.T("选择时装后读取真实 PVF 属性"));detail.MaximumSize=new Size(0,72);detail.AutoEllipsis=true;var pic=new PictureBox {Size=new Size(40,40),SizeMode=PictureBoxSizeMode.CenterImage};int page=0,pagesCount=1;Dictionary<string,object> chosen=null,avatarPageData=null;string requestId=null,lastFingerprint=null;
            Func<Task> load=null;load=async()=>{var d=J.O(await Get("/api/avatars/page?page="+page+"&pageSize="+pageSize.SelectedItem+"&q="+Uri.EscapeDataString(query.Text)+"&job="+(job.SelectedItem==null?-1:((Choice)job.SelectedItem).Id)+"&slot="+(slot.SelectedItem==null?-1:((Choice)slot.SelectedItem).Id)+"&rarity="+((Choice)rarity.SelectedItem).Id));if(job.Items.Count==1){foreach(var j in J.Rows(d["jobs"]))job.Items.Add(new Choice(J.N(j,"id"),J.S(j,"name")));job.SelectedIndex=0;foreach(var j in J.Rows(d["slots"]))slot.Items.Add(new Choice(J.N(j,"id"),J.S(j,"name")));slot.SelectedIndex=0;}avatarPageData=d;pagesCount=J.N(d,"pages");grid.Rows.Clear();chosen=null;options.Items.Clear();foreach(var i in J.Rows(d["items"])){int row=grid.Rows.Add(null,J.V(i,"id"),J.S(i,"name"),J.S(i,"slot"),J.S(i,"jobs"));grid.Rows[row].Tag=i;}await LoadIcons(grid,J.Rows(d["items"]).Select(i=>J.N(i,"id")));grid.ClearSelection();detail.Text=TrainerLanguage.T("第 ")+(page+1)+" / "+pagesCount+TrainerLanguage.T(" 页 · 共 ")+J.S(d,"total")+TrainerLanguage.T(" 件永久时装 · 选择时装后设置属性");};
            grid.CellClick+=async(s,e)=>{if(e.RowIndex<0)return;int item=Convert.ToInt32(grid.Rows[e.RowIndex].Cells["id"].Value);await Run(async()=>{chosen=J.O(await Get("/api/avatars/detail?id="+item));options.Items.Clear();foreach(var o in J.Rows(chosen["options"]))options.Items.Add(new Choice(J.N(o,"index"),J.S(o,"name")+" "+J.S(o,"value")));if(options.Items.Count==0)options.Items.Add(new Choice(0,"固定属性"));options.SelectedIndex=0;optionQuery.Text="";detail.Text=TrainerLanguage.Content(J.S(chosen,"name"))+" · "+TrainerLanguage.Content(J.S(chosen,"slot"))+" · "+TrainerLanguage.Content(J.S(chosen,"jobs"))+"\n"+TrainerLanguage.Content(J.S(chosen,"description"));Bitmap b;if(icons.TryGetValue(item,out b))pic.Image=b;},TrainerLanguage.T("正在读取时装属性…"));};
            content.Controls.Add(grid);content.Controls.Add(AdminUi.Bar(Button("上一页",async()=>{if(page>0){page--;await load();}},false),Button("下一页",async()=>{if(page+1<pagesCount){page++;await load();}},false),pic,optionQuery,options,Button("邮件内容…",()=>{using(var f=new Form {Text=TrainerLanguage.T("时装邮件内容"),Size=new Size(650,420),StartPosition=FormStartPosition.CenterParent,Font=Font,BackColor=Theme.Bg,ForeColor=Theme.Text}){var fields=new FormSheet();fields.TextField("sender",TrainerLanguage.T("发件人"),sender,64,false);fields.TextField("subject",TrainerLanguage.T("邮件标题"),subject,200,false);fields.TextField("body",TrainerLanguage.T("邮件正文"),mailBody,3500,true);AdminUi.Stack(f,fields,AdminUi.Bar(Theme.Button("保存",(a,b)=>{sender=Convert.ToString(fields.Value("sender"));subject=Convert.ToString(fields.Value("subject"));mailBody=Convert.ToString(fields.Value("body"));f.DialogResult=DialogResult.OK;},true)));TrainerDisplay.ShowDialog(f,this);}return Task.FromResult(0);},false),Button("查看固定属性",()=>{if(chosen!=null)AdminUi.Dialog(this,TrainerLanguage.T("时装固定属性"),TrainerLanguage.Content(J.S(chosen,"name"))+"\r\n"+TrainerLanguage.Content(AdminUi.Display(chosen["stats"]))+"\r\n"+TrainerLanguage.Content(J.S(chosen,"description")));return Task.FromResult(0);},false),Button("发送所选时装",async()=>{int id=NeedRole();if(chosen==null)throw new InvalidOperationException(TrainerLanguage.T("请先选择时装。"));if(options.SelectedItem==null)throw new InvalidOperationException(TrainerLanguage.T("请先选择有效的时装属性。"));int opt=((Choice)options.SelectedItem).Id;string fp=id+":"+J.S(chosen,"id")+":"+opt+":"+sender+":"+subject+":"+mailBody;if(lastFingerprint!=fp){requestId=Guid.NewGuid().ToString("N");lastFingerprint=fp;}await Post("/api/avatars/send",J.D("id",id,"item",J.N(chosen,"id"),"option",opt,"token",J.S(chosen,"token"),"requestId",requestId,"sender",sender,"subject",subject,"body",mailBody));requestId=null;lastFingerprint=null;},true)));
            TrainerDisplay.FollowLanguage(detail,()=>{if(chosen!=null)detail.Text=TrainerLanguage.Content(J.S(chosen,"name"))+" · "+TrainerLanguage.Content(J.S(chosen,"slot"))+" · "+TrainerLanguage.Content(J.S(chosen,"jobs"))+"\n"+TrainerLanguage.Content(J.S(chosen,"description"));else if(avatarPageData!=null)detail.Text=TrainerLanguage.T("第 ")+(page+1)+" / "+pagesCount+TrainerLanguage.T(" 页 · 共 ")+J.S(avatarPageData,"total")+TrainerLanguage.T(" 件永久时装 · 选择时装后设置属性");});
            optionQuery.TextChanged+=(a,b)=>{if(chosen==null)return;int prior=options.SelectedItem==null?0:((Choice)options.SelectedItem).Id;options.Items.Clear();foreach(var o in J.Rows(chosen["options"]))if((J.S(o,"name")+" "+J.S(o,"value")+" "+TrainerLanguage.Content(J.S(o,"name")+" "+J.S(o,"value"))).IndexOf(optionQuery.Text,StringComparison.OrdinalIgnoreCase)>=0)options.Items.Add(new Choice(J.N(o,"index"),J.S(o,"name")+" "+J.S(o,"value")));if(options.Items.Count==0&&J.Rows(chosen["options"]).Count==0)options.Items.Add(new Choice(0,"固定属性"));if(options.Items.Count>0)options.SelectedIndex=0;foreach(Choice v in options.Items)if(v.Id==prior)options.SelectedItem=v;};content.Controls.Add(detail);content.Controls.Add(AdminUi.Bar(query,job,slot,rarity,pageSize,Button("查询",async()=>{page=0;await load();},false)));await load();
        }
        private async Task BuildInventory()
        {
            int id=NeedRole(),page=0,pagesCount=1,total=0;
            var query=Theme.TextBox("查找背包物品","");query.Width=170;
            var space=Theme.Combo("物品栏",130);space.Items.Add(new Choice(-1,"全部物品栏"));
            string[] names={"道具","装扮","仓库","穿戴","扩展栏4","账号仓库","扩展栏6","宠物"};
            foreach(int i in new[]{0,1,2,3,7})space.Items.Add(new Choice(i,names[i]));
            space.SelectedIndex=0;
            var grid=Theme.Grid("背包清理列表");Theme.CheckColumn(grid,"pick");Theme.IconColumn(grid);
            Theme.TextColumn(grid,"id",TrainerLanguage.T("物品编号"),90,false,false);
            Theme.TextColumn(grid,"name",TrainerLanguage.T("物品名称"),160,true,false);
            Theme.TextColumn(grid,"space",TrainerLanguage.T("位置"),120,false,false);
            Theme.TextColumn(grid,"count",TrainerLanguage.T("数量"),80,false,false);
            itemHover.Attach(grid,r=>ItemTipTarget.Inventory(r.Tag as Dictionary<string,object>));
            var info=AdminUi.Note("");info.Dock=DockStyle.Bottom;
            var picks=new BagSelection();
            bool binding=false;
            var all=Theme.Button("全选本页",null,false);
            var clear=Theme.Button("清空选择",null,false);
            Button remove=null,single=null;
            Action update=()=>
            {
                int checkedHere=0,remaining=0;
                foreach(DataGridViewRow row in grid.Rows)
                {
                    if(Convert.ToBoolean(row.Cells["pick"].Value))checkedHere++;
                    else if(!row.Cells["pick"].ReadOnly)remaining++;
                }
                all.Enabled=remaining>0;
                clear.Enabled=remove.Enabled=picks.Count>0;
                var currentItem=grid.CurrentRow==null?null:grid.CurrentRow.Tag as Dictionary<string,object>;
                single.Enabled=picks.Count==0&&currentItem!=null&&J.N(currentItem,"item_space")!=0;
                string caption=TrainerLanguage.F("共 {0:N0} 项     第 {1} / {2} 页",total,page+1,pagesCount)
                    +" · "+TrainerLanguage.F("已选 {0} 格",picks.Count);
                if(checkedHere<picks.Count)caption+=" · "+TrainerLanguage.F("其中 {0} 项不在本页",picks.Count-checkedHere);
                info.Text=caption+"\r\n"+TrainerLanguage.T("离线批量删除仅限未锁定的普通背包物品。其他栏位请选中一行单独删除。");
            };
            grid.CellValueChanged+=(s,e)=>
            {
                if(binding||e.RowIndex<0||e.ColumnIndex!=grid.Columns["pick"].Index)return;
                var row=grid.Rows[e.RowIndex];
                if(row.Tag==null)return;
                picks.Set(J.O(row.Tag),Convert.ToBoolean(row.Cells["pick"].Value));
                update();
            };
            grid.SelectionChanged+=(s,e)=>{if(!binding&&single!=null&&!grid.IsDisposed&&!grid.Disposing)update();};
            Action<bool> checkPage=check=>
            {
                grid.EndEdit();binding=true;
                try
                {
                    if(!check)picks.Clear();
                    foreach(DataGridViewRow row in grid.Rows)
                        row.Cells["pick"].Value=picks.Set(J.O(row.Tag),check);
                }
                finally{binding=false;}
                update();
            };
            all.Click+=(s,e)=>checkPage(true);clear.Click+=(s,e)=>checkPage(false);
            Func<Task> load=async()=>
            {
                NeedRole();
                int area=((Choice)space.SelectedItem).Id;
                string url="/api/inventory/page?id="+id+"&q="+Uri.EscapeDataString(query.Text)
                    +"&space="+(area<0?"all":area.ToString())+"&pageSize=50&page=";
                var d=J.O(await Get(url+page));
                total=J.N(d,"total");pagesCount=Math.Max(1,(total+49)/50);
                if(page>=pagesCount){page=pagesCount-1;d=J.O(await Get(url+page));}
                if(grid.IsDisposed)return;
                NeedRole();
                var rows=J.Rows(d["items"]);
                binding=true;
                try
                {
                    grid.Rows.Clear();
                    foreach(var item in rows)
                    {
                        int location=J.N(item,"item_space");
                        bool allowed=BagSelection.Eligible(item);
                        string title=J.S(item,"name");
                        if(!allowed&&location==0)title+=" "+TrainerLanguage.T("（受保护）");
                        int index=grid.Rows.Add(picks.Restore(item),null,J.V(item,"item_key"),title,
                            TrainerLanguage.T(names[Math.Min(7,Math.Max(0,location))])+" / "+J.S(item,"slot_index"),J.V(item,"item_count"));
                        var row=grid.Rows[index];row.Tag=item;row.Cells["pick"].ReadOnly=!allowed;
                        if(!allowed)row.Cells["pick"].Style.BackColor=Theme.Bg;
                    }
                }
                finally{binding=false;}
                update();
                await LoadIcons(grid,rows.Select(i=>J.N(i,"item_key")));
            };
            remove=Button("删除勾选物品",async()=>
            {
                NeedRole();grid.EndEdit();
                var rows=picks.Items();
                if(!CleanupReview.Confirm(this,id,rows,false,0))
                {status(TrainerLanguage.T("已取消删除，勾选已保留。"),false);return;}
                NeedRole();
                var result=await Post(CleanupReview.BagPath,CleanupReview.Payload(id,rows,false));
                checkPage(false);await load();await refreshRole();
                status(J.S(result,"message"),false);
            },false);
            // Keep the original single-item management action for other tabs.
            single=Button("删除当前行",async()=>
            {
                NeedRole();
                if(picks.Count!=0||grid.SelectedRows.Count!=1)
                    throw new InvalidOperationException(TrainerLanguage.T("请选择一件要删除的物品。"));
                var i=J.O(grid.SelectedRows[0].Tag);
                if(J.N(i,"item_space")==0)throw new InvalidOperationException(TrainerLanguage.T("请勾选普通背包中未锁定的物品。"));
                if(!Confirm(TrainerLanguage.T("删除“")+TrainerLanguage.Content(J.S(i,"name"))+" × "+J.S(i,"item_count")+
                    TrainerLanguage.T("”（栏 ")+J.S(i,"item_space")+TrainerLanguage.T(" 格 ")+J.S(i,"slot_index")+"）？"))return;
                NeedRole();
                await Post("/api/inventory/delete",J.D("id",id,"space",J.N(i,"item_space"),"slot",J.N(i,"slot_index")));
                await load();await refreshRole();
            },false);
            var search=Button("查询",async()=>{page=0;await load();},false);
            query.KeyDown+=(s,e)=>{if(e.KeyCode==Keys.Enter){e.SuppressKeyPress=true;search.PerformClick();}};
            space.SelectedIndexChanged+=(s,e)=>search.PerformClick();
            var actions=AdminUi.Bar(all,clear,remove,single);actions.Dock=DockStyle.Bottom;
            content.Controls.Add(grid);content.Controls.Add(info);content.Controls.Add(actions);
            content.Controls.Add(AdminUi.Bar(query,space,search,Button("上一页",async()=>{if(page>0){page--;await load();}},false),
                Button("下一页",async()=>{if(page+1<pagesCount){page++;await load();}},false)));
            TrainerDisplay.FollowLanguage(info,update);
            update();await load();
        }
        private async Task BuildPremium()
        {
            int id=NeedRole();var contracts=J.Rows(await Get("/api/premium?id="+id));var dungeons=AdminUi.Array(await Get("/api/dungeons?id="+id));var f=new FormSheet();f.ChoiceField("service",TrainerLanguage.T("契约种类"),new[]{new Choice(22,"霸王契约 · 装备 +5 级"),new Choice(27,"达人契约 · 技能 +5 级"),new Choice(256,"黑钻")},256);f.Number("days","增加天数",1,36500,30,0);
            var text=String.Join("\n",new[]{22,27,256}.Select(service=>{var c=contracts.FirstOrDefault(x=>J.N(x,"service_id")==service);return (service==22?TrainerLanguage.T("霸王契约"):service==27?TrainerLanguage.T("达人契约"):TrainerLanguage.T("黑钻"))+"："+(c==null?TrainerLanguage.T("未开通"):AdminUi.Time(c["expires_at"]));}));
            var scroll=AdminUi.Scroll();AdminUi.Stack(scroll,AdminUi.Note(text+TrainerLanguage.T("\n副本难度记录：")+dungeons.Length+TrainerLanguage.T(" 张。契约和王图权限由同账号角色共享，部分状态重登后显示。")),f,AdminUi.Bar(Button("发放契约",async()=>{await Post("/api/premium/grant",J.D("id",NeedRole(),"service",f.Value("service"),"days",f.Value("days")));await LoadPage(7);},true),Button("移除所选契约",async()=>{if(Confirm(TrainerLanguage.T("移除所选账号契约？"))){await Post("/api/premium/remove",J.D("id",NeedRole(),"service",f.Value("service")));await LoadPage(7);}},false)),AdminUi.Bar(Button("一键开启王图",async()=>{await Post("/api/dungeons/set",J.D("id",NeedRole(),"open",true));await LoadPage(7);},false),Button("恢复默认难度",async()=>{if(Confirm(TrainerLanguage.T("恢复此账号默认副本难度？"))){await Post("/api/dungeons/set",J.D("id",NeedRole(),"open",false));await LoadPage(7);}},false)));content.Controls.Add(scroll);
        }
        private static string RewardNames(object items){var rows=J.Rows(items);return rows.Count==0?TrainerLanguage.T("无"):String.Join("、",rows.Select(i=>TrainerLanguage.Content(J.S(i,"name"))+" × "+J.S(i,"count")));}
        private sealed class QuestChoice {public int Value {get;set;}public string Text {get;set;}}
    }

}
