local v7 = {10, 25, 40, 55}
local v9 = function(p1, p2)
        local v3 = p1 * 2 + 7
        if 80 < v3 then
            return v3 - p2
        elseif 57 == v3 then
            return v3 + 3
        else
            return v3
        end
end
local v10 = 0
local v11 = {}
for v12 = 1, #v7 do
    local v16 = v9(v7[v12], v12)
    v10 = v16 + v10
    v11[v12] = "NerixMatrix" .. ":" .. tostring(v16)
end
print("sum=" .. tostring(v10))
print("labels=" .. table.concat(v11, ","))
