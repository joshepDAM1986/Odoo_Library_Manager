from odoo import _, api, fields, models
from odoo.exceptions import UserError

DEFAULT_LATE_FEE_PER_DAY = 1.0
DEFAULT_LATE_FEE_MAX_AMOUNT = 0.0
DEFAULT_LATE_FEE_GRACE_DAYS = 0

class LibraryLateFee(models.Model):
    _name = 'library.late.fee'
    _description = 'Library Late Fee'
    _inherit = ['mail.thread']
    _order = 'end_date desc, id desc'
    name = fields.Char(
        string='Fee Reference', required=True, readonly=True,
        copy=False, default='New')
    loan_id = fields.Many2one(
        'library.loan', string='Loan', required=True, readonly=True,
        ondelete='restrict', index=True)
    book_id = fields.Many2one(
        related='loan_id.book_id', string='Book', store=True, readonly=True)
    member_id = fields.Many2one(
        related='loan_id.member_id', string='Member', store=True, readonly=True)
    due_date = fields.Date(
        related='loan_id.due_date', string='Due Date', store=True, readonly=True)
    company_id = fields.Many2one(
        'res.company', string='Company',
        default=lambda self: self.env.company, readonly=True)
    end_date = fields.Date(
        string='Counted Until', readonly=True,
        help='Last day included in the fee. While the loan is ongoing it is '
             'updated daily; once the loan ends it is frozen.')
    grace_days = fields.Integer(string='Fee Grace Days', readonly=True)
    days_late = fields.Integer(
        string='Days Late', compute='_compute_amounts', store=True)
    rate_per_day = fields.Monetary(
        string='Rate per Day', readonly=True, currency_field='currency_id')
    max_amount = fields.Monetary(
        string='Maximum Amount', readonly=True, currency_field='currency_id')
    amount = fields.Monetary(
        string='Amount', compute='_compute_amounts', store=True,
        currency_field='currency_id')
    currency_id = fields.Many2one(
        'res.currency', string='Currency',
        default=lambda self: self.env.company.currency_id, readonly=True)
    state = fields.Selection([
        ('unpaid', 'Unpaid'),
        ('paid', 'Paid'),
    ], string='Status', default='unpaid', tracking=True, index=True)
    payment_date = fields.Date(string='Paid On', readonly=True)
    paid_by = fields.Many2one('res.users', string='Paid By', readonly=True)
    invoice_id = fields.Many2one(
        'account.move', string='Invoice', readonly=True, copy=False,
        ondelete='set null')
    invoice_state = fields.Selection(
        related='invoice_id.payment_state', string='Invoice Payment',
        readonly=True)
    invoice_move_state = fields.Selection(
        related='invoice_id.state', string='Invoice Status', readonly=True)
    _sql_constraints = [
        ('loan_unique', 'UNIQUE(loan_id)', 'Only one late fee per loan.'),
    ]

    @api.model

    def _get_number_setting(self, key, default, cast=float):
        """ Obtiene un ajuste numérico. """
        value = self.env['ir.config_parameter'].sudo().get_param(key, default)
        try:
            return cast(value)
        except (TypeError, ValueError):
            return default

    @api.model

    def _current_settings(self):
        """ Gestiona la configuración actual. """
        return {
            'rate': max(self._get_number_setting(
                'library_manager.late_fee_per_day', DEFAULT_LATE_FEE_PER_DAY), 0),
            'max': max(self._get_number_setting(
                'library_manager.late_fee_max_amount',
                DEFAULT_LATE_FEE_MAX_AMOUNT), 0),
            'grace': max(self._get_number_setting(
                'library_manager.late_fee_grace_days',
                DEFAULT_LATE_FEE_GRACE_DAYS, int), 0),
        }

    @api.depends('due_date', 'end_date', 'grace_days', 'rate_per_day', 'max_amount')

    def _compute_amounts(self):
        """ Calcula los importes. """
        for fee in self:
            days = 0
            if fee.due_date and fee.end_date:
                days = max((fee.end_date - fee.due_date).days - fee.grace_days, 0)
            amount = days * fee.rate_per_day
            if fee.max_amount > 0:
                amount = min(amount, fee.max_amount)
            fee.days_late = days
            fee.amount = amount

    @api.model_create_multi

    def create(self, vals_list):
        """ Crea registros aplicando la lógica del modelo. """
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'library.late.fee')
        return super().create(vals_list)

    def unlink(self):
        """ Impide eliminar multas. """
        raise UserError(_("Late fees cannot be deleted."))

    @api.model

    def _create_for_loan(self, loan, end_date):
        """ Crea la multa para el préstamo. """
        settings = self._current_settings()
        if settings['rate'] <= 0:
            return self.browse()
        return self.create({
            'loan_id': loan.id,
            'end_date': end_date,
            'grace_days': settings['grace'],
            'rate_per_day': settings['rate'],
            'max_amount': settings['max'],
            'currency_id': self.env.company.currency_id.id,
        })

    @api.model

    def _finalize_for_loans(self, loans, end_date=None):
        """ Gestiona las multas al finalizar préstamos. """
        end_date = end_date or fields.Date.context_today(self)
        for loan in loans:
            fee = self.search([('loan_id', '=', loan.id)], limit=1)
            if fee:
                if fee.state == 'unpaid':
                    fee.end_date = end_date
            elif (loan.due_date and end_date > loan.due_date):
                self._create_for_loan(loan, end_date)

    @api.model

    def _cron_update_fees(self):
        """ Ejecuta la tarea programada actualizar multas. """
        today = fields.Date.context_today(self)
        settings = self._current_settings()
        if settings['rate'] <= 0:
            return
        loans = self.env['library.loan'].search([
            ('state', '=', 'ongoing'), ('due_date', '<', today)])
        for loan in loans:
            fee = self.search([('loan_id', '=', loan.id)], limit=1)
            if fee:
                if fee.state == 'unpaid' and fee.end_date != today:
                    fee.end_date = today
            else:
                self._create_for_loan(loan, today)
        returned = self.env['library.loan'].search([
            ('state', '=', 'returned'), ('return_date', '!=', False)])
        for loan in returned:
            if not (loan.due_date and loan.return_date > loan.due_date):
                continue
            fee = self.search([('loan_id', '=', loan.id)], limit=1)
            if fee:
                if fee.state == 'unpaid' and fee.end_date != loan.return_date:
                    fee.end_date = loan.return_date
            else:
                self._create_for_loan(loan, loan.return_date)

    def action_mark_paid(self):
        """ Ejecuta la acción marcar como pagada. """
        for fee in self:
            if fee.state != 'unpaid':
                raise UserError(_("Only unpaid late fees can be paid."))
            fee.write({
                'state': 'paid',
                'payment_date': fields.Date.context_today(self),
                'paid_by': self.env.user.id,
            })
        self._maybe_reactivate_members(self.mapped('member_id'))

    def action_reset_unpaid(self):
        """ Ejecuta la acción restablecer como no pagada. """
        for fee in self:
            if fee.state != 'paid':
                raise UserError(_("Only paid late fees can be reset."))
            if fee.invoice_id and fee.invoice_id.payment_state in (
                    'partial', 'in_payment', 'paid'):
                raise UserError(_(
                    "You cannot mark this late fee as unpaid because its "
                    "invoice already has a registered payment."))
            fee.write({
                'state': 'unpaid',
                'payment_date': False,
                'paid_by': False,
            })

    @api.model

    def _maybe_reactivate_members(self, members):
        """ Ejecuta condicionalmente la reactivación de socios. """
        today = fields.Date.context_today(self)
        for member in members:
            if member.state != 'suspended':
                continue
            if member.suspension_reason not in ('overdue', 'late_fee'):
                continue
            if self.search_count([
                    ('member_id', '=', member.id), ('state', '=', 'unpaid')]):
                continue
            if self.env['library.loan'].search([
                    ('member_id', '=', member.id), ('state', '=', 'ongoing'),
                    ('due_date', '<', today)], limit=1):
                continue
            member.action_activate()

    def _get_income_account(self):
        """ Obtiene la cuenta de ingresos. """
        account = self.env.ref(
            'library_manager.account_library_late_fee',
            raise_if_not_found=False)
        if account:
            return account
        return self.env['account.account'].create({
            'name': 'Library Late Fees',
            'code': 'LMFINE',
            'account_type': 'income',
            'company_id': self.company_id.id,
        })

    def action_create_invoice(self):
        """ Ejecuta la acción crear la factura. """
        self.ensure_one()
        if not self.env.user.has_group('account.group_account_invoice'):
            raise UserError(_(
                "You need invoicing rights to create a late fee invoice."))
        if not self.invoice_id:
            if self.state != 'paid':
                raise UserError(_("Only paid late fees can be invoiced."))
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
                'invoice_line_ids': [(0, 0, {
                    'name': _('Late fee - %(book)s (%(loan)s)') % {
                        'book': self.book_id.name,
                        'loan': self.loan_id.name,
                    },
                    'quantity': self.days_late,
                    'price_unit': self.rate_per_day,
                    'account_id': account.id,
                })],
            })
            self.invoice_id = invoice
        return {
            'type': 'ir.actions.act_window',
            'name': self.invoice_id.name,
            'res_model': 'account.move',
            'res_id': self.invoice_id.id,
            'views': [(False, 'form')],
            'view_mode': 'form',
            'target': 'current',
        }
