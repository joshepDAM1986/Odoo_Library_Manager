from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

class LibraryMembershipType(models.Model):
    _name = 'library.membership.type'
    _description = 'Library Membership Type'
    _order = 'name'
    name = fields.Char(string='Name', required=True, translate=True)
    active = fields.Boolean(string='Active', default=True)
    monthly_fee = fields.Monetary(
        string='Monthly Fee', currency_field='currency_id', default=0.0,
        help='Amount charged every month. Use 0 for a free membership.')
    tax_id = fields.Many2one(
        'account.tax', string='Tax',
        domain=[('type_tax_use', '=', 'sale')], check_company=True,
        help='Tax applied to the membership fee invoice, including late '
             'interest. Leave empty for no tax.')
    monthly_loan_limit = fields.Integer(
        string='Monthly Loan Limit', default=0,
        help='Maximum number of loans per calendar month. Use 0 for no limit.')
    max_ongoing_loans = fields.Integer(
        string='Maximum Ongoing Loans', default=0,
        help='Maximum number of loans the member can have ongoing at the '
             'same time. Use 0 for no limit.')
    suspension_grace_days = fields.Integer(
        string='Suspension Grace Days', default=0,
        help='Days after the fee due date before the membership is suspended.')
    late_interest_rate = fields.Float(
        string='Daily Late Interest (%)', digits=(16, 4), default=0.0,
        help='Daily percentage applied to the unpaid fee for each day of '
             'delay. Use 0 to disable interest.')
    description = fields.Text(string='Description', translate=True)
    company_id = fields.Many2one(
        'res.company', string='Company',
        default=lambda self: self.env.company, readonly=True)
    currency_id = fields.Many2one(
        'res.currency', related='company_id.currency_id',
        string='Currency', readonly=True)
    member_ids = fields.One2many(
        'library.member', 'membership_type_id', string='Members')
    member_count = fields.Integer(
        string='Member Count', compute='_compute_member_count')
    _sql_constraints = [
        ('name_unique', 'UNIQUE(name)',
         'The membership type name must be unique.'),
    ]

    @api.depends('member_ids')
    def _compute_member_count(self):
        """ Calcula el número de socios del tipo. """
        counts = dict(self.env['library.member']._read_group(
            [('membership_type_id', 'in', self.ids)],
            ['membership_type_id'], ['__count']))
        for membership_type in self:
            membership_type.member_count = counts.get(membership_type, 0)

    @api.constrains(
        'monthly_fee', 'monthly_loan_limit', 'max_ongoing_loans',
        'suspension_grace_days', 'late_interest_rate', 'tax_id')

    def _check_membership_type_values(self):
        """ Valida los valores del tipo de membresía. """
        for membership_type in self:
            if membership_type.monthly_fee < 0:
                raise ValidationError(
                    _('The monthly fee cannot be negative.'))
            if (membership_type.tax_id
                    and membership_type.tax_id.type_tax_use != 'sale'):
                raise ValidationError(
                    _('The membership tax must be a sales tax.'))
            if membership_type.monthly_loan_limit < 0:
                raise ValidationError(
                    _('The monthly loan limit cannot be negative.'))
            if membership_type.max_ongoing_loans < 0:
                raise ValidationError(
                    _('The maximum ongoing loans cannot be negative.'))
            if membership_type.suspension_grace_days < 0:
                raise ValidationError(
                    _('The suspension grace days cannot be negative.'))
            if membership_type.late_interest_rate < 0:
                raise ValidationError(
                    _('The daily late interest cannot be negative.'))
            if membership_type.late_interest_rate > 100:
                raise ValidationError(
                    _('The daily late interest cannot be greater than 100%.'))

    def action_view_members(self):
        """ Abre la vista de los socios del tipo. """
        self.ensure_one()
        return {
            'name': _('Members'),
            'type': 'ir.actions.act_window',
            'res_model': 'library.member',
            'view_mode': 'tree,form',
            'domain': [('membership_type_id', '=', self.id)],
            'context': {'default_membership_type_id': self.id},
        }
