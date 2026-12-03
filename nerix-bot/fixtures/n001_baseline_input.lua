local seed = 7
local items = { 10, 25, 40, 55 }
local prefix = "NerixMatrix"

local function transform(value, index)
    local adjusted = value * 2 + seed
    if adjusted > 80 then
        return adjusted - index
    elseif adjusted == 57 then
        return adjusted + 3
    else
        return adjusted
    end
end

local sum = 0
local labels = {}
for i = 1, #items do
    local result = transform(items[i], i)
    sum = sum + result
    labels[i] = prefix .. ":" .. tostring(result)
end

print("sum=" .. tostring(sum))
print("labels=" .. table.concat(labels, ","))
