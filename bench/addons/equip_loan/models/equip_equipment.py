from odoo import fields, models
from odoo.tools import SQL


class EquipEquipment(models.Model):
    _name = "equip.equipment"
    _description = "Equipment"
    _order = "name, id"

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    quantity_out = fields.Integer(string="Units Out", readonly=True, copy=False)
    recount_ids = fields.One2many("equip.recount", "equipment_id", string="Recount History")

    def action_recount(self):
        """Refresh the units out of each loan line, then the total per equipment."""
        lines = self.env["equip.loan.line"].sudo().search([("equipment_id", "in", self.ids)])
        for line in lines:
            line.quantity_out = line.quantity - line.quantity_returned
        lines.flush_recordset(["equipment_id", "quantity_out"])
        self.env.cr.execute(SQL(
            """
            SELECT equipment_id, SUM(quantity_out)
              FROM equip_loan_line
             WHERE equipment_id = ANY(%s)
          GROUP BY equipment_id
            """,
            self.ids,
        ))
        totals = dict(self.env.cr.fetchall())
        for equipment in self:
            equipment.quantity_out = totals.get(equipment.id, 0)
        self.env["equip.recount"].create([
            {"equipment_id": equipment.id, "quantity_out": equipment.quantity_out}
            for equipment in self
        ])


class EquipRecount(models.Model):
    _name = "equip.recount"
    _description = "Equipment Recount"
    _order = "id desc"

    equipment_id = fields.Many2one("equip.equipment", required=True, ondelete="cascade", index=True)
    quantity_out = fields.Integer(string="Units Out", readonly=True)
