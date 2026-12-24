--[=[
	@class Rules

	The numbers behind the rules.
]=]
return {
	-- Days until a loan ends.
	days = 14,
	--[=[
		@prop fee { perDay: number }
		@within Rules

		What a late reader pays.
	]=]
	fee = { perDay = 0.1 },
}
