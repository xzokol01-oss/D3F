local v7 = function()
        local v1 = 0
        for v2 = 1, 100 do
            v1 = (v2 + 31 * v1) % 997
        end
        return v1 == 871
end
if v7() then
    print("Hello World")
else
    print("World Hello")
end
