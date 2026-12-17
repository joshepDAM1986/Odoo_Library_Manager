from datetime import timedelta
from odoo import _, api, fields, models
from .name_initial import INITIAL_SELECTION, name_initial

class LibraryMember(models.Model):
    _name = 'library.member'
    _description = 'Library Member'
    _inherits = {'res.partner': 'partner_id'}
    _inherit = ['mail.thread']
    _order = 'member_number desc'
    partner_id = fields.Many2one(
        'res.partner',
        string='Linked Contact',
        required=True,
        ondelete='restrict',
        index=True,
    )
    member_number = fields.Char(
        string='Member Number',
        readonly=True,
        copy=False,
        index=True,
    )
    join_date = fields.Date(
        string='Join Date',
        default=fields.Date.context_today,
    )
    state = fields.Selection([
        ('active', 'Active'),
        ('suspended', 'Suspended'),
        ('cancelled', 'Cancelled'),
    ], string='Status', default='active', tracking=True)
    suspension_reason = fields.Selection([
        ('overdue', 'Overdue loan'),
        ('late_fee', 'Unpaid late fee'),
        ('membership', 'Unpaid membership fee'),
        ('manual', 'Manual'),
    ], string='Suspension Reason', readonly=True)
    notes = fields.Text(string='Member Notes')
    active = fields.Boolean(default=True)
    name_initial = fields.Selection(
        INITIAL_SELECTION, string='Initial',
        compute='_compute_name_initial', store=True,
        help='First letter of the name, used by the side panel filter.')
    loan_ids = fields.One2many('library.loan', 'member_id', string='Loans')
    loan_count = fields.Integer(string='Loan Count', compute='_compute_loan_count')
    late_fee_ids = fields.One2many(
        'library.late.fee', 'member_id', string='Late Fees')
    late_fee_count = fields.Integer(
        string='Late Fee Count', compute='_compute_late_fee_counts')
    late_fee_unpaid_count = fields.Integer(
        string='Unpaid Late Fee Count', compute='_compute_late_fee_counts')
    late_fee_unpaid_amount = fields.Monetary(
        string='Unpaid Late Fees', compute='_compute_late_fee_counts',
        currency_field='currency_id')
    membership_type_id = fields.Many2one(
        'library.membership.type', string='Membership Type',
        ondelete='restrict', index=True,
        default=lambda self: self.env.ref(
            'library_manager.membership_type_free').id)
    membership_end_date = fields.Date(
        string='Membership End Date', readonly=True, copy=False)
    membership_previous_type_id = fields.Many2one(
        'library.membership.type', string='Previous Membership Type',
        readonly=True, copy=False, ondelete='restrict')
    monthly_loan_limit = fields.Integer(
        string='Monthly Loan Limit',
        related='membership_type_id.monthly_loan_limit', readonly=True)
    max_ongoing_loans = fields.Integer(
        string='Maximum Ongoing Loans',
        related='membership_type_id.max_ongoing_loans', readonly=True)
    monthly_loan_count = fields.Integer(
        string='Loans This Month', compute='_compute_monthly_loan_count')
    ongoing_loan_count = fields.Integer(
        string='Ongoing Loans', compute='_compute_ongoing_loan_count')
    membership_payment_ids = fields.One2many(
        'library.membership.payment', 'member_id', string='Membership Fees')
    membership_payment_count = fields.Integer(
        string='Membership Payment Count',
        compute='_compute_membership_payments')
    membership_unpaid_count = fields.Integer(
        string='Unpaid Membership Payment Count',
        compute='_compute_membership_payments')
    membership_unpaid_amount = fields.Monetary(
        string='Unpaid Membership Fees',
        compute='_compute_membership_payments',
        currency_field='currency_id')
    membership_next_due_date = fields.Date(
        string='Next Membership Due Date',
        compute='_compute_membership_payments')
    currency_id = fields.Many2one(
        'res.currency', related='partner_id.company_id.currency_id',
        string='Currency', readonly=True)
    _sql_constraints = [
        ('member_number_unique', 'UNIQUE(member_number)',
         'The member number must be unique.'),
    ]

    @api.constrains('partner_id')
    def _check_unique_member_vat(self):
        """ Valida la unicidad del NIF del socio. """
        self.mapped('partner_id')._check_library_member_vat_unique()

    @api.depends('partner_id.name')
    def _compute_name_initial(self):
        """ Calcula la inicial del nombre. """
        for member in self:
            member.name_initial = name_initial(member.partner_id.name)

    @api.depends('loan_ids')
    def _compute_loan_count(self):
        """ Calcula el número de préstamos. """
        data = self.env['library.loan']._read_group(
            [('member_id', 'in', self.ids)], ['member_id'], ['__count'])
        counts = {member.id: count for member, count in data}
        for member in self:
            member.loan_count = counts.get(member.id, 0)

    @api.depends('late_fee_ids.state', 'late_fee_ids.amount')
    def _compute_late_fee_counts(self):
        """ Calcula los contadores de multas. """
        unpaid = self.env['library.late.fee']._read_group(
            [('member_id', 'in', self.ids), ('state', '=', 'unpaid')],
            ['member_id'], ['__count'])
        unpaid_counts = {m.id: count for m, count in unpaid}
        totals = self.env['library.late.fee']._read_group(
            [('member_id', 'in', self.ids)], ['member_id'], ['__count'])
        total_counts = {m.id: count for m, count in totals}
        amounts = self.env['library.late.fee']._read_group(
            [('member_id', 'in', self.ids), ('state', '=', 'unpaid')],
            ['member_id'], ['amount:sum'])
        amount_totals = {m.id: amount for m, amount in amounts}
        for member in self:
            member.late_fee_count = total_counts.get(member.id, 0)
            member.late_fee_unpaid_count = unpaid_counts.get(member.id, 0)
            member.late_fee_unpaid_amount = amount_totals.get(member.id, 0.0)

    @api.depends(
        'membership_payment_ids.state', 'membership_payment_ids.total_amount',
        'membership_payment_ids.due_date')

    def _compute_membership_payments(self):
        """ Calcula los contadores de cuotas de membresía. """
        Payment = self.env['library.membership.payment']
        totals = Payment._read_group(
            [('member_id', 'in', self.ids)], ['member_id'], ['__count'])
        total_counts = {member.id: count for member, count in totals}
        unpaid = Payment._read_group(
            [('member_id', 'in', self.ids), ('state', '=', 'pending')],
            ['member_id'], ['__count'])
        unpaid_counts = {member.id: count for member, count in unpaid}
        amounts = Payment._read_group(
            [('member_id', 'in', self.ids), ('state', '=', 'pending')],
            ['member_id'], ['total_amount:sum'])
        amount_totals = {member.id: amount for member, amount in amounts}
        next_due = Payment._read_group(
            [('member_id', 'in', self.ids), ('state', '=', 'pending')],
            ['member_id'], ['due_date:min'])
        next_dates = {member.id: due_date for member, due_date in next_due}
        for member in self:
            member.membership_payment_count = total_counts.get(member.id, 0)
            member.membership_unpaid_count = unpaid_counts.get(member.id, 0)
            member.membership_unpaid_amount = amount_totals.get(member.id, 0.0)
            member.membership_next_due_date = next_dates.get(member.id)

    @api.depends('loan_ids.state', 'loan_ids.loan_date')
    def _compute_monthly_loan_count(self):
        """ Calcula los préstamos del mes natural actual. """
        today = fields.Date.context_today(self)
        first_day = today.replace(day=1)
        next_month = (first_day + timedelta(days=32)).replace(day=1)
        data = self.env['library.loan']._read_group([
            ('member_id', 'in', self.ids),
            ('state', 'in', ('ongoing', 'returned', 'lost')),
            ('loan_date', '>=', first_day),
            ('loan_date', '<', next_month),
        ], ['member_id'], ['__count'])
        counts = {member.id: count for member, count in data}
        for member in self:
            member.monthly_loan_count = counts.get(member.id, 0)

    @api.depends('loan_ids.state')
    def _compute_ongoing_loan_count(self):
        """ Calcula los préstamos actualmente en curso. """
        data = self.env['library.loan']._read_group(
            [('member_id', 'in', self.ids), ('state', '=', 'ongoing')],
            ['member_id'], ['__count'])
        counts = {member.id: count for member, count in data}
        for member in self:
            member.ongoing_loan_count = counts.get(member.id, 0)

    @api.depends('name', 'state')
    @api.depends_context('lang')
    def _compute_display_name(self):
        """ Calcula el nombre a mostrar. """
        for member in self:
            name = member.name or ''
            if member.state == 'suspended':
                name = _("%s (Suspended)", name)
            member.display_name = name

    @api.model_create_multi
    def create(self, vals_list):
        """Create members and apply model defaults."""
        for vals in vals_list:
            if not vals.get('member_number'):
                vals['member_number'] = self.env['ir.sequence'].next_by_code(
                    'library.member')
            if not vals.get('membership_type_id'):
                vals['membership_type_id'] = self.env.ref(
                    'library_manager.membership_type_free').id
        return super().create(vals_list)

    def _send_suspension_email(self):
        """ Envía el correo de suspensión. """
        template = self.env.ref(
            'library_manager.mail_template_library_member_suspended',
            raise_if_not_found=False,
        )
        if not template:
            return
        for member in self:
            if not member.email:
                continue
            template.send_mail(
                member.id,
                force_send=False,
                raise_exception=False,
            )

    def _send_activation_email(self):
        """ Envía el correo de activación. """
        template = self.env.ref(
            'library_manager.mail_template_library_member_activated',
            raise_if_not_found=False,
        )
        if not template:
            return
        for member in self:
            if not member.email:
                continue
            template.send_mail(
                member.id,
                force_send=False,
                raise_exception=False,
            )

    def _has_active_membership(self):
        self.ensure_one()
        return self.state == 'active' and bool(self.membership_type_id)

    def action_suspend(self, reason='manual'):
        to_notify = self.filtered(lambda member: member.state != 'suspended')
        if not to_notify:
            return
        to_notify.write({
            'state': 'suspended',
            'suspension_reason': reason,
        })
        to_notify._send_suspension_email()

    def action_activate(self):
        to_notify = self.filtered(lambda member: member.state == 'suspended')
        if not to_notify:
            return
        to_notify.write({
            'state': 'active',
            'suspension_reason': False,
        })
        to_notify._send_activation_email()

    def _send_membership_cancelled_email(self):
        """Queue the membership cancellation email."""
        template = self.env.ref(
            'library_manager.mail_template_library_membership_cancelled',
            raise_if_not_found=False,
        )
        if not template:
            return
        for member in self:
            if not member.email:
                continue
            template.send_mail(
                member.id,
                force_send=False,
                raise_exception=False,
            )

    def action_cancel_membership(self):
        """Cancel the member's membership and notify them by email."""
        for member in self:
            if not member.membership_type_id:
                continue
            member._send_membership_cancelled_email()
            member.write({
                'state': 'cancelled',
                'suspension_reason': False,
                'membership_previous_type_id': member.membership_type_id.id,
                'membership_type_id': False,
                'membership_end_date': fields.Date.context_today(member),
            })
            member.message_post(body=_(
                "Membership cancelled by %(user)s.") % {
                    'user': self.env.user.name,
                })

    def _send_membership_resubscribed_email(self):
        """Queue the membership re-subscription notice."""
        template = self.env.ref(
            'library_manager.mail_template_library_membership_resubscribed',
            raise_if_not_found=False,
        )
        if not template:
            return
        for member in self:
            if not member.email:
                continue
            template.send_mail(
                member.id,
                force_send=False,
                raise_exception=False,
            )

    def action_renew_membership(self):
        """Restore the member's membership type and notify them by email."""
        free_type = self.env.ref('library_manager.membership_type_free')
        for member in self:
            if member.membership_type_id:
                continue
            membership_type = member.membership_previous_type_id or free_type
            member.write({
                'state': 'active',
                'membership_type_id': membership_type.id,
                'membership_end_date': False,
                'membership_previous_type_id': False,
            })
            member._send_membership_resubscribed_email()
            member.message_post(body=_(
                "Membership renewed by %(user)s: %(type)s.") % {
                    'user': self.env.user.name,
                    'type': membership_type.name,
                })

    def action_view_late_fees(self):
        """ Abre la vista de las multas. """
        self.ensure_one()
        return {
            'name': _('Late Fees'),
            'type': 'ir.actions.act_window',
            'res_model': 'library.late.fee',
            'view_mode': 'tree,form',
            'domain': [('member_id', '=', self.id)],
            'context': {'default_member_id': self.id},
        }

    def action_view_membership_payments(self):
        """ Abre la vista de las cuotas de membresía. """
        self.ensure_one()
        return {
            'name': _('Membership Fees'),
            'type': 'ir.actions.act_window',
            'res_model': 'library.membership.payment',
            'view_mode': 'tree,form',
            'domain': [('member_id', '=', self.id)],
            'context': {'default_member_id': self.id},
        }

    def action_view_loans(self):
        """ Abre la vista de los préstamos. """
        self.ensure_one()
        return {
            'name': _('Loans'),
            'type': 'ir.actions.act_window',
            'res_model': 'library.loan',
            'view_mode': 'tree,form',
            'domain': [('member_id', '=', self.id)],
            'context': {'default_member_id': self.id},
        }
