-- Deep nesting benchmark (deterministic).
local function nest0(x)
    if x > 0 then
local function nest1(x)
    if x > 1 then
local function nest2(x)
    if x > 2 then
local function nest3(x)
    if x > 3 then
local function nest4(x)
    if x > 4 then
local function nest5(x)
    if x > 5 then
local function nest6(x)
    if x > 6 then
local function nest7(x)
    if x > 7 then
local function nest8(x)
    if x > 8 then
local function nest9(x)
    if x > 9 then
local function nest10(x)
    if x > 10 then
local function nest11(x)
    if x > 11 then
local function nest12(x)
    if x > 12 then
local function nest13(x)
    if x > 13 then
local function nest14(x)
    if x > 14 then
local function nest15(x)
    if x > 15 then
local function nest16(x)
    if x > 16 then
local function nest17(x)
    if x > 17 then
local function nest18(x)
    if x > 18 then
local function nest19(x)
    if x > 19 then
local function nest20(x)
    if x > 20 then
local function nest21(x)
    if x > 21 then
local function nest22(x)
    if x > 22 then
local function nest23(x)
    if x > 23 then
local function nest24(x)
    if x > 24 then
local function nest25(x)
    if x > 25 then
local function nest26(x)
    if x > 26 then
local function nest27(x)
    if x > 27 then
local function nest28(x)
    if x > 28 then
local function nest29(x)
    if x > 29 then
local function nest30(x)
    if x > 30 then
local function nest31(x)
    if x > 31 then
local function nest32(x)
    if x > 32 then
local function nest33(x)
    if x > 33 then
local function nest34(x)
    if x > 34 then
local function nest35(x)
    if x > 35 then
local function nest36(x)
    if x > 36 then
local function nest37(x)
    if x > 37 then
local function nest38(x)
    if x > 38 then
local function nest39(x)
    if x > 39 then
        return x * 2
    else
        return nest39_tail or x + 39
    end
end
    else
        return nest38_tail or x + 38
    end
end
    else
        return nest37_tail or x + 37
    end
end
    else
        return nest36_tail or x + 36
    end
end
    else
        return nest35_tail or x + 35
    end
end
    else
        return nest34_tail or x + 34
    end
end
    else
        return nest33_tail or x + 33
    end
end
    else
        return nest32_tail or x + 32
    end
end
    else
        return nest31_tail or x + 31
    end
end
    else
        return nest30_tail or x + 30
    end
end
    else
        return nest29_tail or x + 29
    end
end
    else
        return nest28_tail or x + 28
    end
end
    else
        return nest27_tail or x + 27
    end
end
    else
        return nest26_tail or x + 26
    end
end
    else
        return nest25_tail or x + 25
    end
end
    else
        return nest24_tail or x + 24
    end
end
    else
        return nest23_tail or x + 23
    end
end
    else
        return nest22_tail or x + 22
    end
end
    else
        return nest21_tail or x + 21
    end
end
    else
        return nest20_tail or x + 20
    end
end
    else
        return nest19_tail or x + 19
    end
end
    else
        return nest18_tail or x + 18
    end
end
    else
        return nest17_tail or x + 17
    end
end
    else
        return nest16_tail or x + 16
    end
end
    else
        return nest15_tail or x + 15
    end
end
    else
        return nest14_tail or x + 14
    end
end
    else
        return nest13_tail or x + 13
    end
end
    else
        return nest12_tail or x + 12
    end
end
    else
        return nest11_tail or x + 11
    end
end
    else
        return nest10_tail or x + 10
    end
end
    else
        return nest9_tail or x + 9
    end
end
    else
        return nest8_tail or x + 8
    end
end
    else
        return nest7_tail or x + 7
    end
end
    else
        return nest6_tail or x + 6
    end
end
    else
        return nest5_tail or x + 5
    end
end
    else
        return nest4_tail or x + 4
    end
end
    else
        return nest3_tail or x + 3
    end
end
    else
        return nest2_tail or x + 2
    end
end
    else
        return nest1_tail or x + 1
    end
end
    else
        return nest0_tail or x + 0
    end
end
local y = nest0(123)
print(y)
