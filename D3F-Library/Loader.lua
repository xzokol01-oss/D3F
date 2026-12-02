-- D3F loader: always runs the newest commit, never a cached copy.
local GlobalEnv = getgenv and getgenv() or _G
local HttpService = game:GetService("HttpService")

local function Get(Url)
	local Request = request or http_request or (syn and syn.request)
	if Request then
		local Ok, Response = pcall(Request, { Url = Url, Method = "GET", Headers = { ["User-Agent"] = "D3F" } })
		if Ok and Response and Response.Body then return Response.Body end
	end
	local Ok, Body = pcall(game.HttpGet, game, Url)
	return Ok and Body or nil
end

-- The commit SHA makes every URL unique, so no cache can serve old files.
local Commit = "main"
local Ok, Data = pcall(function()
	return HttpService:JSONDecode(Get("https://api.github.com/repos/xzokol01-oss/D3F/commits/main"))
end)
if Ok and type(Data) == "table" and type(Data.sha) == "string" then
	Commit = Data.sha
end
GlobalEnv.D3FCommit = Commit

local Source = Get("https://raw.githubusercontent.com/xzokol01-oss/D3F/" .. Commit .. "/D3F-Library/Main.lua")
local Chunk = Source and loadstring(Source)
if not Chunk then return warn("[D3F] failed to load") end
return Chunk()
