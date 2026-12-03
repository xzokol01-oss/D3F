local v2 = (function()
        local v18, v19, v20, v21, v22, v23, v24, v25, v26, v27, v28, v29, v30, v31, v32, v33, v34, v35
        local v4 = {}
        local v5 = v4
        v5["__index"] = v4
        local v8 = table.unpack
        local v7 = table.pack
        local v9 = math.abs
        local v10
        v10 = function(p1, p2)
        local v3 = type(p1)
        local _s1 = v3 ~= "table"
        if v3 ~= "table" then
            _s1 = v3 ~= "userdata"
        end
        if _s1 then
            return false
        elseif p2 == nil then
            return true
        else
            local v4 = typeof
            if type(v4) ~= "function" then
                return true
            else
                local _r2, _r3 = pcall(v4, p1)
                local v5 = _r2
                local _s4 = not v5
                if not not v5 then
                    _s4 = _r3 == p2
                end
                return _s4
            end
        end
end
        local v11
        v11 = function(p1, ...)
        local v2 = v7(pcall(p1, ...))
        return v2[1], v8(v2, 2, v2.n)
end
        local v12
        v12 = function(p1, ...)
        local v2 = v7(pcall(p1, ...))
        if not v2[1] then
            return nil
        else
            return v2[2]
        end
end
        local v14 = {{id = 1542191698, f = function(p1)
        return p1.foo
end, want = "foo!"}, {id = 517580327, f = function(p1)
        return tostring(p1)
end, want = "tlzcm"}, {id = 153069855, f = function(p1)
        return p1 .. "x"
end, want = "cat"}, {id = 1804591902, f = function(p1)
        return getmetatable(p1)
end, want = "locked"}, {id = 866482450, f = function(p1)
        return type(p1)
end, want = "table"}, {id = 1497437183, f = function(p1)
        local v2 = next(p1)
        return type(v2)
end, want = "nil"}, {id = 1480270359, f = function(p1)
        p1["bar"] = 7
        return p1.bar
end, want = 7}}
        local v15 = {{id = 1630784206, f = function(p1)
        return #p1
end, want = 7}, {id = 27298345, f = function(p1)
        return p1(5)
end, want = 5}, {id = 1160718816, f = function(p1)
        local v2 = getmetatable(p1)
        local _s1 = v2
        if v2 then
            _s1 = v2.__iter
        end
        local v3 = _s1
        if type(v3) ~= "function" then
            return -1
        else
            local _r2, _r3, _r4 = v3(p1)
            local v6 = _r4
            local v4 = _r2
            local v7 = 0
            if type(v4) == "function" then
                local v8 = v4(_r3, v6)
                if v8 ~= nil then
                    v6 = v8
                    v7 = v7 + 1
                end
            end
            return v7
        end
end, want = 2}, {id = 161175939, f = function(p1)
        return tostring(p1)
end, want = "b"}}
        local v16 = {{id = 626707581, f = function()
        return 10
end, want = 10}, {id = 823435717, f = function()
        return 2
end, want = 2}, {id = 1851903806, f = function()
        return 4294967295
end, want = 4294967295.0}, {id = 739594934, f = function()
        return bit32.rrotate(4294967301.0, 1)
end, want = 2147483650.0}, {id = 1354603141, f = function()
        return 4294967295
end, want = 4294967295.0}, {id = 1630889477, f = function()
        return 4294967295
end, want = 4294967295.0}, {id = 643673535, f = function()
        return 4294967290
end, want = 4294967290.0}, {id = 1696022688, f = function()
        return tonumber("4294967295")
end, want = 4294967295.0}}
        local v17
        v17 = function(p1)
        return "buffer" == type(p1)
end
        v18 = function(p1, p2)
        if "table" ~= type(buffer) then
            local v4 = #p2 + 1
            p2[v4] = "buffer"
            return
        else
            local v5 = v12(buffer.create, 8)
            if not v17(v5) then
                local v7 = #p2 + 1
                p2[v7] = 1282974111
                return
            else
                if 8 ~= v12(buffer.len, v5) then
                    local v9 = #p2 + 1
                    p2[v9] = 2074459924
                end
                v11(buffer.writeu8, v5, 0, 7)
                if 7 ~= v12(buffer.readu8, v5, 0) then
                    local lv11 = #p2 + 1
                    p2[lv11] = 547111228
                end
                v11(buffer.writeu8, v5, 0, 0)
                v11(buffer.writeu8, v5, 1, 0)
                v11(buffer.writeu8, v5, 2, 128)
                v11(buffer.writeu8, v5, 3, 63)
                if 1 ~= v12(buffer.readf32, v5, 0) then
                    local v13 = #p2 + 1
                    p2[v13] = 148325859
                end
                local v14 = v12(buffer.create, 8)
                if v17(v14) then
                    v11(buffer.writef64, v14, 0, 2.5)
                    local _r1 = 2.5 ~= v12(buffer.readf64, v14, 0)
                    local _r4 = 0
                    if 2.5 ~= v12(buffer.readf64, v14, 0) then
                        local v15 = p2
                        local v16 = #p2 + 1
                        v15[v16] = 2029450828
                        _r1 = 2029450828
                        _r2 = v15
                        _r3 = v16
                        _r4 = true
                    end
                    _r5 = _r4
                    _r6 = 2.5
                end
                local lv17 = v12(buffer.create, 8)
                if v17(lv17) then
                    v11(buffer.writeu8, v5, 0, 7)
                    v11(buffer.writeu8, v5, 1, 9)
                    if not v11(buffer.copy, lv17, 0, v5, 0, 2) then
                        local v19 = #p2 + 1
                        p2[v19] = 2128248099
                    else
                        local _t7 = 7 ~= v12(buffer.readu8, lv17, 0)
                        local _r14 = _t7
                        if not _t7 then
                            local _t8 = 9 ~= v12(buffer.readu8, lv17, 1)
                            local _r10 = _t8
                            local _r11 = lv17
                            local _r12 = 1
                            local _r13 = 0
                            if not _t8 then
                                local _t9 = 0 ~= v12(buffer.readu8, lv17, 2)
                                _r10 = _t9
                                _r11 = false
                                _r12 = lv17
                                _r13 = 2
                            end
                            _r14 = _r10
                            _r15 = _r10
                            _r16 = nil
                            _r17 = _r11
                            _r18 = _r12
                            _r19 = _r13
                        end
                        if _r14 then
                            local v21 = #p2 + 1
                            p2[v21] = 718253687
                        end
                    end
                    _r20 = 0
                    _r21 = v5
                    _r22 = 0
                    _r23 = 2
                end
                local v22 = v12(buffer.fromstring, "hdnuj")
                if not v17(v22) then
                    local v24 = #p2 + 1
                    p2[v24] = 1378582500
                else
                    if 5 ~= v12(buffer.len, v22) then
                        local v26 = #p2 + 1
                        p2[v26] = 184245665
                    end
                    if "hdnuj" ~= v12(buffer.readstring, v22, 0, 5) then
                        local v28 = #p2 + 1
                        p2[v28] = 1375025999
                    end
                    if "hdnuj" ~= v12(buffer.tostring, v22) then
                        local v30 = #p2 + 1
                        p2[v30] = 1143145311
                    end
                end
                return
            end
        end
end
        v19 = function(p1, p2)
        local v4
        local v3 = {foo = "foo!"}
        v4 = setmetatable({}, {__index = function(p1, p2)
        local lv3 = v3[p2]
        if lv3 ~= nil then
            return lv3
        else
            return p2 .. "!"
        end
end, __newindex = function(p1, p2, p3)
        v3[p2] = p3
        return
end, __concat = function()
        return "cat"
end, __tostring = function()
        return "tlzcm"
end, __metatable = "locked"})
        for v8, v9 in ipairs(v14) do
            local _r1, _r2 = v11(v9.f, v4)
            if not _r1 or v9.want ~= _r2 then
                local v13 = #p2 + 1
                p2[v13] = v9.id
            end
        end
        local lv14 = setmetatable({}, {__len = function()
        return 7
end, __call = function(p1, p2)
        return p2
end, __iter = function()
        return next, {1, 2}, nil
end, __tostring = function()
        return "b"
end, __index = function()
        return nil
end, __newindex = function()
        return
end})
        for v18, v19 in ipairs(v15) do
            local _r3, _r4 = v11(v19.f, lv14)
            if not _r3 or v19.want ~= _r4 then
                local v23 = #p2 + 1
                p2[v23] = v19.id
            end
        end
        if not v11(function()
        local v1 = setmetatable({}, {})
        setmetatable(v1, nil)
        return v1
end) then
            local v25 = #p2 + 1
            p2[v25] = 1590950413
        end
        local _r5, _r6 = v11(pcall, function()
        error("x")
        return
end)
        if not _r5 or false ~= _r6 then
            local v29 = #p2 + 1
            p2[v29] = 1872341806
        end
        return
end
        v20 = function(p1, p2)
        if "table" ~= type(bit32) then
            local v4 = #p2 + 1
            p2[v4] = "bit32"
            return
        else
            for v8, v9 in ipairs(v16) do
                local _r1, _r2 = v11(v9.f)
                if not _r1 or v9.want ~= _r2 then
                    local v12 = p2
                    local v13 = #p2 + 1
                    v12[v13] = v9.id
                    _r3 = v12
                    _r4 = v13
                end
            end
            return
        end
end
        v21 = function(p1, p2)
        local v5, v6
        local _r1, _r2 = v11(function()
        return bit32
end)
        local v4 = _r2
        local v3 = _r1
        local _r4 = v3
        local _r6 = nil
        local _r7 = nil
        if v3 then
            local _t3 = "table" == type(v4)
            _r4 = _t3
            _r5 = _t3
            _r6 = false
            _r7 = false
        end
        local _r23 = _r6
        local _r24 = _r7
        if _r4 then
            local _r8, _r9 = v11(function()
        return v4.countrz
end)
            v6 = _r9
            v5 = _r8
            local _r11 = v5
            local _r13 = _r6
            if v5 then
                local _t10 = "function" == type(v6)
                _r11 = _t10
                _r12 = _t10
                _r13 = "function"
            end
            local _r21 = _r13
            local _r22 = _r7
            if _r11 then
                local _r14, _r15 = v11(v6, 8)
                local v8 = _r15
                local v7 = _r14
                local _r16 = not v7 or 3 ~= v8
                local _r17 = 3 ~= v8
                local _r18 = 3
                if not v7 or 3 ~= v8 then
                    local v9 = p2
                    local v10 = #p2 + 1
                    v9[v10] = 1498391572
                    _r16 = 1498391572
                    _r17 = v9
                    _r18 = v10
                end
                _r19 = _r16
                _r20 = _r17
                _r21 = _r18
                _r22 = nil
            end
            _r23 = _r21
            _r24 = _r22
        end
        local _r25, _r26 = v11(function()
        return utf8
end)
        local v12 = _r26
        local lv11 = _r25
        local _r28 = lv11
        local _r30 = _r23
        if lv11 then
            local _t27 = "table" == type(v12)
            _r28 = _t27
            _r29 = _t27
            _r30 = nil
        end
        if _r28 then
            local _r31, _r32 = v11(function()
        return v12.len
end)
            local v14 = _r32
            local v13 = _r31
            local _r34 = v13
            local _r36 = _r30
            if v13 then
                local _t33 = "function" == type(v14)
                _r34 = _t33
                _r35 = _t33
                _r36 = true
            end
            local _r44 = _r36
            local _r45 = _r24
            if _r34 then
                local _r37, _r38 = v11(v14, "hello")
                local v16 = _r38
                local v15 = _r37
                local _r39 = not v15 or 5 ~= v16
                local _r40 = 5 ~= v16
                local _r41 = 5
                if not v15 or 5 ~= v16 then
                    local v17 = p2
                    local v18 = #p2 + 1
                    v17[v18] = 1423643148
                    _r39 = 1423643148
                    _r40 = v17
                    _r41 = v18
                end
                _r42 = _r39
                _r43 = _r40
                _r44 = _r41
                _r45 = true
            end
            _r46 = _r44
            _r47 = _r45
        end
        local _r48, _r49 = v11(function()
        return task
end)
        local v20 = _r49
        local v19 = _r48
        local _r51 = v19
        if v19 then
            local _t50 = "table" == type(v20)
            _r51 = _t50
            _r52 = _t50
            _r53 = "table"
        end
        if _r51 then
            local _r54, _r55 = v11(function()
        for v4, v5 in ipairs({"spawn", "delay", "cancel"}) do
            local v6 = v20[v5]
            local _s1 = v6 ~= nil
            if v6 ~= nil then
                _s1 = type(v6) ~= "function"
            end
            if _s1 then
                return false
            end
        end
        return true
end)
            if _r54 and not _r55 then
                local v23 = p2
                local v24 = #p2 + 1
                v23[v24] = 783105920
                _r56 = 783105920
                _r57 = v23
                _r58 = v24
            end
        end
        return
end
        v22 = function(p1, p2)
        local v3 = function(p1, lp2, p3)
        local _r1, _r2 = v11(function()
        local _r1 = lp2
        if lp2 then
            _r1 = lp2.new
        end
        return _r1
end)
        local v5 = _r2
        local v4 = _r1
        local _r4 = v4
        if v4 then
            local _t3 = "function" == type(v5)
            _r4 = _t3
            _r5 = _t3
            _r6 = "function"
        end
        if _r4 then
            local _r7, _r8 = v11(function()
        return p3(v5)
end)
            if not _r7 or not _r8 then
                local v8 = p2
                local v9 = #p2 + 1
                v8[v9] = 1236715881 .. p1
                _r9 = 1236715881 .. p1
                _r10 = v8
                _r11 = v9
            end
        end
        return
end
        v3("vector3", Vector3, function(p1)
        local v2 = p1(1, 2, 3)
        local _r2 = 1 == v2.X
        if 1 == v2.X then
            local _r1 = 2 == v2.Y
            if 2 == v2.Y then
                _r1 = 3 == v2.Z
            end
            _r2 = _r1
        end
        return _r2
end)
        v3("vector2", Vector2, function(p1)
        local v2 = p1(2, 4)
        local _s1 = v2.X == 2
        if v2.X == 2 then
            _s1 = v2.Y == 4
        end
        return _s1
end)
        v3("udim", UDim, function(p1)
        local v2 = p1(0.5, 10)
        local _r1 = 0.5 == v2.Scale
        if 0.5 == v2.Scale then
            _r1 = 10 == v2.Offset
        end
        return _r1
end)
        v3("udim2", UDim2, function(p1)
        local v2 = p1(0.5, 10, 0.25, 20)
        local _r1 = 10 == v2.X.Offset
        if 10 == v2.X.Offset then
            _r1 = 0.25 == v2.Y.Scale
        end
        return _r1
end)
        return
end
        v23 = function(p1, p2)
        local _r1, _r2, _r3, _r4, _r5 = v11(function()
        local v1 = Enum.MouseBehavior
        return v1, v1.Default, v1.FromName, v1.FromValue
end)
        local v7 = _r5
        local v6 = _r4
        local v5 = _r3
        local v4 = _r2
        local v3 = _r1
        if not v3 or nil == v5 then
            return
        else
            local v8
            v8 = function(p1, p2)
        if type(p1) ~= "function" then
            return true
        else
            local _r1, _r2 = v11(p1, v4, p2)
            local v3 = _r1
            local _s3 = v3
            if v3 then
                _s3 = _r2 == v5
            end
            return _s3
        end
end
            local _r6, _r7 = v11(function()
        local _t1 = v8(v6, v5.Name)
        local _r3 = _t1
        if _t1 then
            local _t2 = v8(v7, v5.Value)
            _r3 = _t2
        end
        return _r3
end)
            if not _r6 or not _r7 then
                local v12 = #p2 + 1
                p2[v12] = 267610075
            end
            return
        end
end
        v24 = function(p1, p2)
        local _r1, _r2 = v11(function()
        local _r1 = Instance
        if Instance then
            _r1 = Instance.new
        end
        return _r1
end)
        local v4 = _r2
        local v3 = _r1
        local _r4 = not v3
        if not not v3 then
            local _t3 = "function" ~= type(v4)
            _r4 = _t3
            _r5 = _t3
            _r6 = "function"
        end
        if _r4 then
            return
        else
            local v8 = nil
            local v7 = nil
            local v6 = nil
            local v5 = nil
            local _r7, _r8 = v11(function()
        v5 = v4("Folder")
        v6 = v4("Folder")
        v6["Name"] = "NrxProbeChild"
        v6["Parent"] = v5
        local _s3 = v6.Parent ~= v5
        if v6.Parent == v5 then
            local _t1 = v5:FindFirstChild("NrxProbeChild") ~= v6
            local _s2 = _t1
            if not _t1 then
                _s2 = not v6:IsA("Folder")
            end
            _s3 = _s2
        end
        if _s3 then
            return false
        else
            v7 = v6:Clone()
            local _s5 = v7 == nil
            if v7 ~= nil then
                local _s4 = v7.Name ~= v6.Name
                if v7.Name == v6.Name then
                    _s4 = v7.Parent ~= nil
                end
                _s5 = _s4
            end
            if _s5 then
                return false
            else
                v8 = v5.ChildAdded:Connect(function()
        return
end)
                if v8.Connected ~= true then
                    return false
                else
                    v8:Disconnect()
                    return v8.Connected == false
                end
            end
        end
end)
            if nil ~= v8 then
                v11(function()
        v8:Disconnect()
        return
end)
                _r9 = false
            end
            if nil ~= v7 then
                v11(function()
        v7:Destroy()
        return
end)
            end
            if nil ~= v6 then
                v11(function()
        v6:Destroy()
        return
end)
            end
            if nil ~= v5 then
                v11(function()
        v5:Destroy()
        return
end)
            end
            if not _r7 or not _r8 then
                local v12 = #p2 + 1
                p2[v12] = 1921267551
            end
            return
        end
end
        v25 = function(p1, p2)
        local _r1, _r2, _r3 = v11(function()
        local _r1 = Ray
        if Ray then
            _r1 = Ray.new
        end
        local _r2 = Vector3
        if Vector3 then
            _r2 = Vector3.new
        end
        return _r1, _r2
end)
        local v5 = _r3
        local v4 = _r2
        local v3 = _r1
        local _r8 = not v3
        if not not v3 then
            local _t4 = "function" ~= type(v4)
            local _r6 = _t4
            local _r7 = nil
            if not _t4 then
                local _t5 = "function" ~= type(v5)
                _r6 = _t5
                _r7 = "function"
            end
            _r8 = _r6
            _r9 = true
            _r10 = _r7
        end
        if _r8 then
            return
        else
            local _r11, _r12, _r13 = v11(function()
        local _t1 = v5(1, 2, 3)
        local _t2 = v4(_t1, v5(1, 0, 0))
        return _t2, v5(4, 6, 3)
end)
            local v8 = _r13
            local v7 = _r12
            local v6 = _r11
            if not v6 or nil == v7 then
                return
            else
                local _r14, _r15, _r16 = v11(function()
        return v7.ClosestPoint, v7.Distance
end)
                local lv11 = _r16
                local v10 = _r15
                local lv9 = _r14
                local _r22 = not lv9
                if not not lv9 then
                    local _t17 = "function" ~= type(v10)
                    local _r19 = _t17
                    local _r20 = _t17
                    local _r21 = true
                    if not _t17 then
                        local _t18 = "function" ~= type(lv11)
                        _r19 = _t18
                        _r20 = _t18
                        _r21 = "function"
                    end
                    _r22 = _r19
                    _r23 = _r19
                    _r24 = _r20
                    _r25 = _r21
                end
                if _r22 then
                    return
                else
                    local _r26, _r27 = v11(function()
        local v1 = v10(v7, v8)
        local v2 = lv11(v7, v8)
        local _t1 = "number" == type(v2)
        local _r15 = _t1
        if _t1 then
            local _t2 = v9(v2 - 4) < 0.001
            local _r14 = _t2
            if _t2 then
                local _t3 = "number" == type(v1.X)
                local _r13 = _t3
                if _t3 then
                    local _t4 = "number" == type(v1.Y)
                    local _r12 = _t4
                    if _t4 then
                        local _t5 = "number" == type(v1.Z)
                        local _r11 = _t5
                        if _t5 then
                            local _t6 = v9(v1.X - 4) < 0.001
                            local _r10 = _t6
                            if _t6 then
                                local _t7 = v9(v1.Y - 2) < 0.001
                                local _r9 = _t7
                                if _t7 then
                                    local _t8 = v9(v1.Z - 3) < 0.001
                                    _r9 = _t8
                                end
                                _r10 = _r9
                            end
                            _r11 = _r10
                        end
                        _r12 = _r11
                    end
                    _r13 = _r12
                end
                _r14 = _r13
            end
            _r15 = _r14
        end
        return _r15
end)
                    if not _r26 or not _r27 then
                        local v15 = #p2 + 1
                        p2[v15] = 29009973
                    end
                    return
                end
            end
        end
end
        v26 = function(p1, p2)
        local _r1, _r2, _r3, _r4, _r5 = v11(function()
        local v1 = workspace.Terrain
        local _r1 = Vector3
        if Vector3 then
            _r1 = Vector3.new
        end
        return v1, _r1, v1.WorldToCell, v1.CellCornerToWorld
end)
        local v7 = _r5
        local v6 = _r4
        local v5 = _r3
        local v4 = _r2
        local v3 = _r1
        local _r15 = not v3
        if not not v3 then
            local _t6 = "function" ~= type(v5)
            local _r11 = _t6
            local _r12 = _t6
            local _r13 = _r4
            local _r14 = _r5
            if not _t6 then
                local _t7 = "function" ~= type(v6)
                local _r9 = _t7
                local _r10 = true
                if not _t7 then
                    local _t8 = "function" ~= type(v7)
                    _r9 = _t8
                    _r10 = "function"
                end
                _r11 = _r9
                _r12 = _r9
                _r13 = false
                _r14 = _r10
            end
            _r15 = _r11
            _r16 = _r11
            _r17 = _r12
            _r18 = _r13
            _r19 = _r14
        end
        if _r15 then
            return
        else
            local _r20, _r21, _r22 = v11(function()
        local _t1 = v6(v4, v5(5, 9, 13))
        return _t1, v7(v4, 1, 2, 3)
end)
            local v10 = _r22
            local v9 = _r21
            if not _r20 then
                return
            else
                local _r23, _r24 = v11(function()
        local _r5 = 1 == v9.X
        if 1 == v9.X then
            local _r4 = 2 == v9.Y
            if 2 == v9.Y then
                local _r3 = 3 == v9.Z
                if 3 == v9.Z then
                    local _r2 = 4 == v10.X
                    if 4 == v10.X then
                        local _r1 = 8 == v10.Y
                        if 8 == v10.Y then
                            _r1 = 12 == v10.Z
                        end
                        _r2 = _r1
                    end
                    _r3 = _r2
                end
                _r4 = _r3
            end
            _r5 = _r4
        end
        return _r5
end)
                if not _r23 or not _r24 then
                    local v14 = #p2 + 1
                    p2[v14] = 1285412311
                end
                return
            end
        end
end
        v27 = function(p1, p2)
        local v7, v8
        local _r1, _r2 = v11(function()
        local _r1 = debug
        if debug then
            _r1 = debug.traceback
        end
        return _r1
end)
        local v4 = _r2
        local v3 = _r1
        local _r4 = not v3
        if not not v3 then
            local _t3 = "function" ~= type(v4)
            _r4 = _t3
            _r5 = _t3
            _r6 = "function"
        end
        if _r4 then
            return
        else
            local _r7, _r8 = v11(function()
        local v2 = nil
        local v1 = nil
        for v3 = 1, 2 do
            local v7 = v4("NrxTrace", 2)
            if type(v7) ~= "string" then
                return false
            elseif v3 == 1 then
                v1 = v7
            else
                v2 = v7
            end
        end
        if v1 ~= v2 then
            return false
        else
            local _r1, _r2 = string.find(v1, "NrxTrace", 1, true)
            local v10 = _r2
            local v9 = _r1
            local _s3 = v9 ~= 1
            if v9 == 1 then
                _s3 = v10 ~= 8
            end
            if _s3 then
                return false
            elseif string.match(v1, "^NrxTrace") ~= "NrxTrace" then
                return false
            elseif string.gmatch(v1, "NrxTrace")() ~= "NrxTrace" then
                return false
            elseif string.sub(v1, v9, v10) ~= "NrxTrace" then
                return false
            elseif string.char(string.byte(v1, v9, v10)) ~= "NrxTrace" then
                return false
            else
                local v11 = nil
                local _r4, _r5 = string.gsub(v1, "NrxTrace", function(p1)
        v11 = p1
        return p1
end)
                local v13 = _r5
                local v12 = _r4
                local _s7 = v12 == v1
                if v12 == v1 then
                    local _s6 = v13 == 1
                    if v13 == 1 then
                        _s6 = v11 == "NrxTrace"
                    end
                    _s7 = _s6
                end
                return _s7
            end
        end
end)
            if not _r7 or not _r8 then
                v7 = p2
                v8 = #p2 + 1
                v7[v8] = 990379314
            end
            return
        end
end
        v28 = function(p1, p2)
        local _t1 = "table" ~= type(Random)
        local _r3 = _t1
        local _r6 = nil
        if not _t1 then
            local _t2 = "function" ~= type(Random.new)
            _r3 = _t2
            _r4 = _t2
            _r5 = nil
            _r6 = "new"
        end
        if _r3 then
            return
        else
            local _r7, _r8 = v11(Random.new, 1)
            local v4 = _r8
            local v3 = _r7
            local _r9, _r10 = v11(Random.new, 1)
            local v6 = _r10
            local v5 = _r9
            local _r22 = not v3
            local _r25 = _r6
            local _r26 = nil
            local _r27 = nil
            if not not v3 then
                local _r17 = not v5
                local _r18 = not v5
                local _r19 = _r6
                local _r20 = nil
                local _r21 = nil
                if not not v5 then
                    local _t11 = not v10(v4, "Random")
                    local _r13 = _t11
                    local _r14 = _t11
                    local _r15 = "Random"
                    local _r16 = nil
                    if not _t11 then
                        local _t12 = not v10(v6, "Random")
                        _r13 = _t12
                        _r14 = _t12
                        _r15 = nil
                        _r16 = "Random"
                    end
                    _r17 = _r13
                    _r18 = _r13
                    _r19 = _r14
                    _r20 = _r15
                    _r21 = _r16
                end
                _r22 = _r17
                _r23 = _r17
                _r24 = _r18
                _r25 = _r19
                _r26 = _r20
                _r27 = _r21
            end
            if _r22 then
                local v8 = #p2 + 1
                p2[v8] = 297984944
                return
            else
                local _r28, _r29 = v11(function()
        return v4:NextInteger(1, 1000)
end)
                local lv10 = _r29
                local v9 = _r28
                local _r30, _r31 = v11(function()
        return v6:NextInteger(1, 1000)
end)
                local v12 = _r31
                local lv11 = _r30
                local _r97 = not v9
                local _r100 = _r25
                local _r101 = _r26
                local _r102 = _r27
                local _r103 = nil
                local _r104 = nil
                local _r105 = nil
                local _r106 = nil
                if not not v9 then
                    local _r86 = not lv11
                    local _r87 = not lv11
                    local _r88 = _r25
                    local _r89 = _r26
                    local _r90 = _r27
                    local _r91 = nil
                    local _r92 = nil
                    local _r93 = nil
                    local _r94 = nil
                    local _r95 = nil
                    local _r96 = nil
                    if not not lv11 then
                        local _t32 = "number" ~= type(lv10)
                        local _r76 = _t32
                        local _r77 = _t32
                        local _r78 = nil
                        local _r79 = _r27
                        local _r80 = nil
                        local _r81 = nil
                        local _r82 = nil
                        local _r83 = nil
                        local _r84 = nil
                        local _r85 = nil
                        if not _t32 then
                            local _t33 = "number" ~= type(v12)
                            local _r67 = _t33
                            local _r68 = _t33
                            local _r69 = _r27
                            local _r70 = nil
                            local _r71 = nil
                            local _r72 = nil
                            local _r73 = nil
                            local _r74 = nil
                            local _r75 = nil
                            if not _t33 then
                                local _r59 = 0 ~= lv10 % 1
                                local _r60 = 0 ~= lv10 % 1
                                local _r61 = nil
                                local _r62 = nil
                                local _r63 = nil
                                local _r64 = nil
                                local _r65 = nil
                                local _r66 = nil
                                if 0 == lv10 % 1 then
                                    local _r52 = 0 ~= v12 % 1
                                    local _r53 = 0 ~= v12 % 1
                                    local _r54 = nil
                                    local _r55 = nil
                                    local _r56 = nil
                                    local _r57 = nil
                                    local _r58 = nil
                                    if 0 == v12 % 1 then
                                        local _r46 = lv10 < 1
                                        local _r47 = lv10 < 1
                                        local _r48 = true
                                        local _r49 = nil
                                        local _r50 = nil
                                        local _r51 = nil
                                        if not (lv10 < 1) then
                                            local _r41 = 1000 < lv10
                                            local _r42 = 1000 < lv10
                                            local _r43 = nil
                                            local _r44 = nil
                                            local _r45 = nil
                                            if not (1000 < lv10) then
                                                local _r37 = v12 < 1
                                                local _r38 = v12 < 1
                                                local _r39 = true
                                                local _r40 = nil
                                                if not (v12 < 1) then
                                                    local _r34 = 1000 < v12
                                                    local _r35 = 1000 < v12
                                                    local _r36 = nil
                                                    if not (1000 < v12) then
                                                        _r34 = v12 ~= lv10
                                                        _r35 = v12 ~= lv10
                                                        _r36 = v12
                                                    end
                                                    _r37 = _r34
                                                    _r38 = _r34
                                                    _r39 = _r35
                                                    _r40 = _r36
                                                end
                                                _r41 = _r37
                                                _r42 = _r37
                                                _r43 = _r38
                                                _r44 = _r39
                                                _r45 = _r40
                                            end
                                            _r46 = _r41
                                            _r47 = _r41
                                            _r48 = _r42
                                            _r49 = _r43
                                            _r50 = _r44
                                            _r51 = _r45
                                        end
                                        _r52 = _r46
                                        _r53 = _r46
                                        _r54 = _r47
                                        _r55 = _r48
                                        _r56 = _r49
                                        _r57 = _r50
                                        _r58 = _r51
                                    end
                                    _r59 = _r52
                                    _r60 = _r52
                                    _r61 = _r53
                                    _r62 = _r54
                                    _r63 = _r55
                                    _r64 = _r56
                                    _r65 = _r57
                                    _r66 = _r58
                                end
                                _r67 = _r59
                                _r68 = _r59
                                _r69 = _r60
                                _r70 = _r61
                                _r71 = _r62
                                _r72 = _r63
                                _r73 = _r64
                                _r74 = _r65
                                _r75 = _r66
                            end
                            _r76 = _r67
                            _r77 = _r67
                            _r78 = _r68
                            _r79 = _r69
                            _r80 = _r70
                            _r81 = _r71
                            _r82 = _r72
                            _r83 = _r73
                            _r84 = _r74
                            _r85 = _r75
                        end
                        _r86 = _r76
                        _r87 = _r76
                        _r88 = _r77
                        _r89 = _r78
                        _r90 = _r79
                        _r91 = _r80
                        _r92 = _r81
                        _r93 = _r82
                        _r94 = _r83
                        _r95 = _r84
                        _r96 = _r85
                    end
                    _r97 = _r86
                    _r98 = _r86
                    _r99 = _r87
                    _r100 = _r88
                    _r101 = _r89
                    _r102 = _r90
                    _r103 = _r91
                    _r104 = _r92
                    _r105 = _r93
                    _r106 = _r94
                    _r107 = _r95
                    _r108 = _r96
                end
                if _r97 then
                    local v14 = #p2 + 1
                    p2[v14] = 1937977589
                    _r109 = v14
                end
                local _r110, _r111 = v11(function()
        return v4:NextNumber(0, 1)
end)
                local v16 = _r111
                local v15 = _r110
                local _r112, _r113 = v11(function()
        return v6:NextNumber(0, 1)
end)
                local v18 = _r113
                local v17 = _r112
                local _r158 = not v15
                if not not v15 then
                    local _r149 = not v17
                    local _r150 = not v17
                    local _r151 = _r100
                    local _r152 = _r101
                    local _r153 = _r102
                    local _r154 = _r103
                    local _r155 = _r104
                    local _r156 = _r105
                    local _r157 = _r106
                    if not not v17 then
                        local _t114 = "number" ~= type(v16)
                        local _r141 = _t114
                        local _r142 = _t114
                        local _r143 = _r101
                        local _r144 = _r102
                        local _r145 = _r103
                        local _r146 = _r104
                        local _r147 = _r105
                        local _r148 = _r106
                        if not _t114 then
                            local _t115 = "number" ~= type(v18)
                            local _r134 = _t115
                            local _r135 = _t115
                            local _r136 = true
                            local _r137 = _r103
                            local _r138 = _r104
                            local _r139 = _r105
                            local _r140 = _r106
                            if not _t115 then
                                local _r128 = v16 < 0
                                local _r129 = v16 < 0
                                local _r130 = _r103
                                local _r131 = _r104
                                local _r132 = _r105
                                local _r133 = _r106
                                if not (v16 < 0) then
                                    local _r123 = 1 < v16
                                    local _r124 = 1 < v16
                                    local _r125 = _r104
                                    local _r126 = _r105
                                    local _r127 = _r106
                                    if not (1 < v16) then
                                        local _r119 = v18 < 0
                                        local _r120 = v18 < 0
                                        local _r121 = _r105
                                        local _r122 = _r106
                                        if not (v18 < 0) then
                                            local _r116 = 1 < v18
                                            local _r117 = 1 < v18
                                            local _r118 = false
                                            if not (1 < v18) then
                                                _r116 = v18 ~= v16
                                                _r117 = v18 ~= v16
                                                _r118 = v18
                                            end
                                            _r119 = _r116
                                            _r120 = _r116
                                            _r121 = _r117
                                            _r122 = _r118
                                        end
                                        _r123 = _r119
                                        _r124 = _r119
                                        _r125 = _r120
                                        _r126 = _r121
                                        _r127 = _r122
                                    end
                                    _r128 = _r123
                                    _r129 = _r123
                                    _r130 = _r124
                                    _r131 = _r125
                                    _r132 = _r126
                                    _r133 = _r127
                                end
                                _r134 = _r128
                                _r135 = _r128
                                _r136 = _r129
                                _r137 = _r130
                                _r138 = _r131
                                _r139 = _r132
                                _r140 = _r133
                            end
                            _r141 = _r134
                            _r142 = _r134
                            _r143 = _r135
                            _r144 = _r136
                            _r145 = _r137
                            _r146 = _r138
                            _r147 = _r139
                            _r148 = _r140
                        end
                        _r149 = _r141
                        _r150 = _r141
                        _r151 = _r142
                        _r152 = _r143
                        _r153 = _r144
                        _r154 = _r145
                        _r155 = _r146
                        _r156 = _r147
                        _r157 = _r148
                    end
                    _r158 = _r149
                    _r159 = _r149
                    _r160 = _r150
                    _r161 = _r151
                    _r162 = _r152
                    _r163 = _r153
                    _r164 = _r154
                    _r165 = _r155
                    _r166 = _r156
                    _r167 = _r157
                end
                if _r158 then
                    local v20 = #p2 + 1
                    p2[v20] = 1889960609
                end
                return
            end
        end
end
        v29 = function(p1, p2)
        local _r1, _r2 = v11(Color3.fromRGB, 120, 95, 172)
        local v4 = _r2
        local v3 = _r1
        local _s3 = not v3
        if not not v3 then
            _s3 = not v10(v4, "Color3")
        end
        if _s3 then
            local v6 = #p2 + 1
            p2[v6] = 933225250
            return
        else
            local v7 = function(p1, p2)
        if type(p1) ~= "number" then
            return false
        else
            local _t1 = v9(p1 - p2 / 255) < 0.01
            local _s2 = _t1
            if not _t1 then
                _s2 = v9(p1 - p2) < 0.5
            end
            return _s2
        end
end
            local _r4, _r5 = v11(function()
        return v4.R
end)
            local v8 = _r4
            local _r6, _r7 = v11(function()
        return v4.G
end)
            local lv10 = _r6
            local _r8, _r9 = v11(function()
        return v4.B
end)
            local v12 = _r8
            local _s10 = not v8
            if not not v8 then
                _s10 = not v7(_r5, 120)
            end
            if _s10 then
                local v15 = #p2 + 1
                p2[v15] = 1579786935
            end
            local _s11 = not lv10
            if not not lv10 then
                _s11 = not v7(_r7, 95)
            end
            if _s11 then
                local v17 = #p2 + 1
                p2[v17] = 1553472517
            end
            local _s12 = not v12
            if not not v12 then
                _s12 = not v7(_r9, 172)
            end
            if _s12 then
                local v19 = #p2 + 1
                p2[v19] = 1004365095
            end
            local _r13, _r14 = v11(function()
        return v4.ToHex
end)
            local v20 = _r13
            local _s15 = v20
            if v20 then
                _s15 = type(_r14) == "function"
            end
            if _s15 then
                local _r16, _r17 = v11(function()
        return v4:ToHex()
end)
                local v23 = _r17
                if not _r16 then
                    local v25 = #p2 + 1
                    p2[v25] = 1330535096
                else
                    local _t18 = type(v23) == "string"
                    local _s20 = _t18
                    if _t18 then
                        local _obj19 = v23:gsub("^#", "")
                        _s20 = _obj19:upper() ~= "785FAC"
                    end
                    if _s20 then
                        local v27 = #p2 + 1
                        p2[v27] = 1000744749
                    end
                end
            end
            return
        end
end
        v30 = function(p1, p2)
        local v3 = coroutine.create(function()
        return
end)
        local _r1, _r2 = v11(coroutine.status, v3)
        local v4 = _r1
        local _s3 = not v4
        if not not v4 then
            _s3 = _r2 ~= "suspended"
        end
        if _s3 then
            local v8 = #p2 + 1
            p2[v8] = 288240163
        end
        local _r4, _r5, _r6 = v11(coroutine.resume, v3)
        local v9 = _r4
        local v12 = select(2, v11(coroutine.status, v3))
        local _s9 = not v9
        if not not v9 then
            local _t7 = type(_r5) ~= "boolean"
            local _s8 = _t7
            if not _t7 then
                _s8 = v12 ~= "dead"
            end
            _s9 = _s8
        end
        if _s9 then
            local v14 = #p2 + 1
            p2[v14] = 838839274
        end
        local _r10, _r11 = v11(coroutine.create, function(p1)
        coroutine.yield(p1 + 1)
        return "done"
end)
        local v16 = _r11
        local v15 = _r10
        local _s12 = v15
        if v15 then
            _s12 = type(v16) == "thread"
        end
        if _s12 then
            local _r13, _r14, _r15 = v11(coroutine.resume, v16, 41)
            local v18 = _r14
            local v17 = _r13
            local _s17 = not v17
            if not not v17 then
                local _s16 = not v18
                if not not v18 then
                    _s16 = _r15 ~= 42
                end
                _s17 = _s16
            end
            if _s17 then
                local v21 = #p2 + 1
                p2[v21] = 1396664891
            end
            local _r18, _r19, _r20 = v11(coroutine.resume, v16)
            local v23 = _r19
            local v22 = _r18
            local _s22 = not v22
            if not not v22 then
                local _s21 = not v23
                if not not v23 then
                    _s21 = _r20 ~= "done"
                end
                _s22 = _s21
            end
            if _s22 then
                local v26 = #p2 + 1
                p2[v26] = 594398148
            end
            if type(coroutine.close) == "function" then
                local v27 = v11(coroutine.close, v16)
                if not v27 then
                    local v29 = #p2 + 1
                    p2[v29] = 321716366
                end
            end
        else
            local v31 = #p2 + 1
            p2[v31] = 187124953
        end
        local _r23, _r24 = v11(coroutine.status, coroutine.running())
        local v32 = _r23
        local _s25 = not v32
        if not not v32 then
            _s25 = type(_r24) ~= "string"
        end
        if _s25 then
            local v35 = #p2 + 1
            p2[v35] = 119833456
        end
        return
end
        v31 = function(p1, p2)
        local _r1, _r2 = v11(function()
        return workspace
end)
        local v4 = _r2
        if not _r1 or nil == v4 then
            local v6 = #p2 + 1
            p2[v6] = "workspace"
            return
        elseif not v10(v4, "Instance") then
            local v8 = #p2 + 1
            p2[v8] = 293900193
            return
        else
            local _r3, _r4 = v11(function()
        return game
end)
            local lv10 = _r4
            if _r3 and nil ~= lv10 then
                local _r5, _r6 = v11(function()
        return lv10:GetService("Workspace")
end)
                if not _r5 or v4 ~= _r6 then
                    local v13 = p2
                    local v14 = #p2 + 1
                    v13[v14] = 285201254
                    _r7 = v13
                    _r8 = v14
                end
            end
            local _r9, _r10 = v11(function()
        return v4.ClassName
end)
            if not _r9 or "Workspace" ~= _r10 then
                local v18 = #p2 + 1
                p2[v18] = 662000666
            end
            return
        end
end
        v32 = {{1911324561, function()
        return "A"
end, "A"}, {1319403260, function()
        return 65
end, 65}, {901613177, function()
        return string.sub("abc", 2, 2)
end, "b"}, {1173500876, function()
        return "ab"
end, "ab"}, {643673535, function()
        return 6
end, 6}, {492589248, function()
        return 1
end, 1}, {1258715094, function()
        return -2
end, -2}, {135810961, function()
        return tonumber(" -23 ")
end, -23}, {1889961323, function()
        return tonumber("not-a-number")
end, nil}, {497746496, function()
        return select("#", nil, false, nil)
end, 3}, {1572646547, function()
        return string.rep("ab", 2)
end, "abab"}, {1255984345, function()
        return type(table.create(3))
end, "table"}, {537098275, function()
        return table.move({1, 2, 3}, 1, 2, 1, {})[2]
end, 2}, {739594934, function()
        return bit32.rrotate(4294967301.0, 1)
end, 2147483650.0}}
        v33 = function(p1, p2)
        for v6, v7 in ipairs(v32) do
            local _r1, _r2 = v11(v7[2])
            local v8 = _r1
            local _s3 = not v8
            if not not v8 then
                _s3 = _r2 ~= v7[3]
            end
            if _s3 then
                local lv11 = #p2 + 1
                p2[lv11] = 77784353 .. v7[1]
            end
        end
        return
end
        v34 = function(p1, p2)
        local _r1 = p1.ff
        if not p1.ff then
            _r1 = 1
            _r2 = true
        end
        local v3 = _r1
        if 3 <= v3 then
            return
        else
            local v4 = isexecutorclosure
            if "function" ~= type(v4) then
                if 1 == v3 then
                    local v5 = p2
                    local v6 = #p2 + 1
                    v5[v6] = 670588107
                    _r3 = 670588107
                    _r4 = v5
                    _r5 = v6
                end
            else
                local _r6, _r7 = v11(function()
        local _t1 = v4(function()
        return
end) ~= true
        local _s2 = _t1
        if not _t1 then
            _s2 = v4(v4) ~= true
        end
        if _s2 then
            return false
        else
            local _t3 = v4(print) ~= false
            local _s4 = _t3
            if not _t3 then
                _s4 = v4(math.abs) ~= false
            end
            if _s4 then
                return false
            else
                local _s5 = loadstring
                if not loadstring then
                    _s5 = load
                end
                local v1 = _s5
                local _t6 = type(v1) == "function"
                local _s7 = _t6
                if _t6 then
                    _s7 = v4(v1) ~= true
                end
                if _s7 then
                    return false
                else
                    local v2 = hookfunction
                    local _t8 = type(v2) == "function"
                    local _s9 = _t8
                    if _t8 then
                        _s9 = v4(v2) ~= true
                    end
                    if _s9 then
                        return false
                    else
                        local v3 = game
                        local _s12 = v3 == nil
                        if v3 ~= nil then
                            local _t10 = type(v3.GetService) ~= "function"
                            local _s11 = _t10
                            if not _t10 then
                                _s11 = v4(v3.GetService) ~= false
                            end
                            _s12 = _s11
                        end
                        if _s12 then
                            return false
                        else
                            return true
                        end
                    end
                end
            end
        end
end)
                local v7 = _r6
                local _r8 = not v7
                if not not v7 then
                    _r8 = _r7 ~= true
                    _r9 = true
                    _r10 = true
                end
                if _r8 then
                    local v10 = #p2 + 1
                    p2[v10] = 670588107
                end
            end
            local _r11 = cloneref
            if not cloneref then
                _r11 = clonereference
            end
            local lv11 = _r11
            if "function" ~= type(lv11) then
                if 1 == v3 then
                    local v12 = p2
                    local v13 = #p2 + 1
                    v12[v13] = 161355563
                    _r12 = false
                    _r13 = v12
                    _r14 = v13
                end
            else
                local _r15, _r16 = v11(function()
        local v1 = Instance.new("Folder")
        local v2 = lv11(v1)
        local _s3 = v2 == nil
        if v2 ~= nil then
            local _t1 = typeof(v2) ~= "Instance"
            local _s2 = _t1
            if not _t1 then
                _s2 = type(v2) ~= "userdata"
            end
            _s3 = _s2
        end
        if _s3 then
            return false
        else
            local _s4 = v1 == v2
            if v1 ~= v2 then
                _s4 = rawequal(v1, v2)
            end
            if _s4 then
                return false
            else
                local v3 = compareinstances
                if type(v3) == "function" then
                    local _t5 = v3(v1, v2) ~= true
                    local _s6 = _t5
                    if not _t5 then
                        _s6 = v3(v1, v1) ~= true
                    end
                    if _s6 then
                        return false
                    end
                end
                return true
            end
        end
end)
                if not _r15 or true ~= _r16 then
                    local v17 = #p2 + 1
                    p2[v17] = 161355563
                end
            end
            return
        end
end
        v4.new = function(p1)
        local _r1 = p1
        if not p1 then
            _r1 = {}
        end
        p1 = _r1
        local v2 = setmetatable({}, v4)
        local _r2 = p1.fT
        if not p1.fT then
            _r2 = "error"
        end
        v2["fT"] = _r2
        v2["fP"] = p1.fP
        local _r3 = p1.ff
        if not p1.ff then
            _r3 = 1
        end
        v2["ff"] = _r3
        v2["fB"] = p1.fB
        v2["fs"] = {}
        v2["_yieldCount"] = 0
        return v2
end
        v4.fU = function(p1, p2)
        do
            local _t1 = "string" ~= type("K7IEKR0HH8S7")
            if _t1 or false then
                local v4 = #p2 + 1
                p2[v4] = 392004174
                return
            else
                for v5 = 1, 12 do
                    local v9 = ("K7IEKR0HH8S7"):byte(v5)
                    local _r11 = nil == v9
                    if nil ~= v9 then
                        local _r2 = 48 <= v9
                        local _r3 = nil
                        if 48 <= v9 then
                            _r2 = v9 <= 57
                            _r3 = false
                        end
                        local _r7 = _r2
                        local _r8 = _r2
                        local _r9 = _r3
                        local _r10 = nil
                        if not _r2 then
                            local _r4 = 65 <= v9
                            local _r5 = 65 <= v9
                            local _r6 = nil
                            if 65 <= v9 then
                                _r4 = v9 <= 90
                                _r5 = v9 <= 90
                                _r6 = 90
                            end
                            _r7 = _r4
                            _r8 = _r4
                            _r9 = _r5
                            _r10 = _r6
                        end
                        _r11 = not _r7
                        _r12 = not _r7
                        _r13 = _r8
                        _r14 = _r9
                        _r15 = _r10
                    end
                    if _r11 then
                        local v11 = #p2 + 1
                        p2[v11] = 625219766
                        return
                    end
                end
                local v12 = 0
                for v13 = 1, 12 do
                    v12 = (v12 * 31 + ("K7IEKR0HH8S7"):byte(v13)) % 2147483647
                end
                if 1249626396 ~= v12 then
                    local v18 = #p2 + 1
                    p2[v18] = 2124025323
                end
                return
            end
        end
end
        v35 = {{"nonce", v4.fU, 1}, {"buffer", v18, 2}, {"meta", v19, 3}, {"random", v28, 4}, {"extra-libraries", v21, 5}, {"datatypes", v22, 6}, {"enum-lookup", v23, 7}, {"instances", v24, 8}, {"traceback-consistency", v27, 9}, {"ray-geometry", v25, 10}, {"terrain-geometry", v26, 11}, {"color", v29, 12}, {"coroutine", v30, 13}, {"bit32", v20, 14}, {"workspace", v31, 15}, {"host", v33, 16}, {"executor", v34, 17}}
        v4._pauseCheck = function(p1, p2)
        if 0 ~= p2 % 4 or 5 <= p1._yieldCount then
            return
        else
            local v3 = task
            local _t1 = "table" == type(v3)
            local _r3 = _t1
            if _t1 then
                local _t2 = "function" == type(v3.wait)
                _r3 = _t2
                _r4 = _t2
                _r5 = "function"
                _r6 = "wait"
            end
            if _r3 then
                p1["_yieldCount"] = p1._yieldCount + 1
                pcall(v3.wait, 0.0005)
            end
            return
        end
end
        v4.fW = function(p1, p2, p3, p4, p5)
        local _s3 = p3
        if not p3 then
            local _s1 = p2 == nil
            if p2 == nil then
                _s1 = 1
            end
            local _s2 = _s1
            if not _s1 then
                _s2 = 2
            end
            _s3 = _s2
        end
        p3 = _s3
        local _s4 = p4
        if not p4 then
            _s4 = 63319471
        end
        local _s5 = p5
        if not p5 then
            _s5 = 9432025
        end
        p5 = _s5
        p4 = _s4
        local v6 = {}
        local v7 = 0
        for v11, v12 in ipairs(v35) do
            local v14 = v12[2]
            local v13 = v12[1]
            local _s6 = p2 == nil
            if p2 ~= nil then
                _s6 = p2[v11]
            end
            if _s6 then
                local _r7, _r8 = pcall(v14, p1, v6)
                if not _r7 then
                    local v18 = #v6 + 1
                    v6[v18] = v13 .. ".exception"
                end
                v7 = v7 + 1
                p4 = (p4 * 233 + 952008 + v12[3] * 748773 + v11 * 97 + p3 * 331 + v7 * 17) % 67108864
                p5 = (p5 * 51 + p4 * 3 + v11 * 131 + p3 * 197 + v7 * 29) % 67108864
                p1:_pauseCheck(v7)
            end
        end
        p1["fs"] = v6
        if 2 <= #v6 then
            return p1:fA()
        else
            p4 = (p4 * 31 + p3 * 65599 + v7 * 31337) % 67108864
            p5 = (p5 * 167 + p4 * 5 + p3 * 104729 + v7 * 8191) % 67108864
            return p1:fI(), p4, p5, v7
        end
end
        v4.fA = function(p1)
        if p1.fT == "return" then
            return false
        else
            local _s1 = p1.fT == "callback"
            if p1.fT == "callback" then
                _s1 = type(p1.fP) == "function"
            end
            if _s1 then
                return p1.fP(p1.fs)
            else
                error(p1.fB, 0)
                return
            end
        end
end
        v4.fI = function(p1)
        return true
end
        v4.fS = function(p1)
        p1["_yieldCount"] = 0
        local _r1, _r2, _r3, _r4 = v4.fW(p1, nil, 1, 63319471, 9432025)
        local v7 = _r4
        local v6 = _r3
        local v5 = _r2
        local lv4 = _r1
        if lv4 ~= true then
            return lv4
        else
            local _s7 = v7 ~= #v35
            if v7 == #v35 then
                local _t5 = type(v5) ~= "number"
                local _s6 = _t5
                if not _t5 then
                    _s6 = type(v6) ~= "number"
                end
                _s7 = _s6
            end
            if _s7 then
                return false
            else
                local v8 = {}
                local v9 = 0
                for v10 = 1, 12 do
                    v9 = (v9 * 7 + ("K7IEKR0HH8S7"):byte(v10)) % 1009
                end
                local v14 = #v35
                local v15 = {}
                for v16 = 1, v14 do
                    v15[v16] = v16
                end
                local _s8 = v14 < 8
                if v14 < 8 then
                    _s8 = v14
                end
                local _s9 = _s8
                if not _s8 then
                    _s9 = 8
                end
                local v22 = _s9
                for v23 = 1, v22 do
                    v9 = (v9 * 31 + v23 * 17) % 1009
                    local v27 = v9 % #v15 + 1
                    local v29 = v15[v27]
                    v8[v29] = true
                    table.remove(v15, v27)
                end
                local _r10, _r11, _r12, _r13 = v4.fW(p1, v8, 2, v5, v6)
                local v30 = _r10
                local _s14 = v30 ~= true
                if v30 == true then
                    _s14 = _r13 ~= v22
                end
                if _s14 then
                    return false
                else
                    return true, _r11, _r12
                end
            end
        end
end
        return v4
end)()
local v3 = v2.new({fT = "error", ff = 1, fB = ""})
local _r1, _r2, _r3, _r4 = pcall(function()
        return v3:fS()
end)
local v5 = _r2
local v4 = _r1
local _t5 = getfenv().pcall
local v8 = _t5(getfenv().error, "")
local _s6 = not v4
if not not v4 then
    _s6 = v5 ~= true
end
if _s6 then
    error("Nerix anti-tamper check failed")
end
if v8 ~= false then
    error("Nerix anti-tamper check failed")
end
