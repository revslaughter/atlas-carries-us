-- Tests of the rules, one function per test.
local Library = require("../src/shared/Library")

local function open()
	return Library.new(function() end)
end

return {
	["refuses a missing book"] = function()
		assert(open():borrow("x") == "missing")
	end,
}
