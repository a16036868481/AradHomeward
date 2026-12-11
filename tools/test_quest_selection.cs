// Compile with the trainer sources and /main:QuestSelectionCheck.
// Uses an in-memory grid only. No game service, character or save is needed.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows.Forms;
using Dnf60Desktop;

internal static class QuestSelectionCheck
{
    private static void Check(bool ok,string test)
    {
        if(!ok)throw new InvalidOperationException(test);
    }

    private static void Page(DataGridView grid,QuestSelection selection,int first,int count,int completed)
    {
        grid.Rows.Clear();
        for(int i=0;i<count;i++)
        {
            var row=grid.Rows[grid.Rows.Add(false,first+i,0)];
            selection.Restore(row,i<completed,3);
        }
    }

    [STAThread]
    static void Main()
    {
        var selection=new QuestSelection();
        using(var grid=new DataGridView {AllowUserToAddRows=false})
        {
            grid.Columns.Add(new DataGridViewCheckBoxColumn {Name="pick"});
            grid.Columns.Add("id","ID");
            grid.Columns.Add("choice","Reward");
            Page(grid,selection,1,9,0);
            grid.Rows[7].Cells["choice"].Value=2;
            selection.SetPage(grid,true);
            selection.SetPage(grid,true);
            Check(selection.Count==9 && grid.Rows.Cast<DataGridViewRow>().All(r=>(bool)r.Cells["pick"].Value),"select nine once");
            Check((int)selection.RequestItems().Single(x=>(int)x["questId"]==8)["choice"]==2,"reward index");
            selection.Set(grid.Rows[3],false);
            Page(grid,selection,10,50,5);
            selection.SetPage(grid,true);
            Check(selection.Count==53 && !selection.RequestItems().Any(x=>(int)x["questId"]>=10&&(int)x["questId"]<15),"disabled rows");
            Page(grid,selection,1,9,1);
            Check(selection.Count==52 && !(bool)grid.Rows[3].Cells["pick"].Value &&
                (int)grid.Rows[7].Cells["choice"].Value==2,"page restoration and newly completed quest");
            selection.SetPage(grid,false);
            Page(grid,selection,10,50,5);
            Check(selection.Count==0&&grid.Rows.Cast<DataGridViewRow>().All(r=>!(bool)r.Cells["pick"].Value),"clear across pages");
            Page(grid,selection,1,50,0);
            selection.SetPage(grid,true);
            Page(grid,selection,51,200,3);
            selection.Set(grid.Rows[199],true);
            selection.SetPage(grid,true);
            Check(selection.Count==100 && selection.RequestItems().Select(x=>x["questId"]).Distinct().Count()==100,"batch capacity");
            Check((bool)grid.Rows[51].Cells["pick"].Value&&!(bool)grid.Rows[52].Cells["pick"].Value&&
                (bool)grid.Rows[199].Cells["pick"].Value,"fill in order without displacing manual picks");
            selection.Set(grid.Rows[100],true);
            Check(!(bool)grid.Rows[100].Cells["pick"].Value,"manual overflow");
            grid.Rows[199].Cells["choice"].Value=1;
            selection.Set(grid.Rows[199],true);
            var pending=selection.RequestItems();
            Check((int)pending.Single(x=>(int)x["questId"]==250)["choice"]==1,"reward edit at capacity");
            selection.Set(grid.Rows[199],false);
            selection.SetPage(grid,true);
            Check((bool)grid.Rows[52].Cells["pick"].Value&&selection.Count==100,"refill after deselection");
            selection.SetPage(grid,false);
            Page(grid,selection,51,200,0);
            Check(selection.Count==0&&pending.Length==100,"no stale picks after reload and retry payload intact");
            Page(grid,selection,1,9,9);
            selection.SetPage(grid,true);
            Page(grid,selection,1,0,0);
            selection.SetPage(grid,true);
            Check(selection.Count==0,"completed and empty pages");
            Page(grid,selection,1,4,1);
            grid.Rows[1].Tag=J.D("id",2,"status","active","deleteToken","two");
            grid.Rows[2].Tag=J.D("id",3,"status","available");
            grid.Rows[3].Tag=J.D("id",4,"status","active"); // pending completion
            selection.SetPage(grid,true);
            Check(selection.Count==3&&selection.ActiveItems().Length==1,"keep completion and deletion separate");
            Page(grid,selection,5,1,0);
            grid.Rows[0].Tag=J.D("id",5,"status","active","deleteToken","five");
            selection.SetPage(grid,true);
            var quests=CleanupReview.Payload(9,selection.ActiveItems(),true);
            var qs=(Dictionary<string,object>[])quests["items"];
            Check(J.N(quests,"id")==9&&qs.Length==2&&J.N(qs[0],"questId")==2&&J.S(qs[1],"deleteToken")=="five","abandon across pages");
            grid.Rows[0].Tag=J.D("id",5,"status","active","deleteToken","changed");
            selection.Restore(grid.Rows[0],false,1);
            Check(selection.ActiveItems().Length==1&&!(bool)grid.Rows[0].Cells["pick"].Value,"changed quest");
            selection.SetPage(grid,false);
            Check(selection.ActiveItems().Length==0,"clear off-page quest picks");
            var bag=new BagSelection();
            var first=J.D("slot_index",7,"item_space",0,"item_key",61,"item_count",8,"deleteToken","slot7");
            var second=J.D("slot_index",8,"item_space",0,"item_key",61,"item_count",2,"deleteToken","slot8");
            var nonBag=J.D("slot_index",7,"item_space",2,"deleteToken","not-eligible");
            var locked=J.D("slot_index",9,"item_space",0);
            Check(bag.Set(second,true)&&bag.Set(first,true)&&bag.Set(first,true)&&bag.Count==2,"distinct stacks, no duplicate");
            Check(!bag.Set(nonBag,true)&&!bag.Set(locked,true)&&!bag.Restore(nonBag)&&bag.Restore(first),"hidden and protected slots");
            var items=CleanupReview.Payload(11,bag.Items(),false);
            var slots=(Dictionary<string,object>[])items["items"];
            Check(J.N(items,"id")==11&&slots.Length==2&&J.N(slots[0],"item")==61&&J.N(slots[0],"space")==0&&
                  J.N(slots[0],"count")==8&&J.N(slots[1],"slot")==8&&J.S(slots[1],"deleteToken")=="slot8","exact stack identity");
            Check(!bag.Restore(J.D("slot_index",7,"item_space",0,"deleteToken","new"))&&bag.Count==1,"changed stack");
            bag.Clear();
            Check(bag.Count==0&&!bag.Restore(second),"clear bag across pages");
            Console.WriteLine("Cleanup selection passed: active only, protected slots, same-item stacks, stale rows and payloads.");
            Console.WriteLine("Quest selection passed: nine rows, rewards, completed/empty, cross-page, cap, clear, retry.");
        }
    }
}
