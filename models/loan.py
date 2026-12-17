from datetime import timedelta
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

DEFAULT_LOAN_DAYS = 14
DEFAULT_GRACE_DAYS = 0
DEFAULT_REMINDER_DAYS = 3
DEFAULT_RENEWAL_DAYS = 7
DEFAULT_MAX_RENEWALS = 2

class LibraryLoan(models.Model):
    _name = 'library.loan'
    _description = 'Library Loan'
    _inherit = ['mail.thread']
    _order = 'loan_date desc, id desc'
    name = fields.Char(
        string='Loan Reference', required=True, readonly=True,
        copy=False, default='New')
    book_id = fields.Many2one(
        'library.book', string='Book', required=True,
        ondelete='restrict', tracking=True, index=True,
        domain=[('state', '=', 'available')])
    member_id = fields.Many2one(
        'library.member', string='Member', required=True,
        ondelete='restrict', tracking=True, index=True)
    loan_date = fields.Date(
        string='Loan Date', required=True,
        default=fields.Date.context_today)
    due_date = fields.Date(
        string='Due Date', required=True,
        default=lambda self: self._default_due_date())
    return_date = fields.Date(string='Return Date', readonly=True, tracking=True)
    overdue_email_sent_at = fields.Datetime(
            string='Overdue Email Sent At',
            readonly=True,
            copy=False,
        )
    reminder_email_sent_at = fields.Datetime(
        string='Reminder Email Sent At',
        readonly=True,
        copy=False,
    )
    renewal_count = fields.Integer(
        string='Renewals', default=0, readonly=True, copy=False,
    )
    late_fee_ids = fields.One2many(
        'library.late.fee', 'loan_id', string='Late Fees')
    late_fee_count = fields.Integer(
        string='Late Fee Count', compute='_compute_late_fee_count')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('ongoing', 'Ongoing'),
        ('returned', 'Returned'),
        ('cancelled', 'Cancelled'),
        ('lost', 'Lost'),
    ], string='Status', default='draft', tracking=True, index=True)
    member_state = fields.Selection(related='member_id.state', string='Member Status')
    member_membership_type_id = fields.Many2one(
        'library.membership.type', related='member_id.membership_type_id',
        string='Member Membership Type')
    days_overdue = fields.Integer(
        string='Days Overdue', compute='_compute_days_overdue')
    calendar_display_name = fields.Char(
        string='Calendar Label', compute='_compute_calendar_display_name')

    @api.depends('name', 'book_id.name', 'member_id.name')
    def _compute_calendar_display_name(self):
        """ Calcula el nombre para calendario. """
        for loan in self:
            loan.calendar_display_name = _('%(book)s (%(member)s)') % {
                'book': loan.book_id.name or '',
                'member': loan.member_id.name or '',
            }

    @api.depends('late_fee_ids')
    def _compute_late_fee_count(self):
        """ Calcula el número de multas. """
        counts = dict(self.env['library.late.fee']._read_group(
            [('loan_id', 'in', self.ids)], ['loan_id'], ['__count']))
        for loan in self:
            loan.late_fee_count = counts.get(loan, 0)

    @api.depends('due_date', 'return_date', 'state')
    def _compute_days_overdue(self):
        """ Calcula los días de retraso. """
        today = fields.Date.context_today(self)
        for loan in self:
            loan.days_overdue = 0
            if not loan.due_date:
                continue
            if loan.state == 'ongoing':
                end_date = today
            elif loan.state == 'returned' and loan.return_date:
                end_date = loan.return_date
            else:
                continue
            loan.days_overdue = max((end_date - loan.due_date).days, 0)

    @api.model
    def _get_int_setting(self, key, default):
        """ Obtiene un ajuste entero. """
        value = self.env['ir.config_parameter'].sudo().get_param(key, default)
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def _default_due_date(self):
        """ Devuelve el valor por defecto de due date. """
        days = self._get_int_setting(
            'library_manager.loan_days', DEFAULT_LOAN_DAYS)
        return fields.Date.context_today(self) + timedelta(days=max(days, 1))

    @api.constrains('loan_date', 'due_date', 'return_date')
    def _check_dates(self):
        """ Valida las fechas. """
        for loan in self:
            if loan.due_date < loan.loan_date:
                raise ValidationError(_(
                    "The due date cannot be earlier than the loan date."
                ))
            if loan.return_date and loan.return_date < loan.loan_date:
                raise ValidationError(_(
                    "The return date cannot be earlier than the loan date."
                ))

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        for loan in self:
            if loan.state != 'draft':
                raise UserError(_(
                    "Only draft loans can be deleted. "
                    "Return or cancel the loan instead."
                ))

    @api.model_create_multi
    def create(self, vals_list):
        """ Crea registros aplicando la lógica del modelo. """
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('library.loan')
        return super().create(vals_list)

    def write(self, vals):
        """ Actualiza registros aplicando la lógica del modelo. """
        if 'due_date' in vals:
            vals = dict(vals,
                        overdue_email_sent_at=False,
                        reminder_email_sent_at=False)
        return super().write(vals)

    def action_confirm(self):
        """ Confirma los préstamos en borrador aplicando los límites del tipo. """
        for loan in self:
            if loan.state != 'draft':
                raise UserError(_("Only draft loans can be confirmed."))
            if not loan.member_id._has_active_membership():
                raise UserError(_(
                    "The member must have an active membership "
                    "to confirm the loan."))
            loan._check_monthly_loan_limit()
            loan._check_ongoing_loan_limit()
            loan.book_id.action_borrow()
            loan.state = 'ongoing'

    def _check_monthly_loan_limit(self):
        """ Valida el límite mensual de préstamos del tipo de socio. """
        self.ensure_one()
        membership_type = self.member_id.membership_type_id
        limit = membership_type.monthly_loan_limit if membership_type else 0
        if limit <= 0:
            return
        today = fields.Date.context_today(self)
        first_day = today.replace(day=1)
        next_month = (first_day + timedelta(days=32)).replace(day=1)
        count = self.search_count([
            ('member_id', '=', self.member_id.id),
            ('state', 'in', ('ongoing', 'returned', 'lost')),
            ('loan_date', '>=', first_day),
            ('loan_date', '<', next_month),
            ('id', '!=', self.id),
        ])
        if count >= limit:
            raise UserError(_(
                "The member has reached the monthly loan limit (%(limit)s) "
                "of their membership type.") % {'limit': limit})

    def _check_ongoing_loan_limit(self):
        """ Valida el límite de préstamos simultáneos del tipo de socio. """
        self.ensure_one()
        membership_type = self.member_id.membership_type_id
        limit = membership_type.max_ongoing_loans if membership_type else 0
        if limit <= 0:
            return
        count = self.search_count([
            ('member_id', '=', self.member_id.id),
            ('state', '=', 'ongoing'),
            ('id', '!=', self.id),
        ])
        if count >= limit:
            raise UserError(_(
                "The member has reached the ongoing loan limit (%(limit)s) "
                "of their membership type.") % {'limit': limit})

    def action_return(self):
        for loan in self:
            if loan.state != 'ongoing':
                raise UserError(_("Only ongoing loans can be returned."))
            loan.book_id.action_return()
            loan.write({
                'state': 'returned',
                'return_date': fields.Date.context_today(self),
            })
            self.env['library.reservation']._notify_first_for_book(loan.book_id)
            self.env['library.late.fee']._finalize_for_loans(
                loan, loan.return_date)

    def action_renew(self):
        for loan in self:
            if loan.state != 'ongoing':
                raise UserError(_("Only ongoing loans can be renewed."))
            if self.env['library.reservation'].search_count([
                ('book_id', '=', loan.book_id.id),
                ('state', 'in', ('pending', 'available')),
            ], limit=1):
                raise UserError(_(
                    "This loan cannot be renewed because there are pending "
                    "reservations for this book."))
            if not loan.member_id._has_active_membership():
                raise UserError(_(
                    "The member must have an active membership "
                    "to renew the loan."))
            max_renewals = max(self._get_int_setting(
                'library_manager.max_renewals', DEFAULT_MAX_RENEWALS), 0)
            if loan.renewal_count >= max_renewals:
                raise UserError(_(
                    "This loan has reached the maximum number of renewals."
                ))
            days = max(self._get_int_setting(
                'library_manager.renewal_days', DEFAULT_RENEWAL_DAYS), 1)
            today = fields.Date.context_today(self)
            base_date = max(loan.due_date or today, today)
            new_due_date = base_date + timedelta(days=days)
            loan.write({
                'due_date': new_due_date,
                'renewal_count': loan.renewal_count + 1,
            })
            loan.message_post(body=_(
                "Loan %(loan)s renewed by %(user)s. New due date: %(date)s.") % {
                    'loan': loan.name,
                    'user': self.env.user.name,
                    'date': new_due_date,
                })

    def action_cancel(self):
        for loan in self:
            if loan.state not in ('draft', 'ongoing'):
                raise UserError(_("Only draft or ongoing loans can be cancelled."))
            if loan.state == 'ongoing' and loan.book_id.state == 'borrowed':
                loan.book_id.action_return()
                self.env['library.reservation']._notify_first_for_book(
                    loan.book_id)
            loan.state = 'cancelled'
            self.env['library.late.fee']._finalize_for_loans(loan)

    def action_view_late_fees(self):
        """ Abre la vista de las multas. """
        self.ensure_one()
        return {
            'name': _('Late Fees'),
            'type': 'ir.actions.act_window',
            'res_model': 'library.late.fee',
            'view_mode': 'tree,form',
            'domain': [('loan_id', '=', self.id)],
            'context': {'default_loan_id': self.id},
        }

    @api.model
    def _cron_send_overdue_emails(self):
        today = fields.Date.context_today(self)
        loans = self.search([
            ('state', '=', 'ongoing'),
            ('due_date', '<', today),
            ('overdue_email_sent_at', '=', False),
        ])
        template = self.env.ref(
            'library_manager.mail_template_library_loan_overdue',
            raise_if_not_found=False,
        )
        if not template:
            return
        for loan in loans:
            if not loan.member_id.email:
                continue
            mail_id = template.send_mail(
                loan.id,
                force_send=False,
                raise_exception=False,
            )
            if mail_id:
                loan.overdue_email_sent_at = fields.Datetime.now()

    @api.model
    def _cron_send_due_soon_emails(self):
        reminder_days = max(self._get_int_setting(
            'library_manager.reminder_days', DEFAULT_REMINDER_DAYS), 0)
        target_date = fields.Date.context_today(self) + timedelta(days=reminder_days)
        loans = self.search([
            ('state', '=', 'ongoing'),
            ('due_date', '=', target_date),
            ('reminder_email_sent_at', '=', False),
        ])
        template = self.env.ref(
            'library_manager.mail_template_library_loan_due_soon',
            raise_if_not_found=False,
        )
        if not template:
            return
        for loan in loans:
            if not loan.member_id.email:
                continue
            mail_id = template.send_mail(
                loan.id,
                force_send=False,
                raise_exception=False,
            )
            if mail_id:
                loan.reminder_email_sent_at = fields.Datetime.now()

    def _suspend_member(self, reason):
        """ Suspende al socio. """
        self.ensure_one()
        member = self.member_id
        if member.state != 'active':
            return False
        member.action_suspend('overdue')
        member.message_post(body=reason)
        return True

    @api.model
    def _cron_suspend_overdue_members(self):
        grace_days = max(self._get_int_setting(
            'library_manager.grace_days', DEFAULT_GRACE_DAYS), 0)
        cutoff = fields.Date.context_today(self) - timedelta(days=grace_days)
        loans = self.search([
            ('state', '=', 'ongoing'),
            ('due_date', '<', cutoff),
            ('member_id.state', '=', 'active'),
        ])
        for loan in loans:
            loan._suspend_member(
                _("Suspended automatically: loan %(loan)s of the book "
                  "'%(book)s' is overdue (due date %(date)s).") % {
                    'loan': loan.name,
                    'book': loan.book_id.name,
                    'date': loan.due_date,
                })
        unpaid_fees = self.env['library.late.fee'].search([
            ('state', '=', 'unpaid'),
            ('amount', '>', 0),
            ('member_id.state', '=', 'active'),
            ('due_date', '<', cutoff),
        ])
        for member in unpaid_fees.mapped('member_id'):
            member.action_suspend('late_fee')