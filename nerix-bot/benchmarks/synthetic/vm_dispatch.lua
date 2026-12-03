-- Synthetic VM-style dispatch benchmark (deterministic).
local handlers = {}
handlers[0] = function(state, a, b)
    state.accum = (state.accum + a * 1 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[1] = function(state, a, b)
    state.accum = (state.accum + a * 2 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[2] = function(state, a, b)
    state.accum = (state.accum + a * 3 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[3] = function(state, a, b)
    state.accum = (state.accum + a * 4 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[4] = function(state, a, b)
    state.accum = (state.accum + a * 5 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[5] = function(state, a, b)
    state.accum = (state.accum + a * 6 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[6] = function(state, a, b)
    state.accum = (state.accum + a * 7 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[7] = function(state, a, b)
    state.accum = (state.accum + a * 8 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[8] = function(state, a, b)
    state.accum = (state.accum + a * 9 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[9] = function(state, a, b)
    state.accum = (state.accum + a * 10 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[10] = function(state, a, b)
    state.accum = (state.accum + a * 11 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[11] = function(state, a, b)
    state.accum = (state.accum + a * 12 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[12] = function(state, a, b)
    state.accum = (state.accum + a * 13 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[13] = function(state, a, b)
    state.accum = (state.accum + a * 14 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[14] = function(state, a, b)
    state.accum = (state.accum + a * 15 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[15] = function(state, a, b)
    state.accum = (state.accum + a * 16 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[16] = function(state, a, b)
    state.accum = (state.accum + a * 17 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[17] = function(state, a, b)
    state.accum = (state.accum + a * 18 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[18] = function(state, a, b)
    state.accum = (state.accum + a * 19 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[19] = function(state, a, b)
    state.accum = (state.accum + a * 20 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[20] = function(state, a, b)
    state.accum = (state.accum + a * 21 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[21] = function(state, a, b)
    state.accum = (state.accum + a * 22 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[22] = function(state, a, b)
    state.accum = (state.accum + a * 23 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[23] = function(state, a, b)
    state.accum = (state.accum + a * 24 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[24] = function(state, a, b)
    state.accum = (state.accum + a * 25 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[25] = function(state, a, b)
    state.accum = (state.accum + a * 26 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[26] = function(state, a, b)
    state.accum = (state.accum + a * 27 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[27] = function(state, a, b)
    state.accum = (state.accum + a * 28 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[28] = function(state, a, b)
    state.accum = (state.accum + a * 29 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[29] = function(state, a, b)
    state.accum = (state.accum + a * 30 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[30] = function(state, a, b)
    state.accum = (state.accum + a * 31 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[31] = function(state, a, b)
    state.accum = (state.accum + a * 32 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[32] = function(state, a, b)
    state.accum = (state.accum + a * 33 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[33] = function(state, a, b)
    state.accum = (state.accum + a * 34 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[34] = function(state, a, b)
    state.accum = (state.accum + a * 35 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[35] = function(state, a, b)
    state.accum = (state.accum + a * 36 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[36] = function(state, a, b)
    state.accum = (state.accum + a * 37 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[37] = function(state, a, b)
    state.accum = (state.accum + a * 38 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[38] = function(state, a, b)
    state.accum = (state.accum + a * 39 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[39] = function(state, a, b)
    state.accum = (state.accum + a * 40 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[40] = function(state, a, b)
    state.accum = (state.accum + a * 41 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[41] = function(state, a, b)
    state.accum = (state.accum + a * 42 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[42] = function(state, a, b)
    state.accum = (state.accum + a * 43 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[43] = function(state, a, b)
    state.accum = (state.accum + a * 44 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[44] = function(state, a, b)
    state.accum = (state.accum + a * 45 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[45] = function(state, a, b)
    state.accum = (state.accum + a * 46 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[46] = function(state, a, b)
    state.accum = (state.accum + a * 47 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[47] = function(state, a, b)
    state.accum = (state.accum + a * 48 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[48] = function(state, a, b)
    state.accum = (state.accum + a * 49 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[49] = function(state, a, b)
    state.accum = (state.accum + a * 50 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[50] = function(state, a, b)
    state.accum = (state.accum + a * 51 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[51] = function(state, a, b)
    state.accum = (state.accum + a * 52 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[52] = function(state, a, b)
    state.accum = (state.accum + a * 53 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[53] = function(state, a, b)
    state.accum = (state.accum + a * 54 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[54] = function(state, a, b)
    state.accum = (state.accum + a * 55 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[55] = function(state, a, b)
    state.accum = (state.accum + a * 56 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[56] = function(state, a, b)
    state.accum = (state.accum + a * 57 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[57] = function(state, a, b)
    state.accum = (state.accum + a * 58 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[58] = function(state, a, b)
    state.accum = (state.accum + a * 59 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[59] = function(state, a, b)
    state.accum = (state.accum + a * 60 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[60] = function(state, a, b)
    state.accum = (state.accum + a * 61 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[61] = function(state, a, b)
    state.accum = (state.accum + a * 62 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[62] = function(state, a, b)
    state.accum = (state.accum + a * 63 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[63] = function(state, a, b)
    state.accum = (state.accum + a * 64 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[64] = function(state, a, b)
    state.accum = (state.accum + a * 65 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[65] = function(state, a, b)
    state.accum = (state.accum + a * 66 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[66] = function(state, a, b)
    state.accum = (state.accum + a * 67 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[67] = function(state, a, b)
    state.accum = (state.accum + a * 68 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[68] = function(state, a, b)
    state.accum = (state.accum + a * 69 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[69] = function(state, a, b)
    state.accum = (state.accum + a * 70 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[70] = function(state, a, b)
    state.accum = (state.accum + a * 71 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[71] = function(state, a, b)
    state.accum = (state.accum + a * 72 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[72] = function(state, a, b)
    state.accum = (state.accum + a * 73 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[73] = function(state, a, b)
    state.accum = (state.accum + a * 74 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[74] = function(state, a, b)
    state.accum = (state.accum + a * 75 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[75] = function(state, a, b)
    state.accum = (state.accum + a * 76 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[76] = function(state, a, b)
    state.accum = (state.accum + a * 77 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[77] = function(state, a, b)
    state.accum = (state.accum + a * 78 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[78] = function(state, a, b)
    state.accum = (state.accum + a * 79 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[79] = function(state, a, b)
    state.accum = (state.accum + a * 80 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[80] = function(state, a, b)
    state.accum = (state.accum + a * 81 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[81] = function(state, a, b)
    state.accum = (state.accum + a * 82 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[82] = function(state, a, b)
    state.accum = (state.accum + a * 83 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[83] = function(state, a, b)
    state.accum = (state.accum + a * 84 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[84] = function(state, a, b)
    state.accum = (state.accum + a * 85 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[85] = function(state, a, b)
    state.accum = (state.accum + a * 86 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[86] = function(state, a, b)
    state.accum = (state.accum + a * 87 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[87] = function(state, a, b)
    state.accum = (state.accum + a * 88 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[88] = function(state, a, b)
    state.accum = (state.accum + a * 89 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[89] = function(state, a, b)
    state.accum = (state.accum + a * 90 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[90] = function(state, a, b)
    state.accum = (state.accum + a * 91 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[91] = function(state, a, b)
    state.accum = (state.accum + a * 92 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[92] = function(state, a, b)
    state.accum = (state.accum + a * 93 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[93] = function(state, a, b)
    state.accum = (state.accum + a * 94 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[94] = function(state, a, b)
    state.accum = (state.accum + a * 95 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
handlers[95] = function(state, a, b)
    state.accum = (state.accum + a * 96 + b) % 100000
    state.count = state.count + 1
    return state.accum
end
local state = { accum = 0, count = 0 }
local bytecode = {}
bytecode[1] = 2
bytecode[2] = 56
bytecode[3] = 25
bytecode[4] = 9
bytecode[5] = 15
bytecode[6] = 41
bytecode[7] = 60
bytecode[8] = 28
bytecode[9] = 60
bytecode[10] = 27
bytecode[11] = 60
bytecode[12] = 28
bytecode[13] = 54
bytecode[14] = 34
bytecode[15] = 30
bytecode[16] = 2
bytecode[17] = 17
bytecode[18] = 35
bytecode[19] = 3
bytecode[20] = 59
bytecode[21] = 20
bytecode[22] = 4
bytecode[23] = 18
bytecode[24] = 33
bytecode[25] = 37
bytecode[26] = 3
bytecode[27] = 15
bytecode[28] = 8
bytecode[29] = 63
bytecode[30] = 22
bytecode[31] = 56
bytecode[32] = 30
bytecode[33] = 5
bytecode[34] = 0
bytecode[35] = 55
bytecode[36] = 61
bytecode[37] = 32
bytecode[38] = 20
bytecode[39] = 24
bytecode[40] = 0
bytecode[41] = 7
bytecode[42] = 34
bytecode[43] = 34
bytecode[44] = 59
bytecode[45] = 63
bytecode[46] = 46
bytecode[47] = 19
bytecode[48] = 57
bytecode[49] = 53
bytecode[50] = 14
bytecode[51] = 45
bytecode[52] = 12
bytecode[53] = 61
bytecode[54] = 59
bytecode[55] = 58
bytecode[56] = 37
bytecode[57] = 14
bytecode[58] = 49
bytecode[59] = 43
bytecode[60] = 11
bytecode[61] = 31
bytecode[62] = 39
bytecode[63] = 33
bytecode[64] = 48
bytecode[65] = 55
bytecode[66] = 24
bytecode[67] = 63
bytecode[68] = 0
bytecode[69] = 26
bytecode[70] = 60
bytecode[71] = 34
bytecode[72] = 28
bytecode[73] = 19
bytecode[74] = 60
bytecode[75] = 57
bytecode[76] = 11
bytecode[77] = 54
bytecode[78] = 63
bytecode[79] = 46
bytecode[80] = 29
bytecode[81] = 41
bytecode[82] = 47
bytecode[83] = 37
bytecode[84] = 13
bytecode[85] = 22
bytecode[86] = 52
bytecode[87] = 34
bytecode[88] = 5
bytecode[89] = 3
bytecode[90] = 22
bytecode[91] = 33
bytecode[92] = 59
bytecode[93] = 11
bytecode[94] = 61
bytecode[95] = 11
bytecode[96] = 16
bytecode[97] = 39
bytecode[98] = 25
bytecode[99] = 40
bytecode[100] = 36
bytecode[101] = 28
bytecode[102] = 43
bytecode[103] = 0
bytecode[104] = 25
bytecode[105] = 39
bytecode[106] = 49
bytecode[107] = 58
bytecode[108] = 13
bytecode[109] = 48
bytecode[110] = 31
bytecode[111] = 43
bytecode[112] = 19
bytecode[113] = 37
bytecode[114] = 56
bytecode[115] = 29
bytecode[116] = 39
bytecode[117] = 49
bytecode[118] = 17
bytecode[119] = 55
bytecode[120] = 14
bytecode[121] = 5
bytecode[122] = 30
bytecode[123] = 60
bytecode[124] = 30
bytecode[125] = 50
bytecode[126] = 37
bytecode[127] = 63
bytecode[128] = 53
bytecode[129] = 0
bytecode[130] = 2
bytecode[131] = 22
bytecode[132] = 37
bytecode[133] = 0
bytecode[134] = 50
bytecode[135] = 33
bytecode[136] = 13
bytecode[137] = 30
bytecode[138] = 31
bytecode[139] = 14
bytecode[140] = 55
bytecode[141] = 33
bytecode[142] = 30
bytecode[143] = 23
bytecode[144] = 50
bytecode[145] = 43
bytecode[146] = 33
bytecode[147] = 46
bytecode[148] = 22
bytecode[149] = 53
bytecode[150] = 36
bytecode[151] = 45
bytecode[152] = 5
bytecode[153] = 22
bytecode[154] = 51
bytecode[155] = 40
bytecode[156] = 13
bytecode[157] = 25
bytecode[158] = 42
bytecode[159] = 46
bytecode[160] = 41
bytecode[161] = 31
bytecode[162] = 9
bytecode[163] = 20
bytecode[164] = 14
bytecode[165] = 49
bytecode[166] = 3
bytecode[167] = 58
bytecode[168] = 49
bytecode[169] = 11
bytecode[170] = 51
bytecode[171] = 18
bytecode[172] = 58
bytecode[173] = 60
bytecode[174] = 28
bytecode[175] = 41
bytecode[176] = 29
bytecode[177] = 53
bytecode[178] = 54
bytecode[179] = 34
bytecode[180] = 21
bytecode[181] = 37
bytecode[182] = 43
bytecode[183] = 57
bytecode[184] = 0
bytecode[185] = 24
bytecode[186] = 11
bytecode[187] = 12
bytecode[188] = 33
bytecode[189] = 54
bytecode[190] = 21
bytecode[191] = 41
bytecode[192] = 10
bytecode[193] = 6
bytecode[194] = 48
bytecode[195] = 31
bytecode[196] = 41
bytecode[197] = 4
bytecode[198] = 18
bytecode[199] = 50
bytecode[200] = 3
bytecode[201] = 18
bytecode[202] = 55
bytecode[203] = 29
bytecode[204] = 23
bytecode[205] = 33
bytecode[206] = 43
bytecode[207] = 9
bytecode[208] = 25
bytecode[209] = 46
bytecode[210] = 45
bytecode[211] = 58
bytecode[212] = 12
bytecode[213] = 55
bytecode[214] = 18
bytecode[215] = 4
bytecode[216] = 37
bytecode[217] = 2
bytecode[218] = 7
bytecode[219] = 12
bytecode[220] = 43
bytecode[221] = 63
bytecode[222] = 17
bytecode[223] = 37
bytecode[224] = 17
bytecode[225] = 47
bytecode[226] = 63
bytecode[227] = 50
bytecode[228] = 22
bytecode[229] = 51
bytecode[230] = 52
bytecode[231] = 60
bytecode[232] = 14
bytecode[233] = 43
bytecode[234] = 6
bytecode[235] = 2
bytecode[236] = 26
bytecode[237] = 31
bytecode[238] = 46
bytecode[239] = 63
bytecode[240] = 55
bytecode[241] = 23
bytecode[242] = 52
bytecode[243] = 32
bytecode[244] = 12
bytecode[245] = 17
bytecode[246] = 54
bytecode[247] = 26
bytecode[248] = 3
bytecode[249] = 61
bytecode[250] = 52
bytecode[251] = 18
bytecode[252] = 43
bytecode[253] = 33
bytecode[254] = 17
bytecode[255] = 23
bytecode[256] = 20
bytecode[257] = 40
bytecode[258] = 5
bytecode[259] = 56
bytecode[260] = 57
bytecode[261] = 57
bytecode[262] = 11
bytecode[263] = 25
bytecode[264] = 43
bytecode[265] = 16
bytecode[266] = 7
bytecode[267] = 51
bytecode[268] = 29
bytecode[269] = 20
bytecode[270] = 13
bytecode[271] = 51
bytecode[272] = 57
bytecode[273] = 4
bytecode[274] = 16
bytecode[275] = 60
bytecode[276] = 47
bytecode[277] = 48
bytecode[278] = 4
bytecode[279] = 11
bytecode[280] = 57
bytecode[281] = 18
bytecode[282] = 22
bytecode[283] = 34
bytecode[284] = 55
bytecode[285] = 20
bytecode[286] = 25
bytecode[287] = 12
bytecode[288] = 28
bytecode[289] = 13
bytecode[290] = 50
bytecode[291] = 0
bytecode[292] = 51
bytecode[293] = 5
bytecode[294] = 33
bytecode[295] = 22
bytecode[296] = 29
bytecode[297] = 7
bytecode[298] = 30
bytecode[299] = 62
bytecode[300] = 39
bytecode[301] = 18
bytecode[302] = 38
bytecode[303] = 19
bytecode[304] = 19
bytecode[305] = 13
bytecode[306] = 4
bytecode[307] = 6
bytecode[308] = 27
bytecode[309] = 31
bytecode[310] = 5
bytecode[311] = 15
bytecode[312] = 36
bytecode[313] = 45
bytecode[314] = 46
bytecode[315] = 34
bytecode[316] = 26
bytecode[317] = 19
bytecode[318] = 9
bytecode[319] = 62
bytecode[320] = 51
bytecode[321] = 24
bytecode[322] = 32
bytecode[323] = 4
bytecode[324] = 14
bytecode[325] = 63
bytecode[326] = 44
bytecode[327] = 40
bytecode[328] = 24
bytecode[329] = 60
bytecode[330] = 60
bytecode[331] = 50
bytecode[332] = 4
bytecode[333] = 48
bytecode[334] = 56
bytecode[335] = 45
bytecode[336] = 44
bytecode[337] = 61
bytecode[338] = 6
bytecode[339] = 32
bytecode[340] = 43
bytecode[341] = 33
bytecode[342] = 16
bytecode[343] = 59
bytecode[344] = 34
bytecode[345] = 13
bytecode[346] = 13
bytecode[347] = 28
bytecode[348] = 61
bytecode[349] = 10
bytecode[350] = 23
bytecode[351] = 56
bytecode[352] = 24
bytecode[353] = 27
bytecode[354] = 5
bytecode[355] = 14
bytecode[356] = 25
bytecode[357] = 18
bytecode[358] = 37
bytecode[359] = 10
bytecode[360] = 19
bytecode[361] = 58
bytecode[362] = 7
bytecode[363] = 60
bytecode[364] = 12
bytecode[365] = 45
bytecode[366] = 23
bytecode[367] = 17
bytecode[368] = 49
bytecode[369] = 43
bytecode[370] = 20
bytecode[371] = 0
bytecode[372] = 59
bytecode[373] = 16
bytecode[374] = 31
bytecode[375] = 41
bytecode[376] = 16
bytecode[377] = 24
bytecode[378] = 47
bytecode[379] = 35
bytecode[380] = 13
bytecode[381] = 28
bytecode[382] = 8
bytecode[383] = 10
bytecode[384] = 36
bytecode[385] = 54
bytecode[386] = 59
bytecode[387] = 53
bytecode[388] = 18
bytecode[389] = 36
bytecode[390] = 23
bytecode[391] = 16
bytecode[392] = 49
bytecode[393] = 62
bytecode[394] = 52
bytecode[395] = 21
bytecode[396] = 51
bytecode[397] = 48
bytecode[398] = 2
bytecode[399] = 38
bytecode[400] = 43
bytecode[401] = 32
bytecode[402] = 28
bytecode[403] = 25
bytecode[404] = 29
bytecode[405] = 2
bytecode[406] = 7
bytecode[407] = 61
bytecode[408] = 10
bytecode[409] = 1
bytecode[410] = 53
bytecode[411] = 10
bytecode[412] = 47
bytecode[413] = 59
bytecode[414] = 60
bytecode[415] = 42
bytecode[416] = 17
bytecode[417] = 48
bytecode[418] = 9
bytecode[419] = 39
bytecode[420] = 7
bytecode[421] = 46
bytecode[422] = 47
bytecode[423] = 57
bytecode[424] = 10
bytecode[425] = 41
bytecode[426] = 23
bytecode[427] = 40
bytecode[428] = 9
bytecode[429] = 59
bytecode[430] = 29
bytecode[431] = 42
bytecode[432] = 25
bytecode[433] = 46
bytecode[434] = 56
bytecode[435] = 23
bytecode[436] = 27
bytecode[437] = 5
bytecode[438] = 16
bytecode[439] = 1
bytecode[440] = 55
bytecode[441] = 31
bytecode[442] = 52
bytecode[443] = 37
bytecode[444] = 6
bytecode[445] = 31
bytecode[446] = 18
bytecode[447] = 56
bytecode[448] = 11
bytecode[449] = 25
bytecode[450] = 43
bytecode[451] = 63
bytecode[452] = 21
bytecode[453] = 16
bytecode[454] = 19
bytecode[455] = 44
bytecode[456] = 10
bytecode[457] = 17
bytecode[458] = 59
bytecode[459] = 51
bytecode[460] = 58
bytecode[461] = 28
bytecode[462] = 15
bytecode[463] = 5
bytecode[464] = 10
bytecode[465] = 46
bytecode[466] = 47
bytecode[467] = 11
bytecode[468] = 25
bytecode[469] = 6
bytecode[470] = 12
bytecode[471] = 15
bytecode[472] = 2
bytecode[473] = 12
bytecode[474] = 32
bytecode[475] = 28
bytecode[476] = 16
bytecode[477] = 57
bytecode[478] = 44
bytecode[479] = 63
bytecode[480] = 50
bytecode[481] = 48
bytecode[482] = 18
bytecode[483] = 3
bytecode[484] = 19
bytecode[485] = 57
bytecode[486] = 29
bytecode[487] = 2
bytecode[488] = 37
bytecode[489] = 10
bytecode[490] = 34
bytecode[491] = 9
bytecode[492] = 7
bytecode[493] = 52
bytecode[494] = 37
bytecode[495] = 10
bytecode[496] = 16
bytecode[497] = 33
bytecode[498] = 44
bytecode[499] = 22
bytecode[500] = 17
bytecode[501] = 31
bytecode[502] = 44
bytecode[503] = 1
bytecode[504] = 32
bytecode[505] = 59
bytecode[506] = 48
bytecode[507] = 16
bytecode[508] = 7
bytecode[509] = 42
bytecode[510] = 61
bytecode[511] = 58
bytecode[512] = 24
bytecode[513] = 14
bytecode[514] = 23
bytecode[515] = 39
bytecode[516] = 21
bytecode[517] = 59
bytecode[518] = 41
bytecode[519] = 59
bytecode[520] = 1
bytecode[521] = 9
bytecode[522] = 32
bytecode[523] = 38
bytecode[524] = 3
bytecode[525] = 40
bytecode[526] = 9
bytecode[527] = 23
bytecode[528] = 16
bytecode[529] = 31
bytecode[530] = 3
bytecode[531] = 33
bytecode[532] = 58
bytecode[533] = 18
bytecode[534] = 5
bytecode[535] = 40
bytecode[536] = 25
bytecode[537] = 18
bytecode[538] = 54
bytecode[539] = 44
bytecode[540] = 37
bytecode[541] = 44
bytecode[542] = 3
bytecode[543] = 5
bytecode[544] = 4
bytecode[545] = 25
bytecode[546] = 54
bytecode[547] = 53
bytecode[548] = 16
bytecode[549] = 9
bytecode[550] = 23
bytecode[551] = 5
bytecode[552] = 42
bytecode[553] = 46
bytecode[554] = 62
bytecode[555] = 53
bytecode[556] = 26
bytecode[557] = 17
bytecode[558] = 54
bytecode[559] = 40
bytecode[560] = 2
bytecode[561] = 55
bytecode[562] = 51
bytecode[563] = 23
bytecode[564] = 49
bytecode[565] = 34
bytecode[566] = 36
bytecode[567] = 12
bytecode[568] = 42
bytecode[569] = 57
bytecode[570] = 28
bytecode[571] = 18
bytecode[572] = 46
bytecode[573] = 33
bytecode[574] = 48
bytecode[575] = 13
bytecode[576] = 9
bytecode[577] = 63
bytecode[578] = 17
bytecode[579] = 21
bytecode[580] = 8
bytecode[581] = 40
bytecode[582] = 5
bytecode[583] = 17
bytecode[584] = 37
bytecode[585] = 25
bytecode[586] = 30
bytecode[587] = 48
bytecode[588] = 33
bytecode[589] = 47
bytecode[590] = 55
bytecode[591] = 63
bytecode[592] = 26
bytecode[593] = 50
bytecode[594] = 38
bytecode[595] = 19
bytecode[596] = 11
bytecode[597] = 53
bytecode[598] = 5
bytecode[599] = 60
bytecode[600] = 55
bytecode[601] = 54
bytecode[602] = 36
bytecode[603] = 41
bytecode[604] = 6
bytecode[605] = 20
bytecode[606] = 8
bytecode[607] = 45
bytecode[608] = 18
bytecode[609] = 13
bytecode[610] = 29
bytecode[611] = 25
bytecode[612] = 45
bytecode[613] = 38
bytecode[614] = 31
bytecode[615] = 58
bytecode[616] = 27
bytecode[617] = 44
bytecode[618] = 13
bytecode[619] = 42
bytecode[620] = 25
bytecode[621] = 10
bytecode[622] = 33
bytecode[623] = 51
bytecode[624] = 0
bytecode[625] = 57
bytecode[626] = 0
bytecode[627] = 2
bytecode[628] = 23
bytecode[629] = 55
bytecode[630] = 25
bytecode[631] = 24
bytecode[632] = 12
bytecode[633] = 44
bytecode[634] = 39
bytecode[635] = 29
bytecode[636] = 11
bytecode[637] = 45
bytecode[638] = 32
bytecode[639] = 32
bytecode[640] = 59
bytecode[641] = 18
bytecode[642] = 61
bytecode[643] = 49
bytecode[644] = 27
bytecode[645] = 21
bytecode[646] = 41
bytecode[647] = 9
bytecode[648] = 53
bytecode[649] = 13
bytecode[650] = 6
bytecode[651] = 3
bytecode[652] = 17
bytecode[653] = 44
bytecode[654] = 28
bytecode[655] = 47
bytecode[656] = 39
bytecode[657] = 51
bytecode[658] = 18
bytecode[659] = 14
bytecode[660] = 33
bytecode[661] = 62
bytecode[662] = 60
bytecode[663] = 21
bytecode[664] = 56
bytecode[665] = 35
bytecode[666] = 62
bytecode[667] = 36
bytecode[668] = 25
bytecode[669] = 5
bytecode[670] = 56
bytecode[671] = 34
bytecode[672] = 30
bytecode[673] = 50
bytecode[674] = 30
bytecode[675] = 51
bytecode[676] = 35
bytecode[677] = 20
bytecode[678] = 55
bytecode[679] = 46
bytecode[680] = 45
bytecode[681] = 3
bytecode[682] = 50
bytecode[683] = 1
bytecode[684] = 8
bytecode[685] = 14
bytecode[686] = 43
bytecode[687] = 21
bytecode[688] = 5
bytecode[689] = 21
bytecode[690] = 34
bytecode[691] = 28
bytecode[692] = 54
bytecode[693] = 18
bytecode[694] = 49
bytecode[695] = 9
bytecode[696] = 3
bytecode[697] = 52
bytecode[698] = 13
bytecode[699] = 14
bytecode[700] = 6
bytecode[701] = 58
bytecode[702] = 25
bytecode[703] = 3
bytecode[704] = 47
bytecode[705] = 40
bytecode[706] = 38
bytecode[707] = 44
bytecode[708] = 54
bytecode[709] = 15
bytecode[710] = 21
bytecode[711] = 28
bytecode[712] = 23
bytecode[713] = 1
bytecode[714] = 61
bytecode[715] = 44
bytecode[716] = 5
bytecode[717] = 29
bytecode[718] = 34
bytecode[719] = 34
bytecode[720] = 8
bytecode[721] = 46
bytecode[722] = 36
bytecode[723] = 59
bytecode[724] = 19
bytecode[725] = 46
bytecode[726] = 27
bytecode[727] = 16
bytecode[728] = 19
bytecode[729] = 24
bytecode[730] = 29
bytecode[731] = 43
bytecode[732] = 1
bytecode[733] = 19
bytecode[734] = 32
bytecode[735] = 2
bytecode[736] = 27
bytecode[737] = 26
bytecode[738] = 25
bytecode[739] = 62
bytecode[740] = 3
bytecode[741] = 19
bytecode[742] = 62
bytecode[743] = 60
bytecode[744] = 39
bytecode[745] = 16
bytecode[746] = 32
bytecode[747] = 61
bytecode[748] = 48
bytecode[749] = 31
bytecode[750] = 49
bytecode[751] = 36
bytecode[752] = 22
bytecode[753] = 3
bytecode[754] = 41
bytecode[755] = 22
bytecode[756] = 8
bytecode[757] = 20
bytecode[758] = 1
bytecode[759] = 47
bytecode[760] = 27
bytecode[761] = 48
bytecode[762] = 18
bytecode[763] = 23
bytecode[764] = 54
bytecode[765] = 4
bytecode[766] = 20
bytecode[767] = 41
bytecode[768] = 3
bytecode[769] = 49
bytecode[770] = 26
bytecode[771] = 28
bytecode[772] = 39
bytecode[773] = 13
bytecode[774] = 1
bytecode[775] = 40
bytecode[776] = 28
bytecode[777] = 60
bytecode[778] = 6
bytecode[779] = 50
bytecode[780] = 12
bytecode[781] = 22
bytecode[782] = 2
bytecode[783] = 46
bytecode[784] = 2
bytecode[785] = 40
bytecode[786] = 46
bytecode[787] = 19
bytecode[788] = 41
bytecode[789] = 60
bytecode[790] = 2
bytecode[791] = 7
bytecode[792] = 60
bytecode[793] = 43
bytecode[794] = 61
bytecode[795] = 3
bytecode[796] = 13
bytecode[797] = 33
bytecode[798] = 33
bytecode[799] = 39
bytecode[800] = 16
bytecode[801] = 6
bytecode[802] = 40
bytecode[803] = 56
bytecode[804] = 22
bytecode[805] = 6
bytecode[806] = 48
bytecode[807] = 59
bytecode[808] = 0
bytecode[809] = 19
bytecode[810] = 39
bytecode[811] = 12
bytecode[812] = 21
bytecode[813] = 12
bytecode[814] = 61
bytecode[815] = 45
bytecode[816] = 51
bytecode[817] = 15
bytecode[818] = 56
bytecode[819] = 56
bytecode[820] = 27
bytecode[821] = 32
bytecode[822] = 30
bytecode[823] = 53
bytecode[824] = 51
bytecode[825] = 48
bytecode[826] = 27
bytecode[827] = 51
bytecode[828] = 1
bytecode[829] = 10
bytecode[830] = 29
bytecode[831] = 53
bytecode[832] = 22
bytecode[833] = 10
bytecode[834] = 46
bytecode[835] = 63
bytecode[836] = 48
bytecode[837] = 43
bytecode[838] = 29
bytecode[839] = 22
bytecode[840] = 23
bytecode[841] = 28
bytecode[842] = 23
bytecode[843] = 59
bytecode[844] = 32
bytecode[845] = 38
bytecode[846] = 49
bytecode[847] = 63
bytecode[848] = 29
bytecode[849] = 38
bytecode[850] = 26
bytecode[851] = 9
bytecode[852] = 7
bytecode[853] = 62
bytecode[854] = 54
bytecode[855] = 14
bytecode[856] = 30
bytecode[857] = 15
bytecode[858] = 44
bytecode[859] = 1
bytecode[860] = 54
bytecode[861] = 41
bytecode[862] = 42
bytecode[863] = 8
bytecode[864] = 52
bytecode[865] = 50
bytecode[866] = 19
bytecode[867] = 54
bytecode[868] = 56
bytecode[869] = 15
bytecode[870] = 38
bytecode[871] = 19
bytecode[872] = 23
bytecode[873] = 47
bytecode[874] = 57
bytecode[875] = 56
bytecode[876] = 21
bytecode[877] = 34
bytecode[878] = 49
bytecode[879] = 9
bytecode[880] = 37
bytecode[881] = 43
bytecode[882] = 41
bytecode[883] = 32
bytecode[884] = 38
bytecode[885] = 8
bytecode[886] = 29
bytecode[887] = 5
bytecode[888] = 42
bytecode[889] = 54
bytecode[890] = 50
bytecode[891] = 51
bytecode[892] = 40
bytecode[893] = 54
bytecode[894] = 24
bytecode[895] = 61
bytecode[896] = 29
bytecode[897] = 8
bytecode[898] = 54
bytecode[899] = 12
bytecode[900] = 59
bytecode[901] = 22
bytecode[902] = 44
bytecode[903] = 3
bytecode[904] = 50
bytecode[905] = 63
bytecode[906] = 17
bytecode[907] = 48
bytecode[908] = 4
bytecode[909] = 32
bytecode[910] = 17
bytecode[911] = 31
bytecode[912] = 34
bytecode[913] = 8
bytecode[914] = 15
bytecode[915] = 37
bytecode[916] = 40
bytecode[917] = 21
bytecode[918] = 8
bytecode[919] = 35
bytecode[920] = 61
bytecode[921] = 14
bytecode[922] = 23
bytecode[923] = 46
bytecode[924] = 6
bytecode[925] = 20
bytecode[926] = 0
bytecode[927] = 7
bytecode[928] = 53
bytecode[929] = 13
bytecode[930] = 26
bytecode[931] = 10
bytecode[932] = 12
bytecode[933] = 37
bytecode[934] = 26
bytecode[935] = 17
bytecode[936] = 17
bytecode[937] = 41
bytecode[938] = 16
bytecode[939] = 0
bytecode[940] = 26
bytecode[941] = 61
bytecode[942] = 48
bytecode[943] = 27
bytecode[944] = 30
bytecode[945] = 31
bytecode[946] = 59
bytecode[947] = 16
bytecode[948] = 33
bytecode[949] = 43
bytecode[950] = 54
bytecode[951] = 37
bytecode[952] = 9
bytecode[953] = 4
bytecode[954] = 34
bytecode[955] = 42
bytecode[956] = 17
bytecode[957] = 48
bytecode[958] = 27
bytecode[959] = 16
bytecode[960] = 40
bytecode[961] = 44
bytecode[962] = 54
bytecode[963] = 61
bytecode[964] = 17
bytecode[965] = 19
bytecode[966] = 9
bytecode[967] = 4
bytecode[968] = 33
bytecode[969] = 53
bytecode[970] = 34
bytecode[971] = 38
bytecode[972] = 51
bytecode[973] = 16
bytecode[974] = 21
bytecode[975] = 61
bytecode[976] = 34
bytecode[977] = 37
bytecode[978] = 32
bytecode[979] = 52
bytecode[980] = 2
bytecode[981] = 49
bytecode[982] = 42
bytecode[983] = 32
bytecode[984] = 63
bytecode[985] = 46
bytecode[986] = 14
bytecode[987] = 29
bytecode[988] = 28
bytecode[989] = 14
bytecode[990] = 46
bytecode[991] = 1
bytecode[992] = 30
bytecode[993] = 51
bytecode[994] = 41
bytecode[995] = 19
bytecode[996] = 20
bytecode[997] = 55
bytecode[998] = 26
bytecode[999] = 45
bytecode[1000] = 42
bytecode[1001] = 60
bytecode[1002] = 19
bytecode[1003] = 32
bytecode[1004] = 62
bytecode[1005] = 40
bytecode[1006] = 57
bytecode[1007] = 34
bytecode[1008] = 15
bytecode[1009] = 38
bytecode[1010] = 54
bytecode[1011] = 62
bytecode[1012] = 28
bytecode[1013] = 39
bytecode[1014] = 19
bytecode[1015] = 19
bytecode[1016] = 42
bytecode[1017] = 43
bytecode[1018] = 9
bytecode[1019] = 60
bytecode[1020] = 15
bytecode[1021] = 28
bytecode[1022] = 42
bytecode[1023] = 0
bytecode[1024] = 33
bytecode[1025] = 57
bytecode[1026] = 4
bytecode[1027] = 24
bytecode[1028] = 53
bytecode[1029] = 49
bytecode[1030] = 56
bytecode[1031] = 59
bytecode[1032] = 13
bytecode[1033] = 2
bytecode[1034] = 16
bytecode[1035] = 40
bytecode[1036] = 40
bytecode[1037] = 43
bytecode[1038] = 17
bytecode[1039] = 28
bytecode[1040] = 13
bytecode[1041] = 5
bytecode[1042] = 15
bytecode[1043] = 59
bytecode[1044] = 9
bytecode[1045] = 17
bytecode[1046] = 52
bytecode[1047] = 3
bytecode[1048] = 19
bytecode[1049] = 22
bytecode[1050] = 54
bytecode[1051] = 37
bytecode[1052] = 44
bytecode[1053] = 35
bytecode[1054] = 22
bytecode[1055] = 58
bytecode[1056] = 43
bytecode[1057] = 21
bytecode[1058] = 9
bytecode[1059] = 16
bytecode[1060] = 61
bytecode[1061] = 28
bytecode[1062] = 5
bytecode[1063] = 9
bytecode[1064] = 16
bytecode[1065] = 35
bytecode[1066] = 52
bytecode[1067] = 57
bytecode[1068] = 42
bytecode[1069] = 25
bytecode[1070] = 54
bytecode[1071] = 61
bytecode[1072] = 51
bytecode[1073] = 24
bytecode[1074] = 5
bytecode[1075] = 18
bytecode[1076] = 5
bytecode[1077] = 59
bytecode[1078] = 12
bytecode[1079] = 18
bytecode[1080] = 52
bytecode[1081] = 34
bytecode[1082] = 9
bytecode[1083] = 3
bytecode[1084] = 53
bytecode[1085] = 35
bytecode[1086] = 55
bytecode[1087] = 45
bytecode[1088] = 30
bytecode[1089] = 41
bytecode[1090] = 28
bytecode[1091] = 28
bytecode[1092] = 44
bytecode[1093] = 49
bytecode[1094] = 42
bytecode[1095] = 15
bytecode[1096] = 59
bytecode[1097] = 0
bytecode[1098] = 43
bytecode[1099] = 15
bytecode[1100] = 61
bytecode[1101] = 41
bytecode[1102] = 31
bytecode[1103] = 5
bytecode[1104] = 14
bytecode[1105] = 14
bytecode[1106] = 3
bytecode[1107] = 3
bytecode[1108] = 35
bytecode[1109] = 6
bytecode[1110] = 26
bytecode[1111] = 23
bytecode[1112] = 24
bytecode[1113] = 33
bytecode[1114] = 53
bytecode[1115] = 37
bytecode[1116] = 53
bytecode[1117] = 23
bytecode[1118] = 15
bytecode[1119] = 48
bytecode[1120] = 42
bytecode[1121] = 57
bytecode[1122] = 10
bytecode[1123] = 7
bytecode[1124] = 53
bytecode[1125] = 29
bytecode[1126] = 4
bytecode[1127] = 5
bytecode[1128] = 45
bytecode[1129] = 51
bytecode[1130] = 14
bytecode[1131] = 23
bytecode[1132] = 48
bytecode[1133] = 45
bytecode[1134] = 55
bytecode[1135] = 26
bytecode[1136] = 48
bytecode[1137] = 51
bytecode[1138] = 13
bytecode[1139] = 19
bytecode[1140] = 4
bytecode[1141] = 10
bytecode[1142] = 45
bytecode[1143] = 13
bytecode[1144] = 40
bytecode[1145] = 48
bytecode[1146] = 19
bytecode[1147] = 8
bytecode[1148] = 53
bytecode[1149] = 48
bytecode[1150] = 62
bytecode[1151] = 45
bytecode[1152] = 51
bytecode[1153] = 57
bytecode[1154] = 47
bytecode[1155] = 0
bytecode[1156] = 62
bytecode[1157] = 30
bytecode[1158] = 8
bytecode[1159] = 8
bytecode[1160] = 22
bytecode[1161] = 49
bytecode[1162] = 3
bytecode[1163] = 3
bytecode[1164] = 55
bytecode[1165] = 36
bytecode[1166] = 35
bytecode[1167] = 27
bytecode[1168] = 19
bytecode[1169] = 34
bytecode[1170] = 14
bytecode[1171] = 42
bytecode[1172] = 60
bytecode[1173] = 44
bytecode[1174] = 15
bytecode[1175] = 23
bytecode[1176] = 37
bytecode[1177] = 63
bytecode[1178] = 56
bytecode[1179] = 46
bytecode[1180] = 47
bytecode[1181] = 61
bytecode[1182] = 61
bytecode[1183] = 58
bytecode[1184] = 24
bytecode[1185] = 6
bytecode[1186] = 14
bytecode[1187] = 7
bytecode[1188] = 60
bytecode[1189] = 4
bytecode[1190] = 7
bytecode[1191] = 60
bytecode[1192] = 30
bytecode[1193] = 41
bytecode[1194] = 3
bytecode[1195] = 12
bytecode[1196] = 9
bytecode[1197] = 14
bytecode[1198] = 35
bytecode[1199] = 33
bytecode[1200] = 60
for i = 1, #bytecode do
    handlers[bytecode[i]](state, i % 11, i % 7)
end
print("accum=" .. tostring(state.accum))
