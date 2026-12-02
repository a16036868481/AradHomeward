// Copyright (c) 2026 eirros. All rights reserved.
using System;
using System.Drawing;
using System.Globalization;
using System.Windows.Forms;

namespace Dnf60Desktop
{
    internal sealed class ItemBrowseOptions : FlowLayoutPanel
    {
        private readonly NumericUpDown minimum=Theme.Number("最低等级",0,999,0,65);
        private readonly NumericUpDown maximum=Theme.Number("最高等级",0,999,99,65);
        private readonly ComboBox slot=Theme.Combo("装备部位",165),sort=Theme.Combo("物品排序",180),size=Theme.Combo("每页数量",75);
        private static readonly string[] slots={"","weapon","coat","pants","shoulder","waist","shoes","amulet","wrist","ring","title name","creature","artifact red","artifact blue","artifact green"};
        private static readonly string[] sortKeys={"id","name","level","type","rarity"};
        private bool changing;
        internal event EventHandler Changed;
        internal string SortField {get{return sortKeys[sort.SelectedIndex/2];}}
        internal bool Descending {get{return sort.SelectedIndex%2==1;}}

        internal ItemBrowseOptions()
        {
            Dock=DockStyle.Top;AutoSize=true;MinimumSize=new Size(10,43);WrapContents=true;
            Padding=new Padding(0,3,0,5);BackColor=Theme.Bg;
            string[] labels={"全部部位","武器","上衣","下装","头肩","腰带","鞋","项链","手镯","戒指","称号","宠物装备","红色宠物装备","蓝色宠物装备","绿色宠物装备"};
            for(int i=0;i<labels.Length;i++)slot.Items.Add(new Choice(i,labels[i]));slot.SelectedIndex=0;
            string[] sorts={"编号从小到大","编号从大到小","名称正序","名称倒序","等级从低到高","等级从高到低","类型正序","类型倒序","稀有度从低到高","稀有度从高到低"};
            for(int i=0;i<sorts.Length;i++)sort.Items.Add(new Choice(i,sorts[i]));sort.SelectedIndex=0;
            size.Items.AddRange(new object[]{50,100,200});size.SelectedIndex=0;
            Controls.AddRange(new Control[]{Label("最低等级"),minimum,Label("最高等级"),maximum,slot,sort,Label("每页数量"),size});
            minimum.ValueChanged+=Notify;maximum.ValueChanged+=Notify;slot.SelectedIndexChanged+=Notify;
            sort.SelectedIndexChanged+=Notify;size.SelectedIndexChanged+=Notify;
            TrainerLanguage.Attach(this);
        }
        private static Label Label(string text)
        {var label=Theme.Label(TrainerLanguage.T(text),9,Theme.Muted);label.Margin=new Padding(5,8,5,0);return label;}
        private void Notify(object sender,EventArgs args)
        {if(!changing&&Changed!=null)Changed(this,EventArgs.Empty);}
        internal void SetCategory(string category)
        {
            changing=true;
            try {slot.Enabled=String.IsNullOrEmpty(category)||category=="all"||category=="equipment";if(!slot.Enabled)slot.SelectedIndex=0;}
            finally {changing=false;}
        }
        internal void ToggleSort(string field)
        {
            int index=Array.IndexOf(sortKeys,field);if(index<0)return;
            sort.SelectedIndex=index*2+(SortField==field&&!Descending?1:0);
        }
        internal string Query
        {
            get {return "&minLevel="+minimum.Value.ToString(CultureInfo.InvariantCulture)+
                "&maxLevel="+maximum.Value.ToString(CultureInfo.InvariantCulture)+
                "&subtype="+Uri.EscapeDataString(slot.Enabled?slots[slot.SelectedIndex]:"")+
                "&sort="+SortField+"&direction="+(Descending?"desc":"asc")+"&pageSize="+size.SelectedItem;}
        }
        internal void MarkSort(DataGridView grid)
        {
            foreach(DataGridViewColumn column in grid.Columns)
            {
                string field=column.Name=="category"?"type":column.Name;
                if(Array.IndexOf(sortKeys,field)<0)continue;
                column.SortMode=DataGridViewColumnSortMode.Programmatic;
                column.HeaderCell.SortGlyphDirection=field==SortField?(Descending?SortOrder.Descending:SortOrder.Ascending):SortOrder.None;
            }
        }
    }
}
