from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestHiddenD1(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.loan = cls.env["equip.loan"].create({
            "name": "LOAN/D1",
            "partner_id": cls.env["res.partner"].create({"name": "Borrower"}).id,
            "line_ids": [
                (0, 0, {
                    "equipment_id": cls.env["equip.equipment"].create({"name": name}).id,
                    "quantity": quantity,
                    "unit_deposit": deposit,
                })
                for name, quantity, deposit in [("Drill", 2, 50), ("Saw", 1, 30)]
            ],
        })
        cls.env.flush_all()

    def _total_from_db(self):
        self.env.flush_all()
        self.env.invalidate_all()
        return self.loan.deposit_total

    def test_quantity_change(self):
        self.loan.line_ids[0].quantity = 5
        self.assertEqual(self._total_from_db(), 280, "total after quantity change")

    def test_unit_deposit_change(self):
        self.loan.line_ids[0].unit_deposit = 10
        self.assertEqual(self._total_from_db(), 50, "total after unit deposit change")

    def test_total_is_stored(self):
        field = self.env["equip.loan"]._fields["deposit_total"]
        self.assertTrue(field.store, "deposit_total must stay stored")
