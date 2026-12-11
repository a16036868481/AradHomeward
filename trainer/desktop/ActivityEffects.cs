// Copyright (c) 2026 eirros. All rights reserved.
// Custom contributions; see the project LICENSE.txt and retained third-party notices.
using System;
using System.Globalization;
using System.Linq;

namespace Dnf60Desktop
{
    internal enum ActivityEffectKind
    {
        Switch, ClearExperience, DropProbability, PartyExperience, PaidCardReward, ClientOnly, Unsupported
    }

    internal sealed class ActivityEffect
    {
        internal const int DefaultSetting = -1;
        internal const int CustomOption = -1;
        internal const int KagonExchange = 60001;

        // Values match the ACT12 event registry. The editor converts the
        // stored values into the units players see (multipliers or percentages).
        internal static readonly ActivityEffect[] Common =
        {
            new ActivityEffect(1, "无限疲劳", "副本疲劳消耗归零，疲劳耗尽也可进入需要疲劳的副本。", "副本免疲劳"),
            new ActivityEffect(3, "通关经验加成", "副本通关时按所选倍率计算基础通关经验。", null,
                ActivityEffectKind.ClearExperience, 100, 0, 50, 100, 200, 400),
            new ActivityEffect(7, "掉落倍率", "普通随机掉落、深渊掉落和通关翻牌装备的基础掉落概率按所选倍数计算。", null,
                ActivityEffectKind.DropProbability, 1, 1, 2, 3, 5, 10, 0),
            new ActivityEffect(15, "燃烧疲劳", "按当天累计消耗的疲劳分档增加通关经验，达到指定档位时返还疲劳。", "分档增加经验并返还疲劳"),
            new ActivityEffect(36, "活动怪物", "有活动怪物配置的常规副本可在部分房间额外刷出活动怪物。出现机会和种类由副本配置决定。", "副本追加活动怪物"),
            new ActivityEffect(54, "女枪手组队加成", "至少两人组队且有女枪手时，全队通关时按基础经验获得一次额外经验。", null,
                ActivityEffectKind.PartyExperience, 20, 0, 10, 20, 50, 100),
            new ActivityEffect(66, "成长礼物", "活动期间新建女枪手时，背包会收到一个女枪手的成长礼盒（Lv.1）。", "新建女枪手送成长礼盒"),
            new ActivityEffect(KagonExchange, "卡坤武器兑换", "5 级起每个角色可在卡坤处领取一次本职业成长礼盒。25 级起可用任一旧版兑换券换取一件职业成长武器。", "每张券可换一件职业成长武器"),
            new ActivityEffect(74, "翻牌加成", "通关后用金币翻牌时，有机会获得双倍道具和金币奖励。翻牌费只收一次。", null,
                ActivityEffectKind.PaidCardReward, 10000, 0, 1000, 2500, 5000, 7500, 10000),
            new ActivityEffect(75, "情侣经验", "至少两人组队且同时有男性和女性角色时，全队获得额外通关经验。此活动也开放情人节任务。", null,
                ActivityEffectKind.PartyExperience, 20, 0, 10, 20, 50, 100),
            new ActivityEffect(76, "赛丽亚装饰", "开放赛丽亚装饰任务。击败怪物有机会掉落红纸和鞭炮，概率按服务端设置计算。", "装饰任务与材料掉落"),
            new ActivityEffect(102, "停用道具通关经验加成", "副本结算时，道具提供的额外通关经验设为 0。", "道具通关经验加成为 0")
        };

        // The server forwards these IDs to the A12 client for native event
        // handling. There is no configurable server reward attached to them.
        private static readonly int[] clientEventIds =
        {
            2, 4, 5, 6, 8, 10, 12, 13, 16, 17, 19, 24, 25, 29, 30, 32, 33, 38, 39, 40, 41, 42, 43,
            49, 52, 53, 56, 57, 58, 59, 60, 64, 65, 67, 69, 70, 71, 72, 73, 77
        };

        internal readonly int Id, DefaultValue;
        internal readonly string Name;
        internal readonly int[] Presets;
        private readonly ActivityEffectKind kind;
        private readonly string explanation, fixedSummary;

        private ActivityEffect(int id, string name, string explanation, string fixedSummary,
            ActivityEffectKind kind = ActivityEffectKind.Switch, int defaultValue = 0, params int[] presets)
        {
            Id = id;
            Name = name;
            this.explanation = explanation;
            this.fixedSummary = fixedSummary;
            this.kind = kind;
            DefaultValue = defaultValue;
            Presets = presets;
        }

