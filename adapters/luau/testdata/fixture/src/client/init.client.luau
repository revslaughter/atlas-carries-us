-- Shows what the desk answers.
local ReplicatedStorage = game:GetService("ReplicatedStorage")

local plural = require(ReplicatedStorage.Shared.plural)
local borrow = ReplicatedStorage:WaitForChild("Borrow")

borrow.OnClientEvent:Connect(function(refusal)
	print(refusal or plural(1, "book"))
end)
