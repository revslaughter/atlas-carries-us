--!strict
-- The shapes that every part of the library shares.

-- One book on the shelf.
export type Book = {
	-- The key of the book.
	read id: string,
	title: string,
	tags: { string }, -- Words that readers search for.
}

-- Why the library refuses a loan.
export type Refusal = "missing" | "lent"

export type Labelled = { label: string }

-- A book with a label on its back.
export type LabelledBook = Book & Labelled

return {}
