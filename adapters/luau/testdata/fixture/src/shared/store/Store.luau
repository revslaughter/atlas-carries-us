--!strict
local Types = require("../Types")

--[=[
	@class Store

	Keeps books in memory. [Library] uses it.

	:::tip Another store
	Give a subclass its own [Store:find].
	:::
]=]
local Store = {}
Store.__index = Store

--[=[
	@within Store
	@interface Options
	.capacity number -- How many books fit.
	.strict boolean -- Whether [Store:add] refuses a second copy.

	Settles how a store behaves.
]=]

--[=[
	@prop books { [string]: Book }
	@within Store
	@readonly
	@private

	The books by their key.
]=]

--[=[
	Makes an empty store.

	@param options Options -- The settings.
	@return Store -- A store without books.
]=]
function Store.new(options)
	local self = setmetatable({}, Store)
	self.books = {} :: { [string]: Types.Book }
	self.options = options
	return self
end

--[=[
	Adds a book.

	```lua
	store:add({ id = "a", title = "A", tags = {} })
	```

	@error "full" -- No room stays for the book.
	@since v0.2.0
	@tag shelf
]=]
function Store:add(book: Types.Book)
	self:check()
	self.books[book.id] = book
end

--[=[
	Finds a book by its key.

	@deprecated v0.3.0 -- Use [Library:borrow].
	@param id string -- The key.
]=]
function Store:find(id: string): Types.Book?
	return self.books[id]
end

function Store:check()
	assert(self.options, "no options")
end

return Store
