from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .late_fee import (
    DEFAULT_LATE_FEE_GRACE_DAYS,
    DEFAULT_LATE_FEE_MAX_AMOUNT,
    DEFAULT_LATE_FEE_PER_DAY,
)
from .loan import (
    DEFAULT_GRACE_DAYS,
    DEFAULT_LOAN_DAYS,
    DEFAULT_MAX_RENEWALS,
    DEFAULT_REMINDER_DAYS,
    DEFAULT_RENEWAL_DAYS,
)


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # Los campos con config_parameter se guardan solos en ir.config_parameter
    # al pulsar Guardar; se mantienen las mismas claves que ya usaba el módulo
    # para no romper instalaciones existentes.
    library_gemini_api_key = fields.Char(
        string='Gemini API Key',
        config_parameter='library_manager.gemini_api_key',
        help='API key created in Google AI Studio. Without a key the AI '
             'category suggestion is disabled and the rest of the module '
             'keeps working.',
    )
    library_gemini_model = fields.Char(
        string='Gemini Model',
        config_parameter='library_manager.gemini_model',
        help='Model used for the AI category suggestion. '
             'The default is gemini-3.5-flash-lite.',
    )
    library_loan_days = fields.Integer(
        string='Default Loan Period (days)',
        default=DEFAULT_LOAN_DAYS,
        config_parameter='library_manager.loan_days',
        help='Days a new loan lasts by default. Loans that already exist '
             'keep their own due date.',
    )
    library_grace_days = fields.Integer(
        string='Grace Period Before Suspension (days)',
        default=DEFAULT_GRACE_DAYS,
        config_parameter='library_manager.grace_days',
        help='Days after the due date before the daily job suspends the '
             'member. Overdue notices are still sent from the due date.',
    )
    library_reminder_days = fields.Integer(
        string='Due Soon Reminder (days before)',
        default=DEFAULT_REMINDER_DAYS,
        config_parameter='library_manager.reminder_days',
        help='Days before the due date when the reminder email is queued. '
             'Use 0 to send it on the due date.',
    )
    library_renewal_days = fields.Integer(
        string='Renewal Period (days)',
        default=DEFAULT_RENEWAL_DAYS,
        config_parameter='library_manager.renewal_days',
        help='Days added to the due date each time a loan is renewed.',
    )
    library_max_renewals = fields.Integer(
        string='Maximum Renewals',
        default=DEFAULT_MAX_RENEWALS,
        config_parameter='library_manager.max_renewals',
        help='How many times the same loan can be renewed. Use 0 to disable renewals.',
    )
    library_late_fee_per_day = fields.Float(
        string='Late Fee per Day',
        default=DEFAULT_LATE_FEE_PER_DAY,
        digits=(16, 2),
        config_parameter='library_manager.late_fee_per_day',
        help='Amount charged for each day of delay. Use 0 to disable late fees.',
    )
    library_late_fee_max_amount = fields.Float(
        string='Maximum Late Fee per Loan',
        default=DEFAULT_LATE_FEE_MAX_AMOUNT,
        digits=(16, 2),
        config_parameter='library_manager.late_fee_max_amount',
        help='Cap per loan. Use 0 for no limit.',
    )
    library_late_fee_grace_days = fields.Integer(
        string='Late Fee Grace Days',
        default=DEFAULT_LATE_FEE_GRACE_DAYS,
        config_parameter='library_manager.late_fee_grace_days',
        help='Days after the due date before the fee starts counting. '
             'Independent from the suspension grace period.',
    )

    @api.constrains(
        'library_loan_days', 'library_grace_days', 'library_reminder_days',
        'library_renewal_days', 'library_max_renewals',
        'library_late_fee_per_day', 'library_late_fee_max_amount',
        'library_late_fee_grace_days',
    )
    def _check_library_settings(self):
        for settings in self:
            if settings.library_loan_days < 1:
                raise ValidationError(
                    _('The loan period must be at least 1 day.'))
            if settings.library_grace_days < 0:
                raise ValidationError(
                    _('The grace period cannot be negative.'))
            if settings.library_reminder_days < 0:
                raise ValidationError(
                    _('The reminder period cannot be negative.'))
            if settings.library_renewal_days < 1:
                raise ValidationError(
                    _('The renewal period must be at least 1 day.'))
            if settings.library_max_renewals < 0:
                raise ValidationError(
                    _('The maximum number of renewals cannot be negative.'))
            if settings.library_late_fee_per_day < 0:
                raise ValidationError(
                    _('The late fee per day cannot be negative.'))
            if settings.library_late_fee_max_amount < 0:
                raise ValidationError(
                    _('The maximum late fee cannot be negative.'))
            if settings.library_late_fee_grace_days < 0:
                raise ValidationError(
                    _('The late fee grace period cannot be negative.'))
