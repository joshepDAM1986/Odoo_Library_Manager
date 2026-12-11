import logging
from datetime import timedelta
from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

class LibraryMembershipPayment(models.Model):
    _name = 'library.membership.payment'
    _description = 'Library Membership Payment'
    _inherit = ['mail.thread']
    _order = 'period_date desc, id desc'
    name = fields.Char(
        string='Payment Reference', required=True, readonly=True,
        copy=False, default='New', index=True)
    member_id = fields.Many2one(
        'library.member', string='Member', required=True,
        ondelete='restrict', tracking=True, index=True)
    membership_type_id = fields.Many2one(
        'library.membership.type', string='Membership Type',
        ondelete='restrict', readonly=True)
    period_date = fields.Date(
        string='Period', required=True, readonly=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1))
    due_date = fields.Date(
        string='Due Date', required=True, readonly=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1))
    company_id = fields.Many2one(
        'res.company', string='Company',
        default=lambda self: self.env.company, readonly=True)
    currency_id = fields.Many2one(
        'res.currency', string='Currency',
        default=lambda self: self.env.company.currency_id, readonly=True)
    monthly_fee = fields.Monetary(
        string='Monthly Fee', readonly=True, currency_field='currency_id')
    grace_days = fields.Integer(string='Grace Days', readonly=True)
    interest_rate = fields.Float(
        string='Daily Interest (%)', digits=(16, 4), readonly=True)
    counted_until = fields.Date(
        string='Counted Until', readonly=True,
        help='Last day included in the interest calculation.')
    days_late = fields.Integer(
        string='Days Late', compute='_compute_amounts', store=True)
    interest_amount = fields.Monetary(
        string='Interest', compute='_compute_amounts', store=True,
        currency_field='currency_id')
    total_amount = fields.Monetary(
        string='Total', compute='_compute_amounts', store=True,
        currency_field='currency_id')
    state = fields.Selection([
        ('pending', 'Pending'),
        ('paid', 'Paid'),
    ], string='Status', default='pending', tracking=True, index=True)
    payment_date = fields.Date(string='Paid On', readonly=True)
    paid_by = fields.Many2one('res.users', string='Paid By', readonly=True)
    invoice_id = fields.Many2one(
        'account.move', string='Invoice', readonly=True, copy=False,
        ondelete='set null')
    invoice_payment_state = fields.Selection(
        related='invoice_id.payment_state', string='Invoice Payment',
        readonly=True)
    invoice_state = fields.Selection(
        related='invoice_id.state', string='Invoice Status', readonly=True)
    _sql_constraints = [
        ('member_period_unique', 'UNIQUE(member_id, period_date)',
         'Only one membership fee can exist per member and month.'),
    ]

    @api.depends(
        'due_date', 'counted_until', 'monthly_fee', 'interest_rate')

    def _compute_amounts(self):
        """ Calcula los días de retraso y los importes. """
        for payment in self:
            days = 0
            if payment.due_date and payment.counted_until:
                days = max(
                    (payment.counted_until - payment.due_date).days, 0)
            payment.days_late = days
            payment.interest_amount = (
                payment.monthly_fee * payment.interest_rate / 100.0 * days)
            payment.total_amount = (
                payment.monthly_fee + payment.interest_amount)

    @api.model_create_multi

    def create(self, vals_list):
        """ Crea registros aplicando la lógica del modelo. """
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'library.membership.payment')
            if not vals.get('counted_until'):
                vals['counted_until'] = fields.Date.context_today(self)
        return super().create(vals_list)

    def _get_income_account(self):
        """ Obtiene la cuenta de ingresos de membresías. """
        account = self.env.ref(
            'library_manager.account_library_membership',
            raise_if_not_found=False)
        if account:
            return account
        return self.env['account.account'].create({
            'name': 'Library Membership Fees',
            'code': 'LMMEMB',
            'account_type': 'income',
            'company_id': self.company_id.id,
        })

    def _invoice_line_commands(self, account):
        """ Prepara las líneas de factura de la cuota y los intereses. """
        self.ensure_one()
        period = self.period_date.strftime('%Y-%m') if self.period_date else ''
        taxes = self.membership_type_id.tax_id
        lines = [(0, 0, {
            'name': _('Membership fee - %(type)s (%(period)s)') % {
                'type': self.membership_type_id.name or '',
                'period': period,
            },
            'quantity': 1,
            'price_unit': self.monthly_fee,
            'account_id': account.id,
            'tax_ids': [(6, 0, taxes.ids)],
        })]
        if self.interest_amount > 0:
            lines.append((0, 0, {
                'name': _('Late payment interest (%(period)s)') % {
                    'period': period,
                },
                'quantity': 1,
                'price_unit': self.interest_amount,
                'account_id': account.id,
                'tax_ids': [(6, 0, taxes.ids)],
            }))
        return lines

    def _create_invoice(self):
        """ Crea la factura borrador de la cuota si no existe. """
        self.ensure_one()
        if self.invoice_id:
            return self.invoice_id
        if not self.env.user.has_group('account.group_account_invoice'):
            raise UserError(_(
                "You need invoicing rights to create a membership fee invoice."))
        journal = self.env['account.journal'].search([
            ('type', '=', 'sale'),
            ('company_id', '=', self.company_id.id),
        ], limit=1)
        if not journal:
            raise UserError(_(
                "No sales journal is configured for this company."))
        account = self._get_income_account()
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'company_id': self.company_id.id,
            'partner_id': self.member_id.partner_id.id,
            'journal_id': journal.id,
            'invoice_date': fields.Date.context_today(self),
            'invoice_line_ids': self._invoice_line_commands(account),
        })
        self.invoice_id = invoice
        return invoice

    def _send_renewal_email(self):
        """Queue the monthly membership renewal email."""
        template = self.env.ref(
            'library_manager.mail_template_library_membership_renewed',
            raise_if_not_found=False,
        )
        if not template:
            return
        for payment in self:
            if not payment.member_id.email:
                continue
            template.send_mail(
                payment.id,
                force_send=False,
                raise_exception=False,
            )

    def _update_invoice_lines(self):
        """ Mantiene sincronizadas las líneas de la factura borrador. """
        for payment in self:
            invoice = payment.invoice_id
            if not invoice or invoice.state != 'draft':
                continue
            invoice.write({
                'invoice_line_ids': [(5, 0, 0)] + payment._invoice_line_commands(
                    payment._get_income_account()),
            })

    def action_create_invoice(self):
        """ Crea o abre la factura de la cuota. """
        self.ensure_one()
        invoice = self._create_invoice()
        self._update_invoice_lines()
        return {
            'type': 'ir.actions.act_window',
            'name': invoice.name,
            'res_model': 'account.move',
            'res_id': invoice.id,
            'views': [(False, 'form')],
            'view_mode': 'form',
            'target': 'current',
        }

    def _mark_paid(self, payment_date):
        """ Marca la cuota como pagada y reactiva al socio si procede. """
        for payment in self:
            payment.write({
                'state': 'paid',
                'payment_date': payment_date,
                'paid_by': self.env.user.id,
                'counted_until': payment_date,
            })
        self._reactivate_members_if_possible()

    def _has_overdue_payment(self, member):
        """ Comprueba si el socio tiene alguna cuota vencida. """
        today = fields.Date.context_today(self)
        for payment in self.search([
            ('member_id', '=', member.id), ('state', '=', 'pending')]):
            if (payment.due_date and
                    (today - payment.due_date).days > payment.grace_days):
                return True
        return False

    def _reactivate_members_if_possible(self):
        """ Reactiva socios suspendidos por impago sin deudas pendientes. """
        today = fields.Date.context_today(self)
        for member in self.mapped('member_id'):
            if member.state != 'suspended':
                continue
            if member.suspension_reason != 'membership':
                continue
            if self._has_overdue_payment(member):
                continue
            if self.env['library.late.fee'].search_count([
                ('member_id', '=', member.id), ('state', '=', 'unpaid')]):
                continue
            if self.env['library.loan'].search([
                ('member_id', '=', member.id), ('state', '=', 'ongoing'),
                ('due_date', '<', today)], limit=1):
                continue
            member.action_activate()

    @api.model

    def _generate_current_period_payments(self, today):
        """Genera y devuelve las cuotas nuevas del periodo actual."""
        period = today.replace(day=1)
        next_month = (period + timedelta(days=32)).replace(day=1)
        due_date = next_month - timedelta(days=1)
        new_payments = self.browse()
        members = self.env['library.member'].search([
            ('active', '=', True),
            ('membership_type_id', '!=', False),
        ])
        for member in members:
            membership_type = member.membership_type_id
            if membership_type.monthly_fee <= 0:
                continue
            if self.search_count([
                ('member_id', '=', member.id),
                ('period_date', '=', period),
            ]):
                continue
            payment = self.create({
                'member_id': member.id,
                'membership_type_id': membership_type.id,
                'period_date': period,
                'due_date': due_date,
                'monthly_fee': membership_type.monthly_fee,
                'grace_days': membership_type.suspension_grace_days,
                'interest_rate': membership_type.late_interest_rate,
                'counted_until': today,
                'company_id': membership_type.company_id.id,
                'currency_id': membership_type.currency_id.id,
            })
            try:
                payment._create_invoice()
            except UserError as error:
                _logger.warning(
                    'Could not create the invoice for membership payment %s: %s',
                    payment.name, error)
            new_payments |= payment
        return new_payments

    @api.model

    def _update_pending_payments(self, today):
        """ Actualiza intereses y sincroniza facturas de cuotas pendientes. """
        for payment in self.search([('state', '=', 'pending')]):
            if payment.counted_until != today:
                payment.counted_until = today
            if not payment.invoice_id:
                continue
            if payment.invoice_id.payment_state in ('paid', 'in_payment'):
                payment._mark_paid(today)
            else:
                payment._update_invoice_lines()

    @api.model

    def _suspend_unpaid_members(self, today):
        """ Suspende socios con cuotas vencidas fuera del periodo de gracia. """
        for payment in self.search([('state', '=', 'pending')]):
            member = payment.member_id
            if member.state != 'active':
                continue
            if not payment.due_date:
                continue
            if (today - payment.due_date).days <= payment.grace_days:
                continue
            member.action_suspend('membership')
            member.message_post(body=_(
                "Suspended automatically: the membership fee for %(period)s "
                "is overdue (due date %(date)s).") % {
                    'period': payment.period_date.strftime('%Y-%m'),
                    'date': payment.due_date,
                })

    @api.model

    def _cron_process_membership_payments(self):
        """Process membership fees and their related notifications."""
        today = fields.Date.context_today(self)
        new_payments = self._generate_current_period_payments(today)
        new_payments._send_renewal_email()
        self._update_pending_payments(today)
        self._suspend_unpaid_members(today)
