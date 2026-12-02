# D3F Library

مكتبة واجهات D3F بالأبيض والأسود + سكربت مميزات كامل بواجهة جديدة.
PC + Mobile.

## التشغيل

```lua
loadstring(game:HttpGet("https://raw.githubusercontent.com/xzokol01-oss/D3F/main/D3F-Library/Loader.lua"))()
```

زر **D3F** العائم يفتح ويقفل الواجهة (أو `RightControl`).

## الملفات

| الملف | الوصف |
| --- | --- |
| `Library.lua` | المكتبة — Window, Tab, Section, Button, Toggle, Slider, Dropdown, Input, Keybind, Label, Paragraph, Profile, Log, PlayerPicker, Notify, Dialog, FloatingButton |
| `Loader.lua` | يشغّل آخر نسخة دائماً بدون كاش |
| `Main.lua` | السكربت — 9 تابات: الرئيسية، الاعب، استهداف، الانميشنات، اللعبة، الشات، الحماية، اوامر، الإعدادات |

## استخدام المكتبة في سكربت ثاني

```lua
local Library = loadstring(game:HttpGet("https://raw.githubusercontent.com/xzokol01-oss/D3F/main/D3F-Library/Library.lua"))()

local Window = Library:CreateWindow({ Title = "D3F", Subtitle = "MY SCRIPT", ConfigFile = "D3F/MyScript.json" })
local Tab = Window:Tab({ Title = "الرئيسية", Sub = "Home" })
local Section = Tab:Section({ Title = "عام" })

Section:Toggle({ Title = "تفعيل", Flag = "Enabled", Callback = function(State) print(State) end })
Section:Slider({ Title = "السرعة", Flag = "Speed", Min = 16, Max = 200, Default = 16, Callback = function(V) end })
Section:Button({ Title = "زر", Callback = function() Window:Notify({ Title = "D3F", Content = "تم" }) end })

Library:LoadConfig()
Window:SetOpen(true)
```

© D3F
