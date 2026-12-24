-- Collects lines and prints them together.
local Log = {}

local lines: { string } = {}

function Log.write(line: string)
	table.insert(lines, line)
end

function Log.flush()
	for _, line in lines do
		print(line)
	end
	table.clear(lines)
end

return { write = Log.write, flush = Log.flush }
