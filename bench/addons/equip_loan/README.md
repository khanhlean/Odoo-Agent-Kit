# Equipment Loan

Lend equipment to partners and track the deposit they owe.

## Business rules

- A loan has one or more lines. Each line is an equipment, a quantity and a deposit per unit.
- The total deposit of a loan is the sum of quantity × unit deposit over its lines. It is always up to date, however the lines were changed.
- The total deposit is stored in the database, because reports sort, filter and group by it.
- **Recalculate** on an equipment updates, in one click, how many units are still out (quantity minus returned quantity, over all its loan lines). It adds one line to the recount history.
- A daily job emails the borrower of each overdue loan that is not returned, once per loan. When a borrower has no email address, the loan is noted in the server log with its reference and tried again at the next run. The other borrowers still get their reminder. The **Send Reminder** button shows an error instead.
- Users only access the loans, and the loan lines, of their selected companies.
