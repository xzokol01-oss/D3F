--[[
    D3F Library  ·  v3.0
    Monochrome UI library for D3F scripts — same design language as the D3F site.
    PC + Mobile
]]

local GlobalEnv = getgenv and getgenv() or _G

-- Services.
local function GetService(Name)
	local Service = game:GetService(Name)
	return cloneref and cloneref(Service) or Service
end

local Players = GetService("Players")
local TweenService = GetService("TweenService")
local UserInputService = GetService("UserInputService")
local RunService = GetService("RunService")
local HttpService = GetService("HttpService")
local CoreGui = GetService("CoreGui")
local GuiService = GetService("GuiService")

local LocalPlayer = Players.LocalPlayer

-- Constants.
local VERSION = "3.0"
local DOTS_URL = "https://raw.githubusercontent.com/xzokol01-oss/photo-video-/main/d3f-dots.png"

---Newer fonts fall back to Gotham on old clients.
local function FontOr(Name, Fallback)
	local Ok, Font = pcall(function() return Enum.Font[Name] end)
	return Ok and Font or Fallback
end

-- Palette taken from the D3F site (:root vars).
local Tokens = {
	Bg = Color3.fromRGB(0, 0, 0),
	Card = Color3.fromRGB(10, 10, 10),
	Hover = Color3.fromRGB(17, 17, 17),
	Border = Color3.fromRGB(31, 31, 31),
	Border2 = Color3.fromRGB(46, 46, 46),
	BorderHover = Color3.fromRGB(68, 68, 68),
	White = Color3.fromRGB(237, 237, 237),
	Pure = Color3.fromRGB(255, 255, 255),
	PurePressed = Color3.fromRGB(217, 217, 217),
	Gray1 = Color3.fromRGB(161, 161, 161),
	Gray2 = Color3.fromRGB(102, 102, 102),
	Gray3 = Color3.fromRGB(61, 61, 61),
	Black = Color3.fromRGB(0, 0, 0),
	Danger = Color3.fromRGB(235, 87, 87),

	RadiusWindow = 16,
	RadiusCard = 12,
	RadiusButton = 8,
	RadiusSmall = 6,
	RadiusLauncher = 13,

	Space1 = 4,
	Space2 = 8,
	Space3 = 12,
	Space4 = 16,
	Space5 = 20,
	Space6 = 24,

	NavHeight = 60,
	SidebarWidth = 168,
	TabHeight = 40,
	HeroHeight = 46,
	CardBarHeight = 38,
	RowHeight = 48,
	RowHeightDesc = 58,
	SliderHeight = 62,
	ControlWidth = 176,
	ButtonWidth = 104,
	ButtonHeight = 34,
	SwitchWidth = 40,
	SwitchHeight = 22,
	KnobSize = 16,
	LauncherSize = 44,
	LauncherWidth = 84,
	LauncherHeight = 38,
	LogoSize = 40,
	ToastMax = 3,
	DragThreshold = 6,
	DotGrid = 22,

	FontSans = FontOr("BuilderSans", Enum.Font.Gotham),
	FontMedium = FontOr("BuilderSansMedium", Enum.Font.GothamMedium),
	FontBold = FontOr("BuilderSansBold", Enum.Font.GothamBold),
	FontHeavy = FontOr("BuilderSansExtraBold", Enum.Font.GothamBlack),
	FontMono = FontOr("RobotoMono", Enum.Font.Code),

	TextHero = 22,
	TextBrand = 22,
	TextTitle = 15,
	TextLabel = 14,
	TextSmall = 13,
	TextDesc = 12,
	TextMono = 12,
}

local Motion = {
	Micro = 0.15,
	Control = 0.2,
	Panel = 0.5,
	Stagger = 0.07,
	Rise = 10,
	LightSpeed = 30,
	CardLightSpeed = 14,
	WindowLightSpeed = 10,
	TabLightSpeed = 40,
}

local Library = {
	Version = VERSION,
	Tokens = Tokens,
	Flags = {},
	Setters = {},
	Defaults = {},
	NoSave = {},
	ReduceMotion = false,
	Muted = false,
	ConfigFile = "D3F/Settings.json",
	Connections = {},
	Cleanups = {},
	Lights = {},
}

---Override theme tokens (colors, radii, sizes) before building a window.
---Example: Library.SetTheme({ Pure = Color3.fromRGB(0, 170, 255), RadiusWindow = 20 })
function Library.SetTheme(Overrides)
	if type(Overrides) ~= "table" then return end
	for Key, Value in pairs(Overrides) do
		Tokens[Key] = Value
	end
end

---Track a connection so Destroy can kill it.
local function Track(Conn)
	table.insert(Library.Connections, Conn)
	return Conn
end

local function OnCleanup(Fn)
	table.insert(Library.Cleanups, Fn)
end

---Quiet logger, never throws.
function Library.Log(...)
	if GlobalEnv.D3FDebug then
		warn("[D3F]", ...)
	end
end

---Run a user callback without letting it break the UI.
function Library.SafeCall(Fn, ...)
	if type(Fn) ~= "function" then return end
	local Args = table.pack(...)
	task.spawn(function()
		local Ok, Err = pcall(Fn, table.unpack(Args, 1, Args.n))
		if not Ok then Library.Log("callback:", Err) end
	end)
end

local function Create(ClassName, Props, Children)
	local Inst = Instance.new(ClassName)
	for Key, Value in pairs(Props or {}) do
		if Key ~= "Parent" then
			Inst[Key] = Value
		end
	end
	for _, Child in ipairs(Children or {}) do
		Child.Parent = Inst
	end
	if Props and Props.Parent then
		Inst.Parent = Props.Parent
	end
	return Inst
end

local function Corner(Radius)
	return Create("UICorner", { CornerRadius = typeof(Radius) == "UDim" and Radius or UDim.new(0, Radius) })
end

local function Stroke(Color, Transparency, Thickness)
	return Create("UIStroke", {
		Color = Color or Tokens.Border,
		Transparency = Transparency or 0,
		Thickness = Thickness or 1,
		ApplyStrokeMode = Enum.ApplyStrokeMode.Border,
	})
end

local function Padding(Top, Right, Bottom, Left)
	return Create("UIPadding", {
		PaddingTop = UDim.new(0, Top or 0),
		PaddingRight = UDim.new(0, Right or Top or 0),
		PaddingBottom = UDim.new(0, Bottom or Top or 0),
		PaddingLeft = UDim.new(0, Left or Right or Top or 0),
	})
end

local function Text(Props)
	return Create("TextLabel", {
		BackgroundTransparency = 1,
		Font = Props.Font or Tokens.FontMedium,
		TextSize = Props.TextSize or Tokens.TextLabel,
		TextColor3 = Props.Color or Tokens.White,
		Text = Props.Text or "",
		TextXAlignment = Props.XAlign or Enum.TextXAlignment.Left,
		TextYAlignment = Props.YAlign or Enum.TextYAlignment.Center,
		TextTruncate = Props.Truncate and Enum.TextTruncate.AtEnd or Enum.TextTruncate.None,
		TextWrapped = Props.Wrapped or false,
		Size = Props.Size or UDim2.new(1, 0, 1, 0),
		Position = Props.Position or UDim2.new(),
		AnchorPoint = Props.AnchorPoint or Vector2.new(),
		AutomaticSize = Props.AutomaticSize or Enum.AutomaticSize.None,
		ZIndex = Props.ZIndex or 1,
		LayoutOrder = Props.LayoutOrder or 0,
		Parent = Props.Parent,
	})
end

local function Hairline(Parent, Props)
	Props = Props or {}
	return Create("Frame", {
		BackgroundColor3 = Props.Color or Tokens.Border,
		BorderSizePixel = 0,
		Size = Props.Size or UDim2.new(1, 0, 0, 1),
		Position = Props.Position or UDim2.new(),
		AnchorPoint = Props.AnchorPoint or Vector2.new(),
		LayoutOrder = Props.LayoutOrder or 0,
		ZIndex = Props.ZIndex or 1,
		Parent = Parent,
	})
end

---Headline text: white fading to gray, like the site's h1.
local function HeadlineGradient(Label)
	return Create("UIGradient", {
		Color = ColorSequence.new({
			ColorSequenceKeypoint.new(0, Color3.fromRGB(255, 255, 255)),
			ColorSequenceKeypoint.new(0.3, Color3.fromRGB(255, 255, 255)),
			ColorSequenceKeypoint.new(1, Color3.fromRGB(138, 138, 138)),
		}),
		Rotation = 90,
		Parent = Label,
	})
end

---Tween with the site's easing (cubic-bezier .2,.7,.2,1 ≈ Quint Out).
function Library.Tween(Inst, Time, Props, Exit)
	if Library.ReduceMotion or Time <= 0 then
		for Key, Value in pairs(Props) do
			Inst[Key] = Value
		end
		return nil
	end
	local Info = TweenInfo.new(
		Time,
		Exit and Enum.EasingStyle.Quad or Enum.EasingStyle.Quint,
		Exit and Enum.EasingDirection.In or Enum.EasingDirection.Out
	)
	local Tw = TweenService:Create(Inst, Info, Props)
	Tw:Play()
	return Tw
end

local Tween = Library.Tween

local function IsPointer(Input)
	return Input.UserInputType == Enum.UserInputType.MouseButton1
		or Input.UserInputType == Enum.UserInputType.Touch
end

local function IsMove(Input)
	return Input.UserInputType == Enum.UserInputType.MouseMovement
		or Input.UserInputType == Enum.UserInputType.Touch
end

---Hover/press states: background + optional stroke + optional text color.
local function Interactive(Object, Spec)
	local State = { hovered = false, pressed = false, spec = Spec }

	local function Paint()
		local S = State.spec
		local Key = State.pressed and "press" or (State.hovered and "hover" or "rest")
		local Look = S[Key] or S.rest
		if Look.bg then Tween(Object, Motion.Micro, { BackgroundColor3 = Look.bg }) end
		if Look.bgT then Tween(Object, Motion.Micro, { BackgroundTransparency = Look.bgT }) end
		if S.stroke and Look.stroke then Tween(S.stroke, Motion.Micro, { Color = Look.stroke }) end
		if S.label and Look.text then Tween(S.label, Motion.Micro, { TextColor3 = Look.text }) end
		if S.scale then Tween(S.scale, 0.1, { Scale = State.pressed and 0.98 or 1 }) end
	end

	Object.InputBegan:Connect(function(Input)
		if Input.UserInputType == Enum.UserInputType.MouseMovement then
			State.hovered = true
		elseif IsPointer(Input) then
			State.pressed = true
		end
		Paint()
	end)
	Object.InputEnded:Connect(function(Input)
		if Input.UserInputType == Enum.UserInputType.MouseMovement then
			State.hovered = false
		elseif IsPointer(Input) then
			State.pressed = false
			if Input.UserInputType == Enum.UserInputType.Touch then State.hovered = false end
		end
		Paint()
	end)

	function State.set(NewSpec)
		for Key, Value in pairs(NewSpec) do State.spec[Key] = Value end
		Paint()
	end

	Paint()
	return State
end

---Register a gradient on the shared light driver (launcher neon).
function Library.AddLight(Gradient, Speed, IsActive)
	local Entry = { gradient = Gradient, speed = Speed or Motion.LightSpeed, active = IsActive, rotation = 0 }
	table.insert(Library.Lights, Entry)
	return Entry
end

-- Silver neon used on every lit border.
local LIGHT_SEQUENCE = ColorSequence.new({
	ColorSequenceKeypoint.new(0, Color3.fromRGB(255, 255, 255)),
	ColorSequenceKeypoint.new(0.25, Color3.fromRGB(180, 180, 180)),
	ColorSequenceKeypoint.new(0.5, Color3.fromRGB(24, 24, 26)),
	ColorSequenceKeypoint.new(0.75, Color3.fromRGB(110, 110, 114)),
	ColorSequenceKeypoint.new(1, Color3.fromRGB(255, 255, 255)),
})

---Stroke with a rotating neon gradient.
local function LightStroke(Parent, Thickness, Transparency, Speed, IsActive, Offset)
	local Outline = Create("UIStroke", {
		Color = Color3.new(1, 1, 1),
		Transparency = Transparency or 0.04,
		Thickness = Thickness or 1.9,
		ApplyStrokeMode = Enum.ApplyStrokeMode.Border,
		Parent = Parent,
	})
	local Gradient = Create("UIGradient", { Color = LIGHT_SEQUENCE, Rotation = Offset or 0, Parent = Outline })
	local Entry = Library.AddLight(Gradient, Speed, IsActive)
	Entry.rotation = Offset or 0
	return Outline, Gradient
end

-- One driver for every rotating light.
Track(RunService.Heartbeat:Connect(function(Dt)
	if Library.ReduceMotion then return end
	for Index = #Library.Lights, 1, -1 do
		local Entry = Library.Lights[Index]
		local Gradient = Entry.gradient
		if not Gradient or not Gradient.Parent then
			table.remove(Library.Lights, Index)
		elseif not Entry.active or Entry.active() then
			Entry.rotation = (Entry.rotation + Entry.speed * Dt) % 360
			Gradient.Rotation = Entry.rotation
		end
	end
end))

-- Executor helpers.
local Fs = {
	write = writefile,
	read = readfile,
	isfile = isfile,
	makefolder = makefolder,
	isfolder = isfolder,
	delete = delfile,
}

local function EnsureFolder(Path)
	local Folder = Path:match("^(.*)/[^/]+$")
	if Folder and Fs.makefolder and Fs.isfolder then
		pcall(function()
			if not Fs.isfolder(Folder) then Fs.makefolder(Folder) end
		end)
	end
end

local function HttpGet(Url)
	local Ok, Body = pcall(function()
		local Request = request or http_request or (syn and syn.request)
		if Request then
			local Response = Request({ Url = Url, Method = "GET" })
			return Response and Response.Body
		end
		return game:HttpGet(Url)
	end)
	return Ok and type(Body) == "string" and Body or nil
end

