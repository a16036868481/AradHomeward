// Compile for x86 with cl /std:c++17 /EHsc /utf-8 /MT and pass the installed zh-Hans.arlp.
#include "../setup/localization/LanguageMap.h"
#include <cassert>
#include <cstdio>

int wmain(int argc, wchar_t **argv)
{
    if (argc != 2) return 1;
    LanguageMap dictionary;
    if (!dictionary.Load(argv[1])) return 2;
    NativeLanguageCache cache;
    bool changed = false;
    const auto* title = cache.Lookup(100, L"装扮套装属性设置窗", dictionary, changed);
    assert(changed && wcsstr(title, L"称号") && wcsstr(title, L"装备格"));
    const auto* prompt = cache.Lookup(101,
        L"请确认要购买的物品\n点击下面的<购买>按钮，\n就能完成结算", dictionary, changed);
    assert(changed && wcsstr(prompt, L"装扮页衣柜") && wcsstr(prompt, L"<购买>"));
    assert(wcsstr(dictionary.Lookup(L"- 购买结果 -"), L"衣柜"));
    assert(wcsstr(dictionary.Lookup(L"\n 错误 : 物品栏空间不足"), L"装备、装扮"));
    for (auto teacher : {L"G.S.D", L"风振", L"凯丽", L"莎兰", L"歌兰蒂斯"})
    {
        std::wstring source = std::wstring(teacher) + L"的赐教";
        for (auto pad : {L"", L"    "})
        {
            std::wstring text = dictionary.Lookup((pad + source).c_str());
            assert(text.find(L"9格装扮、1格装备") != std::wstring::npos);
        }
    }
    // Generic inventory errors, items and player chat should not be rewritten.
    for (auto text : {L"物品栏空间不足", L"无色小晶块", L"背包", L"测试：物品栏空间不足"})
        assert(dictionary.Lookup(text) == text);
    assert(cache.Lookup(100, L"装扮套装属性设置窗", dictionary, changed) == title);
    std::printf("shop dictionary and persistent cache OK (%zu entries)\n", dictionary.Count());
    return 0;
}
