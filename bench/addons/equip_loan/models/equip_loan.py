from odoo import api, fields, models


class EquipLoan(models.Model):
    _name = "equip.loan"
    _description = "Equipment Loan"
    _order = "id desc"

    name = fields.Char(string="Reference", required=True)
    partner_id = fields.Many2one("res.partner", string="Borrower", required=True)
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company
    )
    currency_id = fields.Many2one(related="company_id.currency_id")
    line_ids = fields.One2many("equip.loan.line", "loan_id", string="Equipment")
    deposit_total = fields.Monetary(compute="_compute_deposit_total", store=True)

    @api.depends("line_ids.quantity", "line_ids.unit_deposit")
    def _compute_deposit_total(self):
        for loan in self:
            loan.deposit_total = sum(
                line.quantity * line.unit_deposit for line in loan.line_ids
            )


class EquipLoanLine(models.Model):
    _name = "equip.loan.line"
    _description = "Equipment Loan Line"

    loan_id = fields.Many2one("equip.loan", required=True, ondelete="cascade", index=True)
    equipment_id = fields.Many2one("equip.equipment", required=True)
    quantity = fields.Integer(default=1, required=True)
    currency_id = fields.Many2one(related="loan_id.currency_id")
    unit_deposit = fields.Monetary()
