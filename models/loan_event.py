from odoo import _, api, fields, models, tools


class LibraryLoanEvent(models.Model):
    """Un registro por fecha relevante de cada préstamo.

    El calendario de ``library.loan`` dibujaba una barra desde la fecha de
    préstamo hasta la de vencimiento. Eso llenaba la pantalla y no distinguía
    fechas concretas. Este modelo expone cada fecha como un evento de un solo
    día: inicio, fin previsto y devolución real (si existe). Es de solo lectura:
    los datos siguen viviendo en ``library.loan``.
    """

    _name = 'library.loan.event'
    _description = 'Loan Calendar Event'
    _auto = False
    _rec_name = 'event_label'
    _order = 'event_date, id'

    loan_id = fields.Many2one('library.loan', string='Loan', readonly=True)
    book_id = fields.Many2one('library.book', string='Book', readonly=True)
    member_id = fields.Many2one('library.member', string='Member', readonly=True)

    event_date = fields.Date(string='Date', readonly=True)
    event_type = fields.Selection([
        ('loan', 'Loan start'),
        ('due', 'Expected end'),
        ('return', 'Actual return'),
    ], string='Event type', readonly=True)
    loan_state = fields.Selection([
        ('draft', 'Draft'),
        ('ongoing', 'Ongoing'),
        ('returned', 'Returned'),
        ('cancelled', 'Cancelled'),
        ('lost', 'Lost'),
    ], string='Loan Status', readonly=True)
    return_date = fields.Date(string='Return Date', readonly=True)
    is_overdue = fields.Boolean(string='Overdue', readonly=True)

    # El titulo del evento reutiliza la etiqueta "libro (socio)" del préstamo.
    event_label = fields.Char(
        string='Calendar Label', compute='_compute_event_label')
    # Índice de color de Odoo: azul inicio, naranja/rojo fin previsto, verde
    # devolución, gris préstamos cancelados o perdidos.
    color_index = fields.Integer(string='Color', compute='_compute_color_index')
    # Los fines previstos sin devolución se marcan como pendientes: se pintan
    # en naranja sólido, frente al verde de los ya completados.
    is_hatched = fields.Boolean(string='Pending', compute='_compute_is_hatched')

    @api.depends('loan_id', 'loan_id.calendar_display_name')
    def _compute_event_label(self):
        for event in self:
            event.event_label = (
                event.loan_id.calendar_display_name or event.loan_id.name or '')

    @api.depends('event_type', 'loan_state', 'is_overdue', 'return_date')
    def _compute_color_index(self):
        for event in self:
            if event.loan_state in ('cancelled', 'lost'):
                event.color_index = 0
            elif event.event_type == 'loan':
                event.color_index = 4
            elif event.event_type == 'due':
                if event.return_date:
                    event.color_index = 10
                elif event.is_overdue:
                    event.color_index = 1
                else:
                    event.color_index = 2
            elif event.event_type == 'return':
                event.color_index = 10
            else:
                event.color_index = 0

    @api.depends('event_type', 'return_date')
    def _compute_is_hatched(self):
        for event in self:
            event.is_hatched = bool(
                event.event_type == 'due' and not event.return_date)

    def action_open_loan(self):
        """Abre el préstamo original desde un evento del calendario."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.loan_id.name,
            'res_model': 'library.loan',
            'res_id': self.loan_id.id,
            'views': [(False, 'form')],
            'view_mode': 'form',
            'target': 'current',
        }

    def _query(self):
        return """
            SELECT
                ROW_NUMBER() OVER (ORDER BY event_date, loan_id, event_type) AS id,
                events.*
            FROM (
                SELECT
                    l.id AS loan_id,
                    l.book_id AS book_id,
                    l.member_id AS member_id,
                    l.loan_date AS event_date,
                    'loan' AS event_type,
                    l.state AS loan_state,
                    l.return_date AS return_date,
                    FALSE AS is_overdue
                FROM library_loan l
                WHERE l.loan_date IS NOT NULL
                UNION ALL
                SELECT
                    l.id AS loan_id,
                    l.book_id AS book_id,
                    l.member_id AS member_id,
                    l.due_date AS event_date,
                    'due' AS event_type,
                    l.state AS loan_state,
                    l.return_date AS return_date,
                    (l.state = 'ongoing' AND l.due_date < CURRENT_DATE)
                FROM library_loan l
                WHERE l.due_date IS NOT NULL
                UNION ALL
                SELECT
                    l.id AS loan_id,
                    l.book_id AS book_id,
                    l.member_id AS member_id,
                    l.return_date AS event_date,
                    'return' AS event_type,
                    l.state AS loan_state,
                    l.return_date AS return_date,
                    FALSE AS is_overdue
                FROM library_loan l
                WHERE l.return_date IS NOT NULL
            ) AS events
        """

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(
            "CREATE OR REPLACE VIEW %s AS (%s)" % (self._table, self._query()))
