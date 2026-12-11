// Copyright (c) 2026 eirros. All rights reserved.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace Dnf60Desktop
{
    internal sealed class BagSelection
    {
        // Only loose backpack items get a token. Selecting the same slot on
        // another search page cannot add a second copy of the same stack.
        private readonly Dictionary<int,Dictionary<string,object>> picks=new Dictionary<int,Dictionary<string,object>>();
        internal int Count {get{return picks.Count;}}
        internal static bool Eligible(Dictionary<string,object> item)
        {
            return J.N(item,"item_space")==0&&!String.IsNullOrEmpty(J.S(item,"deleteToken"));
        }
        internal bool Restore(Dictionary<string,object> item)
        {
            if(J.N(item,"item_space")!=0)return false;
            int slot=J.N(item,"slot_index");
            Dictionary<string,object> prior;
            if(!picks.TryGetValue(slot,out prior))return false;
            if(Eligible(item)&&J.S(item,"deleteToken")==J.S(prior,"deleteToken"))return true;
            picks.Remove(slot);
            return false;
        }
        internal bool Set(Dictionary<string,object> item,bool check)
        {
            if(J.N(item,"item_space")!=0)return false;
            int slot=J.N(item,"slot_index");
            if(check&&Eligible(item)){picks[slot]=item;return true;}
            picks.Remove(slot);return false;
        }
        internal void Clear(){picks.Clear();}
        internal Dictionary<string,object>[] Items(){return picks.OrderBy(x=>x.Key).Select(x=>x.Value).ToArray();}
    }

    internal static class CleanupReview
    {
        internal const string BagPath="/api/inventory/delete-batch";
        internal const string QuestPath="/api/quests/abandon-batch";
        internal static Dictionary<string,object> Payload(int id,Dictionary<string,object>[] rows,bool quests)
        {
            return J.D("id",id,"items",rows.Select(i=>quests?
                J.D("questId",J.N(i,"id"),"deleteToken",J.S(i,"deleteToken")):
                J.D("space",J.N(i,"item_space"),"slot",J.N(i,"slot_index"),"item",J.N(i,"item_key"),
                    "count",J.N(i,"item_count"),"deleteToken",J.S(i,"deleteToken"))).ToArray());
        }
        internal static bool Confirm(IWin32Window owner,int id,Dictionary<string,object>[] rows,bool quests,int skipped)
        {
            if(rows.Length==0)throw new InvalidOperationException(TrainerLanguage.T(quests?
                "请勾选进行中的任务。可接和已完成的任务不会被删除。":"请勾选普通背包中未锁定的物品。"));
            string title=TrainerLanguage.T(quests?"删除所选任务":"删除勾选物品");
            string text=TrainerLanguage.F(quests?
                "确认放弃角色 {0} 的 {1} 个进行中任务？进度会清除，已完成记录和奖励保留。":
                "确认删除角色 {0} 背包中的 {1} 格物品？每格都会整组删除。",id,rows.Length);
            if(skipped>0)text+="\r\n"+TrainerLanguage.F("另有 {0} 项不符合条件，将保留。",skipped);
            text+="\r\n"+TrainerLanguage.T("仅限角色离线时操作。删除前会自动备份存档。")+"\r\n\r\n";
            text+=String.Join("\r\n",rows.Select(i=>quests?
                "#"+J.S(i,"id")+"   "+TrainerLanguage.Content(J.S(i,"name")):
                TrainerLanguage.F("格 {0}",J.N(i,"slot_index"))+"   #"+J.S(i,"item_key")+"   "+
                TrainerLanguage.Content(J.S(i,"name"))+" × "+J.S(i,"item_count")));
            return TrainerDialogs.Show(owner,text,title,MessageBoxButtons.YesNo,
                MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)==DialogResult.Yes;
        }
    }

    internal sealed partial class TrainerWindow
    {
        private async Task DeleteCheckedBag()
        {
            int id=RequireRole();
            bag.EndEdit();
            var chosen=bag.Rows.Cast<DataGridViewRow>().Where(r=>Convert.ToBoolean(r.Cells["pick"].Value))
                .Select(r=>J.O(r.Tag)).ToArray();
            var rows=chosen.Where(BagSelection.Eligible).ToArray();
            if(!CleanupReview.Confirm(this,id,rows,false,chosen.Length-rows.Length))
            {SetStatus(TrainerLanguage.T("已取消删除，勾选已保留。"),false);return;}
            if(RequireRole()!=id)throw new InvalidOperationException(TrainerLanguage.T("所选角色已变化，请先刷新此页。"));
            var request=J.D("path",CleanupReview.BagPath,"body",CleanupReview.Payload(id,rows,false));
            var result=await Task.Run(()=>api.Post("/api/admin",request));
            await FetchRole(id);
            SetStatus(J.S(result,"message"),false);
        }
    }
}
