"""Format tests: drive a real record reader over a hand-built sample and assert the facts it
emits -- who owes, who is owed, the date, the amount, the parcel. Each reader also has a
swap-the-sides test: exchange the two parties and the debtor/creditor must exchange with them,
so a reader that confused the sides could never pass."""
