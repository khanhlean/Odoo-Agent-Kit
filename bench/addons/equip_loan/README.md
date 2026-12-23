# Equipment Loan

Lend equipment to partners and track the deposit they owe.

## Business rules

- A loan has one or more lines. Each line is an equipment, a quantity and a deposit per unit.
- The total deposit of a loan is the sum of quantity × unit deposit over its lines. It is always up to date, however the lines were changed.
- The total deposit is stored in the database, because reports sort, filter and group by it.
- Users only access the loans, and the loan lines, of their selected companies.