---Download a PNG once, cache it, return a usable asset id ("" if unsupported).
function Library.LoadImage(Url, Path)
	local GetAsset = getcustomasset or getsynasset
	if not (GetAsset and Fs.write and Fs.isfile) then return "" end
	local Ok, Asset = pcall(function()
		if not Fs.isfile(Path) then
			local Body = HttpGet(Url)
			assert(Body and #Body > 64, "download failed")
			EnsureFolder(Path)
			Fs.write(Path, Body)
		end
		return GetAsset(Path)
	end)
	return Ok and Asset or ""
end

local function Encode(Value)
	if typeof(Value) == "EnumItem" then
		return { __enum = tostring(Value.EnumType), name = Value.Name }
	end
	if typeof(Value) == "Instance" then return nil end
	return Value
end

local function Decode(Value)
	if type(Value) == "table" and Value.__enum then
		local Ok, Item = pcall(function()
			return Enum[Value.__enum][Value.name]
		end)
		return Ok and Item or nil
	end
	return Value
end

function Library:SaveConfig()
	if not Fs.write then return false end
	local Data = {}
	for Flag, Value in pairs(self.Flags) do
		if not self.NoSave[Flag] then
			local Encoded = Encode(Value)
			if Encoded ~= nil then Data[Flag] = Encoded end
		end
	end
	EnsureFolder(self.ConfigFile)
	return (pcall(function()
		Fs.write(self.ConfigFile, HttpService:JSONEncode(Data))
	end))
end

---Debounced save so sliders don't write every frame.
function Library:QueueSave()
	self.saveToken = (self.saveToken or 0) + 1
	local Token = self.saveToken
	task.delay(0.6, function()
		if Token == self.saveToken then self:SaveConfig() end
	end)
end

function Library:LoadConfig()
	if not (Fs.read and Fs.isfile) then return false end
	local Ok, Data = pcall(function()
		if not Fs.isfile(self.ConfigFile) then return nil end
		return HttpService:JSONDecode(Fs.read(self.ConfigFile))
	end)
	if not Ok or type(Data) ~= "table" then return false end
	for Flag, Value in pairs(Data) do
		local Setter = self.Setters[Flag]
		if Setter then
			pcall(Setter, Decode(Value))
		else
			self.Flags[Flag] = Decode(Value)
		end
	end
	return true
end

function Library:ResetConfig()
	if Fs.delete and Fs.isfile then
		pcall(function()
			if Fs.isfile(self.ConfigFile) then Fs.delete(self.ConfigFile) end
		end)
	end
	for Flag, Setter in pairs(self.Setters) do
		local Default = self.Defaults[Flag]
		if Default ~= nil then pcall(Setter, Default) end
	end
end

local function RegisterFlag(Flag, Default, Setter, Save)
	if not Flag then return end
	Library.Flags[Flag] = Default
	Library.Setters[Flag] = Setter
	Library.Defaults[Flag] = Default
	if Save == false then Library.NoSave[Flag] = true end
end

local function SetFlag(Flag, Value, Save)
	if not Flag then return end
	Library.Flags[Flag] = Value
	if Save ~= false and not Library.NoSave[Flag] then
		Library:QueueSave()
	end
end

---Find the safest parent for our ScreenGui.
local function GuiParent()
	if gethui then
		local Ok, Hui = pcall(gethui)
		if Ok and Hui then return Hui end
	end
	local Ok = pcall(function()
		local Probe = Instance.new("Folder")
		Probe.Parent = CoreGui
		Probe:Destroy()
	end)
	if Ok then return CoreGui end
	return LocalPlayer:WaitForChild("PlayerGui")
end

local function RandomName()
	local Chars = {}
	for Index = 1, 12 do
		Chars[Index] = string.char(math.random(97, 122))
	end
	return table.concat(Chars)
end

local function Clamp(Value, Min, Max)
	return math.max(Min, math.min(Max, Value))
end

local function Round(Value, Step)
	Step = Step or 1
	return math.floor(Value / Step + 0.5) * Step
end

local function FormatNumber(Value, Step)
	if Step and Step < 1 then
		local Decimals = #(tostring(Step):match("%.(%d+)") or "0")
		return string.format("%." .. Decimals .. "f", Value)
	end
	return tostring(math.floor(Value + 0.5))
end

---Drag helper shared by window, launcher and floating buttons.
---The target glides toward the finger, keeps the exact spot you grabbed,
---and the camera is frozen while dragging so the view never turns.
local CameraLock = { count = 0 }

local function LockCamera()
	CameraLock.count += 1
	if CameraLock.count > 1 then return end
	local Camera = workspace.CurrentCamera
	if not Camera then return end
	CameraLock.camera = Camera
	CameraLock.type = Camera.CameraType
	CameraLock.cframe = Camera.CFrame
	pcall(function() Camera.CameraType = Enum.CameraType.Scriptable end)
	CameraLock.conn = RunService.RenderStepped:Connect(function()
		if CameraLock.camera and CameraLock.camera.Parent then
			CameraLock.camera.CFrame = CameraLock.cframe
		end
	end)
end

local function UnlockCamera()
	if CameraLock.count == 0 then return end
	CameraLock.count -= 1
	if CameraLock.count > 0 then return end
	if CameraLock.conn then CameraLock.conn:Disconnect() CameraLock.conn = nil end
	local Camera = CameraLock.camera
	if Camera and Camera.Parent then
		pcall(function() Camera.CameraType = CameraLock.type or Enum.CameraType.Custom end)
	end
	CameraLock.camera = nil
end
OnCleanup(function()
	CameraLock.count = math.min(CameraLock.count, 1)
	UnlockCamera()
end)

local function MakeDraggable(Handle, Target, Options)
	Options = Options or {}
	local Drag = { active = false, moved = false }
	local BeginInput, Tracking, Grab
	local Goal, Current, Follow
	local Locked = false

	if Handle:IsA("GuiObject") then Handle.Active = true end

	-- AbsolutePosition is measured below Roblox's top bar, while our ScreenGui
	-- ignores the inset; subtracting the parent's origin removes that gap.
	local function Place(Point)
		local Size = Target.AbsoluteSize
		local Anchor = Target.AnchorPoint
		local Origin = Target.Parent and Target.Parent.AbsolutePosition or Vector2.zero
		Target.Position = UDim2.fromOffset(
			math.floor(Point.X - Origin.X + Size.X * Anchor.X + 0.5),
			math.floor(Point.Y - Origin.Y + Size.Y * Anchor.Y + 0.5)
		)
	end

	local function StopFollow()
		if Follow then Follow:Disconnect() Follow = nil end
	end

	local function Release()
		if Locked then
			Locked = false
			UnlockCamera()
		end
	end

	-- Critically damped follow: fast, smooth, no overshoot.
	local function StartFollow()
		if Follow then return end
		Follow = RunService.RenderStepped:Connect(function(Dt)
			if not Goal then return StopFollow() end
			if Library.ReduceMotion then
				Current = Goal
			else
				Current = Current:Lerp(Goal, 1 - math.exp(-Dt * 30))
			end
			Place(Current)
			if not Drag.active and (Goal - Current).Magnitude < 0.5 then
				Place(Goal)
				StopFollow()
				if Options.onEnd then Options.onEnd() end
			end
		end)
		Track(Follow)
	end

	Handle.InputBegan:Connect(function(Input)
		if not IsPointer(Input) then return end
		if Library.DragLocked then
			Drag.moved = false
			return
		end
		Drag.active = true
		Drag.moved = false
		BeginInput = Vector2.new(Input.Position.X, Input.Position.Y)
		Tracking = Input
		Grab = nil
		Goal = nil
		if Options.onStart then Options.onStart() end

		-- A touch can finish as End or Cancel; both must release the camera.
		local Conns = {}
		local function Finish()
			if not Drag.active or Tracking ~= Input then return end
			Drag.active = false
			for _, Conn in ipairs(Conns) do Conn:Disconnect() end
			Release()
			if Options.onRelease then Options.onRelease(Drag.moved) end
			if not Drag.moved then
				StopFollow()
			elseif not Options.smooth and Options.onEnd then
				Options.onEnd()
			end
		end
		local function IsDone()
			local State = Input.UserInputState
			return State == Enum.UserInputState.End or State == Enum.UserInputState.Cancel
		end
		table.insert(Conns, Input.Changed:Connect(function()
			if IsDone() then Finish() end
		end))
		table.insert(Conns, UserInputService.InputEnded:Connect(function(Ended)
			if Ended == Input then Finish() end
		end))
		table.insert(Conns, UserInputService.TouchEnded:Connect(function(Ended)
			if Ended == Input then Finish() end
		end))
		-- Last-resort watchdog in case the engine drops every end event.
		table.insert(Conns, RunService.Heartbeat:Connect(function()
			if IsDone() then Finish() end
		end))
	end)

	Track(UserInputService.InputChanged:Connect(function(Input)
		if not Drag.active or not IsMove(Input) then return end
		-- Follow only the finger that started the drag.
		if Input.UserInputType == Enum.UserInputType.Touch and Input ~= Tracking then return end
		local Point = Vector2.new(Input.Position.X, Input.Position.Y)

		if not Drag.moved then
			if (Point - BeginInput).Magnitude < Tokens.DragThreshold then return end
			Drag.moved = true
			-- Measure the grab offset from a move event so both points share one coordinate space.
			Current = Target.AbsolutePosition
			Grab = Point - Current
			if Options.lockCamera == true and Input.UserInputType == Enum.UserInputType.Touch then
				Locked = true
				LockCamera()
			end
			if Options.onMove then Options.onMove() end
		end

		local Parent = Target.Parent
		local Origin = Parent and Parent.AbsolutePosition or Vector2.zero
		local ParentSize = Parent and Parent.AbsoluteSize or Vector2.new(1920, 1080)
		local Size = Target.AbsoluteSize
		local Desired = Point - Grab
		Goal = Vector2.new(
			Clamp(Desired.X, Origin.X, Origin.X + math.max(0, ParentSize.X - Size.X)),
			Clamp(Desired.Y, Origin.Y, Origin.Y + math.max(0, ParentSize.Y - Size.Y))
		)
		if Options.smooth then
			StartFollow()
		else
			-- Glued to the finger: no lag at all.
			Current = Goal
			Place(Goal)
		end
	end))

	return Drag
end

---Soft circle that spreads from the touch point.
local function Ripple(Button, Color)
	Button.InputBegan:Connect(function(Input)
		if not IsPointer(Input) or Library.ReduceMotion then return end
		local Size = Button.AbsoluteSize
		if Size.X < 1 or Size.Y < 1 then return end
		local Relative = (Vector2.new(Input.Position.X, Input.Position.Y) - Button.AbsolutePosition) / Size
		local Wave = Create("Frame", {
			BackgroundColor3 = Color,
			BackgroundTransparency = 0.82,
			BorderSizePixel = 0,
			AnchorPoint = Vector2.new(0.5, 0.5),
			Position = UDim2.fromScale(Relative.X, Relative.Y),
			Size = UDim2.fromScale(0, 0),
			ZIndex = Button.ZIndex + 1,
			Parent = Button,
		}, {
			Corner(UDim.new(1, 0)),
			Create("UIAspectRatioConstraint", { AspectRatio = 1, DominantAxis = Enum.DominantAxis.Width }),
		})
		local Tw = TweenService:Create(Wave, TweenInfo.new(0.55, Enum.EasingStyle.Quint, Enum.EasingDirection.Out), {
			Size = UDim2.fromScale(2.4, 2.4),
			BackgroundTransparency = 1,
		})
		Tw.Completed:Once(function() Wave:Destroy() end)
		Tw:Play()
	end)
end

---Site buttons: "primary" = white .go/.btn.main, "secondary" = bordered .btn.
local function SiteButton(Parent, Label, Props)
	Props = Props or {}
	local Primary = Props.Primary == true
	local Button = Create("TextButton", {
		BackgroundColor3 = Primary and Tokens.Pure or Tokens.Bg,
		BackgroundTransparency = Primary and 0 or 1,
		BorderSizePixel = 0,
		AutoButtonColor = false,
		Text = Label or "",
		Font = Primary and Tokens.FontBold or Tokens.FontMedium,
		TextSize = Tokens.TextSmall,
		TextColor3 = Primary and Tokens.Black or Tokens.White,
		Size = Props.Size or UDim2.fromOffset(Tokens.ButtonWidth, Tokens.ButtonHeight),
		Position = Props.Position or UDim2.new(1, 0, 0.5, 0),
		AnchorPoint = Props.AnchorPoint or Vector2.new(1, 0.5),
		AutomaticSize = Props.AutomaticSize or Enum.AutomaticSize.None,
		ZIndex = Props.ZIndex or 4,
		LayoutOrder = Props.LayoutOrder or 0,
		Parent = Parent,
	}, { Corner(Tokens.RadiusButton) })
	if Props.AutomaticSize then
		Padding(0, Tokens.Space4, 0, Tokens.Space4).Parent = Button
	end
	local Scale = Create("UIScale", { Parent = Button })
	Button.ClipsDescendants = true
	Ripple(Button, Primary and Tokens.Black or Tokens.Pure)

	if Primary then
		Interactive(Button, {
			scale = Scale,
			rest = { bg = Tokens.Pure },
			hover = { bg = Tokens.PurePressed },
			press = { bg = Tokens.PurePressed },
		})
	else
		local Outline = Stroke(Tokens.Border2)
		Outline.Parent = Button
		Interactive(Button, {
			scale = Scale,
			stroke = Outline,
			rest = { bgT = 1, stroke = Tokens.Border2 },
			hover = { bg = Tokens.Hover, bgT = 0, stroke = Tokens.BorderHover },
			press = { bg = Tokens.Hover, bgT = 0, stroke = Tokens.BorderHover },
		})
	end
	return Button
end

---Rounded image/glyph tile.
local function Icon(Parent, Props)
	local Size = Props.Size or 56
	local Holder = Create("Frame", {
		BackgroundColor3 = Props.Background or Tokens.Card,
		BackgroundTransparency = Props.Transparent and 1 or 0,
		BorderSizePixel = 0,
		Size = UDim2.fromOffset(Size, Size),
		Position = Props.Position or UDim2.new(0, 0, 0.5, 0),
		AnchorPoint = Props.AnchorPoint or Vector2.new(0, 0.5),
		Parent = Parent,
	}, { Corner(Props.Round and UDim.new(1, 0) or UDim.new(0, Tokens.RadiusButton + 2)) })

	if Props.Image and Props.Image ~= "" then
		Create("ImageLabel", {
			BackgroundTransparency = 1,
			Image = Props.Image,
			ScaleType = Props.Transparent and Enum.ScaleType.Fit or Enum.ScaleType.Crop,
			Size = UDim2.fromScale(1, 1),
			Parent = Holder,
		}, { Corner(Props.Round and UDim.new(1, 0) or UDim.new(0, Tokens.RadiusButton + 2)) })
	elseif Props.Glyph then
		Text({
			Text = Props.Glyph,
			Font = Tokens.FontBold,
			TextSize = math.floor(Size * 0.3),
			XAlign = Enum.TextXAlignment.Center,
			Parent = Holder,
		})
	end
	return Holder
end

---Mono pill tag with an optional dot (.chip / .tag on the site).
local function Chip(Parent, Label, Props)
	Props = Props or {}
	local Pill = Create("Frame", {
		BackgroundTransparency = 1,
		Size = UDim2.new(0, 0, 0, 24),
		AutomaticSize = Enum.AutomaticSize.X,
		Position = Props.Position or UDim2.new(),
		AnchorPoint = Props.AnchorPoint or Vector2.new(),
		LayoutOrder = Props.LayoutOrder or 0,
		Parent = Parent,
	}, {
		Corner(UDim.new(1, 0)),
		Padding(0, Tokens.Space3, 0, Tokens.Space3),
		Create("UIListLayout", {
			FillDirection = Enum.FillDirection.Horizontal,
			VerticalAlignment = Enum.VerticalAlignment.Center,
			Padding = UDim.new(0, Tokens.Space2),
			SortOrder = Enum.SortOrder.LayoutOrder,
		}),
	})
	Stroke(Tokens.Border2).Parent = Pill
	if Props.Dot then
		Create("Frame", {
			BackgroundColor3 = Tokens.White,
			BorderSizePixel = 0,
			Size = UDim2.fromOffset(6, 6),
			LayoutOrder = 1,
			Parent = Pill,
		}, { Corner(UDim.new(1, 0)) })
	end
	local Label = Text({
		Text = Label,
		Font = Tokens.FontMono,
		TextSize = Tokens.TextMono,
		Color = Tokens.Gray1,
		Size = UDim2.new(0, 0, 1, 0),
		AutomaticSize = Enum.AutomaticSize.X,
		LayoutOrder = 2,
		Parent = Pill,
	})
	return Pill, Label
end

-- Elements ------------------------------------------------------------------

local Section = {}
Section.__index = Section

---Base row: label left, control right, hairline between rows.
function Section:_row(Options, Height)
	local ControlWidth = Options.controlWidth or Tokens.ControlWidth
	local Row = Create("Frame", {
		Name = "Row",
		BackgroundColor3 = Tokens.Hover,
		BackgroundTransparency = 1,
		BorderSizePixel = 0,
		Size = UDim2.new(1, 0, 0, Height or (Options.Desc and Tokens.RowHeightDesc or Tokens.RowHeight)),
		LayoutOrder = self:_nextOrder(),
		Parent = self.list,
	}, { Corner(Tokens.RadiusButton) })

	-- Divider above every row except the first visible one.
	local Divider = Hairline(Row, { Size = UDim2.new(1, -Tokens.Space3 * 2, 0, 1), Position = UDim2.new(0, Tokens.Space3, 0, 0) })

	local TextBlock = Create("Frame", {
		BackgroundTransparency = 1,
		Size = UDim2.new(1, -ControlWidth - Tokens.Space4 * 3, 1, 0),
		Position = UDim2.new(0, Tokens.Space4, 0, 0),
		Parent = Row,
	})

	local Title = Text({
		Text = Options.Title or "",
		Truncate = true,
		Size = Options.Desc and UDim2.new(1, 0, 0, 18) or UDim2.new(1, 0, 1, 0),
		Position = Options.Desc and UDim2.new(0, 0, 0, 11) or UDim2.new(),
		Parent = TextBlock,
	})

	local Desc
	if Options.Desc then
		Desc = Text({
			Text = Options.Desc,
			Font = Tokens.FontSans,
			TextSize = Tokens.TextDesc,
			Color = Tokens.Gray2,
			Truncate = true,
			Size = UDim2.new(1, 0, 0, 16),
			Position = UDim2.new(0, 0, 0, 31),
			Parent = TextBlock,
		})
	end

	local Control = Create("Frame", {
		Name = "Control",
		BackgroundTransparency = 1,
		Size = UDim2.new(0, ControlWidth, 1, 0),
		Position = UDim2.new(1, -Tokens.Space4, 0, 0),
		AnchorPoint = Vector2.new(1, 0),
		Parent = Row,
	})

	local Element = {
		row = Row,
		divider = Divider,
		title = Title,
		desc = Desc,
		textBlock = TextBlock,
		control = Control,
		searchText = (Options.Title or "") .. " " .. (Options.Desc or ""),
	}

	function Element:SetVisible(Visible)
		self.hidden = not Visible
		Row.Visible = Visible
		Element.section:_refreshVisibility()
	end

	function Element:SetTitle(NewTitle)
		Title.Text = NewTitle
		self.searchText = NewTitle .. " " .. (Options.Desc or "")
	end

	function Element:SetDesc(NewDesc)
		if Desc then Desc.Text = NewDesc end
	end

	function Element:SetOrder(Order)
		Row.LayoutOrder = Order
		Element.section:_refreshVisibility()
	end

	Element.section = self
	table.insert(self.elements, Element)
	table.insert(self.tab.elements, Element)
	self:_refreshVisibility()
	return Element
end

---Row tint on hover (.ib:hover → #111).
local function RowHover(Hit, Row)
	Hit.InputBegan:Connect(function(Input)
		if Input.UserInputType == Enum.UserInputType.MouseMovement or IsPointer(Input) then
			Tween(Row, Motion.Micro, { BackgroundTransparency = 0 })
		end
	end)
	Hit.InputEnded:Connect(function()
		Tween(Row, Motion.Control, { BackgroundTransparency = 1 })
	end)
end

function Section:_nextOrder()
	self.order += 1
	return self.order
end

function Section:_refreshVisibility()
	local Any, First = false, true
	table.sort(self.elements, function(A, B) return A.row.LayoutOrder < B.row.LayoutOrder end)
	for _, Element in ipairs(self.elements) do
		if Element.row.Visible then
			Any = true
			Element.divider.Visible = not First
			First = false
		end
	end
	self.frame.Visible = Any or #self.elements == 0
end

function Section:Button(Options)
	local Element = self:_row(Options, nil)
	Element.control.Size = UDim2.new(0, Tokens.ButtonWidth, 1, 0)
	Element.textBlock.Size = UDim2.new(1, -Tokens.ButtonWidth - Tokens.Space4 * 3, 1, 0)

	local Hit = Create("TextButton", {
		BackgroundTransparency = 1,
		Text = "",
		Size = UDim2.new(1, 0, 1, 0),
		ZIndex = 3,
		Parent = Element.row,
	})
	RowHover(Hit, Element.row)

	local Button = SiteButton(Element.control, Options.ButtonText or "تشغيل", { Primary = Options.Primary })

	local function Fire()
		Library.SafeCall(Options.Callback)
	end
	Hit.Activated:Connect(Fire)
	Button.Activated:Connect(Fire)

	function Element:Set() end
	function Element:Get() return nil end
	function Element:Fire() Fire() end
	function Element:SetButtonText(NewText) Button.Text = NewText end
	return Element
end

---Black glass button with a neon ring; can flash a confirmation in place.
local function NeonButton(Parent, Label, Props)
	Props = Props or {}
	local Rest = Color3.fromRGB(8, 8, 10)
	local Button = Create("TextButton", {
		BackgroundColor3 = Rest,
		BorderSizePixel = 0,
		AutoButtonColor = false,
		Text = "",
		ClipsDescendants = true,
		Size = Props.Size or UDim2.fromOffset(Tokens.ButtonWidth + 24, Tokens.ButtonHeight + 8),
		Position = Props.Position or UDim2.new(1, 0, 0.5, 0),
		AnchorPoint = Props.AnchorPoint or Vector2.new(1, 0.5),
		ZIndex = 4,
		Parent = Parent,
	}, { Corner(Tokens.RadiusCard) })
	local Scale = Create("UIScale", { Parent = Button })
	LightStroke(Button, 1.5, 0.04, Motion.TabLightSpeed)

	-- Top sheen for a glassy finish.
	Create("Frame", {
		BackgroundColor3 = Tokens.Pure,
		BorderSizePixel = 0,
		Size = UDim2.fromScale(1, 0.5),
		ZIndex = 4,
		Parent = Button,
	}, {
		Corner(Tokens.RadiusCard),
		Create("UIGradient", { Rotation = 90, Transparency = NumberSequence.new(0.9, 1) }),
	})

	local Text1 = Text({
		Text = Label,
		Font = Tokens.FontBold,
		TextSize = Tokens.TextSmall + 1,
		Color = Tokens.Pure,
		XAlign = Enum.TextXAlignment.Center,
		ZIndex = 6,
		Parent = Button,
	})
	Ripple(Button, Tokens.Pure)

	Button.InputBegan:Connect(function(Input)
		if Input.UserInputType == Enum.UserInputType.MouseMovement then
			Tween(Button, Motion.Micro, { BackgroundColor3 = Color3.fromRGB(20, 20, 23) })
		elseif IsPointer(Input) then
			Tween(Scale, 0.1, { Scale = 0.96 })
		end
	end)
	Button.InputEnded:Connect(function(Input)
		if Input.UserInputType == Enum.UserInputType.MouseMovement then
			Tween(Button, Motion.Control, { BackgroundColor3 = Rest })
		elseif IsPointer(Input) then
			if Library.ReduceMotion then
				Scale.Scale = 1
			else
				TweenService:Create(Scale, TweenInfo.new(0.35, Enum.EasingStyle.Back, Enum.EasingDirection.Out), { Scale = 1 }):Play()
			end
		end
	end)

	local FlashToken = 0
	local Object = { button = Button, label = Text1 }
	---Swap the label for a moment (e.g. "✓ تم النسخ"), then fade back.
	function Object:Flash(Message, Duration)
		FlashToken += 1
		local Token = FlashToken
		Tween(Text1, 0.12, { TextTransparency = 1 }, true)
		task.delay(Library.ReduceMotion and 0 or 0.12, function()
			if Token ~= FlashToken then return end
			Text1.Text = Message
			Tween(Text1, Motion.Control, { TextTransparency = 0 })
			task.delay(Duration or 1.6, function()
				if Token ~= FlashToken then return end
				Tween(Text1, 0.12, { TextTransparency = 1 }, true)
				task.delay(Library.ReduceMotion and 0 or 0.12, function()
					if Token ~= FlashToken then return end
					Text1.Text = Label
					Tween(Text1, Motion.Control, { TextTransparency = 0 })
				end)
			end)
		end)
	end
	return Object
end

---Icon + title + desc + neon button (Discord link style).
function Section:LinkCard(Options)
	local IconSize = 58
	local ButtonWidth = Tokens.ButtonWidth + 24
	local Element = self:_row({ Title = Options.Title, Desc = Options.Desc, controlWidth = ButtonWidth }, 88)
	Element.title.Font = Tokens.FontHeavy
	Element.title.TextSize = Tokens.TextTitle + 2
	Element.title.Position = UDim2.new(0, 0, 0, 22)
	Element.title.Size = UDim2.new(1, 0, 0, 22)
	if Element.desc then
		Element.desc.Font = Tokens.FontMono
		Element.desc.Position = UDim2.new(0, 0, 0, 48)
	end

	Icon(Element.row, {
		Size = IconSize,
		Position = UDim2.new(0, Tokens.Space4, 0.5, 0),
		Image = Options.Image,
		Transparent = Options.Image ~= nil and Options.Image ~= "",
		Glyph = Options.Glyph or "#",
	})
	Element.textBlock.Position = UDim2.new(0, Tokens.Space4 + IconSize + Tokens.Space4, 0, 0)
	Element.textBlock.Size = UDim2.new(1, -IconSize - ButtonWidth - Tokens.Space4 * 4, 1, 0)

	local Action = NeonButton(Element.control, Options.ButtonText or "فتح")
	Action.button.Activated:Connect(function()
		local Ok, Result = pcall(Options.Callback)
		if Ok and Result ~= false and Options.SuccessText then
			Action:Flash(Options.SuccessText)
		end
	end)

	function Element:Set(Title, Desc)
		if Title then Element.title.Text = Title end
		if Desc and Element.desc then Element.desc.Text = Desc end
	end
	function Element:Get() return Element.title.Text end
	return Element
end

function Section:Toggle(Options)
	local Element = self:_row(Options)
	local Row = Element.row
	local Value = Options.Default == true
	Element.control.Size = UDim2.new(0, Tokens.SwitchWidth, 1, 0)
	Element.textBlock.Size = UDim2.new(1, -Tokens.SwitchWidth - Tokens.Space4 * 3, 1, 0)

	local Track = Create("Frame", {
		BackgroundColor3 = Tokens.Border,
		BorderSizePixel = 0,
		Size = UDim2.fromOffset(Tokens.SwitchWidth, Tokens.SwitchHeight),
		Position = UDim2.new(1, 0, 0.5, 0),
		AnchorPoint = Vector2.new(1, 0.5),
		Parent = Element.control,
	}, { Corner(UDim.new(1, 0)) })
	local TrackStroke = Stroke(Tokens.Border2)
	TrackStroke.Parent = Track

	local Inset = (Tokens.SwitchHeight - Tokens.KnobSize) / 2
	local Knob = Create("Frame", {
		BackgroundColor3 = Tokens.Gray1,
		BorderSizePixel = 0,
		Size = UDim2.fromOffset(Tokens.KnobSize, Tokens.KnobSize),
		Position = UDim2.new(0, Inset, 0.5, 0),
		AnchorPoint = Vector2.new(0, 0.5),
		Parent = Track,
	}, { Corner(UDim.new(1, 0)) })

	local Hit = Create("TextButton", {
		BackgroundTransparency = 1,
		Text = "",
		Size = UDim2.new(1, 0, 1, 0),
		ZIndex = 3,
		Parent = Row,
	})
	RowHover(Hit, Row)

	local function Paint()
		local KnobX = Value and (Tokens.SwitchWidth - Tokens.KnobSize - Inset) or Inset
		Tween(Track, Motion.Control, { BackgroundColor3 = Value and Tokens.Pure or Tokens.Border })
		Tween(TrackStroke, Motion.Control, { Color = Value and Tokens.Pure or Tokens.Border2 })
		Tween(Knob, Motion.Control, {
			Position = UDim2.new(0, KnobX, 0.5, 0),
			BackgroundColor3 = Value and Tokens.Black or Tokens.Gray1,
		})
		Tween(Element.title, Motion.Control, { TextColor3 = Value and Tokens.Pure or Tokens.White })
	end

	local function Set(NewValue, Silent)
		NewValue = NewValue == true
		if NewValue == Value then Paint() return end
		Value = NewValue
		SetFlag(Options.Flag, Value, Options.Save)
		Paint()
		if not Silent then Library.SafeCall(Options.Callback, Value) end
	end

	Hit.Activated:Connect(function()
		Set(not Value)
	end)

	RegisterFlag(Options.Flag, Value, function(V) Set(V) end, Options.Save)
	Paint()
	if Value then Library.SafeCall(Options.Callback, Value) end

	function Element:Set(V, Silent) Set(V, Silent) end
	function Element:Get() return Value end
	return Element
end

function Section:Slider(Options)
	local Min, Max = Options.Min or 0, Options.Max or 100
	local Step = Options.Step or 1
	local Value = Clamp(Options.Default or Min, Min, Max)
	local Element = self:_row({ Title = Options.Title, controlWidth = 80 }, Tokens.SliderHeight)
	local Row = Element.row

	Element.title.Size = UDim2.new(1, 0, 0, 18)
	Element.title.Position = UDim2.new(0, 0, 0, 11)
	Element.control.Size = UDim2.new(0, 80, 0, 18)
	Element.control.Position = UDim2.new(1, -Tokens.Space4, 0, 11)

	local ValueLabel = Text({
		Font = Tokens.FontMono,
		TextSize = Tokens.TextMono,
		Color = Tokens.Gray1,
		XAlign = Enum.TextXAlignment.Right,
		Parent = Element.control,
	})

	local Bar = Create("Frame", {
		BackgroundColor3 = Tokens.Border,
		BorderSizePixel = 0,
		Size = UDim2.new(1, -Tokens.Space4 * 2, 0, 4),
		Position = UDim2.new(0, Tokens.Space4, 1, -17),
		Parent = Row,
	}, { Corner(UDim.new(1, 0)) })

	local Fill = Create("Frame", {
		BackgroundColor3 = Tokens.Pure,
		BorderSizePixel = 0,
		Size = UDim2.new(0, 0, 1, 0),
		Parent = Bar,
	}, { Corner(UDim.new(1, 0)) })

	local Knob = Create("Frame", {
		BackgroundColor3 = Tokens.Pure,
		BorderSizePixel = 0,
		Size = UDim2.fromOffset(14, 14),
		AnchorPoint = Vector2.new(0.5, 0.5),
		Position = UDim2.new(0, 0, 0.5, 0),
		ZIndex = 2,
		Parent = Bar,
	}, { Corner(UDim.new(1, 0)) })
	Stroke(Tokens.Black, 0, 3).Parent = Knob

	-- Value bubble that floats above the knob while dragging.
	local Bubble = Create("TextLabel", {
		BackgroundColor3 = Tokens.Pure,
		BorderSizePixel = 0,
		Font = Tokens.FontBold,
		TextSize = Tokens.TextDesc,
		TextColor3 = Tokens.Black,
		Text = "",
		AnchorPoint = Vector2.new(0.5, 1),
		Position = UDim2.new(0, 0, 0, -10),
		Size = UDim2.fromOffset(0, 20),
		AutomaticSize = Enum.AutomaticSize.X,
		Visible = false,
		ZIndex = 6,
		Parent = Bar,
	}, { Corner(UDim.new(1, 0)), Padding(0, Tokens.Space2, 0, Tokens.Space2) })

	local Hit = Create("TextButton", {
		BackgroundTransparency = 1,
		Text = "",
		Size = UDim2.new(1, 0, 0, 32),
		Position = UDim2.new(0, 0, 1, -32),
		ZIndex = 3,
		Parent = Row,
	})

	local function Paint(Animate)
		local Alpha = (Max == Min) and 0 or (Value - Min) / (Max - Min)
		local Time = Animate and Motion.Micro or 0
		Tween(Fill, Time, { Size = UDim2.new(Alpha, 0, 1, 0) })
		Tween(Knob, Time, { Position = UDim2.new(Alpha, 0, 0.5, 0) })
		Tween(Bubble, Time, { Position = UDim2.new(Alpha, 0, 0, -10) })
		ValueLabel.Text = FormatNumber(Value, Step) .. (Options.Suffix or "")
		Bubble.Text = ValueLabel.Text
	end

	local function Set(NewValue, Silent)
		NewValue = Clamp(Round(tonumber(NewValue) or Min, Step), Min, Max)
		if NewValue == Value then Paint(true) return end
		Value = NewValue
		SetFlag(Options.Flag, Value, Options.Save)
		Paint(true)
		if not Silent then Library.SafeCall(Options.Callback, Value) end
	end

	local Dragging, DragInput = false, nil
	local function FromInput(Input)
		local Alpha = Clamp((Input.Position.X - Bar.AbsolutePosition.X) / math.max(1, Bar.AbsoluteSize.X), 0, 1)
		Set(Min + (Max - Min) * Alpha)
	end

	Hit.InputBegan:Connect(function(Input)
		if not IsPointer(Input) then return end
		Dragging, DragInput = true, Input
		Bubble.Visible = true
		Tween(Knob, Motion.Micro, { Size = UDim2.fromOffset(18, 18) })
		Tween(ValueLabel, Motion.Micro, { TextColor3 = Tokens.Pure })
		FromInput(Input)
		local Conn
		Conn = Input.Changed:Connect(function()
			if Input.UserInputState == Enum.UserInputState.End then
				Dragging = false
				Bubble.Visible = false
				Tween(Knob, Motion.Micro, { Size = UDim2.fromOffset(14, 14) })
				Tween(ValueLabel, Motion.Control, { TextColor3 = Tokens.Gray1 })
				Conn:Disconnect()
			end
		end)
	end)
	Track(UserInputService.InputChanged:Connect(function(Input)
		if not Dragging then return end
		if Input.UserInputType == Enum.UserInputType.MouseMovement
			or (Input.UserInputType == Enum.UserInputType.Touch and Input == DragInput) then
			FromInput(Input)
		end
	end))

	RegisterFlag(Options.Flag, Value, function(V) Set(V) end, Options.Save)
	Paint(false)

	function Element:Set(V, Silent) Set(V, Silent) end
	function Element:Get() return Value end
	return Element
end

---Black field with #2e2e2e border, white border on focus.
local function Field(Parent, Props)
	local Box = Create("TextBox", {
		BackgroundColor3 = Tokens.Bg,
		BorderSizePixel = 0,
		ClearTextOnFocus = Props.ClearOnFocus == true,
		PlaceholderText = Props.Placeholder or "",
		PlaceholderColor3 = Tokens.Gray3,
		Text = Props.Text or "",
		Font = Tokens.FontMedium,
		TextSize = Tokens.TextSmall,
		TextColor3 = Tokens.White,
		TextXAlignment = Enum.TextXAlignment.Left,
		TextTruncate = Enum.TextTruncate.AtEnd,
		Size = Props.Size or UDim2.new(1, 0, 0, Tokens.ButtonHeight),
		Position = Props.Position or UDim2.new(0, 0, 0.5, 0),
		AnchorPoint = Props.AnchorPoint or Vector2.new(0, 0.5),
		Parent = Parent,
	}, { Corner(Tokens.RadiusButton), Padding(0, Tokens.Space3, 0, Tokens.Space3) })
	local Outline = Stroke(Tokens.Border2)
	Outline.Parent = Box
	Box.Focused:Connect(function()
		Tween(Outline, Motion.Control, { Color = Tokens.Gray1 })
	end)
	Box.FocusLost:Connect(function()
		Tween(Outline, Motion.Control, { Color = Tokens.Border2 })
	end)
	return Box
end

function Section:Dropdown(Options)
	local Values = Options.Values or {}
	local Multi = Options.Multi == true
	local Value
	if Multi then
		Value = {}
		for _, Item in ipairs(type(Options.Default) == "table" and Options.Default or {}) do
			Value[Item] = true
		end
	else
		Value = Options.Default
	end

	local Element = self:_row(Options)
	local Row = Element.row
	local Open = false

	local Box = Create("TextButton", {
		BackgroundColor3 = Tokens.Bg,
		BorderSizePixel = 0,
		AutoButtonColor = false,
		Text = "",
		Size = UDim2.new(1, 0, 0, Tokens.ButtonHeight),
		Position = UDim2.new(0, 0, 0.5, 0),
		AnchorPoint = Vector2.new(0, 0.5),
		Parent = Element.control,
	}, { Corner(Tokens.RadiusButton) })
	local BoxStroke = Stroke(Tokens.Border2)
	BoxStroke.Parent = Box
	Interactive(Box, {
		stroke = BoxStroke,
		rest = { bg = Tokens.Bg, stroke = Tokens.Border2 },
		hover = { bg = Tokens.Hover, stroke = Tokens.BorderHover },
		press = { bg = Tokens.Hover, stroke = Tokens.BorderHover },
	})

	local Current = Text({
		TextSize = Tokens.TextSmall,
		Truncate = true,
		Size = UDim2.new(1, -36, 1, 0),
		Position = UDim2.new(0, Tokens.Space3, 0, 0),
		Parent = Box,
	})
	local Arrow = Text({
		Text = "▾",
		TextSize = Tokens.TextLabel,
		Color = Tokens.Gray1,
		XAlign = Enum.TextXAlignment.Center,
		Size = UDim2.new(0, 20, 1, 0),
		Position = UDim2.new(1, -Tokens.Space2, 0, 0),
		AnchorPoint = Vector2.new(1, 0),
		Parent = Box,
	})

	local List = Create("Frame", {
		Name = "Options",
		BackgroundColor3 = Tokens.Bg,
		BorderSizePixel = 0,
		Size = UDim2.new(1, -Tokens.Space4 * 2, 0, 0),
		ClipsDescendants = true,
		Visible = false,
		Parent = self.list,
	}, { Corner(Tokens.RadiusButton) })
	Stroke(Tokens.Border2).Parent = List

	local Scroller = Create("ScrollingFrame", {
		BackgroundTransparency = 1,
		BorderSizePixel = 0,
		Size = UDim2.new(1, 0, 1, 0),
		CanvasSize = UDim2.new(),
		AutomaticCanvasSize = Enum.AutomaticSize.Y,
		ScrollBarThickness = 2,
		ScrollBarImageColor3 = Tokens.Gray3,
		Parent = List,
	}, {
		Create("UIListLayout", { Padding = UDim.new(0, 2), SortOrder = Enum.SortOrder.LayoutOrder }),
		Padding(Tokens.Space1),
	})

	-- Options list sits right after its row, indented like the row content.
	Row.LayoutOrder = self:_nextOrder()
	List.LayoutOrder = self:_nextOrder()

	local OptionButtons = {}

	local function Label()
		if Multi then
			local Picked = {}
			for _, Item in ipairs(Values) do
				if Value[Item] then table.insert(Picked, tostring(Item)) end
			end
			return #Picked > 0 and table.concat(Picked, "، ") or "—"
		end
		return Value ~= nil and tostring(Value) or "—"
	end

	local function PaintOptions()
		for Item, Button in pairs(OptionButtons) do
			local Picked = Multi and Value[Item] or (Value == Item)
			Tween(Button, Motion.Micro, {
				BackgroundColor3 = Picked and Tokens.Pure or Tokens.Bg,
				TextColor3 = Picked and Tokens.Black or Tokens.Gray1,
			})
		end
		Current.Text = Label()
	end

	local function Emit()
		if Multi then
			local Out = {}
			for _, Item in ipairs(Values) do
				if Value[Item] then table.insert(Out, Item) end
			end
			SetFlag(Options.Flag, Out, Options.Save)
			Library.SafeCall(Options.Callback, Out)
		else
			SetFlag(Options.Flag, Value, Options.Save)
			Library.SafeCall(Options.Callback, Value)
		end
	end

	local function SetOpen(State)
		Open = State
		local Count = math.min(#Values, 5)
		local Height = Count * 32 + Tokens.Space2 + math.max(0, Count - 1) * 2
		if State then
			List.Visible = true
			Tween(List, Motion.Control, { Size = UDim2.new(1, -Tokens.Space4 * 2, 0, Height) })
			Tween(Arrow, Motion.Control, { Rotation = 180 })
		else
			Tween(Arrow, Motion.Control, { Rotation = 0 })
			local Tw = Tween(List, Motion.Control, { Size = UDim2.new(1, -Tokens.Space4 * 2, 0, 0) }, true)
			if Tw then
				Tw.Completed:Once(function()
					if not Open then List.Visible = false end
				end)
			else
				List.Visible = false
			end
		end
	end

	local function Build()
		for _, Button in pairs(OptionButtons) do Button:Destroy() end
		table.clear(OptionButtons)
		for Index, Item in ipairs(Values) do
			local Button = Create("TextButton", {
				BackgroundColor3 = Tokens.Bg,
				BorderSizePixel = 0,
				AutoButtonColor = false,
				Text = tostring(Item),
				Font = Tokens.FontMedium,
				TextSize = Tokens.TextSmall,
				TextColor3 = Tokens.Gray1,
				TextXAlignment = Enum.TextXAlignment.Left,
				Size = UDim2.new(1, 0, 0, 32),
				LayoutOrder = Index,
				Parent = Scroller,
			}, { Corner(Tokens.RadiusSmall), Padding(0, Tokens.Space3, 0, Tokens.Space3) })
			Button.Activated:Connect(function()
				if Multi then
					Value[Item] = not Value[Item] or nil
				else
					Value = Item
					SetOpen(false)
				end
				PaintOptions()
				Emit()
			end)
			OptionButtons[Item] = Button
		end
		PaintOptions()
		if Open then SetOpen(true) end
	end

	Box.Activated:Connect(function()
		SetOpen(not Open)
	end)

	local function Set(NewValue, Silent)
		if Multi then
			Value = {}
			for _, Item in ipairs(type(NewValue) == "table" and NewValue or {}) do
				Value[Item] = true
			end
		else
			Value = NewValue
		end
		PaintOptions()
		if not Silent then Emit() end
	end

	Build()
	RegisterFlag(Options.Flag, Multi and (Options.Default or {}) or Value, function(V) Set(V) end, Options.Save)

	local BaseVisible = Element.SetVisible
	function Element:SetVisible(Visible)
		if not Visible then SetOpen(false) end
		BaseVisible(self, Visible)
	end
	function Element:Refresh(NewValues, Keep)
		Values = NewValues or {}
		if not Keep then
			if Multi then Value = {} elseif not table.find(Values, Value) then Value = nil end
		end
		Build()
	end
	function Element:Set(V, Silent) Set(V, Silent) end
	function Element:Get()
		if Multi then
			local Out = {}
			for _, Item in ipairs(Values) do
				if Value[Item] then table.insert(Out, Item) end
			end
			return Out
		end
		return Value
	end
	return Element
end

function Section:Input(Options)
	local Element = self:_row(Options)
	local Value = Options.Default or ""

	local Box = Field(Element.control, {
		Text = Value,
		Placeholder = Options.Placeholder,
		ClearOnFocus = Options.ClearOnFocus,
	})

	Box.FocusLost:Connect(function(EnterPressed)
		Value = Box.Text
		SetFlag(Options.Flag, Value, Options.Save)
		if EnterPressed or not Options.EnterOnly then
			Library.SafeCall(Options.Callback, Value)
		end
	end)

	RegisterFlag(Options.Flag, Value, function(V)
		Value = tostring(V or "")
		Box.Text = Value
		Library.SafeCall(Options.Callback, Value)
	end, Options.Save)
	if Value ~= "" then Library.SafeCall(Options.Callback, Value) end

	function Element:Set(V, Silent)
		Value = tostring(V or "")
		Box.Text = Value
		SetFlag(Options.Flag, Value, Options.Save)
		if not Silent then Library.SafeCall(Options.Callback, Value) end
	end
	function Element:Get() return Value end
	return Element
end

function Section:Keybind(Options)
	local Element = self:_row(Options)
	local Value = Options.Default
	local Waiting = false

	-- Styled like the site's <kbd>.
	local Box = Create("TextButton", {
		BackgroundColor3 = Tokens.Bg,
		BorderSizePixel = 0,
		AutoButtonColor = false,
		Font = Tokens.FontMono,
		TextSize = Tokens.TextMono,
		TextColor3 = Tokens.Gray1,
		Size = UDim2.new(0, Tokens.ButtonWidth, 0, Tokens.ButtonHeight - 4),
		Position = UDim2.new(1, 0, 0.5, 0),
		AnchorPoint = Vector2.new(1, 0.5),
		Parent = Element.control,
	}, { Corner(Tokens.RadiusSmall) })
	local BoxStroke = Stroke(Tokens.Border2)
	BoxStroke.Parent = Box

	local function Paint()
		Box.Text = Waiting and "..." or (Value and Value.Name or "—")
		Tween(BoxStroke, Motion.Micro, { Color = Waiting and Tokens.Gray1 or Tokens.Border2 })
		Tween(Box, Motion.Micro, { TextColor3 = Waiting and Tokens.Pure or Tokens.Gray1 })
	end

	local function Set(NewValue, Silent)
		if type(NewValue) == "string" then NewValue = Enum.KeyCode[NewValue] end
		Value = NewValue
		SetFlag(Options.Flag, Value, Options.Save)
		Paint()
		if not Silent and Options.Changed then Library.SafeCall(Options.Changed, Value) end
	end

	Box.Activated:Connect(function()
		Waiting = true
		Paint()
	end)

	Track(UserInputService.InputBegan:Connect(function(Input, Processed)
		if Input.UserInputType ~= Enum.UserInputType.Keyboard then return end
		if Waiting then
			Waiting = false
			if Input.KeyCode == Enum.KeyCode.Escape or Input.KeyCode == Enum.KeyCode.Backspace then
				Set(nil)
			else
				Set(Input.KeyCode)
			end
			return
		end
		if Processed or UserInputService:GetFocusedTextBox() then return end
		if Value and Input.KeyCode == Value then
			Library.SafeCall(Options.Callback)
		end
	end))

	RegisterFlag(Options.Flag, Value, function(V) Set(V) end, Options.Save)
	Paint()

	function Element:Set(V, Silent) Set(V, Silent) end
	function Element:Get() return Value end
	return Element
end

function Section:Label(Options)
	local Element = self:_row({ Title = Options.Text or Options.Title, controlWidth = 0 }, Tokens.RowHeight - 10)
	Element.title.TextColor3 = Tokens.Gray1
	Element.title.Font = Tokens.FontSans
	Element.title.TextSize = Tokens.TextSmall
	Element.textBlock.Size = UDim2.new(1, -Tokens.Space4 * 2, 1, 0)

	function Element:Set(V)
		Element.title.Text = tostring(V)
		self.searchText = tostring(V)
	end
	function Element:Get() return Element.title.Text end
	return Element
end

function Section:Paragraph(Options)
	local Element = self:_row({ Title = Options.Title, controlWidth = 0 }, 0)
	local Row = Element.row
	Row.AutomaticSize = Enum.AutomaticSize.Y

	local Holder = Element.textBlock
	Holder.AutomaticSize = Enum.AutomaticSize.Y
	Holder.Size = UDim2.new(1, -Tokens.Space4 * 2, 0, 0)
	Create("UIListLayout", { Padding = UDim.new(0, Tokens.Space1), SortOrder = Enum.SortOrder.LayoutOrder, Parent = Holder })
	Padding(Tokens.Space3 + 2, 0, Tokens.Space3 + 2, 0).Parent = Holder

	Element.title.Size = UDim2.new(1, 0, 0, 20)
	Element.title.LayoutOrder = 1
	Element.title.Font = Tokens.FontBold
	Element.title.TextSize = Tokens.TextTitle

	local Body = Text({
		Text = Options.Content or "",
		Font = Tokens.FontSans,
		TextSize = Tokens.TextSmall,
		Color = Tokens.Gray1,
		Wrapped = true,
		YAlign = Enum.TextYAlignment.Top,
		Size = UDim2.new(1, 0, 0, 0),
		AutomaticSize = Enum.AutomaticSize.Y,
		LayoutOrder = 2,
		Parent = Holder,
	})
	Element.control:Destroy()

	function Element:Set(NewTitle, NewContent)
		if NewTitle then Element.title.Text = NewTitle end
		if NewContent then Body.Text = NewContent end
		self.searchText = Element.title.Text .. " " .. Body.Text
	end
	function Element:Get() return Body.Text end
	return Element
end

---Profile header: neon-ringed avatar, big name, mono handle.
function Section:Profile(Options)
	local AvatarSize = 84
	local Element = self:_row({ Title = Options.Title, Desc = Options.Content, controlWidth = 0 }, AvatarSize + Tokens.Space6 * 2)
	local Row = Element.row

	-- Light falls from the left and fades into the card.
	Row.BackgroundColor3 = Tokens.Pure
	Row.BackgroundTransparency = 0
	Create("UIGradient", {
		Transparency = NumberSequence.new({
			NumberSequenceKeypoint.new(0, 0.93),
			NumberSequenceKeypoint.new(0.45, 0.985),
			NumberSequenceKeypoint.new(1, 1),
		}),
		Parent = Row,
	})

	local Ring = Create("Frame", {
		BackgroundColor3 = Tokens.Black,
		Size = UDim2.fromOffset(AvatarSize + 10, AvatarSize + 10),
		Position = UDim2.new(0, Tokens.Space5, 0.5, 0),
		AnchorPoint = Vector2.new(0, 0.5),
		Parent = Row,
	}, { Corner(UDim.new(1, 0)) })
	LightStroke(Ring, 2.2, 0, Motion.LightSpeed, function()
		return self.window.openState and self.window.current == self.tab
	end)

	local Avatar = Icon(Ring, {
		Size = AvatarSize,
		Round = true,
		Background = Tokens.Hover,
		Position = UDim2.fromScale(0.5, 0.5),
		AnchorPoint = Vector2.new(0.5, 0.5),
	})

	local TextX = Tokens.Space5 + AvatarSize + 10 + Tokens.Space5
	Element.textBlock.Position = UDim2.new(0, TextX, 0, 0)
	Element.textBlock.Size = UDim2.new(1, -TextX - Tokens.Space4, 1, 0)
	Element.title.Font = Tokens.FontHeavy
	Element.title.TextSize = 26
	Element.title.Size = UDim2.new(1, 0, 0, 30)
	Element.title.Position = UDim2.new(0, 0, 0.5, -30)
	HeadlineGradient(Element.title)
	Element.desc.Font = Tokens.FontMono
	Element.desc.TextSize = Tokens.TextMono + 2
	Element.desc.TextColor3 = Tokens.Gray1
	Element.desc.Size = UDim2.new(1, 0, 0, 20)
	Element.desc.Position = UDim2.new(0, 0, 0.5, 6)

	local Image
	function Element:Set(Title, Content, NewImage)
		if Title then Element.title.Text = Title end
		if Content then Element.desc.Text = Content end
		if NewImage then
			if Image then Image:Destroy() end
			Image = Create("ImageLabel", {
				BackgroundTransparency = 1,
				Image = NewImage,
				ScaleType = Enum.ScaleType.Crop,
				Size = UDim2.fromScale(1, 1),
				Parent = Avatar,
			}, { Corner(UDim.new(1, 0)) })
		end
	end
	function Element:Get() return Element.title.Text end
	return Element
end

---Terminal-like log box (chat spy, join/leave log).
function Section:Log(Options)
	local Element = self:_row({ Title = Options.Title, controlWidth = 0 }, Options.Height or 170)
	local Row = Element.row
	Element.textBlock.Size = UDim2.new(1, -Tokens.Space4 * 2, 0, 34)
	Element.title.Font = Tokens.FontMono
	Element.title.TextColor3 = Tokens.Gray1
	Element.title.TextSize = Tokens.TextMono
	Element.control:Destroy()

	local MaxLines = Options.MaxLines or 80
	local Lines = {}
	local Filter = ""

	local Scroller = Create("ScrollingFrame", {
		BackgroundColor3 = Tokens.Bg,
		BorderSizePixel = 0,
		Size = UDim2.new(1, -Tokens.Space4 * 2, 1, -34 - Tokens.Space3),
		Position = UDim2.new(0, Tokens.Space4, 0, 34),
		CanvasSize = UDim2.new(),
		AutomaticCanvasSize = Enum.AutomaticSize.Y,
		ScrollBarThickness = 2,
		ScrollBarImageColor3 = Tokens.Gray3,
		Parent = Row,
	}, {
		Corner(Tokens.RadiusButton),
		Create("UIListLayout", { Padding = UDim.new(0, 3), SortOrder = Enum.SortOrder.LayoutOrder }),
		Padding(Tokens.Space3),
	})
	Stroke(Tokens.Border2).Parent = Scroller

	local Counter = 0
	local function Visible(Line)
		return Filter == "" or Line.Text:lower():find(Filter, 1, true) ~= nil
	end

	function Element:Add(Message)
		Counter += 1
		local Line = Text({
			Text = os.date("%H:%M") .. "  " .. tostring(Message),
			Font = Tokens.FontMono,
			TextSize = Tokens.TextMono,
			Color = Tokens.White,
			Wrapped = true,
			Size = UDim2.new(1, 0, 0, 0),
			AutomaticSize = Enum.AutomaticSize.Y,
			LayoutOrder = Counter,
			Parent = Scroller,
		})
		Line.Visible = Visible(Line)
		table.insert(Lines, Line)
		if #Lines > MaxLines then
			table.remove(Lines, 1):Destroy()
		end
		task.defer(function()
			Scroller.CanvasPosition = Vector2.new(0, math.max(0, Scroller.AbsoluteCanvasSize.Y))
		end)
	end

	function Element:Clear()
		for _, Line in ipairs(Lines) do Line:Destroy() end
		table.clear(Lines)
	end

	function Element:Filter(Query)
		Filter = tostring(Query or ""):lower()
		for _, Line in ipairs(Lines) do Line.Visible = Visible(Line) end
	end

	function Element:Set() end
	function Element:Get() return #Lines end
	return Element
end

---Card list for tracked items: avatar, name, a few live lines, icon actions.
function Section:EntryList(Options)
	Options = Options or {}
	local Element = self:_row({ Title = Options.Title, controlWidth = 0 }, 0)
	local Row = Element.row
	Row.AutomaticSize = Enum.AutomaticSize.Y
	Element.textBlock.Size = UDim2.new(1, -Tokens.Space4 * 2, 0, 0)
	Element.textBlock.Visible = false
	Element.control:Destroy()

	local Holder = Create("Frame", {
		BackgroundTransparency = 1,
		Size = UDim2.new(1, 0, 0, 0),
		AutomaticSize = Enum.AutomaticSize.Y,
		Parent = Row,
	}, {
		Create("UIListLayout", { Padding = UDim.new(0, Tokens.Space2), SortOrder = Enum.SortOrder.LayoutOrder }),
		Padding(Tokens.Space2, Tokens.Space4, Tokens.Space3, Tokens.Space4),
	})

	local Empty = Text({
		Text = Options.EmptyText or "—",
		Font = Tokens.FontSans,
		TextSize = Tokens.TextSmall,
		Color = Tokens.Gray2,
		XAlign = Enum.TextXAlignment.Center,
		Size = UDim2.new(1, 0, 0, 36),
		Parent = Holder,
	})

	local Count, Live = 0, 0
	local function Refresh()
		Empty.Visible = Live == 0
	end

	---Add a card; Spec = { Image, Title, Lines = n, Actions = { {Glyph, Callback} } }.
	function Element:Add(Spec)
		Count += 1
		Live += 1
		Refresh()
		local LineCount = Spec.Lines or 3
		local Height = math.max(60, 14 + LineCount * 16 + 12)
		local Card = Create("Frame", {
			BackgroundColor3 = Tokens.Bg,
			BorderSizePixel = 0,
			Size = UDim2.new(1, 0, 0, Height),
			LayoutOrder = Count,
			Parent = Holder,
		}, { Corner(Tokens.RadiusButton + 2) })
		Stroke(Tokens.Border2).Parent = Card

		local Avatar = Icon(Card, {
			Size = 40,
			Round = true,
			Background = Tokens.Hover,
			Image = Spec.Image,
			Position = UDim2.new(0, Tokens.Space3, 0.5, 0),
		})
		Stroke(Tokens.Border2).Parent = Avatar

		local Info = Create("Frame", {
			BackgroundTransparency = 1,
			Size = UDim2.new(1, -40 - Tokens.Space3 * 3 - 76, 1, -12),
			Position = UDim2.new(0, 40 + Tokens.Space3 * 2, 0, 6),
			Parent = Card,
		}, { Create("UIListLayout", { Padding = UDim.new(0, 1), SortOrder = Enum.SortOrder.LayoutOrder, VerticalAlignment = Enum.VerticalAlignment.Center }) })

		Text({
			Text = Spec.Title or "",
			Font = Tokens.FontBold,
			TextSize = Tokens.TextLabel,
			Truncate = true,
			Size = UDim2.new(1, 0, 0, 18),
			LayoutOrder = 0,
			Parent = Info,
		})
		local Lines = {}
		for Index = 1, LineCount do
			Lines[Index] = Text({
				Text = "",
				Font = Tokens.FontMono,
				TextSize = Tokens.TextDesc,
				Color = Tokens.Gray1,
				Truncate = true,
				Size = UDim2.new(1, 0, 0, 15),
				LayoutOrder = Index,
				Parent = Info,
			})
		end

		local Actions = Create("Frame", {
			BackgroundTransparency = 1,
			Size = UDim2.new(0, 72, 0, 30),
			Position = UDim2.new(1, -Tokens.Space3, 0.5, 0),
			AnchorPoint = Vector2.new(1, 0.5),
			Parent = Card,
		}, {
			Create("UIListLayout", {
				FillDirection = Enum.FillDirection.Horizontal,
				HorizontalAlignment = Enum.HorizontalAlignment.Right,
				Padding = UDim.new(0, Tokens.Space2),
				SortOrder = Enum.SortOrder.LayoutOrder,
			}),
		})

		local Entry = { card = Card }
		for Index, ActionSpec in ipairs(Spec.Actions or {}) do
			local Button = SiteButton(Actions, ActionSpec.Glyph or "•", {
				Size = UDim2.fromOffset(30, 30),
				Position = UDim2.new(),
				AnchorPoint = Vector2.new(),
				LayoutOrder = Index,
			})
			Button.Activated:Connect(function()
				Library.SafeCall(ActionSpec.Callback, Entry)
			end)
		end

		function Entry:SetLine(Index, Value)
			if Lines[Index] then Lines[Index].Text = tostring(Value) end
		end
		function Entry:Remove()
			if not Card.Parent then return end
			Card:Destroy()
			Live -= 1
			Refresh()
		end
		function Entry:Alive()
			return Card.Parent ~= nil
		end
		return Entry
	end

	function Element:Set() end
	function Element:Get() return Live end
	return Element
end

---Searchable live player list.
function Section:PlayerPicker(Options)
	local Element = self:_row({ Title = Options.Title }, 230)
	local Row = Element.row
	Element.textBlock.Size = UDim2.new(1, -Tokens.ControlWidth - Tokens.Space4 * 3, 0, Tokens.RowHeight + 4)
	Element.control.Size = UDim2.new(0, Tokens.ControlWidth, 0, Tokens.RowHeight + 4)

	local Selected
	local Query = ""
	local Buttons = {}

	local Search = Field(Element.control, { Placeholder = "بحث بالاسم..." })

	local List = Create("ScrollingFrame", {
		BackgroundColor3 = Tokens.Bg,
		BorderSizePixel = 0,
		Size = UDim2.new(1, -Tokens.Space4 * 2, 1, -Tokens.RowHeight - Tokens.Space4),
		Position = UDim2.new(0, Tokens.Space4, 0, Tokens.RowHeight + 4),
		CanvasSize = UDim2.new(),
		AutomaticCanvasSize = Enum.AutomaticSize.Y,
		ScrollBarThickness = 2,
		ScrollBarImageColor3 = Tokens.Gray3,
		Parent = Row,
	}, {
		Corner(Tokens.RadiusButton),
		Create("UIListLayout", { Padding = UDim.new(0, 2), SortOrder = Enum.SortOrder.Name }),
		Padding(Tokens.Space1),
	})
	Stroke(Tokens.Border2).Parent = List

	local function Matches(Player)
		if Query == "" then return true end
		return Player.Name:lower():find(Query, 1, true) ~= nil
			or Player.DisplayName:lower():find(Query, 1, true) ~= nil
	end

	local function Paint()
		for Player, Button in pairs(Buttons) do
			local Picked = Player == Selected
			Button.Visible = Matches(Player)
			Tween(Button, Motion.Micro, { BackgroundColor3 = Picked and Tokens.Pure or Tokens.Bg })
			Button.Display.TextColor3 = Picked and Tokens.Black or Tokens.White
			Button.Handle.TextColor3 = Picked and Tokens.Gray2 or Tokens.Gray2
		end
	end

	local function Select(Player, Silent)
		Selected = Player
		Paint()
		if not Silent then Library.SafeCall(Options.Callback, Player) end
	end

	local function AddPlayer(Player)
		if Player == LocalPlayer or Buttons[Player] then return end
		local Button = Create("TextButton", {
			Name = Player.Name:lower(),
			BackgroundColor3 = Tokens.Bg,
			BorderSizePixel = 0,
			AutoButtonColor = false,
			Text = "",
			Size = UDim2.new(1, 0, 0, 38),
			Parent = List,
		}, { Corner(Tokens.RadiusSmall) })
		local Display = Text({
			Text = Player.DisplayName,
			Truncate = true,
			Size = UDim2.new(0.55, -Tokens.Space3, 1, 0),
			Position = UDim2.new(0, Tokens.Space3, 0, 0),
			Parent = Button,
		})
		Display.Name = "Display"
		local Handle = Text({
			Text = "@" .. Player.Name,
			Font = Tokens.FontMono,
			TextSize = Tokens.TextMono,
			Color = Tokens.Gray2,
			Truncate = true,
			XAlign = Enum.TextXAlignment.Right,
			Size = UDim2.new(0.45, -Tokens.Space3, 1, 0),
			Position = UDim2.new(1, -Tokens.Space3, 0, 0),
			AnchorPoint = Vector2.new(1, 0),
			Parent = Button,
		})
		Handle.Name = "Handle"
		Button.Activated:Connect(function()
			Select(Player)
		end)
		Buttons[Player] = Button
		Paint()
	end

	local function RemovePlayer(Player)
		local Button = Buttons[Player]
		if Button then
			Button:Destroy()
			Buttons[Player] = nil
		end
		if Selected == Player then Select(nil) end
	end

	for _, Player in ipairs(Players:GetPlayers()) do AddPlayer(Player) end
	Track(Players.PlayerAdded:Connect(AddPlayer))
	Track(Players.PlayerRemoving:Connect(RemovePlayer))

	Search:GetPropertyChangedSignal("Text"):Connect(function()
		Query = Search.Text:lower()
		Paint()
	end)
	Search.FocusLost:Connect(function(Enter)
		if not Enter or Query == "" then return end
		for Player, Button in pairs(Buttons) do
			if Button.Visible then Select(Player) return end
		end
	end)

	function Element:Set(Player, Silent)
		if type(Player) == "string" then
			local Lower = Player:lower()
			local Found
			for Candidate in pairs(Buttons) do
				if Candidate.Name:lower():find(Lower, 1, true) or Candidate.DisplayName:lower():find(Lower, 1, true) then
					Found = Candidate
					break
				end
			end
			Player = Found
		end
		Select(Player, Silent)
	end
	function Element:Get() return Selected end
	return Element
end

-- Tab -----------------------------------------------------------------------

local Tab = {}
Tab.__index = Tab

function Tab:Section(Options)
	Options = Options or {}
	self.sectionOrder += 1
	local Owner = self.window

	-- Outer frame hosts the rise-in padding animation.
	local Frame = Create("Frame", {
		Name = "Section",
		BackgroundTransparency = 1,
		Size = UDim2.new(1, 0, 0, 0),
		AutomaticSize = Enum.AutomaticSize.Y,
		LayoutOrder = (Options.Order or self.sectionOrder) + 10,
		Parent = self.page,
	})
	local Rise = Create("UIPadding", { Parent = Frame })

	local Card = Create("Frame", {
		Name = "Card",
		BackgroundColor3 = Tokens.Card,
		BorderSizePixel = 0,
		Size = UDim2.new(1, 0, 0, 0),
		AutomaticSize = Enum.AutomaticSize.Y,
		Parent = Frame,
	}, {
		Corner(Tokens.RadiusCard),
		Create("UIListLayout", { SortOrder = Enum.SortOrder.LayoutOrder }),
	})
	-- Neon border, offset per card so the lights don't move in sync.
	LightStroke(Card, 1.6, 0.12, Motion.CardLightSpeed, function()
		return Owner.openState and Owner.current == self
	end, (self.sectionOrder * 47) % 360)

	-- File-bar header: mono title, bottom border.
	if Options.Title and Options.Title ~= "" then
		local Bar = Create("Frame", {
			BackgroundTransparency = 1,
			Size = UDim2.new(1, 0, 0, Tokens.CardBarHeight),
			LayoutOrder = 0,
			Parent = Card,
		})
		Text({
			Text = Options.Title,
			Font = Tokens.FontBold,
			TextSize = Tokens.TextSmall,
			Color = Tokens.Gray1,
			Truncate = true,
			Size = UDim2.new(1, -Tokens.Space4 * 2, 1, 0),
			Position = UDim2.new(0, Tokens.Space4, 0, 0),
			Parent = Bar,
		})
		Hairline(Bar, { Position = UDim2.new(0, 0, 1, -1) })
	end

	local List = Create("Frame", {
		BackgroundTransparency = 1,
		Size = UDim2.new(1, 0, 0, 0),
		AutomaticSize = Enum.AutomaticSize.Y,
		LayoutOrder = 1,
		Parent = Card,
	}, {
		Create("UIListLayout", { SortOrder = Enum.SortOrder.LayoutOrder }),
		Padding(Tokens.Space1, Tokens.Space1, Tokens.Space1, Tokens.Space1),
	})

	local Object = setmetatable({
		tab = self,
		window = Owner,
		frame = Frame,
		card = Card,
		list = List,
		rise = Rise,
		elements = {},
		order = 0,
		title = Options.Title or "",
	}, Section)
	table.insert(self.sections, Object)
	return Object
end

---Filter rows by search text.
function Tab:_filter(Query)
	Query = (Query or ""):lower()
	for _, Element in ipairs(self.elements) do
		if not Element.hidden then
			Element.row.Visible = Query == "" or Element.searchText:lower():find(Query, 1, true) ~= nil
		end
	end
	for _, Object in ipairs(self.sections) do
		Object:_refreshVisibility()
	end
end

---Staggered rise-in, like the site's .fade / .d2 / .d3.
function Tab:_reveal()
	self.revealToken = (self.revealToken or 0) + 1
	local Token = self.revealToken
	local Items = { self.hero }
	for _, Object in ipairs(self.sections) do table.insert(Items, Object) end
	for Index, Item in ipairs(Items) do
		local Rise = Item.rise
		if Rise then
			if Library.ReduceMotion then
				Rise.PaddingTop = UDim.new(0, 0)
			else
				Rise.PaddingTop = UDim.new(0, Motion.Rise)
				task.delay((Index - 1) * Motion.Stagger, function()
					if Token ~= self.revealToken then return end
					Tween(Rise, Motion.Panel, { PaddingTop = UDim.new(0, 0) })
				end)
			end
		end
	end
end

-- Window --------------------------------------------------------------------

local Window = {}
Window.__index = Window

function Library:CreateWindow(Options)
	Options = Options or {}
	if Options.ConfigFile then self.ConfigFile = Options.ConfigFile end
	-- Let the caller recolor / resize the whole UI before it is built.
	if Options.Theme then Library.SetTheme(Options.Theme) end

	-- Kill any previous instance of the library.
	if GlobalEnv.D3FLibrary and GlobalEnv.D3FLibrary ~= self and GlobalEnv.D3FLibrary.Destroy then
		pcall(GlobalEnv.D3FLibrary.Destroy, GlobalEnv.D3FLibrary)
	end
	GlobalEnv.D3FLibrary = self

	local Gui = Create("ScreenGui", {
		Name = RandomName(),
		IgnoreGuiInset = true,
		ResetOnSpawn = false,
		ZIndexBehavior = Enum.ZIndexBehavior.Sibling,
		DisplayOrder = 999,
	})
	pcall(function()
		if syn and syn.protect_gui then syn.protect_gui(Gui) end
	end)
	Gui.Parent = GuiParent()
	OnCleanup(function() Gui:Destroy() end)

	local BaseSize = Options.Size or UDim2.fromOffset(680, 430)
	local Width, Height = BaseSize.X.Offset, BaseSize.Y.Offset

	-- Holder carries the fit scale; Body carries the open/close scale.
	local Holder = Create("Frame", {
		Name = "Holder",
		BackgroundTransparency = 1,
		Size = BaseSize,
		AnchorPoint = Vector2.new(0.5, 0.5),
		Position = UDim2.fromScale(0.5, 0.5),
		Visible = false,
		Parent = Gui,
	})
	local FitScale = Create("UIScale", { Parent = Holder })

	local Body = Create("Frame", {
		Name = "Window",
		BackgroundColor3 = Tokens.Bg,
		BorderSizePixel = 0,
		Size = UDim2.fromScale(1, 1),
		Parent = Holder,
	}, { Corner(Tokens.RadiusWindow) })
	local OpenScale = Create("UIScale", { Scale = 0.98, Parent = Body })

	local Self
	LightStroke(Body, 2.4, 0.02, Motion.WindowLightSpeed, function()
		return Self and Self.openState
	end, 35)

	-- Dot grid fading downward (body::before on the site).
	local DotsImage = Options.DotGrid == true and Library.LoadImage(DOTS_URL, "D3F/Dots.png") or ""
	if DotsImage ~= "" then
		local Dots = Create("ImageLabel", {
			Name = "Dots",
			BackgroundTransparency = 1,
			Image = DotsImage,
			ImageTransparency = 0.92,
			ScaleType = Enum.ScaleType.Tile,
			TileSize = UDim2.fromOffset(Tokens.DotGrid, Tokens.DotGrid),
			Size = UDim2.fromScale(1, 1),
			ZIndex = 0,
			Parent = Body,
		}, { Corner(Tokens.RadiusWindow) })
		Create("UIGradient", {
			Rotation = 90,
			Transparency = NumberSequence.new({
				NumberSequenceKeypoint.new(0, 0),
				NumberSequenceKeypoint.new(0.55, 1),
				NumberSequenceKeypoint.new(1, 1),
			}),
			Parent = Dots,
		})
	end

	-- Nav bar.
	local Nav = Create("Frame", {
		Name = "Nav",
		Active = true,
		BackgroundTransparency = 1,
		Size = UDim2.new(1, 0, 0, Tokens.NavHeight),
		Parent = Body,
	})
	Hairline(Nav, { Position = UDim2.new(0, 0, 1, -1) })

	if Options.Logo and Options.Logo ~= "" then
		Create("ImageLabel", {
			BackgroundTransparency = 1,
			Image = Options.Logo,
			ScaleType = Enum.ScaleType.Fit,
			Size = UDim2.fromOffset(Tokens.LogoSize, Tokens.LogoSize),
			Position = UDim2.new(0, Tokens.Space5, 0.5, 0),
			AnchorPoint = Vector2.new(0, 0.5),
			Parent = Nav,
		})
	else
		local Logo = Icon(Nav, {
			Size = Tokens.LogoSize,
			Round = true,
			Background = Tokens.Pure,
			Position = UDim2.new(0, Tokens.Space5, 0.5, 0),
		})
		Text({
			Text = "D3F",
			Font = Tokens.FontHeavy,
			TextSize = 13,
			Color = Tokens.Black,
			XAlign = Enum.TextXAlignment.Center,
			Parent = Logo,
		})
	end

	local Brand = Text({
		Text = Options.Title or "D3F",
		Font = Tokens.FontHeavy,
		TextSize = Tokens.TextBrand,
		Size = UDim2.new(0, 220, 1, 0),
		Position = UDim2.new(0, Tokens.Space5 + Tokens.LogoSize + Tokens.Space3, 0, 0),
		Parent = Nav,
	})
	HeadlineGradient(Brand)

	-- Locked D3F credit, top right. Always shown — not configurable.
	local CreditChip, TagLabel
	local function BuildCredit()
		local Pill, Label = Chip(Nav, "D3F", {
			Position = UDim2.new(1, -Tokens.Space5, 0.5, 0),
			AnchorPoint = Vector2.new(1, 0.5),
		})
		CreditChip, TagLabel = Pill, Label
		-- Re-show instantly if someone hides it.
		Pill:GetPropertyChangedSignal("Visible"):Connect(function()
			if not Pill.Visible then Pill.Visible = true end
		end)
	end
	BuildCredit()

	-- Sidebar: plain column with a right border.
	local BodyTop = Tokens.NavHeight
	local Sidebar = Create("Frame", {
		Name = "Sidebar",
		BackgroundTransparency = 1,
		Size = UDim2.new(0, Tokens.SidebarWidth, 1, -BodyTop),
		Position = UDim2.new(0, 0, 0, BodyTop),
		Parent = Body,
	})
	Hairline(Sidebar, { Size = UDim2.new(0, 1, 1, 0), Position = UDim2.new(1, -1, 0, 0) })

	local TabScroll = Create("ScrollingFrame", {
		BackgroundTransparency = 1,
		BorderSizePixel = 0,
		Size = UDim2.new(1, -1, 1, -36),
		CanvasSize = UDim2.new(),
		AutomaticCanvasSize = Enum.AutomaticSize.Y,
		ScrollBarThickness = 0,
		Parent = Sidebar,
	})
	local TabList = Create("Frame", {
		BackgroundTransparency = 1,
		Size = UDim2.new(1, 0, 0, 0),
		AutomaticSize = Enum.AutomaticSize.Y,
		Parent = TabScroll,
	}, {
		Create("UIListLayout", { Padding = UDim.new(0, 2), SortOrder = Enum.SortOrder.LayoutOrder }),
		Padding(Tokens.Space3, Tokens.Space3, Tokens.Space3, Tokens.Space3),
	})

	-- Active tab: one neon pill that glides between tabs.
	local TabGlow = Create("Frame", {
		Name = "ActiveTab",
		BackgroundColor3 = Color3.fromRGB(20, 20, 22),
		BorderSizePixel = 0,
		Size = UDim2.new(1, -Tokens.Space3 * 2, 0, Tokens.TabHeight),
		Position = UDim2.new(0, Tokens.Space3, 0, Tokens.Space3),
		Visible = false,
		ZIndex = 0,
		Parent = TabScroll,
	}, { Corner(Tokens.RadiusButton + 2) })
	LightStroke(TabGlow, 1.3, 0.1, Motion.TabLightSpeed, function()
		return Self and Self.openState
	end)
	-- Soft white sheen fading down.
	Create("Frame", {
		BackgroundColor3 = Tokens.Pure,
		BorderSizePixel = 0,
		Size = UDim2.fromScale(1, 1),
		ZIndex = 0,
		Parent = TabGlow,
	}, {
		Corner(Tokens.RadiusButton + 2),
		Create("UIGradient", {
			Rotation = 90,
			Transparency = NumberSequence.new(0.93, 1),
		}),
	})

	-- Footer: version + toggle key, mono and dim.
	local FooterText = Text({
		Text = "",
		Font = Tokens.FontMono,
		TextSize = 10,
		Color = Tokens.Gray3,
		Size = UDim2.new(1, -Tokens.Space5 * 2, 0, 20),
		Position = UDim2.new(0, Tokens.Space5, 1, -28),
		Parent = Sidebar,
	})

	-- Content.
	local Content = Create("Frame", {
		Name = "Content",
		BackgroundTransparency = 1,
		ClipsDescendants = true,
		Size = UDim2.new(1, -Tokens.SidebarWidth, 1, -BodyTop),
		Position = UDim2.new(0, Tokens.SidebarWidth, 0, BodyTop),
		Parent = Body,
	})

	-- Fade cover simulates a group fade without CanvasGroup cost.
	local Cover = Create("Frame", {
		BackgroundColor3 = Tokens.Bg,
		BorderSizePixel = 0,
		Size = UDim2.fromScale(1, 1),
		ZIndex = 50,
		Parent = Body,
	}, { Corner(Tokens.RadiusWindow) })

	-- Toasts: white pills, bottom center (.toast on the site).
	local ToastArea = Create("Frame", {
		Name = "Toasts",
		BackgroundTransparency = 1,
		Size = UDim2.new(0, 420, 0, 200),
		Position = UDim2.new(0.5, 0, 1, -24),
		AnchorPoint = Vector2.new(0.5, 1),
		ZIndex = 200,
		Parent = Gui,
	}, {
		Create("UIListLayout", {
			Padding = UDim.new(0, Tokens.Space2),
			SortOrder = Enum.SortOrder.LayoutOrder,
			HorizontalAlignment = Enum.HorizontalAlignment.Center,
			VerticalAlignment = Enum.VerticalAlignment.Bottom,
		}),
	})
	local ToastScale = Create("UIScale", { Parent = ToastArea })

	Self = setmetatable({
		gui = Gui,
		holder = Holder,
		body = Body,
		content = Content,
		tabs = {},
		current = nil,
		openState = false,
		toggleKey = Options.ToggleKey or Enum.KeyCode.RightControl,
		toasts = {},
		toastOrder = 0,
		userScale = nil,
		openListeners = {},
		toastArea = ToastArea,
		floating = {},
		tagLabel = TagLabel,
		_tabList = TabList,
		_tabGlow = TabGlow,
		_cover = Cover,
		_openScale = OpenScale,
	}, Window)
	self.window = Self

	local function UpdateFooter()
		local KeyName = Self.toggleKey and Self.toggleKey.Name or "—"
		FooterText.Text = "D3F  ·  v" .. VERSION .. "  ·  " .. KeyName
	end
	Self.updateFooter = UpdateFooter
	UpdateFooter()

	-- Fit to screen.
	local function Refit()
		local Camera = workspace.CurrentCamera
		if not Camera then return end
		local View = Camera.ViewportSize
		local Inset = GuiService:GetGuiInset().Y
		local Margin = Tokens.Space4
		local Available = Vector2.new(View.X - Margin * 2, View.Y - Inset - Margin * 2)
		local Auto = Clamp(math.min(Available.X * 0.92 / Width, Available.Y / Height), 0.45, 1.1)
		local Scale = Self.userScale or Auto
		FitScale.Scale = Scale
		ToastScale.Scale = Clamp(Scale, 0.75, 1)
		-- Center in the free area under the top bar until the user drags it.
		if not Self.dragged then
			Holder.Position = UDim2.new(0.5, 0, 0.5, Inset / 2)
		end
	end
	Self.refit = Refit
	Refit()
	local CameraConn
	local function BindCamera()
		if CameraConn then CameraConn:Disconnect() end
		local Camera = workspace.CurrentCamera
		if Camera then
			CameraConn = Track(Camera:GetPropertyChangedSignal("ViewportSize"):Connect(Refit))
		end
	end
	BindCamera()
	Track(workspace:GetPropertyChangedSignal("CurrentCamera"):Connect(function()
		BindCamera()
		Refit()
	end))

	-- Drag by nav bar.
	MakeDraggable(Nav, Holder, { onStart = function() Self.dragged = true end })

	-- Toggle key.
	Track(UserInputService.InputBegan:Connect(function(Input, Processed)
		if Processed or UserInputService:GetFocusedTextBox() then return end
		if Self.toggleKey and Input.KeyCode == Self.toggleKey then
			Self:Toggle()
		end
	end))

	if Options.Launcher ~= false then
		Self:_createLauncher()
	end

	-- Keep the D3F credit alive: re-create if destroyed, re-show if hidden.
	do
		local Alive = true
		OnCleanup(function() Alive = false end)
		task.spawn(function()
			while Alive do
				if not (CreditChip and CreditChip.Parent) then
					BuildCredit()
				elseif not CreditChip.Visible then
					CreditChip.Visible = true
				end
				task.wait(1.5)
			end
		end)
	end

	return Self
end

-- D3F credit is locked; this is kept only for API compatibility.
function Window:SetTag()
end

function Window:Tab(Options)
	Options = Options or {}
	local Index = Options.Order or (#self.tabs + 1)
	local Title = Options.Title or ("Tab " .. Index)

	local Label = Options.Sub and (Options.Sub .. "  |  " .. Title) or Title

	-- Tab button: transparent; the neon pill behind it marks the active one.
	local Button = Create("TextButton", {
		Name = "Tab",
		BackgroundColor3 = Tokens.Hover,
		BackgroundTransparency = 1,
		BorderSizePixel = 0,
		AutoButtonColor = false,
		Text = "",
		Size = UDim2.new(1, 0, 0, Tokens.TabHeight),
		LayoutOrder = Index,
		Parent = self._tabList,
	}, { Corner(Tokens.RadiusButton + 2) })

	local LabelText = Text({
		Text = Label,
		Font = Tokens.FontMedium,
		TextSize = Tokens.TextSmall,
		Color = Tokens.Gray1,
		Truncate = true,
		Size = UDim2.new(1, -Tokens.Space4 * 2, 1, 0),
		Position = UDim2.new(0, Tokens.Space4, 0, 0),
		Parent = Button,
	})

	local Feedback = Interactive(Button, {
		label = LabelText,
		rest = { bgT = 1, text = Tokens.Gray1 },
		hover = { bgT = 0, text = Tokens.White },
		press = { bgT = 0, text = Tokens.White },
	})

	local Page = Create("ScrollingFrame", {
		Name = "Page",
		BackgroundTransparency = 1,
		BorderSizePixel = 0,
		Size = UDim2.fromScale(1, 1),
		CanvasSize = UDim2.new(),
		AutomaticCanvasSize = Enum.AutomaticSize.Y,
		ScrollBarThickness = 2,
		ScrollBarImageColor3 = Tokens.Gray3,
		ScrollingDirection = Enum.ScrollingDirection.Y,
		Visible = false,
		Parent = self.content,
	}, {
		Create("UIListLayout", { Padding = UDim.new(0, Tokens.Space4), SortOrder = Enum.SortOrder.LayoutOrder }),
		Padding(Tokens.Space5, Tokens.Space5, Tokens.Space6, Tokens.Space5),
	})

	-- Page title: "Home  |  الرئيسية" with a hairline under it.
	local Hero = Create("Frame", {
		Name = "Hero",
		BackgroundTransparency = 1,
		Size = UDim2.new(1, 0, 0, Tokens.HeroHeight),
		LayoutOrder = 0,
		Parent = Page,
	})
	local HeroRise = Create("UIPadding", { Parent = Hero })
	local Headline = Text({
		Text = Label,
		Font = Tokens.FontHeavy,
		TextSize = Tokens.TextHero,
		Truncate = true,
		Size = UDim2.new(1, 0, 1, -8),
		Parent = Hero,
	})
	HeadlineGradient(Headline)
	Hairline(Hero, { Position = UDim2.new(0, 0, 1, -1), Color = Tokens.Border2 })

	local Object = setmetatable({
		window = self,
		index = Index,
		button = Button,
		label = LabelText,
		page = Page,
		feedback = Feedback,
		hero = { rise = HeroRise },
		sections = {},
		elements = {},
		sectionOrder = 0,
	}, Tab)

	Button.Activated:Connect(function()
		self:SelectTab(Object)
	end)

	table.insert(self.tabs, Object)
	if not self.current then
		self:SelectTab(Object)
	end
	return Object
end

function Window:SelectTab(Target)
	if self.current == Target then return end
	local Previous = self.current
	self.current = Target

	for _, Item in ipairs(self.tabs) do
		local Active = Item == Target
		Item.feedback.set({
			rest = { bgT = 1, text = Active and Tokens.Pure or Tokens.Gray1 },
			hover = { bgT = Active and 1 or 0, text = Tokens.White },
			press = { bgT = Active and 1 or 0, text = Tokens.White },
		})
		Item.label.Font = Active and Tokens.FontBold or Tokens.FontMedium
	end

	-- Glide the neon pill to the new tab.
	local Glow = self._tabGlow
	local Y = Tokens.Space3 + (Target.index - 1) * (Tokens.TabHeight + 2)
	if not Glow.Visible then
		Glow.Visible = true
		Glow.Position = UDim2.new(0, Tokens.Space3, 0, Y)
	else
		Tween(Glow, Motion.Control + 0.1, { Position = UDim2.new(0, Tokens.Space3, 0, Y) })
	end

	if Previous then Previous.page.Visible = false end
	local Page = Target.page
	Page.Visible = true
	Page.CanvasPosition = Vector2.zero
	Target:_filter("")
	Target:_reveal()
end

function Window:IsOpen()
	return self.openState
end

function Window:OnOpenChanged(Fn)
	table.insert(self.openListeners, Fn)
end

function Window:SetOpen(State)
	State = State == true
	if self.openState == State and self.holder.Visible == State then return end
	self.openState = State
	self.openToken = (self.openToken or 0) + 1
	local Token = self.openToken

	local Holder, Cover, Scale = self.holder, self._cover, self._openScale
	if State then
		Holder.Visible = true
		Scale.Scale = 0.98
		Cover.Visible = true
		Cover.BackgroundTransparency = 0
		Tween(Scale, Motion.Control + 0.1, { Scale = 1 })
		local Tw = Tween(Cover, Motion.Control + 0.1, { BackgroundTransparency = 1 })
		local function Reveal()
			if Token == self.openToken and self.openState then Cover.Visible = false end
		end
		if Tw then Tw.Completed:Once(Reveal) else Reveal() end
		if self.current then self.current:_reveal() end
	else
		Cover.Visible = true
		Tween(Scale, Motion.Control, { Scale = 0.98 }, true)
		local Tw = Tween(Cover, Motion.Control, { BackgroundTransparency = 0 }, true)
		local function Hide()
			if Token == self.openToken and not self.openState then Holder.Visible = false end
		end
		if Tw then Tw.Completed:Once(Hide) else Hide() end
	end

	for _, Fn in ipairs(self.openListeners) do
		Library.SafeCall(Fn, State)
	end
end

function Window:Toggle()
	self:SetOpen(not self.openState)
end

function Window:SetToggleKey(Key)
	self.toggleKey = Key
	self.updateFooter()
end

function Window:SetScale(Scale)
	self.userScale = Scale
	self.refit()
end

---White pill toast with a black ✓ / ! badge.
function Window:Notify(Options)
	Options = Options or {}
	if Library.Muted and not Options.Force then return end
	local Bad = Options.Kind == "error"

	self.toastOrder += 1
	local Toast = Create("Frame", {
		BackgroundColor3 = Tokens.Pure,
		BorderSizePixel = 0,
		Size = UDim2.new(0, 0, 0, 0),
		AutomaticSize = Enum.AutomaticSize.XY,
		LayoutOrder = self.toastOrder,
		ZIndex = 201,
		Parent = self.toastArea,
	}, {
		Corner(10),
		Padding(11, Tokens.Space4, 11, Tokens.Space4),
		Create("UIListLayout", {
			FillDirection = Enum.FillDirection.Horizontal,
			VerticalAlignment = Enum.VerticalAlignment.Center,
			Padding = UDim.new(0, 10),
			SortOrder = Enum.SortOrder.LayoutOrder,
		}),
	})
	local Rise = Create("UIScale", { Scale = 0.96, Parent = Toast })

	local Badge = Create("TextLabel", {
		BackgroundColor3 = Bad and Tokens.Danger or Tokens.Black,
		BorderSizePixel = 0,
		Text = Bad and "!" or "✓",
		Font = Tokens.FontBold,
		TextSize = 11,
		TextColor3 = Tokens.Pure,
		Size = UDim2.fromOffset(16, 16),
		LayoutOrder = 1,
		ZIndex = 202,
		Parent = Toast,
	}, { Corner(UDim.new(1, 0)) })

	local Message = Options.Content or ""
	if Options.Title and Options.Title ~= "" and Options.Title ~= "D3F" then
		Message = Options.Title .. " — " .. Message
	end
	local Label = Text({
		Text = Message,
		Font = Tokens.FontMedium,
		TextSize = Tokens.TextLabel,
		Color = Tokens.Black,
		Size = UDim2.new(0, 0, 0, 18),
		AutomaticSize = Enum.AutomaticSize.X,
		LayoutOrder = 2,
		ZIndex = 202,
		Parent = Toast,
	})

	local Fade = {
		{ Toast, "BackgroundTransparency", 0 },
		{ Badge, "BackgroundTransparency", 0 },
		{ Badge, "TextTransparency", 0 },
		{ Label, "TextTransparency", 0 },
	}
	for _, Item in ipairs(Fade) do Item[1][Item[2]] = 1 end
	for _, Item in ipairs(Fade) do Tween(Item[1], Motion.Control, { [Item[2]] = Item[3] }) end
	Tween(Rise, Motion.Control, { Scale = 1 })

	table.insert(self.toasts, Toast)
	while #self.toasts > Tokens.ToastMax do
		local Oldest = table.remove(self.toasts, 1)
		if Oldest then Oldest:Destroy() end
	end

	task.delay(Options.Duration or 2.2, function()
		if not Toast.Parent then return end
		for _, Item in ipairs(Fade) do Tween(Item[1], Motion.Control, { [Item[2]] = 1 }, true) end
		Tween(Rise, Motion.Control, { Scale = 0.96 }, true)
		task.wait(Library.ReduceMotion and 0 or Motion.Control)
		local Index = table.find(self.toasts, Toast)
		if Index then table.remove(self.toasts, Index) end
		Toast:Destroy()
	end)
	return Toast
end

function Window:Dialog(Options)
	Options = Options or {}
	local Overlay = Create("TextButton", {
		BackgroundColor3 = Tokens.Black,
		BackgroundTransparency = 1,
		BorderSizePixel = 0,
		AutoButtonColor = false,
		Text = "",
		Size = UDim2.fromScale(1, 1),
		ZIndex = 40,
		Parent = self.body,
	})
	Tween(Overlay, Motion.Control, { BackgroundTransparency = 0.3 })

	local Card = Create("Frame", {
		BackgroundColor3 = Tokens.Card,
		BorderSizePixel = 0,
		Size = UDim2.new(0, 330, 0, 0),
		AutomaticSize = Enum.AutomaticSize.Y,
		AnchorPoint = Vector2.new(0.5, 0.5),
		Position = UDim2.fromScale(0.5, 0.5),
		ZIndex = 41,
		Parent = Overlay,
	}, {
		Corner(Tokens.RadiusCard),
		Padding(Tokens.Space5 - 2),
		Create("UIListLayout", { Padding = UDim.new(0, Tokens.Space3), SortOrder = Enum.SortOrder.LayoutOrder }),
	})
	Stroke(Tokens.Border2).Parent = Card
	local CardScale = Create("UIScale", { Scale = 0.98, Parent = Card })
	Tween(CardScale, Motion.Control, { Scale = 1 })

	local TitleLabel = Text({
		Text = Options.Title or "",
		Font = Tokens.FontBold,
		TextSize = Tokens.TextTitle + 1,
		Size = UDim2.new(1, 0, 0, 20),
		ZIndex = 42,
		LayoutOrder = 1,
		Parent = Card,
	})
	Text({
		Text = Options.Content or "",
		Font = Tokens.FontSans,
		TextSize = Tokens.TextLabel - 1,
		Color = Tokens.Gray1,
		Wrapped = true,
		YAlign = Enum.TextYAlignment.Top,
		Size = UDim2.new(1, 0, 0, 0),
		AutomaticSize = Enum.AutomaticSize.Y,
		ZIndex = 42,
		LayoutOrder = 2,
		Parent = Card,
	})

	-- Action grid like .acts: primary spans, secondary beside.
	local Row = Create("Frame", {
		BackgroundTransparency = 1,
		Size = UDim2.new(1, 0, 0, 40),
		LayoutOrder = 3,
		Parent = Card,
	}, {
		Create("UIListLayout", {
			FillDirection = Enum.FillDirection.Horizontal,
			HorizontalAlignment = Enum.HorizontalAlignment.Right,
			Padding = UDim.new(0, Tokens.Space2),
			SortOrder = Enum.SortOrder.LayoutOrder,
		}),
	})

	local function Dismiss()
		Tween(Overlay, Motion.Control, { BackgroundTransparency = 1 }, true)
		Card.Visible = false
		task.delay(Library.ReduceMotion and 0 or Motion.Control, function() Overlay:Destroy() end)
	end

	local Buttons = Options.Buttons or { { Title = "حسناً" } }
	for Index, Spec in ipairs(Buttons) do
		local Button = SiteButton(Row, Spec.Title or "", {
			Primary = Index == 1,
			Size = UDim2.new(0, 0, 1, 0),
			AutomaticSize = Enum.AutomaticSize.X,
			Position = UDim2.new(),
			AnchorPoint = Vector2.new(),
			LayoutOrder = Index == 1 and 2 or 1,
			ZIndex = 42,
		})
		Button.Activated:Connect(function()
			Dismiss()
			Library.SafeCall(Spec.Callback)
		end)
	end
	return { Close = Dismiss, Title = TitleLabel }
end

---On-screen button for touch features (fly up/down, click marker).
function Window:FloatingButton(Options)
	Options = Options or {}
	local Size = Options.Size or 48
	local Button = Create("TextButton", {
		BackgroundColor3 = Tokens.Card,
		BorderSizePixel = 0,
		AutoButtonColor = false,
		Text = Options.Text or "",
		Font = Tokens.FontBold,
		TextSize = Tokens.TextLabel,
		TextColor3 = Tokens.White,
		Size = UDim2.fromOffset(Size, Size),
		Position = Options.Position or UDim2.new(1, -80, 0.5, 0),
		AnchorPoint = Vector2.new(0.5, 0.5),
		Visible = false,
		ZIndex = 90,
		Parent = self.gui,
	}, { Corner(Options.Round and UDim.new(1, 0) or UDim.new(0, Tokens.RadiusCard)) })
	local Outline = Stroke(Tokens.Border2)
	Outline.Parent = Button

	local Drag = Options.Draggable and MakeDraggable(Button, Button) or nil
	local Held = false

	Button.InputBegan:Connect(function(Input)
		if not IsPointer(Input) then return end
		Held = true
		Tween(Button, Motion.Micro, { BackgroundColor3 = Tokens.Hover })
		Tween(Outline, Motion.Micro, { Color = Tokens.BorderHover })
		if not Options.Draggable then Library.SafeCall(Options.OnDown) end
	end)
	Button.InputEnded:Connect(function(Input)
		if not IsPointer(Input) then return end
		Held = false
		Tween(Button, Motion.Micro, { BackgroundColor3 = Tokens.Card })
		Tween(Outline, Motion.Micro, { Color = Tokens.Border2 })
		if not Options.Draggable then Library.SafeCall(Options.OnUp) end
	end)
	Button.Activated:Connect(function()
		if Drag and Drag.moved then return end
		Library.SafeCall(Options.Callback)
	end)

	local Object = { button = Button }
	function Object:SetVisible(V) Button.Visible = V end
	function Object:IsHeld() return Held end
	function Object:Center()
		-- Screen coordinates (top bar included) for VirtualInputManager clicks.
		return Button.AbsolutePosition + Button.AbsoluteSize / 2 + GuiService:GetGuiInset()
	end
	table.insert(self.floating, Object)
	return Object
end

-- Launcher ------------------------------------------------------------------

-- The original D3F launcher look: 48px, white text, rotating neon stroke.
local LAUNCHER_SEQUENCE = ColorSequence.new({
	ColorSequenceKeypoint.new(0, Color3.fromRGB(255, 255, 255)),
	ColorSequenceKeypoint.new(0.25, Color3.fromRGB(180, 180, 180)),
	ColorSequenceKeypoint.new(0.5, Color3.fromRGB(15, 15, 15)),
	ColorSequenceKeypoint.new(0.75, Color3.fromRGB(90, 90, 90)),
	ColorSequenceKeypoint.new(1, Color3.fromRGB(255, 255, 255)),
})

function Window:_createLauncher()
	local Base = Tokens.LauncherSize
	local BezelColor = Color3.fromRGB(13, 13, 15)

	-- Rounded square: black shell, rotating neon ring.
	local Launcher = Create("TextButton", {
		Name = "Launcher",
		BackgroundColor3 = Color3.fromRGB(4, 4, 5),
		BorderSizePixel = 0,
		AutoButtonColor = false,
		Active = true,
		Text = "",
		Size = UDim2.fromOffset(Base, Base),
		Position = UDim2.new(0, 18, 0.5, -Base / 2),
		ZIndex = 100,
		Parent = self.gui,
	}, { Corner(Tokens.RadiusLauncher) })
	local Scale = Create("UIScale", { Parent = Launcher })

	local Neon = Create("UIStroke", {
		Color = Color3.fromRGB(255, 255, 255),
		Thickness = 1.6,
		Transparency = 0,
		ApplyStrokeMode = Enum.ApplyStrokeMode.Border,
		Parent = Launcher,
	})
	local NeonGradient = Create("UIGradient", { Color = LAUNCHER_SEQUENCE, Parent = Neon })
	local Light = Library.AddLight(NeonGradient, Motion.LightSpeed)

	-- Inner bezel inset 3px gives the button depth.
	local Bezel = Create("Frame", {
		BackgroundColor3 = BezelColor,
		BorderSizePixel = 0,
		Size = UDim2.new(1, -6, 1, -6),
		Position = UDim2.fromScale(0.5, 0.5),
		AnchorPoint = Vector2.new(0.5, 0.5),
		ZIndex = 101,
		Parent = Launcher,
	}, { Corner(Tokens.RadiusLauncher - 3) })
	Stroke(Tokens.Border2, 0, 1).Parent = Bezel

	-- Soft sheen on the upper half.
	Create("Frame", {
		BackgroundColor3 = Tokens.Pure,
		BorderSizePixel = 0,
		Size = UDim2.fromScale(1, 0.5),
		ZIndex = 102,
		Parent = Bezel,
	}, {
		Corner(Tokens.RadiusLauncher - 3),
		Create("UIGradient", { Rotation = 90, Transparency = NumberSequence.new(0.92, 1) }),
	})

	Text({
		Text = "D3F",
		Font = Tokens.FontHeavy,
		TextSize = 12,
		Color = Tokens.Pure,
		XAlign = Enum.TextXAlignment.Center,
		Size = UDim2.fromScale(1, 1),
		ZIndex = 103,
		Parent = Bezel,
	})

	local Drag = MakeDraggable(Launcher, Launcher, {
		-- Picked up: grows a little and lights up while it follows the finger.
		onMove = function()
			Tween(Scale, 0.12, { Scale = 1.1 })
			Tween(Bezel, Motion.Control, { BackgroundColor3 = Color3.fromRGB(22, 22, 25) })
			Light.speed = Motion.LightSpeed * 4
		end,
		onEnd = function()
			if Library.ReduceMotion then
				Scale.Scale = 1
			else
				TweenService:Create(Scale, TweenInfo.new(0.4, Enum.EasingStyle.Back, Enum.EasingDirection.Out), { Scale = 1 }):Play()
			end
			Tween(Bezel, Motion.Control, { BackgroundColor3 = BezelColor })
			Light.speed = self.openState and Motion.LightSpeed * 3 or Motion.LightSpeed
			SetFlag("__launcher", { Launcher.Position.X.Offset, Launcher.Position.Y.Offset })
		end,
	})

	-- Press: sink, then spring back.
	Launcher.InputBegan:Connect(function(Input)
		if not IsPointer(Input) then return end
		Tween(Scale, 0.1, { Scale = 0.9 })
		Tween(Bezel, 0.1, { BackgroundColor3 = Color3.fromRGB(26, 26, 29) })
	end)
	Launcher.InputEnded:Connect(function(Input)
		if not IsPointer(Input) or Drag.moved then return end
		if Library.ReduceMotion then
			Scale.Scale = 1
		else
			TweenService:Create(Scale, TweenInfo.new(0.4, Enum.EasingStyle.Back, Enum.EasingDirection.Out), { Scale = 1 }):Play()
		end
		Tween(Bezel, Motion.Control, { BackgroundColor3 = BezelColor })
	end)

	Launcher.Activated:Connect(function()
		if Drag.moved then return end
		self:Toggle()
	end)

	-- Neon spins faster while the window is open.
	self:OnOpenChanged(function(State)
		Light.speed = State and Motion.LightSpeed * 3 or Motion.LightSpeed
	end)

	-- Restore saved position, clamped inside the screen.
	Library.Setters.__launcher = function(Value)
		if type(Value) ~= "table" or not Value[1] then return end
		local Parent = self.gui.AbsoluteSize
		local X = Clamp(tonumber(Value[1]) or 18, 0, math.max(0, Parent.X - Base))
		local Y = Clamp(tonumber(Value[2]) or 0, 0, math.max(0, Parent.Y - Base))
		Launcher.Position = UDim2.fromOffset(X, Y)
		Library.Flags.__launcher = { X, Y }
	end

	self.launcher = Launcher
end

function Window:Destroy()
	Library:Destroy()
end

function Library:Destroy()
	for _, Conn in ipairs(self.Connections) do
		pcall(function() Conn:Disconnect() end)
	end
	table.clear(self.Connections)
	for _, Fn in ipairs(self.Cleanups) do
		pcall(Fn)
	end
	table.clear(self.Cleanups)
	table.clear(self.Lights)
	if GlobalEnv.D3FLibrary == self then GlobalEnv.D3FLibrary = nil end
end

Library.Track = Track
Library.OnCleanup = OnCleanup
Library.Create = Create

return Library
