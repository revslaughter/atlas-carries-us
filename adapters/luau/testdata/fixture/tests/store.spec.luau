-- Tests of the store, in groups.
return function()
	local Store = require("../src/shared/store/Store")

	describe("Store", function()
		it("finds a book", function()
			local store = Store.new({})
			store:add({ id = "a", title = "A", tags = {} })
			expect(store:find("a")).to.be.ok()
		end)
	end)
end
