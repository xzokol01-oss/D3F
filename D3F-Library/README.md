# D3F Library

مكتبة واجهات D3F بالأبيض والأسود لسكربتات روبلوكس. عامة — أي مطور يحمّلها ويبني منيو خاص فيه، ويغيّر الألوان والأحجام زي ما يبغى.
PC + Mobile.

## تحميل المكتبة

```lua
local Library = loadstring(game:HttpGet("https://raw.githubusercontent.com/xzokol01-oss/D3F/main/D3F-Library/Library.lua"))()
```

## مثال سريع

```lua
local Library = loadstring(game:HttpGet("https://raw.githubusercontent.com/xzokol01-oss/D3F/main/D3F-Library/Library.lua"))()

local Window = Library:CreateWindow({ Title = "D3F", ConfigFile = "D3F/MyScript.json" })
local Tab = Window:Tab({ Title = "الرئيسية", Sub = "Home" })
local Section = Tab:Section({ Title = "عام" })

Section:Toggle({ Title = "تفعيل", Flag = "Enabled", Callback = function(State) print(State) end })
Section:Slider({ Title = "السرعة", Flag = "Speed", Min = 16, Max = 200, Default = 16, Callback = function(V) end })
Section:Button({ Title = "زر", Callback = function() Window:Notify({ Title = "D3F", Content = "تم" }) end })

Library:LoadConfig()
Window:SetOpen(true)
```

## تغيير الألوان والحجم

مرّر `Theme` عند إنشاء الواجهة، أو استخدم `Library.SetTheme(...)` قبلها. أي مفتاح من `Library.Tokens` تقدر تغيّره:

```lua
local Window = Library:CreateWindow({
    Title = "منيو حقي",
    Theme = {
        Pure        = Color3.fromRGB(0, 170, 255),  -- لون التفعيل / الأزرار
        Bg          = Color3.fromRGB(8, 8, 12),      -- خلفية النافذة
        Card        = Color3.fromRGB(14, 14, 20),    -- الكروت
        RadiusWindow = 20,                           -- تدوير زوايا النافذة
        RadiusCard   = 14,                           -- تدوير الكروت
    },
    Size = UDim2.fromOffset(720, 460),               -- حجم النافذة
})

Window:SetScale(0.9)   -- تكبير / تصغير الواجهة كلها
```

أهم مفاتيح الألوان: `Pure` (اللون الرئيسي)، `Bg`، `Card`، `Hover`، `Border`، `Border2`، `White`، `Gray1`، `Gray2`.
أهم مفاتيح الحجم: `RadiusWindow`، `RadiusCard`، `RadiusButton`، `SidebarWidth`، `RowHeight`.

## العناصر

Window, Tab, Section, Button, LinkCard, Toggle, Slider, Dropdown, Input, Keybind, Label, Paragraph, Profile, Log, PlayerPicker, EntryList, Notify, Dialog, FloatingButton.

كل عنصر فيه `:Set()` و `:Get()` و `:SetVisible()`. الحفظ التلقائي عن طريق `Library:SaveConfig()` / `Library:LoadConfig()`.

© D3F
