{
    "name": "Equipment Loan",
    "summary": "Lend equipment to partners and track deposits",
    "version": "19.0.1.1.0",
    "category": "Inventory",
    "depends": ["mail"],
    "data": [
        "security/ir.model.access.csv",
        "security/ir_rule.xml",
        "data/ir_cron.xml",
        "views/equip_equipment_views.xml",
        "views/equip_loan_views.xml",
    ],
    "installable": True,
    "application": True,
    "license": "LGPL-3",
    "author": "khanhlean",
}
