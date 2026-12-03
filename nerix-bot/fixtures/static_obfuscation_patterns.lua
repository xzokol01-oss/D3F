local lIlIlI = "\072\101\108\108\111"
local _0x1a2b = string.char(87, 111, 114, 108, 100)
local l1l1l1 = table.concat({ lIlIlI, _0x1a2b }, ", ")
local _0xdead = bit32.bxor(255, 240) + 10 * 2
local __0001 = { "alpha", "beta", "gamma" }

if 10 > 20 then
    print("unreachable_branch")
elseif true then
    local lIl1lI = __0001[2]
    print(l1l1l1, _0xdead, lIl1lI)
else
    print("never")
end

local unused_pure = 123 + 456
