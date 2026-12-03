local v8 = {10, 25, 40, 55}
local v10 = function(p1, p2)
        local v3 = 7 + 2 * p1
        if 80 < v3 then
            return v3 - p2
        elseif v3 == 57 then
            return v3 + 3
        else
            return v3
        end
end
local v11 = 0
local v12 = {}
for v13 = 1, #v8 do
    local v17 = v10(v8[v13], v13)
    v11 = v11 + v17
    v12[v13] = "NerixMatrix" .. ":" .. tostring(v17)
end
print("sum=" .. tostring(v11))
print("labels=" .. table.concat(v12, ","))
