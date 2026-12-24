--!strict
--[=[
	@class Clock

	Tells the day that the library counts with.
]=]
local Clock = {}

--- Returns the number of the day.
--- @return number -- Days since the library opened.
function Clock.today(): number
	return os.time() // 86400
end

return Clock
