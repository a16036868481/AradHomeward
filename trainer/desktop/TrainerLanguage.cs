// Copyright (c) 2026 eirros. All rights reserved.
// Custom contributions; see the project LICENSE.txt and retained third-party notices.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Drawing;
using System.Drawing.Text;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace Dnf60Desktop
{
    // This class translates display text only. No account, item definition, input,
    // selected value, grid cell value, or request payload is ever rewritten here.
    internal static class TrainerLanguage
    {
        private sealed class Template
        {
            internal Regex Pattern;
            internal string Target;
        }
        private sealed class LanguageState
        {
            internal string Locale;
            internal Dictionary<string,string> Ui=new Dictionary<string,string>(StringComparer.Ordinal);
            internal Dictionary<string,string> Content=new Dictionary<string,string>(StringComparer.Ordinal);
            internal readonly Dictionary<string,string> Sources=new Dictionary<string,string>(StringComparer.Ordinal);
            internal List<Template> Templates=new List<Template>();
            internal Dictionary<int,List<KeyValuePair<string,string>>> Segments=new Dictionary<int,List<KeyValuePair<string,string>>>();
            internal readonly Dictionary<string,string> Cache=new Dictionary<string,string>(StringComparer.Ordinal);
        }
        private sealed class CaptionState
        {
            internal bool Preserved,Updating,Attached;
            internal string Source,Rendered,AccessibleSource,DescriptionSource;
            internal readonly Dictionary<object,string> ColumnSources=new Dictionary<object,string>();
            internal readonly Dictionary<object,string> ColumnRendered=new Dictionary<object,string>();
        }
        private sealed class GridState
        {
            internal readonly HashSet<string> Ui=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            internal readonly HashSet<string> Content=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            internal readonly HashSet<ComboBox> EditingCombos=new HashSet<ComboBox>();
            internal bool Attached;
        }
        private sealed class TipBinding
        {
            internal ToolTip Tip;
            internal WeakReference Root;
            internal readonly Dictionary<Control,KeyValuePair<string,string>> Captions=new Dictionary<Control,KeyValuePair<string,string>>();
        }
        private static readonly object sync=new object();
        private static readonly ConditionalWeakTable<Control,CaptionState> captions=new ConditionalWeakTable<Control,CaptionState>();
        private static readonly ConditionalWeakTable<DataGridView,GridState> grids=new ConditionalWeakTable<DataGridView,GridState>();
        private static readonly List<WeakReference> roots=new List<WeakReference>();
        private static readonly List<TipBinding> tips=new List<TipBinding>();
        private static readonly Regex placeholder=new Regex(@"\{(?<n>\d+)(?:,-?\d+)?(?::[^{}]*)?\}",RegexOptions.CultureInvariant);
        private static readonly string[] supported={"zh-Hans","zh-Hant","en-US","ja-JP","ko-KR"};
        private static readonly string[][] builtInUiText =
        {
            new[] { "删除所选任务", "刪除所選任務", "Abandon selected", "選択したクエストを放棄", "선택 퀘스트 포기" },
            new[] { "删除勾选物品", "刪除勾選物品", "Delete checked items", "チェックした物品を削除", "체크한 아이템 삭제" },
            new[] { "删除当前行", "刪除目前列", "Delete current row", "現在の行を削除", "현재 행 삭제" },
            new[] { "已选 {0} 格", "已選 {0} 格", "{0} slots selected", "{0} 枠を選択中", "{0}칸 선택" },
            new[] { "格 {0}", "格 {0}", "Slot {0}", "枠 {0}", "{0}번 칸" },
            new[] { "（受保护）", "（受保護）", "(Protected)", "（保護中）", "(보호됨)" },
            new[] { "已取消删除，勾选已保留。", "已取消刪除，勾選已保留。", "Cancelled. Your selections have been kept.", "キャンセルしました。選択は維持されます。", "취소했습니다. 선택은 유지됩니다." },
            new[] { "请勾选进行中的任务。可接和已完成的任务不会被删除。", "請勾選進行中的任務。可接和已完成的任務不會被刪除。", "Select active quests. Available and completed quests are kept.", "進行中のクエストを選択してください。未受注・完了済みは対象外です。", "진행 중인 퀘스트를 선택하세요. 수락 가능하거나 완료된 퀘스트는 유지됩니다." },
            new[] { "请勾选普通背包中未锁定的物品。", "請勾選普通背包中未鎖定的物品。", "Check unlocked items in the regular bag.", "通常のバッグ内でロックされていない物品を選択してください。", "일반 가방에서 잠기지 않은 아이템을 선택하세요." },
            new[] { "确认放弃角色 {0} 的 {1} 个进行中任务？进度会清除，已完成记录和奖励保留。", "確認放棄角色 {0} 的 {1} 個進行中任務？進度會清除，已完成紀錄和獎勵保留。", "Abandon {1} active quests for character {0}? Their progress will be lost. Completed quests and rewards are kept.", "キャラクター {0} の進行中クエスト {1} 件を放棄しますか？進捗は失われます。完了記録と報酬は残ります。", "캐릭터 {0}의 진행 중인 퀘스트 {1}개를 포기할까요? 진행 내역은 사라집니다. 완료 기록과 보상은 유지됩니다." },
            new[] { "确认删除角色 {0} 背包中的 {1} 格物品？每格都会整组删除。", "確認刪除角色 {0} 背包中的 {1} 格物品？每格都會整組刪除。", "Delete {1} stacks from character {0}’s bag? The full quantity in each slot will be removed.", "キャラクター {0} のバッグから {1} 枠を削除しますか？各枠の全個数が失われます。", "캐릭터 {0}의 가방에서 {1}칸을 삭제할까요? 각 칸의 수량이 전부 삭제됩니다." },
            new[] { "另有 {0} 项不符合条件，将保留。", "另有 {0} 項不符合條件，將保留。", "{0} other selections will be kept.", "対象外の {0} 件は残ります。", "다른 {0}개는 삭제 대상이 아니므로 유지됩니다." },
            new[] { "仅限角色离线时操作。删除前会自动备份存档。", "僅限角色離線時操作。刪除前會自動備份存檔。", "The character must be offline. A save backup will be created first.", "キャラクターがオフラインの時のみ操作できます。削除前に自動でバックアップします。", "캐릭터가 오프라인일 때만 가능합니다. 삭제 전에 자동으로 백업합니다." },
            new[] { "离线批量删除仅限未锁定的普通背包物品。其他栏位请选中一行单独删除。", "離線批次刪除僅限未鎖定的普通背包物品。其他欄位請選取一列單獨刪除。", "Batch deletion requires an offline character and unlocked bag items. For other locations, select one row to delete.", "一括削除はオフライン時の未ロックのバッグ内の物品のみです。他の保管場所では 1 行ずつ削除してください。", "오프라인에서 잠기지 않은 일반 가방 아이템만 일괄 삭제할 수 있습니다. 다른 보관함은 한 줄씩 선택하세요." },
            new[] { "批量删除需要角色离线，请先退回角色选择界面。", "批次刪除需要角色離線，請先退回角色選擇畫面。", "Return to character selection before deleting a batch.", "一括削除する前にキャラクター選択画面に戻ってください。", "일괄 삭제 전에 캐릭터 선택 화면으로 돌아가세요." },
            new[] { "所选内容已变化或已锁定，整批未删除。请刷新后重新选择。", "所選內容已變更或已鎖定，整批未刪除。請重新整理後再選擇。", "A selection changed or is locked. Nothing was deleted. Refresh and select again.", "選択内容が変更またはロックされました。削除せずに中止しました。更新して選び直してください。", "선택 항목이 바뀌었거나 잠겼습니다. 삭제하지 않았습니다. 새로 고침 후 다시 선택하세요." },
            new[] { "暂时无法确认角色是否离线，请稍后重试。", "暫時無法確認角色是否離線，請稍後重試。", "Could not verify offline status. Try again later.", "オフライン状態を確認できません。後ほど再試行してください。", "오프라인 상태를 확인할 수 없습니다. 잠시 후 다시 시도하세요." },
            new[] { "存档暂时无法写入，整批未删除。请稍后重试。", "存檔暫時無法寫入，整批未刪除。請稍後重試。", "The save could not be written. Nothing was deleted. Try again later.", "保存できませんでした。削除せずに中止しました。後ほど再試行してください。", "저장할 수 없습니다. 삭제하지 않았습니다. 잠시 후 다시 시도하세요." },
            new[] { "已放弃 {0} 个进行中任务。", "已放棄 {0} 個進行中任務。", "Abandoned {0} active quests.", "進行中のクエストを {0} 件放棄しました。", "진행 중인 퀘스트 {0}개를 포기했습니다." },
            new[] { "已删除 {0} 格背包物品。", "已刪除 {0} 格背包物品。", "Deleted {0} bag stacks.", "バッグから {0} 枠を削除しました。", "가방 아이템 {0}칸을 삭제했습니다." },
            new[] { "批量删除参数无效，请重新选择。", "批次刪除參數無效，請重新選擇。", "Invalid batch. Select again.", "一括削除の指定が無効です。選び直してください。", "잘못된 삭제 요청입니다. 다시 선택하세요." },
            new[] { "请选择有效数量的任务或物品。", "請選擇有效數量的任務或物品。", "Select a valid number of quests or items.", "選択件数を確認してください。", "선택한 퀘스트 또는 아이템 수를 확인하세요." },
            new[] { "已选 {0} / {1} 项", "已選 {0} / {1} 項", "Selected {0} / {1}", "{0} / {1} 件を選択中", "{0} / {1}개 선택" },
            new[] { "其中 {0} 项不在本页", "其中 {0} 項不在本頁", "{0} selected elsewhere", "うち {0} 件はこのページ外", "다른 페이지에서 {0}개 선택" },
            new[] { "本批已满，剩余任务请分批选择。", "本批已滿，剩餘任務請分批選擇。", "Batch full. Select the rest in another batch.", "上限に達しました。残りは次の一括操作で選択してください。", "한도에 도달했습니다. 나머지는 다음에 선택하세요." },
            new[] { "为当前角色完成选中的 {0} 个任务并结算奖励？职业任务可能改变职业。", "為目前角色完成選取的 {0} 個任務並結算獎勵？職業任務可能改變職業。", "Complete {0} selected quests and grant the rewards to this character? Class quests may change their class.", "このキャラクターで選択した {0} 件のクエストを完了し、報酬を受け取りますか？ 転職クエストで職業が変わる場合があります。", "현재 캐릭터의 선택한 퀘스트 {0}개를 완료하고 보상을 받으시겠습니까? 전직 퀘스트로 직업이 바뀔 수 있습니다." },
            new[] { "商人位置查询", "商人位置查詢", "Merchant locations", "商人の場所", "상인 위치" },
            new[] { "搜索商品、编号、商人或地图", "搜尋商品、編號、商人或地圖", "Search goods, ID, merchant or map", "商品・番号・商人・マップを検索", "상품, 번호, 상인 또는 지도 검색" },
            new[] { "商人分类", "商人分類", "Merchant category", "商人の種類", "상인 분류" },
            new[] { "药剂投掷", "藥劑投擲", "Potions and throwables", "ポーション・投擲", "물약 및 투척" },
            new[] { "附魔宝珠", "附魔寶珠", "Enchanting beads", "付与用宝珠", "마법부여 보주" },
            new[] { "地区材料", "地區材料", "Regional materials", "地域素材", "지역 재료" },
            new[] { "晶体材料", "晶體材料", "Cube materials", "キューブ素材", "큐브 재료" },
            new[] { "特殊补给", "特殊補給", "Special supplies", "特殊な補給品", "특수 보급품" },
            new[] { "应用商人显示", "套用商人顯示", "Apply merchant visibility", "商人表示を適用", "상인 표시 적용" },
            new[] { "商人显示已保存，仅调整本机画面；约 2 秒后生效。", "商人顯示已儲存，僅調整本機畫面；約 2 秒後生效。", "Merchant visibility saved for this PC. Applied in about 2 seconds.", "このPCの商人表示を保存しました。約2秒後に反映します。", "이 PC의 상인 표시를 저장했습니다. 약 2초 후 적용됩니다." },
            new[] { "商人及其位置", "商人及其位置", "Merchants and locations", "商人と場所", "상인 및 위치" },
            new[] { "商人", "商人", "Merchant", "商人", "상인" },
            new[] { "所在地图", "所在地圖", "Map", "マップ", "지도" },
            new[] { "坐标", "座標", "Coordinates", "座標", "좌표" },
            new[] { "出售商品", "出售商品", "Goods for sale", "販売商品", "판매 상품" },
            new[] { "摊位商品", "攤位商品", "Stall goods", "露店の商品", "노점 상품" },
            new[] { "查询商人", "查詢商人", "Find merchants", "商人を検索", "상인 검색" },
            new[] { "正在查询商人位置…", "正在查詢商人位置…", "Looking up merchant locations…", "商人の場所を検索中…", "상인 위치 검색 중…" },
            new[] { "查询当前服务的常驻假人摊位，支持按商品名称或编号查找。重建摊位后请刷新；未启动服务时没有在售摊位。双击查看该摊商品。", "查詢目前服務的常駐假人攤位，可按商品名稱或編號查找。重建攤位後請重新整理；服務未啟動時沒有在售攤位。按兩下查看商品。", "Find permanent NPC stalls by item name or ID. Refresh after rebuilding stalls. Start the service to see active stock. Double-click for goods.", "常設NPC露店を商品名・番号で検索します。露店を再作成したら更新してください。稼働中のサービスが必要です。ダブルクリックで商品を表示します。", "아이템 이름이나 번호로 상설 NPC 노점을 검색합니다. 노점 재생성 후 새로 고침하세요. 서버가 실행 중이어야 합니다. 두 번 클릭하면 상품을 봅니다." },
            new[] { "当前查询找到 {0} 个常驻摊位。双击可看全部商品、库存和价格；按商品名称或编号也能搜索。", "目前找到 {0} 個常駐攤位。按兩下可查看全部商品、庫存和價格；可按商品名稱或編號搜尋。", "Found {0} permanent stalls. Double-click for all goods, stock and prices. Search by item name or ID.", "常設露店が{0}件見つかりました。ダブルクリックで全商品・在庫・価格を表示。商品名・番号でも検索できます。", "상설 노점 {0}개를 찾았습니다. 두 번 클릭하면 상품, 재고 및 가격을 봅니다. 아이템 이름이나 번호로도 검색할 수 있습니다." },
            new[] { "最低等级", "最低等級", "Min level", "最低レベル", "최소 레벨" },
            new[] { "最高等级", "最高等級", "Max level", "最高レベル", "최대 레벨" },
            new[] { "装备部位", "裝備部位", "Equipment slot", "装備部位", "장비 부위" },
            new[] { "全部部位", "全部部位", "All slots", "全部位", "모든 부위" },
            new[] { "物品排序", "物品排序", "Item order", "アイテムの並び順", "아이템 정렬" },
            new[] { "每页数量", "每頁數量", "Per page", "表示件数", "페이지당 개수" },
            new[] { "每页任务数", "每頁任務數", "Quests per page", "1ページのクエスト数", "페이지당 퀘스트 수" },
            new[] { "任务分组", "任務分組", "Quest group", "クエスト分類", "퀘스트 분류" },
            new[] { "任务排序", "任務排序", "Quest order", "クエストの並び順", "퀘스트 정렬" },
            new[] { "常规任务", "一般任務", "Regular quests", "通常クエスト", "일반 퀘스트" },
            new[] { "重复任务", "重複任務", "Repeatable quests", "繰り返しクエスト", "반복 퀘스트" },
            new[] { "编号从小到大", "編號從小到大", "ID: ascending", "ID：昇順", "번호 오름차순" },
            new[] { "编号从大到小", "編號從大到小", "ID: descending", "ID：降順", "번호 내림차순" },
            new[] { "名称正序", "名稱正序", "Name: A–Z", "名前：昇順", "이름 오름차순" },
            new[] { "名称倒序", "名稱倒序", "Name: Z–A", "名前：降順", "이름 내림차순" },
            new[] { "等级从低到高", "等級從低到高", "Level: low to high", "レベル：低い順", "레벨 낮은 순" },
            new[] { "等级从高到低", "等級從高到低", "Level: high to low", "レベル：高い順", "레벨 높은 순" },
            new[] { "类型正序", "類型正序", "Type: ascending", "種類：昇順", "종류 오름차순" },
            new[] { "类型倒序", "類型倒序", "Type: descending", "種類：降順", "종류 내림차순" },
            new[] { "稀有度从低到高", "稀有度從低到高", "Rarity: low to high", "レア度：低い順", "희귀도 낮은 순" },
            new[] { "稀有度从高到低", "稀有度從高到低", "Rarity: high to low", "レア度：高い順", "희귀도 높은 순" },
            new[] { "宠物装备", "寵物裝備", "Creature equipment", "クリーチャー装備", "크리쳐 장비" },
            new[] { "红色宠物装备", "紅色寵物裝備", "Red creature artifact", "赤のクリーチャー装備", "붉은 크리쳐 장비" },
            new[] { "蓝色宠物装备", "藍色寵物裝備", "Blue creature artifact", "青のクリーチャー装備", "푸른 크리쳐 장비" },
            new[] { "绿色宠物装备", "綠色寵物裝備", "Green creature artifact", "緑のクリーチャー装備", "녹색 크리쳐 장비" },
            new[] { "城镇移动速度", "城鎮移動速度", "Town movement speed", "街での移動速度", "마을 이동 속도" },
            new[] { "0% 停止移动，100% 为原速。", "0% 停止移動，100% 為原速。", "0% stops movement. 100% is normal speed.",
                "0% で移動停止、100% で通常の速度。", "0%는 이동 정지, 100%는 기본 속도입니다." },
            new[] { "请输入 0–100 的整数。", "請輸入 0–100 的整數。", "Enter a whole number from 0 to 100.",
                "0～100 の整数を入力してください。", "0~100 사이의 정수를 입력하세요." },
            new[] { "城镇移动速度已保存。", "城鎮移動速度已儲存。", "Town movement speed saved.",
                "街での移動速度を保存しました。", "마을 이동 속도를 저장했습니다." },
            new[] { "城镇移动速度保存失败，请重试。", "城鎮移動速度儲存失敗，請重試。", "Could not save the town movement speed. Try again.",
                "街での移動速度を保存できませんでした。再試行してください。", "마을 이동 속도를 저장하지 못했습니다. 다시 시도하세요." },
            new[] { "每张地图摆摊假人数", "每張地圖擺攤假人數", "Bot stall count per map",
                "マップごとのボット露店数", "지도별 봇 노점 수" },
            new[] { "每张有常驻摊位的地图按填写的总人数生成，包含材料、药剂和晶体摊。填 0 关闭常驻摊位，拍卖供货照常运行。",
                "每張有常駐攤位的地圖按填寫的總人數生成，包含材料、藥劑和晶體攤。填 0 關閉常駐攤位，拍賣供貨照常運作。",
                "Each market map gets the entered total across material, potion, and crystal stalls. Enter 0 to close regular stalls. Auction supply continues.",
                "各常設露店マップに、素材・薬剤・キューブの露店を入力した合計数だけ配置します。0 で常設露店を閉じても、競売への供給は続きます。",
                "상설 노점이 있는 지도마다 재료·물약·큐브 노점을 입력한 수만큼 배치합니다. 0으로 설정하면 상설 노점이 닫히며 경매 공급은 계속됩니다." },
            new[] { "保存后服务端会重建摊位或假人，已组队的假人可能短暂离队。",
                "儲存後伺服器會重建攤位或假人，已組隊的假人可能短暫離隊。",
                "Saving rebuilds the stalls or bots. Bots in a party may briefly leave.",
                "保存すると露店やボットが再生成されます。パーティー内のボットが一時的に離脱する場合があります。",
                "저장하면 노점이나 봇을 다시 생성합니다. 파티에 있는 봇은 잠시 나갈 수 있습니다." },
            new[] { "每张地图的常驻假人摊位数量为 0～20，包含材料、药剂及晶体摊。设为 0 关闭。",
                "每張地圖的常駐假人攤位數量為 0～20，包含材料、藥劑及晶體攤。設為 0 關閉。",
                "Number of regular bot stalls per market map (0–20), including material, potion, and crystal stalls. Set 0 to close them.",
                "常設ボット露店の数はマップごとに 0～20 軒です。素材・薬剤・キューブの露店を含みます。0 で閉じます。",
                "시장 지도당 상설 봇 노점 수는 0~20입니다. 재료·물약·큐브 노점이 포함되며, 0은 닫기입니다." },
            new[] { "此旧键仅供兼容。请用 BotsPerRegion 控制常驻假人摊位。",
                "此舊鍵僅供相容。請用 BotsPerRegion 控制常駐假人攤位。",
                "This key is kept for compatibility. Use BotsPerRegion to control regular bot stalls.",
                "この旧設定は互換性のために残っています。常設ボット露店の設定には BotsPerRegion を使います。",
                "이 키는 호환성을 위해 유지됩니다. 상설 봇 노점은 BotsPerRegion으로 조절합니다." },
            new[] { "设为 0 暂停可选玩法。常驻假人摊位有自己的数量设置，拍卖供货照常运行。",
                "設為 0 暫停可選玩法。常駐假人攤位有自己的數量設定，拍賣供貨照常運作。",
                "Set 0 to pause optional activities. Regular bot stalls have their own limit. Auction supply continues.",
                "0 で任意の機能を一時停止します。常設ボット露店には個別の上限があります。オークションへの供給は続きます。",
                "0으로 설정하면 선택 활동을 일시 중지합니다. 상설 봇 노점은 별도 한도를 사용하며 경매 공급은 계속됩니다." },
            new[] { "玩家对假人伤害倍率（%）", "玩家對假人傷害倍率（%）", "Damage dealt to duel bots (%)",
                "決闘ボットへのダメージ倍率（%）", "결투 봇에게 주는 피해 배율(%)" },
            new[] { "玩家对决斗假人的伤害倍率为 1%～1000%，默认 100%。新一局生效。",
                "玩家對決鬥假人的傷害倍率為 1%～1000%，預設 100%。新一局生效。",
                "Damage multiplier against duel bots, 1% to 1000% (default 100%). Applies to the next duel.",
                "決闘ボットへのダメージ倍率は 1%～1000%（既定値 100%）。次の決闘から適用されます。",
                "결투 봇에게 주는 피해 배율은 1%~1000%이며 기본값은 100%입니다. 다음 결투부터 적용됩니다." },
            new[] { "GM 指令已关闭。若卡在赛丽亚房间，请重新选择角色。", "GM 指令已關閉。若卡在賽麗亞房間，請重新選擇角色。",
                "GM commands are disabled. If you are stuck in Seria's room, reselect your character.",
                "GM コマンドを無効にしました。セリアの部屋から出られない場合は、キャラクターを選択し直してください。",
                "GM 명령을 껐습니다. 세리아 방에서 나갈 수 없다면 캐릭터를 다시 선택하세요." },
            new[] { "此账号已关闭 GM 指令。请返回角色选择后再修改。", "此帳號已關閉 GM 指令。請返回角色選擇後再修改。",
                "GM commands are disabled for this account. Return to character selection before editing.",
                "このアカウントでは GM コマンドが無効です。キャラクター選択に戻ってから編集してください。",
                "이 계정의 GM 명령이 꺼져 있습니다. 캐릭터 선택 화면으로 돌아간 뒤 수정하세요." },
            new[] { "已发放 {0} 个附件，请从游戏邮箱领取", "已發放 {0} 個附件，請從遊戲信箱領取",
                "Sent {0} attachment(s). Collect them from your in-game mailbox.",
                "添付アイテムを {0} 件送信しました。ゲーム内の郵便箱から受け取ってください。",
                "첨부 아이템 {0}개를 보냈습니다. 게임 우편함에서 받으세요." },
            new[] { "活动", "活動", "Event", "イベント", "이벤트" },
            new[] { "配置效果", "設定效果", "Configured effect", "設定した効果", "설정 효과" },
            new[] { "按活动编号配置…", "依活動編號設定…", "Configure by event ID…", "イベント ID で設定…", "이벤트 ID로 설정…" },
            new[] { "选择活动效果并安排开启时间。", "選擇活動效果並安排開始時間。", "Choose an event effect and schedule its start.",
                "イベントの効果と開始日時を設定します。", "이벤트 효과와 시작 시간을 설정합니다." },
            new[] { "活动效果", "活動效果", "Event effect", "イベント効果", "이벤트 효과" },
            new[] { "原经验（1 倍）", "原經驗（1 倍）", "Normal XP (1×)", "通常の経験値（1 倍）", "기본 경험치(1배)" },
            new[] { "1.5 倍经验", "1.5 倍經驗", "1.5× XP", "経験値 1.5 倍", "경험치 1.5배" },
            new[] { "双倍经验（2 倍）", "雙倍經驗（2 倍）", "Double XP (2×)", "経験値 2 倍", "경험치 2배" },
            new[] { "三倍经验（3 倍）", "三倍經驗（3 倍）", "Triple XP (3×)", "経験値 3 倍", "경험치 3배" },
            new[] { "五倍经验（5 倍）", "五倍經驗（5 倍）", "Quintuple XP (5×)", "経験値 5 倍", "경험치 5배" },
            new[] { "自定义倍率…", "自訂倍率…", "Custom multiplier…", "倍率を指定…", "배율 직접 설정…" },
            new[] { "自定义倍率（倍）", "自訂倍率（倍）", "Custom multiplier (×)", "指定倍率（倍）", "사용자 지정 배율(배)" },
            new[] { "自定义百分比…", "自訂百分比…", "Custom percentage…", "割合を指定…", "퍼센트 직접 설정…" },
            new[] { "自定义百分比（%）", "自訂百分比（%）", "Custom percentage (%)", "指定割合（%）", "사용자 지정 퍼센트(%)" },
            new[] { "通关经验 ×{0}", "通關經驗 ×{0}", "Clear XP ×{0}", "クリア経験値 ×{0}", "클리어 경험치 ×{0}" },
            new[] { "通关结算示例 {0:N0} → {1:N0} 经验", "通關結算範例 {0:N0} → {1:N0} 經驗",
                "Example clear reward {0:N0} → {1:N0} XP", "クリア経験値の例 {0:N0} → {1:N0}", "클리어 경험치 예시 {0:N0} → {1:N0}" },
            new[] { "基础掉落概率 ×{0}", "基礎掉落機率 ×{0}", "Base drop chance ×{0}", "基本ドロップ率 ×{0}", "기본 드롭 확률 ×{0}" },
            new[] { "概率示例 {0}% → {1}%", "機率範例 {0}% → {1}%", "Example chance {0}% → {1}%", "確率の例 {0}% → {1}%", "확률 예시 {0}% → {1}%" },
            new[] { "通关经验 +{0}%", "通關經驗 +{0}%", "Clear XP +{0}%", "クリア経験値 +{0}%", "클리어 경험치 +{0}%" },
            new[] { "{0}% 概率得双倍翻牌奖励", "{0}% 機率獲得雙倍翻牌獎勵", "{0}% chance of double paid-card rewards",
                "ゴールドカード報酬が 2 倍になる確率 {0}%", "골드 카드 보상 2배 확률 {0}%" },
            new[] { "副本疲劳消耗归零，疲劳耗尽也可进入需要疲劳的副本。", "副本疲勞消耗歸零，疲勞耗盡也能進入需要疲勞的副本。",
                "Fatigue costs are zero, and you can enter fatigue dungeons with no fatigue left.",
                "ダンジョンの疲労度消費が 0 になり、疲労度を使い切っても対象のダンジョンに入れます。",
                "던전 입장과 진행에 피로도가 소모되지 않으며, 남은 피로도가 없어도 해당 던전에 입장할 수 있습니다." },
            new[] { "副本免疲劳", "副本免疲勞", "Zero dungeon fatigue cost", "ダンジョン疲労度消費 0", "던전 피로도 소모 0" },
            new[] { "副本通关时按所选倍率计算基础通关经验。", "副本通關時按所選倍率計算基礎通關經驗。",
                "Multiplies base clear XP by the selected amount at dungeon settlement.",
                "ダンジョンクリア時の基本経験値に選択した倍率を適用します。",
                "던전 클리어 정산 시 기본 경험치에 선택한 배율을 적용합니다." },
            new[] { "普通随机掉落、深渊掉落和通关翻牌装备的基础掉落概率按所选倍数计算。",
                "一般隨機掉落、深淵掉落和通關翻牌裝備的基礎掉落機率按所選倍數計算。",
                "Multiplies the base chance for standard random monster drops, Hell Party drops, and equipment from clear cards.",
                "通常のランダムドロップ、ヘルパーティーのドロップ、クリアカードから出る装備の基本確率に適用します。",
                "일반 무작위 드롭, 지옥파티 드롭, 클리어 카드 장비의 기본 드롭 확률에 배율을 적용합니다." },
            new[] { "按当天累计消耗的疲劳分档增加通关经验，达到指定档位时返还疲劳。",
                "依當天累計消耗的疲勞分級增加通關經驗，達到指定門檻時返還疲勞。",
                "Grants extra clear XP by daily fatigue tiers and restores fatigue at designated thresholds.",
                "当日の累計疲労度に応じてクリア経験値が増え、所定の段階で疲労度が回復します。",
                "당일 누적 피로도 소모량에 따라 클리어 경험치가 증가하고, 정해진 구간에서 피로도를 회복합니다." },
            new[] { "分档增加经验并返还疲劳", "分級增加經驗並返還疲勞", "Tiered XP and fatigue refunds", "段階別の経験値増加と疲労度回復", "구간별 추가 경험치와 피로도 회복" },
            new[] { "有活动怪物配置的常规副本可在部分房间额外刷出活动怪物。出现机会和种类由副本配置决定。",
                "有活動怪物設定的一般副本，部分房間可能額外出現活動怪物。出現機會和種類依副本設定。",
                "Extra event monsters can spawn in some rooms of configured dungeons. Dungeon settings determine their types and chances.",
                "対応ダンジョンの一部の部屋にイベントモンスターが追加出現します。種類と確率はダンジョン設定に従います。",
                "설정된 일반 던전의 일부 방에 이벤트 몬스터가 추가로 등장할 수 있습니다. 종류와 확률은 던전 설정을 따릅니다." },
            new[] { "副本追加活动怪物", "副本追加活動怪物", "Extra event monsters", "イベントモンスターが追加出現", "던전 이벤트 몬스터 추가 등장" },
            new[] { "至少两人组队且有女枪手时，全队通关时按基础经验获得一次额外经验。",
                "至少兩人組隊且有女槍手時，全隊在通關時按基礎經驗獲得一次額外經驗。",
                "In groups of two or more with a Female Gunner, each member receives one bonus based on base clear XP.",
                "2 人以上のパーティーに女性ガンナーがいると、全員が基本クリア経験値に応じたボーナスを 1 回受け取ります。",
                "여성 거너가 포함된 2인 이상 파티는 모든 파티원이 기본 클리어 경험치에 비례한 보너스를 한 번 받습니다." },
            new[] { "活动期间新建女枪手时，背包会收到一个女枪手的成长礼盒（Lv.1）。",
                "活動期間新建女槍手時，背包會收到一個女槍手的成長禮盒（Lv.1）。",
                "A Female Gunner created during the event receives one Lv. 1 Female Gunner Growth Box in the inventory.",
                "イベント期間中に女性ガンナーを作成すると、インベントリに女性ガンナー成長ボックス（Lv.1）が 1 個届きます。",
                "이벤트 기간에 여성 거너를 생성하면 인벤토리에 여성 거너 성장 상자(Lv.1) 1개가 지급됩니다." },
            new[] { "新建女枪手送成长礼盒", "新建女槍手送成長禮盒", "Growth Box for new Female Gunners", "新規女性ガンナーに成長ボックス", "신규 여성 거너에게 성장 상자 지급" },
            new[] { "卡坤武器兑换", "卡坤武器兌換", "Kagon’s Weapon Exchange", "カゴンの武器交換", "카곤의 무기 교환" },
            new[] { "5 级起每个角色可在卡坤处领取一次本职业成长礼盒。25 级起可用任一旧版兑换券换取一件职业成长武器。",
                "5 級起每個角色可在卡坤處領取一次本職業成長禮盒。25 級起可用任一舊版兌換券換取一件職業成長武器。",
                "From Lv. 5, each character can claim one class Growth Box from Kagon. From Lv. 25, trade either legacy coupon for a Growth Weapon for your class.",
                "レベル5からカゴンで職業別の成長ボックスをキャラクターごとに1個受け取れます。レベル25からはどちらの旧交換券でも自職の成長武器1個と交換できます。",
                "5레벨부터 캐릭터당 직업에 맞는 성장 상자 1개를 카곤에게서 받을 수 있습니다. 25레벨부터 기존 교환권 두 종류 중 하나로 직업에 맞는 성장 무기 1개를 교환할 수 있습니다." },
            new[] { "每张券可换一件职业成长武器", "每張券可換一件職業成長武器", "One class Growth Weapon per coupon", "交換券1枚で自職の成長武器1個", "교환권 1장당 직업 성장 무기 1개" },
            new[] { "结束时间（不勾选为不限）", "結束時間（不勾選為不限）", "End time (optional)", "終了日時（任意）", "종료 시간(선택)" },
            new[] { "通关后用金币翻牌时，有机会获得双倍道具和金币奖励。翻牌费只收一次。",
                "通關後用金幣翻牌時，有機會獲得雙倍道具和金幣獎勵。翻牌費只收一次。",
                "Paid clear cards can award double items and gold for a single card fee.",
                "クリア後のゴールドカードで、アイテムとゴールドの報酬が 2 倍になる場合があります。料金はカード 1 枚分です。",
                "클리어 후 골드 카드에서 아이템과 골드를 두 배로 받을 수 있습니다. 카드 비용은 한 번만 차감됩니다." },
            new[] { "至少两人组队且同时有男性和女性角色时，全队获得额外通关经验。此活动也开放情人节任务。",
                "至少兩人組隊且同時有男性和女性角色時，全隊獲得額外通關經驗。此活動也開放情人節任務。",
                "A group of at least two with both male and female characters earns extra clear XP. Enables Valentine's event quests.",
                "2 人以上で男性と女性のキャラクターがいるパーティーは、全員が追加のクリア経験値を得ます。バレンタインクエストも開放します。",
                "남성과 여성 캐릭터가 모두 포함된 2인 이상 파티는 추가 클리어 경험치를 받습니다. 밸런타인데이 퀘스트도 열립니다." },
            new[] { "开放赛丽亚装饰任务。击败怪物有机会掉落红纸和鞭炮，概率按服务端设置计算。",
                "開放賽麗亞裝飾任務。擊敗怪物有機會掉落紅紙和鞭炮，機率依伺服器設定。",
                "Enables Seria decoration quests. Defeated monsters can drop Red Paper and Firecrackers at the configured server rates.",
                "セリアの飾り付けクエストを開放します。モンスターが赤い紙と爆竹を落とす確率はサーバー設定に従います。",
                "세리아 장식 퀘스트가 열립니다. 몬스터 처치 시 서버에 설정된 확률로 붉은 종이와 폭죽이 드롭됩니다." },
            new[] { "装饰任务与材料掉落", "裝飾任務與材料掉落", "Decoration quests and material drops", "飾り付けクエストと素材ドロップ", "장식 퀘스트와 재료 드롭" },
            new[] { "停用道具通关经验加成", "停用道具通關經驗加成", "Disable item clear XP bonuses", "アイテムのクリア経験値ボーナスを無効化", "아이템 클리어 경험치 보너스 끄기" },
            new[] { "副本结算时，道具提供的额外通关经验设为 0。", "副本結算時，道具提供的額外通關經驗設為 0。",
                "Sets extra clear XP from items to zero at dungeon settlement.",
                "ダンジョンのクリア時にアイテムによる追加経験値を 0 にします。",
                "던전 정산 시 아이템이 제공하는 추가 클리어 경험치를 0으로 설정합니다." },
            new[] { "道具通关经验加成为 0", "道具通關經驗加成為 0", "Item clear XP bonuses set to zero", "アイテムのクリア経験値ボーナス 0", "아이템 클리어 경험치 보너스 0" },
            new[] { "旧版客户端活动 {0}", "舊版用戶端活動 {0}", "Legacy client event {0}", "旧クライアントイベント {0}", "구형 클라이언트 이벤트 {0}" },
            new[] { "开启该编号对应的客户端内置活动表现。", "開啟該編號對應的用戶端內建活動效果。",
                "Enables the client-side behavior built in for this event ID.",
                "この ID に対応するクライアント内蔵イベントの演出を有効にします。",
                "이 번호에 해당하는 클라이언트 내장 이벤트 효과를 켭니다." },
            new[] { "客户端内置活动效果", "用戶端內建活動效果", "Built-in client event effect", "クライアント内蔵効果", "클라이언트 내장 효과" },
            new[] { "活动 {0}", "活動 {0}", "Event {0}", "イベント {0}", "이벤트 {0}" },
            new[] { "请选择列表中有明确效果的活动。已有记录可在这里关闭。", "請選擇清單中有效果說明的活動。已有記錄可在此關閉。",
                "Choose a listed event with a defined effect. You can disable an existing entry here.",
                "一覧から効果が指定されているイベントを選んでください。既存の設定はここで終了できます。",
                "목록에서 효과가 정의된 이벤트를 선택하세요. 기존 항목은 여기에서 끌 수 있습니다." },
            new[] { "当前版本未支持", "目前版本未支援", "Unsupported in this version", "現行バージョンでは未対応", "현재 버전에서 미지원" },
            new[] { "旧配置需重新选择效果", "舊設定需要重新選擇效果", "Choose a valid effect for this old setting",
                "旧設定の効果を選び直してください", "이전 설정의 효과를 다시 선택하세요" },
            new[] { "结束时间（当前版本请留空）", "結束時間（目前版本請留空）", "End time (leave unset in this version)",
                "終了日時（このバージョンでは未設定）", "종료 시간(이 버전에서는 미설정)" },
            new[] { "关闭活动「{0}」？", "關閉活動「{0}」？", "Disable \"{0}\"?", "「{0}」を終了しますか？", "‘{0}’ 이벤트를 종료할까요?" }
        };
        private static volatile LanguageState current;
        private static string checkInstallation,checkLocale;
        private static System.Windows.Forms.Timer timer;
        private static long lastProbe;
        private static string signature;
        private static PrivateFontCollection fonts;
        private static HashSet<string> installedFonts;
        private static int fallbackRegistration;
        private static IntPtr fallbackMemory;
        private static GCHandle fallbackBytes;
        private static readonly Dictionary<string,Font> fontCache=new Dictionary<string,Font>();
        [DllImport("gdi32.dll",CharSet=CharSet.Unicode)] private static extern int AddFontResourceEx(string file,uint flags,IntPtr reserved);
        [DllImport("gdi32.dll")] private static extern IntPtr AddFontMemResourceEx(IntPtr data,uint size,IntPtr reserved,ref uint count);
        [DllImport("user32.dll",EntryPoint="SendMessageW",CharSet=CharSet.Unicode)] private static extern IntPtr SendCue(IntPtr handle,int message,IntPtr w,string text);
        internal static event EventHandler Changed;
        internal static string Locale {get{Initialize();return current.Locale;}}
        internal static int UiEntryCount {get{Initialize();return current.Ui.Count;}}
        internal static int ContentEntryCount {get{Initialize();return current.Content.Count;}}

        internal static void Initialize()
        {
            if(current!=null)return;
            lock(sync){if(current==null){current=Load(ReadLocale());signature=FileSignature();}}
        }
        private static string Folder {get{return Path.Combine(checkInstallation??Program.Root,"localization");}}
        // Used by the isolated self-check harness. This never writes selected.ini,
        // changes saves, or starts any product/service process.
        internal static void UseForCheck(string installation,string locale)
        {
            if(String.IsNullOrWhiteSpace(installation)||!Directory.Exists(installation))throw new ArgumentException("Invalid check installation.");
            if(locale!=null&&!supported.Contains(locale))throw new ArgumentException("Unsupported check language.");
            checkInstallation=Path.GetFullPath(installation);checkLocale=locale;current=Load(locale??ReadLocale());signature=FileSignature();
        }
        private static string ReadLocale()
        {
            if(checkLocale!=null)return checkLocale;
            try
            {
                string file=Path.Combine(Folder,"selected.ini");
                using(var reader=new StreamReader(file,Encoding.UTF8,true))
                    while(!reader.EndOfStream)
                    {
                        string line=reader.ReadLine().Trim();int equals=line.IndexOf('=');
                        if(equals>0&&String.Equals(line.Substring(0,equals).Trim(),"Language",StringComparison.OrdinalIgnoreCase))
                        {string value=line.Substring(equals+1).Trim();return supported.FirstOrDefault(id=>String.Equals(id,value,StringComparison.OrdinalIgnoreCase))??"zh-Hans";}
                    }
            }
            catch(IOException){}catch(UnauthorizedAccessException){}
            return "zh-Hans";
        }
        private static string FileSignature()
        {
            var names=new List<string>{Path.Combine(Folder,"selected.ini")};string locale=ReadLocale();
            names.Add(Path.Combine(Folder,"trainer",locale+".json"));names.Add(Path.Combine(Folder,"trainer","content-"+locale+".json"));
            names.Add(Path.Combine(Folder,"packs",locale+".arlp"));
            return String.Join(";",names.Select(name=>{var f=new FileInfo(name);return f.Exists?f.Length+":"+f.LastWriteTimeUtc.Ticks:"missing";}));
        }
        internal static bool ReloadIfChanged()
        {
            Initialize();
            // Keep confirmations and their typed/default choices stable until
            // the user closes the modal operation; retry on the next timer tick.
            if(Application.OpenForms.Cast<Form>().Any(form=>form.Visible&&form.Modal))return false;
            string next;
            try{next=FileSignature();}catch(IOException){return false;}catch(UnauthorizedAccessException){return false;}
            if(next==signature)return false;
            LanguageState loaded;
            try{loaded=Load(ReadLocale());}
            catch(InvalidDataException){return false;}catch(IOException){return false;}catch(UnauthorizedAccessException){return false;}
            catch(ArgumentException){return false;}catch(InvalidOperationException){return false;}
            lock(sync){current=loaded;signature=next;}
            Reapply();var changed=Changed;if(changed!=null)changed(null,EventArgs.Empty);return true;
        }
        private static LanguageState Load(string locale)
        {
            var state=new LanguageState {Locale=locale};
            ReadJson(Path.Combine(Folder,"trainer",locale+".json"),state.Ui);
            int language = Array.IndexOf(supported, locale);
            foreach (string[] translations in builtInUiText)
                state.Ui[translations[0]] = translations[language];
            ReadPack(Path.Combine(Folder,"packs",locale+".arlp"),state.Content);
            ReadJson(Path.Combine(Folder,"trainer","content-"+locale+".json"),state.Content);
            foreach(var row in state.Ui)if(row.Key!=row.Value&&placeholder.IsMatch(row.Key))
            {
                var matches=placeholder.Matches(row.Key);var groups=new HashSet<string>();var pattern=new StringBuilder("\\A");int start=0;
                foreach(Match m in matches)
                {
                    pattern.Append(Regex.Escape(row.Key.Substring(start,m.Index-start)));string n="p"+m.Groups["n"].Value;
                    pattern.Append(groups.Add(n)?"(?<"+n+">.*?)":"\\k<"+n+">");start=m.Index+m.Length;
                }
                pattern.Append(Regex.Escape(row.Key.Substring(start))).Append("\\z");
                state.Templates.Add(new Template {Pattern=new Regex(pattern.ToString(),RegexOptions.Singleline|RegexOptions.CultureInvariant,TimeSpan.FromMilliseconds(60)),Target=row.Value});
            }
            state.Templates=state.Templates.OrderByDescending(row=>row.Pattern.ToString().Length).ToList();
            // Public descriptions must prefer game semantics. The destructive
            // confirmation keyword is a UI instruction, never a stat fragment.
            foreach(var row in state.Ui.Where(pair=>pair.Key!="恢复").Concat(state.Content))
            {
                string source=row.Key;
                if(source.Length<2||source.Length>4096||source[0]=='@'||source==row.Value||placeholder.IsMatch(source)||source.IndexOf('%')>=0||!HasHan(source))continue;
                int key=(source[0]<<16)|source[1];List<KeyValuePair<string,string>> list;
                if(!state.Segments.TryGetValue(key,out list))state.Segments[key]=list=new List<KeyValuePair<string,string>>();
                list.Add(row);
            }
            foreach(var key in state.Segments.Keys.ToArray())state.Segments[key]=state.Segments[key].GroupBy(p=>p.Key,StringComparer.Ordinal).Select(g=>g.Last()).OrderByDescending(p=>p.Key.Length).ToList();
            foreach(var row in state.Ui)if(!state.Sources.ContainsKey(row.Value))state.Sources[row.Value]=row.Key;
            return state;
        }
        private static void ReadJson(string file,Dictionary<string,string> into)
        {
            if(!File.Exists(file))return;
            var serializer=new JavaScriptSerializer {MaxJsonLength=64*1024*1024,RecursionLimit=30};
            var rows=serializer.DeserializeObject(File.ReadAllText(file,Encoding.UTF8)) as Dictionary<string,object>;
            if(rows==null)throw new InvalidDataException("Invalid trainer language dictionary.");
            // Flat dictionaries are the shipped format. An explicit strings wrapper is
            // accepted for future catalogues without treating metadata as translations.
            object wrapped;if(rows.TryGetValue("strings",out wrapped)&&wrapped is Dictionary<string,object>)rows=(Dictionary<string,object>)wrapped;
            foreach(var row in rows)if(row.Value is string&&!String.IsNullOrEmpty(row.Key)&&!String.IsNullOrEmpty((string)row.Value))into[row.Key]=(string)row.Value;
        }
        private static void ReadPack(string file,Dictionary<string,string> into)
        {
            if(!File.Exists(file))return;
            using(var stream=new FileStream(file,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))
            using(var reader=new BinaryReader(stream,Encoding.Unicode))
            {
                if(stream.Length<12)return;byte[] magic=reader.ReadBytes(8);
                if(magic[0]!='A'||magic[1]!='R'||magic[2]!='L'||magic[3]!='P'||magic[4]!=1)return;
                uint count=reader.ReadUInt32();if(count>300000)throw new InvalidDataException("Invalid language pack entry count.");
                for(uint i=0;i<count;i++)
                {
                    if(stream.Length-stream.Position<8)throw new InvalidDataException("Truncated language pack.");
                    uint a=reader.ReadUInt32(),b=reader.ReadUInt32();
                    if(a==0||b==0||a>1000000||b>1000000||(long)(a+b)*2>stream.Length-stream.Position)throw new InvalidDataException("Invalid language pack entry.");
                    string source=Encoding.Unicode.GetString(reader.ReadBytes((int)a*2));string target=Encoding.Unicode.GetString(reader.ReadBytes((int)b*2));
                    if(!source.StartsWith("@",StringComparison.Ordinal)&&ValidDisplay(source,target))into[source]=target;
                }
            }
        }
        private static bool HasHan(string text){foreach(char c in text)if(c>='\u3400'&&c<='\u9fff')return true;return false;}
        private static bool ValidDisplay(string source,string target)
        {
            if(target.IndexOf('\uFFFD')>=0||target.IndexOf('\u2047')>=0||target.Any(value=>value>='\uE000'&&value<='\uF8FF'))return false;
            return Regex.Matches(target,@"\?\?").Count<=Regex.Matches(source,@"\?\?").Count;
        }
        private static string Exact(LanguageState state,string source)
        {string target;return state.Ui.TryGetValue(source,out target)||state.Content.TryGetValue(source,out target)?target:null;}
        private static string ContentExact(LanguageState state,string source)
        {string target;return state.Content.TryGetValue(source,out target)||source!="恢复"&&state.Ui.TryGetValue(source,out target)?target:null;}
        private static string Remember(LanguageState state,string source,string target)
        {if(source!=target)lock(state.Sources){if(state.Sources.Count<20000&&!state.Sources.ContainsKey(target))state.Sources[target]=source;}return target;}
        private static string Original(LanguageState state,string text)
        {if(text==null)return null;string source;lock(state.Sources)return state.Sources.TryGetValue(text,out source)?source:text;}

        internal static string T(string source)
        {
            if(String.IsNullOrEmpty(source))return source??"";Initialize();var state=current;if(state.Locale=="zh-Hans")return source;
            string target=Exact(state,source);if(target!=null)return Remember(state,source,target);
            if(!HasHan(source))return source;
            foreach(var template in state.Templates)
            {
                Match match;try{match=template.Pattern.Match(source);}catch(RegexMatchTimeoutException){continue;}
                if(match.Success)return Remember(state,source,placeholder.Replace(template.Target,m=>match.Groups["p"+m.Groups["n"].Value].Value));
            }
            if(source.IndexOf('\n')>=0)return Remember(state,source,String.Join("\n",source.Replace("\r\n","\n").Split('\n').Select(T)));
            string trim=source.Trim();if(trim!=source&&(target=Exact(state,trim))!=null)return Remember(state,source,source.Substring(0,source.IndexOf(trim,StringComparison.Ordinal))+target+source.Substring(source.IndexOf(trim,StringComparison.Ordinal)+trim.Length));
            return source;
        }
        internal static string F(string source,params object[] values)
        {string target=String.Format(CultureInfo.CurrentCulture,T(source),values);return Remember(current,String.Format(CultureInfo.CurrentCulture,source,values),target);}

        // Call only for public game definitions, descriptions and translated UI
        // explanations. Player/account/mail author strings must never enter this path.
        internal static string Content(string source)
        {
            if(String.IsNullOrEmpty(source))return source??"";Initialize();var state=current;if(state.Locale=="zh-Hans")return source;
            string target=ContentExact(state,source);if(target!=null)return target;
            lock(state.Cache){if(state.Cache.TryGetValue(source,out target))return target;}
            var output=new StringBuilder(source.Length+32);int offset=0;
            while(offset<source.Length)
            {
                bool found=false;List<KeyValuePair<string,string>> list;
                if(offset+1<source.Length&&state.Segments.TryGetValue((source[offset]<<16)|source[offset+1],out list))
                    foreach(var row in list)if(row.Key.Length<=source.Length-offset&&String.CompareOrdinal(source,offset,row.Key,0,row.Key.Length)==0)
                    {output.Append(row.Value);offset+=row.Key.Length;found=true;break;}
                if(!found)output.Append(source[offset++]);
            }
            target=output.ToString();
            lock(state.Cache){if(state.Cache.Count>=8192)state.Cache.Clear();state.Cache[source]=target;}
            return target;
        }
        internal static string Display(string source){string ui=T(source);return ui!=source?ui:Content(source);}

        internal static Font Font(float size,FontStyle style)
        {
            Initialize();
            lock(sync)
            {
                if(fonts==null)
                {
                    fonts=new PrivateFontCollection();string file=Path.Combine(Folder,"fonts","NotoSansCJK-Regular.ttc");
                    if(File.Exists(file)){AddFontResourceEx(file,0x10,IntPtr.Zero);fonts.AddFontFile(file);}
                    string fallback=Path.Combine(Folder,"fonts","AradReturnUI.ttf");
                    if(File.Exists(fallback))
                    {
                        fallbackRegistration=AddFontResourceEx(fallback,0x10,IntPtr.Zero);
                        if(fallbackRegistration==0)
                        {
                            // The font service may not read a sandboxed installation
                            // path. Embed it privately in this process; this changes
                            // no system fonts, policy or other application process.
                            byte[] bytes=File.ReadAllBytes(fallback);fallbackBytes=GCHandle.Alloc(bytes,GCHandleType.Pinned);uint count=0;
                            fallbackMemory=AddFontMemResourceEx(fallbackBytes.AddrOfPinnedObject(),(uint)bytes.Length,IntPtr.Zero,ref count);
                            if(fallbackMemory!=IntPtr.Zero)fallbackRegistration=(int)count;else fallbackBytes.Free();
                        }
                        fonts.AddFontFile(fallback);
                    }
                }
                if(installedFonts==null)using(var installed=new InstalledFontCollection())installedFonts=new HashSet<string>(installed.Families.Select(value=>value.Name),StringComparer.OrdinalIgnoreCase);
                string[] native=current.Locale=="ko-KR"?new[]{"Malgun Gothic","Noto Sans KR"}:
                    current.Locale=="ja-JP"?new[]{"Yu Gothic UI","Meiryo UI","MS UI Gothic"}:
                    current.Locale=="zh-Hant"?new[]{"Microsoft JhengHei UI","Microsoft JhengHei","Microsoft YaHei UI"}:
                    current.Locale=="en-US"?new[]{"Segoe UI","Arial"}:new[]{"Microsoft YaHei UI","Microsoft YaHei","Noto Sans SC"};
                // A private CFF collection is usable by GDI+ but GDI TextRenderer
                // can silently map its HFONT to SimSun. Prefer native Windows sans
                // faces for all WinForms controls so requested size stays legible.
                string available=native.FirstOrDefault(installedFonts.Contains);
                if(available!=null)return new Font(available,size,style,GraphicsUnit.Point);
                var portable=fonts.Families.FirstOrDefault(value=>value.Name=="Arad Return UI");
                if(portable!=null&&fallbackRegistration>0)return new Font(portable,size,style,GraphicsUnit.Point);
                // A damaged/missing optional asset must not request the CFF
                // family known to resolve to a different GDI face on Windows.
                return new Font("Segoe UI",size,style,GraphicsUnit.Point);
            }
        }
        internal static Font Font(float size){return Font(size,FontStyle.Regular);}
        internal static Font FallbackFont(float size,FontStyle style)
        {
            using(var initialize=Font(size,style)){}
            lock(sync){var family=fonts.Families.FirstOrDefault(value=>value.Name=="Arad Return UI");return family!=null&&fallbackRegistration>0?new Font(family,size,style,GraphicsUnit.Point):new Font("Segoe UI",size,style,GraphicsUnit.Point);}
        }
        internal static int FallbackFontRegistrationCount {get{return fallbackRegistration;}}
        internal static bool FallbackFontLoadedFromMemory {get{return fallbackMemory!=IntPtr.Zero;}}

        internal static void Preserve(Control control)
        {if(control!=null)captions.GetOrCreateValue(control).Preserved=true;}
        internal static void SetText(Control control,string source)
        {
            if(control==null||control.IsDisposed)return;Initialize();var state=captions.GetOrCreateValue(control);
            state.Source=source??"";state.Rendered=T(state.Source);state.Updating=true;
            try{control.Text=state.Rendered;}finally{state.Updating=false;}
        }
        internal static void Attach(Control root)
        {
            if(root==null||root.IsDisposed)return;Initialize();
            lock(roots)
            {
                bool covered=false;
                foreach(var weak in roots.ToArray())
                {
                    var existing=weak.Target as Control;
                    if(existing==null||existing.IsDisposed){roots.Remove(weak);continue;}
                    if(Object.ReferenceEquals(existing,root)||existing.Contains(root))covered=true;
                    else if(root.Contains(existing))roots.Remove(weak);
                }
                if(!covered)roots.Add(new WeakReference(root));
            }
            AttachTree(root);
            if(timer==null)
            {
                timer=new System.Windows.Forms.Timer {Interval=900};
                timer.Tick+=(sender,args)=>{long now=DateTime.UtcNow.Ticks;if(now-lastProbe>TimeSpan.TicksPerMillisecond*800){lastProbe=now;ReloadIfChanged();}RefreshToolTips();};timer.Start();
            }
        }
        private static void AttachTree(Control control)
        {
            if(control==null||control.IsDisposed)return;var state=captions.GetOrCreateValue(control);
            if(!state.Attached)
            {
                state.Attached=true;state.Source=Original(current,control.Text);state.AccessibleSource=Original(current,control.AccessibleName);state.DescriptionSource=Original(current,control.AccessibleDescription);
                control.ControlAdded+=(sender,args)=>AttachTree(args.Control);
                control.TextChanged+=(sender,args)=>{if(!state.Updating&&!state.Preserved&&!SkipText(control)){state.Source=Original(current,control.Text);Apply(control,state);}};
                var combo=control as ComboBox;
                if(combo!=null)
                {
                    combo.FormattingEnabled=true;
                    combo.Format+=(sender,args)=>{if(!state.Preserved&&(args.ListItem is Choice||args.ListItem is string))args.Value=Display(Convert.ToString(args.Value,CultureInfo.CurrentCulture));};
                    if(combo.DropDownStyle==ComboBoxStyle.DropDownList&&combo.DrawMode==DrawMode.Normal&&!(combo is DataGridViewComboBoxEditingControl))
                    {
                        // Native DropDownList caches inserted display strings. Paint
                        // from the raw item on each draw so a locale change never
                        // rebuilds Items or raises a selection event on dirty forms.
                        combo.DrawMode=DrawMode.OwnerDrawFixed;
                        Action size=()=>combo.ItemHeight=Math.Max(18,(int)Math.Ceiling(combo.Font.GetHeight())+4);size();
                        combo.FontChanged+=(sender,args)=>size();
                        combo.DrawItem+=(sender,args)=>
                        {
                            args.DrawBackground();
                            if(args.Index>=0&&args.Index<combo.Items.Count)
                            {
                                var box=args.Bounds;box.X+=5;box.Width=Math.Max(1,box.Width-10);
                                TextRenderer.DrawText(args.Graphics,combo.GetItemText(combo.Items[args.Index]),combo.Font,box,args.ForeColor,TextFormatFlags.VerticalCenter|TextFormatFlags.EndEllipsis|TextFormatFlags.NoPrefix);
                            }
                            args.DrawFocusRectangle();
                        };
                    }
                }
                var list=control as ListBox;
                if(list!=null&&list.DrawMode==DrawMode.Normal)
                {list.FormattingEnabled=true;list.Format+=(sender,args)=>{if(!state.Preserved&&(args.ListItem is Choice||args.ListItem is string))args.Value=Display(Convert.ToString(args.Value,CultureInfo.CurrentCulture));};}
                var grid=control as DataGridView;
                if(grid!=null){grid.ColumnAdded+=(sender,args)=>ApplyColumns(grid,state);ApplyColumns(grid,state);}
                if(control.ContextMenuStrip!=null)ApplyMenu(control.ContextMenuStrip.Items);
            }
            Apply(control,state);foreach(Control child in control.Controls)AttachTree(child);
        }
        private static bool SkipText(Control control)
        {return control is TextBoxBase||control is UpDownBase||control is ComboBox||control is ListBox||control is DateTimePicker||control is DataGridView;}
        private static void Apply(Control control,CaptionState state)
        {
            if(control.IsDisposed||state.Preserved||state.Updating)return;state.Updating=true;
            try
            {
                if(!SkipText(control)){state.Rendered=T(state.Source);if(control.Text!=state.Rendered)control.Text=state.Rendered;}
                if(!String.IsNullOrEmpty(state.AccessibleSource))control.AccessibleName=T(state.AccessibleSource);
                if(!String.IsNullOrEmpty(state.DescriptionSource))control.AccessibleDescription=T(state.DescriptionSource);
                var currentFont=control.Font;
                string key=current.Locale+":"+currentFont.SizeInPoints.ToString(CultureInfo.InvariantCulture)+":"+(int)currentFont.Style;Font replacement;
                lock(sync){if(!fontCache.TryGetValue(key,out replacement))fontCache[key]=replacement=Font(currentFont.SizeInPoints,currentFont.Style);}
                if(control.Font.FontFamily.Name!=replacement.FontFamily.Name)control.Font=replacement;
                if(control is TextBox&&control.IsHandleCreated)
                {
                    var input=(TextBox)control;string cue=state.AccessibleSource;
                    if(!String.IsNullOrEmpty(cue)&&(cue.StartsWith("搜索",StringComparison.Ordinal)||cue.StartsWith("查找",StringComparison.Ordinal)||cue.StartsWith("筛选",StringComparison.Ordinal)))SendCue(input.Handle,0x1501,new IntPtr(1),T(cue));
                }
                var navigation=control as NavigationButton;if(navigation!=null)navigation.Invalidate();
                var grid=control as DataGridView;if(grid!=null)ApplyColumns(grid,state);
                var strip=control as ToolStrip;if(strip!=null)ApplyMenu(strip.Items);
            }
            finally{state.Updating=false;}
        }
        private static void ApplyColumns(DataGridView grid,CaptionState state)
        {
            foreach(DataGridViewColumn column in grid.Columns)
            {
                string source,rendered;
                if(!state.ColumnSources.TryGetValue(column,out source)||state.ColumnRendered.TryGetValue(column,out rendered)&&column.HeaderText!=rendered&&column.HeaderText!=source)state.ColumnSources[column]=source=Original(current,column.HeaderText);
                column.HeaderText=T(source);state.ColumnRendered[column]=column.HeaderText;var button=column as DataGridViewButtonColumn;
                if(button!=null&&button.UseColumnTextForButtonValue)
                {
                    object key=column.HeaderCell;
                    if(!state.ColumnSources.TryGetValue(key,out source)||state.ColumnRendered.TryGetValue(key,out rendered)&&button.Text!=rendered&&button.Text!=source)state.ColumnSources[key]=source=Original(current,button.Text);
                    button.Text=T(source);state.ColumnRendered[key]=button.Text;
                }
            }
            grid.Invalidate();
        }
        private static readonly Dictionary<ToolStripItem,KeyValuePair<string,string>> menuCaptions=new Dictionary<ToolStripItem,KeyValuePair<string,string>>();
        private static void ApplyMenu(ToolStripItemCollection items)
        {
            foreach(ToolStripItem item in items)
            {
                KeyValuePair<string,string> saved;if(!menuCaptions.TryGetValue(item,out saved)||item.Text!=saved.Value)saved=new KeyValuePair<string,string>(Original(current,item.Text),item.Text);
                string text=T(saved.Key);menuCaptions[item]=new KeyValuePair<string,string>(saved.Key,text);item.Text=text;
                var menu=item as ToolStripDropDownItem;if(menu!=null)ApplyMenu(menu.DropDownItems);
            }
        }
        internal static void LocalizeGrid(DataGridView grid,string[] uiColumns,string[] contentColumns)
        {
            if(grid==null)return;var state=grids.GetOrCreateValue(grid);
            if(uiColumns!=null)foreach(string key in uiColumns)state.Ui.Add(key);
            if(contentColumns!=null)foreach(string key in contentColumns)state.Content.Add(key);
            if(!state.Attached)
            {
                state.Attached=true;
                grid.CellFormatting+=(sender,args)=>
                {
                    if(args.RowIndex<0||args.ColumnIndex<0)return;
                    var column=grid.Columns[args.ColumnIndex];var comboCell=grid.Rows[args.RowIndex].Cells[args.ColumnIndex] as DataGridViewComboBoxCell;bool combo=comboCell!=null;
                    if(!combo&&!column.ReadOnly&&!grid.ReadOnly&&!grid.Rows[args.RowIndex].Cells[args.ColumnIndex].ReadOnly)return;
                    if(!state.Content.Contains(column.Name)&&!state.Ui.Contains(column.Name))return;
                    string original=args.Value as string;
                    if(comboCell!=null&&!String.IsNullOrEmpty(comboCell.ValueMember)&&!String.IsNullOrEmpty(comboCell.DisplayMember))
                        foreach(object option in comboCell.Items)
                        {object value=Member(option,comboCell.ValueMember);if(Object.Equals(value,args.Value)){original=Convert.ToString(Member(option,comboCell.DisplayMember),CultureInfo.CurrentCulture);break;}}
                    if(original==null)return;
                    if(state.Content.Contains(column.Name)){args.Value=Display(original);args.FormattingApplied=true;}
                    else if(state.Ui.Contains(column.Name)){args.Value=T(original);args.FormattingApplied=true;}
                };
                grid.EditingControlShowing+=(sender,args)=>
                {
                    var combo=args.Control as ComboBox;if(combo==null||!state.EditingCombos.Add(combo))return;
                    combo.FormattingEnabled=true;
                    combo.Format+=(formatSender,formatArgs)=>
                    {
                        if(grid.CurrentCell==null)return;string key=grid.Columns[grid.CurrentCell.ColumnIndex].Name;
                        string original=Convert.ToString(String.IsNullOrEmpty(combo.DisplayMember)?formatArgs.ListItem:Member(formatArgs.ListItem,combo.DisplayMember),CultureInfo.CurrentCulture);
                        if(state.Content.Contains(key))formatArgs.Value=Display(original);
                        else if(state.Ui.Contains(key))formatArgs.Value=T(original);
                    };
                };
            }
        }
        private static object Member(object value,string name)
        {if(value==null)return null;var property=TypeDescriptor.GetProperties(value)[name];return property==null?null:property.GetValue(value);}
        internal static void AttachToolTip(ToolTip toolTip,Control root)
        {
            if(toolTip==null||root==null)return;tips.Add(new TipBinding {Tip=toolTip,Root=new WeakReference(root)});RefreshToolTips();
        }
        private static void RefreshToolTips()
        {
            foreach(var binding in tips.ToArray())
            {
                var root=binding.Root.Target as Control;if(root==null||root.IsDisposed){tips.Remove(binding);continue;}
                try{TranslateTip(binding,root);}catch(ObjectDisposedException){tips.Remove(binding);}
            }
        }
        private static void TranslateTip(TipBinding binding,Control control)
        {
            string actual=binding.Tip.GetToolTip(control);KeyValuePair<string,string> saved;
            if(!binding.Captions.TryGetValue(control,out saved)||actual!=saved.Value)saved=new KeyValuePair<string,string>(Original(current,actual),actual);
            // Exact/template UI matching preserves embedded player data.
            string translated=T(saved.Key);if(actual!=translated)binding.Tip.SetToolTip(control,translated);
            binding.Captions[control]=new KeyValuePair<string,string>(saved.Key,translated);
            foreach(Control child in control.Controls)TranslateTip(binding,child);
        }
        private static void Reapply()
        {
            lock(roots)
            {
                foreach(var weak in roots.ToArray())
                {
                    var root=weak.Target as Control;if(root==null||root.IsDisposed){roots.Remove(weak);continue;}
                    if(root.InvokeRequired){root.BeginInvoke((Action)(()=>AttachTree(root)));continue;}
                    root.SuspendLayout();try{AttachTree(root);root.Invalidate(true);}finally{root.ResumeLayout(true);}
                }
            }
            RefreshToolTips();
        }
    }
}
