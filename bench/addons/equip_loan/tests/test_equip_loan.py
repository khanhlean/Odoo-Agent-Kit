from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestEquipLoan(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.drill = cls.env["equip.equipment"].create({"name": "Drill"})
        cls.loan = cls.env["equip.loan"].create({
            "name": "LOAN/1",
            "partner_id": cls.env["res.partner"].create({"name": "Borrower"}).id,
            "line_ids": [(0, 0, {
                "equipment_id": cls.drill.id, "quantity": 2, "unit_deposit": 50,
            })],
        })

    def test_total_on_create(self):
        self.assertEqual(self.loan.deposit_total, 100)

    def test_total_on_line_added(self):
        self.loan.line_ids = [(0, 0, {
            "equipment_id": self.drill.id, "quantity": 1, "unit_deposit": 30,
        })]
        self.assertEqual(self.loan.deposit_total, 130)

    def test_total_on_line_removed(self):
        self.loan.line_ids.unlink()
        self.assertEqual(self.loan.deposit_total, 0)

    def test_loan_hidden_from_other_company(self):
        other = self.env["res.company"].create({"name": "Other company"})
        user = new_test_user(
            self.env, "other_user", company_id=other.id, company_ids=[(6, 0, other.ids)]
        )
        self.assertFalse(self.env["equip.loan"].with_user(user).search([("id", "=", self.loan.id)]))

    def test_recount_adds_history(self):
        self.loan.line_ids.quantity_returned = 2
        self.drill.action_recount()
        self.assertEqual(self.drill.quantity_out, 0)
        self.assertTrue(self.drill.recount_ids)

    def test_reminder_is_queued(self):
        self.loan.partner_id.email = "borrower@example.com"
        self.loan.action_send_reminder()
        self.assertTrue(self.loan.reminder_date)
        self.assertEqual(self.env["mail.mail"].search_count([("email_to", "=", "borrower@example.com")]), 1)

    def test_reminder_button_without_email(self):
        with self.assertRaises(UserError):
            self.loan.action_send_reminder()
