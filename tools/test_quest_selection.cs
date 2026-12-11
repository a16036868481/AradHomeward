// Compile with the trainer sources and /main:QuestSelectionCheck.
// Uses an in-memory grid only. No game service, character or save is needed.
using System;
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
            Console.WriteLine("Quest selection passed: nine rows, rewards, completed/empty, cross-page, cap, clear, retry.");
        }
    }
}
