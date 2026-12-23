from odoo import fields, models


class EquipEquipment(models.Model):
    _name = "equip.equipment"
    _description = "Equipment"
    _order = "name, id"

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
