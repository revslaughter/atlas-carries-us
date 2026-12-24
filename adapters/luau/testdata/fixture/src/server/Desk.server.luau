--!strict
--[=[
	@class Desk
	@server

	The desk: answers each request for a book.

	| Remote | Direction |
	| --- | --- |
	| `Borrow` | Both ways, see [Library.borrow]. |
	| `Count` | Client to server. |
]=]

local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local RunService = game:GetService("RunService")
local ServerScriptService = game:GetService("ServerScriptService")

local Library = require(ReplicatedStorage.Shared.Library)
local Log = require(ServerScriptService.Server.Log)

local function makeRemote(name: string): RemoteEvent
	local remote = Instance.new("RemoteEvent")
	remote.Name = name
	remote.Parent = ReplicatedStorage
	return remote
end

local borrow = makeRemote("Borrow")
local library = Library.new(function(book)
	Log.write(book.title)
end)

local function onBorrow(player: Player, id: string)
	local refusal = library:borrow(id)
	borrow:FireClient(player, refusal)
end
borrow.OnServerEvent:Connect(onBorrow)

ReplicatedStorage.Count.OnServerInvoke = function()
	return library:count()
end

RunService.Heartbeat:Connect(function()
	Log.flush()
end)

for _, player in Players:GetPlayers() do
	task.spawn(onBorrow, player, "welcome")
end
