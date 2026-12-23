import logging

from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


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
    state = fields.Selection(
        [("out", "On loan"), ("returned", "Returned")], default="out", required=True
    )
    date_due = fields.Date(string="Due Date")
    reminder_date = fields.Date(string="Reminded On", readonly=True, copy=False)
    deposit_total = fields.Monetary(compute="_compute_deposit_total", store=True)

    @api.depends("line_ids.quantity", "line_ids.unit_deposit")
    def _compute_deposit_total(self):
        for loan in self:
            loan.deposit_total = sum(
                line.quantity * line.unit_deposit for line in loan.line_ids
            )

    def action_send_reminder(self):
        """Queue a reminder email to the borrower of each loan."""
        for loan in self:
            if not loan.partner_id.email:
                raise UserError(self.env._(
                    "%(borrower)s has no email address (loan %(loan)s).",
                    borrower=loan.partner_id.name, loan=loan.name,
                ))
            self.env["mail.mail"].sudo().create({
                "subject": self.env._("Please return the equipment of loan %s", loan.name),
                "body_html": self.env._("The loan %s is overdue.", loan.name),
                "email_to": loan.partner_id.email,
            })
            loan.reminder_date = fields.Date.context_today(loan)

    @api.model
    def _cron_send_reminders(self):
        overdue = self.search([
            ("state", "=", "out"),
            ("date_due", "<", fields.Date.context_today(self)),
            ("reminder_date", "=", False),
        ])
        for loan in overdue:
            try:
                with self.env.cr.savepoint():
                    loan.action_send_reminder()
            except UserError as error:
                _logger.warning("No reminder for loan %s: %s", loan.name, error)


class EquipLoanLine(models.Model):
    _name = "equip.loan.line"
    _description = "Equipment Loan Line"

    loan_id = fields.Many2one("equip.loan", required=True, ondelete="cascade", index=True)
    equipment_id = fields.Many2one("equip.equipment", required=True)
    quantity = fields.Integer(default=1, required=True)
    currency_id = fields.Many2one(related="loan_id.currency_id")
    unit_deposit = fields.Monetary()
    quantity_returned = fields.Integer()
    quantity_out = fields.Integer(readonly=True, help="Updated by the recount of the equipment.")
