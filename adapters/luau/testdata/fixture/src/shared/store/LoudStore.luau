--!strict
-- A store that prints each search.
local Store = require("./Store")

local LoudStore = setmetatable({}, { __index = Store })
LoudStore.__index = LoudStore

-- Prints the key, then finds the book as `Store.find` does.
function LoudStore:find(id: string)
	print(id)
	return Store.find(self, id)
end

return LoudStore
