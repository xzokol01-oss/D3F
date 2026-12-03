local v7 = game:GetService("Players")
local v8 = game:GetService("TweenService")
local v9 = v7.LocalPlayer
local v10 = {Enabled = true, Counter = 0, MaxCount = 10, Message = "Hello from Roblox!"}
local v11 = function(p1)
        print("[TEST] " .. p1)
        return
end
local v12 = function(p1, p2)
        return p2 / 2 + 2 * p1
end
local v13 = function()
        local v1 = Instance.new("ScreenGui")
        local v2 = v1
        v2["Name"] = "DeobfuscatorTest"
        local v4 = v1
        v4["ResetOnSpawn"] = false
        local v6 = Instance.new("Frame")
        local v7 = v6
        local _t1 = UDim2.new(0, 250, 0, 150)
        v7["Size"] = _t1
        local _t2 = UDim2.new(0.5, -125, 0.5, -75)
        v6["Position"] = _t2
        local _t3 = Color3.fromRGB(30, 30, 35)
        v6["BackgroundColor3"] = _t3
        v6["Parent"] = v1
        local v15 = Instance.new("TextButton")
        local _t4 = UDim2.new(0, 200, 0, 40)
        v15["Size"] = _t4
        local _t5 = UDim2.new(0.5, -100, 0, 20)
        v15["Position"] = _t5
        v15["Text"] = "Run Test"
        v15["Parent"] = v6
        local v24 = Instance.new("TextLabel")
        local v25 = v24
        local _t6 = UDim2.new(1, 0, 0, 30)
        v25["Size"] = _t6
        local v27 = v24
        local _t7 = UDim2.new(0, 0, 0, 80)
        v27["Position"] = _t7
        local v29 = v24
        v29["Text"] = "Waiting..."
        local v31 = v24
        v31["Parent"] = v6
        v15.MouseButton1Click:Connect(function()
        local v1 = v10
        v1["Counter"] = 1 + v1["Counter"]
        local v3 = v12(v10.Counter, 20)
        v24["Text"] = "Result: " .. v3
        v11("Button clicked " .. v10.Counter .. " times")
        if v10.MaxCount <= v10.Counter then
            v24["Text"] = "Test completed!"
        end
        return
end)
        local _t8 = v9:WaitForChild("PlayerGui")
        v1["Parent"] = _t8
        return
end
if v10.Enabled then
    v13()
end
