// Copyright (c) 2026 eirros. All rights reserved.
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace Dnf60Desktop
{
    internal sealed class ItemPicker : Form
    {
        private readonly LocalApi api;
        private readonly DataGridView grid=Theme.Grid("物品选择列表");
        private readonly TextBox query=Theme.TextBox("搜索物品名称或编号","");
        private readonly ComboBox category=Theme.Combo("物品类别",125);
        private readonly ItemBrowseOptions options=new ItemBrowseOptions();
        private readonly Label info=Theme.Label("",10,Theme.Muted);
        private readonly Dictionary<int,Bitmap> images=new Dictionary<int,Bitmap>();
        private static readonly string[] categories={"all","equipment","avatar","consumable","material","quest","creature","other"};
        private int page,pages=1,generation;
        private bool busy;
        internal Dictionary<string,object> Selected;

        internal ItemPicker(LocalApi api,ItemHoverService itemHover)
        {
            this.api=api;Text=TrainerLanguage.T("选择物品 · 真实图标与名称");Size=new Size(1000,720);MinimumSize=new Size(790,520);
            StartPosition=FormStartPosition.CenterParent;BackColor=Theme.Bg;ForeColor=Theme.Text;Font=TrainerLanguage.Font(9);query.Width=220;
            category.Items.AddRange(new object[]{"全部","装备","时装","消耗品","材料与配方","任务物品","宠物","其他"});category.SelectedIndex=0;
            Theme.IconColumn(grid);Theme.TextColumn(grid,"id",TrainerLanguage.T("编号"),90,false,false);
            Theme.TextColumn(grid,"name",TrainerLanguage.T("名称"),260,true,false);Theme.TextColumn(grid,"category",TrainerLanguage.T("类别"),105,false,false);
            Theme.TextColumn(grid,"rarity",TrainerLanguage.T("品质"),85,false,false);Theme.TextColumn(grid,"level",TrainerLanguage.T("等级"),65,false,false);
            itemHover.Attach(grid,row=>ItemTipTarget.Catalogue(row.Tag as Dictionary<string,object>));
            var search=Theme.Button("搜索",async(s,e)=>{page=0;await LoadItems();},true);
            Controls.Add(grid);Controls.Add(options);Controls.Add(AdminUi.Bar(query,category,search));
            var bottom=AdminUi.Bar(Theme.Button("上一页",async(s,e)=>{if(page>0){page--;await LoadItems();}},false),Theme.Button("下一页",async(s,e)=>{if(page+1<pages){page++;await LoadItems();}},false),info,
                Theme.Button("选择物品",(s,e)=>Pick(),true),Theme.Button("查看详情",async(s,e)=>
                {
                    if(grid.SelectedRows.Count<1)return;
                    try {var row=grid.SelectedRows[0];await itemHover.ShowDetails(this,ItemTipTarget.Catalogue(row.Tag as Dictionary<string,object>),row.Cells["icon"].Value as Image);}
                    catch(Exception error){info.Text=error.Message;}
                },false));bottom.Dock=DockStyle.Bottom;Controls.Add(bottom);
            EventHandler reload=async(s,e)=>{page=0;await LoadItems();};options.Changed+=reload;category.SelectedIndexChanged+=reload;
            query.KeyDown+=(s,e)=>{if(e.KeyCode==Keys.Enter){e.SuppressKeyPress=true;search.PerformClick();}};
            grid.ColumnHeaderMouseClick+=(s,e)=>{if(e.ColumnIndex>=0){string field=grid.Columns[e.ColumnIndex].Name;options.ToggleSort(field=="category"?"type":field);}};options.MarkSort(grid);
            grid.CellDoubleClick+=(s,e)=>{if(e.RowIndex>=0)Pick();};Shown+=async(s,e)=>await LoadItems();
            FormClosed+=(s,e)=>{generation++;foreach(var image in images.Values)image.Dispose();};
        }

        private void Pick()
        {
            if(busy||grid.SelectedRows.Count!=1)return;
            var item=J.O(grid.SelectedRows[0].Tag);
            if(J.V(item,"sendable")!=null&&!J.B(item,"sendable")){info.Text=TrainerLanguage.T("此物品仅供预览，不能发放。");return;}
            Selected=item;DialogResult=DialogResult.OK;
        }

        private async Task LoadItems()
        {
            int version=++generation;busy=true;
            try
            {
                options.SetCategory(categories[category.SelectedIndex]);
                string path="/api/items/page?page="+page+"&q="+Uri.EscapeDataString(query.Text)+"&category="+categories[category.SelectedIndex]+options.Query;
                var data=J.O(await Task.Run(()=>api.Get("/api/admin?lang="+Uri.EscapeDataString(TrainerLanguage.Locale)+"&path="+Uri.EscapeDataString(path))));
                if(IsDisposed||version!=generation)return;
                page=J.N(data,"page");pages=J.N(data,"pages");grid.Rows.Clear();var rows=J.Rows(data["items"]);
                foreach(var item in rows)
                {
                    int index=grid.Rows.Add(null,J.V(item,"id"),J.S(item,"name"),Theme.Category(item),Theme.Rarities[Math.Min(6,J.N(item,"rarity"))],J.V(item,"level"));
                    grid.Rows[index].Tag=item;
                }
                options.MarkSort(grid);info.Text=TrainerLanguage.F("共 {0:N0} 项     第 {1} / {2} 页",J.N(data,"total"),page+1,pages);
                var found=new ConcurrentDictionary<int,Bitmap>();
                var missing=rows.Select(item=>J.N(item,"id")).Distinct().Where(id=>!images.ContainsKey(id)).ToArray();
                await Task.Run(()=>Parallel.ForEach(missing,new ParallelOptions {MaxDegreeOfParallelism=5},id=>
                {
                    try {byte[] bytes=api.Icon(id);if(bytes!=null)using(var stream=new MemoryStream(bytes))using(var image=Image.FromStream(stream))found[id]=new Bitmap(image);}
                    catch { }
                }));
                if(IsDisposed||version!=generation){foreach(var image in found.Values)image.Dispose();return;}
                foreach(var pair in found){if(images.ContainsKey(pair.Key))pair.Value.Dispose();else images[pair.Key]=pair.Value;}
                foreach(DataGridViewRow row in grid.Rows){Bitmap image;if(images.TryGetValue(Convert.ToInt32(row.Cells["id"].Value),out image))row.Cells["icon"].Value=image;}
            }
            catch(Exception error){if(!IsDisposed&&version==generation)info.Text=error.Message;}
            finally {if(version==generation)busy=false;}
        }
    }
}
