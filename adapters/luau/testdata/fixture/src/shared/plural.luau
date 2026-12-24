-- Writes a number with its noun.
return function(n: number, noun: string): string
	return `{n} {noun}{if n == 1 then "" else "s"}`
end
