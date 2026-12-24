--!strict
-- The lending rules. `Library.borrow` applies them to a store.

local ReplicatedStorage = game:GetService("ReplicatedStorage")

local Clock = require(ReplicatedStorage:WaitForChild("Packages"):WaitForChild("Clock"))
local Promise = require(script.Parent.Promise)
local Rules = require("@shared/data/Rules")
local Store = require(script.Parent.store.Store)
local Types = require(script.Parent:WaitForChild("Types"))

local MAX_LOANS = 3
local opened = 0

--[=[
	@class Library

	Lends books to members.

	@external Promise https://eryn.io/roblox-lua-promise/api/Promise
]=]
local Library = {}
Library.__index = Library

type Data = {
	store: typeof(Store.new()),
	loans: { [string]: number },
	onLend: (book: Types.Book) -> (),
}

-- A library that is open.
export type Library = typeof(setmetatable({} :: Data, Library))

local function due(day: number): number
	return day + Rules.days
end

function Library.new(onLend: (book: Types.Book) -> ()): Library
	local data: Data = { store = Store.new({}), loans = {}, onLend = onLend }
	opened += 1
	return setmetatable(data, Library)
end

--[=[
	Lends a book, unless a rule refuses.

	@server
	@yields
	@return Refusal? -- Nothing when the loan holds.
]=]
function Library.borrow(self: Library, id: string): Types.Refusal?
	local book = self.store:find(id)
	if not book then
		return "missing"
	end
	if self.loans[id] or #self.loans >= MAX_LOANS then
		return "lent"
	end
	self.loans[id] = due(Clock.today())
	self.onLend(book)
	return nil
end

@native
function Library.count(self: Library): number
	local n = 0
	for _ in self.loans do
		n += 1
	end
	return n
end

-- Waits for the store in the background.
function Library.ready(self: Library)
	return Promise.new(function()
		self.store:check()
	end)
end

return table.freeze(Library)