        internal static ActivityEffect For(int id)
        {
            var known = Common.FirstOrDefault(activity => activity.Id == id);
            if (known != null) return known;
            if (clientEventIds.Contains(id))
                return new ActivityEffect(id, "旧版客户端活动 {0}", "开启该编号对应的客户端内置活动表现。", "客户端内置活动效果", ActivityEffectKind.ClientOnly);
            return new ActivityEffect(id, "活动 {0}", "请选择列表中有明确效果的活动。已有记录可在这里关闭。", "当前版本未支持", ActivityEffectKind.Unsupported);
        }

        internal bool CanEnable { get { return kind != ActivityEffectKind.Unsupported; } }
        internal bool HasOptions { get { return Presets.Length > 0; } }
        internal bool UsesMultiplier { get { return kind == ActivityEffectKind.ClearExperience || kind == ActivityEffectKind.DropProbability; } }
        internal int DecimalPlaces { get { return kind == ActivityEffectKind.ClearExperience || kind == ActivityEffectKind.PaidCardReward ? 2 : 0; } }
        internal int Maximum { get { return kind == ActivityEffectKind.PaidCardReward ? 10000 : UInt16.MaxValue; } }
        internal string Title
        {
            get
            {
                return kind == ActivityEffectKind.ClientOnly || kind == ActivityEffectKind.Unsupported
                    ? TrainerLanguage.F(Name, Id) : TrainerLanguage.T(Name);
            }
        }

        internal int EffectiveValue(int stored) { return stored == DefaultSetting ? DefaultValue : stored; }
        internal bool IsValid(int value) { return value >= 0 && value <= Maximum; }

        internal decimal DisplayAmount(int value)
        {
            switch (kind)
            {
                case ActivityEffectKind.ClearExperience: return 1 + value / 100m;
                case ActivityEffectKind.PaidCardReward: return value / 100m;
                default: return value;
            }
        }

        internal int ValueFromAmount(decimal amount)
        {
            switch (kind)
            {
                case ActivityEffectKind.ClearExperience: amount = (amount - 1) * 100; break;
                case ActivityEffectKind.PaidCardReward: amount *= 100; break;
            }
            return Decimal.ToInt32(Decimal.Round(amount, 0, MidpointRounding.AwayFromZero));
        }

        internal int ValueForSave(int stored, int value)
        {
            if (!HasOptions || (stored == DefaultSetting && value == DefaultValue)) return stored;
            return value;
        }

        internal string OptionCaption(int value)
        {
            if (kind == ActivityEffectKind.ClearExperience)
            {
                switch (value)
                {
                    case 0: return "原经验（1 倍）";
                    case 50: return "1.5 倍经验";
                    case 100: return "双倍经验（2 倍）";
                    case 200: return "三倍经验（3 倍）";
                    case 400: return "五倍经验（5 倍）";
                }
            }
            return EffectCaption(value);
        }

        internal string Summary(int stored)
        {
            if (!HasOptions) return TrainerLanguage.T(fixedSummary);
            int value = EffectiveValue(stored);
            return IsValid(value) ? EffectCaption(value) : TrainerLanguage.T("旧配置需重新选择效果");
        }

        private string EffectCaption(int value)
        {
            string amount = DisplayAmount(value).ToString("0.##", CultureInfo.CurrentCulture);
            switch (kind)
            {
                case ActivityEffectKind.ClearExperience: return TrainerLanguage.F("通关经验 ×{0}", amount);
                case ActivityEffectKind.DropProbability: return TrainerLanguage.F("基础掉落概率 ×{0}", amount);
                case ActivityEffectKind.PartyExperience: return TrainerLanguage.F("通关经验 +{0}%", amount);
                case ActivityEffectKind.PaidCardReward: return TrainerLanguage.F("{0}% 概率得双倍翻牌奖励", amount);
                default: return TrainerLanguage.T(fixedSummary);
            }
        }

        internal string Describe(int? value)
        {
            string help = TrainerLanguage.T(explanation);
            if (!HasOptions) return help;
            if (!value.HasValue) return help + Environment.NewLine + TrainerLanguage.T("旧配置需重新选择效果");
            switch (kind)
            {
                case ActivityEffectKind.DropProbability:
                    const int sampleProbability = 10;
                    return help + Environment.NewLine + TrainerLanguage.F("概率示例 {0}% → {1}%", sampleProbability, Math.Min(100, sampleProbability * value.Value));
                case ActivityEffectKind.PaidCardReward:
                    return help + Environment.NewLine + EffectCaption(value.Value);
                default:
                    const int sampleExperience = 1000;
                    return help + Environment.NewLine + TrainerLanguage.F("通关结算示例 {0:N0} → {1:N0} 经验", sampleExperience, sampleExperience * (1 + value.Value / 100m));
            }
        }
    }
}
