from datetime import timedelta
from odoo import fields
from odoo.tests.common import TransactionCase
from odoo.tools import mute_logger

class TestLoanReport(TransactionCase):
    @classmethod

    def setUpClass(cls):
        """ Ejecuta setUpClass. """
        super().setUpClass()
        cls.Loan = cls.env['library.loan']
        cls.Report = cls.env['library.loan.report']
        cls.today = fields.Date.context_today(cls.Loan)
        cls.author = cls.env['library.author'].create({'name': 'Report Author'})
        Book = cls.env['library.book']
        cls.popular = Book.create({'name': 'Popular', 'author_id': cls.author.id})
        cls.average = Book.create({'name': 'Average', 'author_id': cls.author.id})
        cls.never = Book.create({'name': 'Never borrowed', 'author_id': cls.author.id})
        cls.member = cls.env['library.member'].create({'name': 'Report Member'})

    def _returned_loan(self, book):
        """ Gestiona returned loan. """
        loan = self.Loan.create({'book_id': book.id, 'member_id': self.member.id})
        loan.action_confirm()
        loan.action_return()
        return loan

    def _rows(self, book):
        """ Gestiona rows. """
        self.env.flush_all()
        return self.Report.search([('book_id', '=', book.id)])

    def test_loans_are_counted_per_book(self):
        """ Ejecuta test loans are counted per book. """
        for _i in range(3):
            self._returned_loan(self.popular)
        self._returned_loan(self.average)
        self.assertEqual(sum(self._rows(self.popular).mapped('loan_count')), 3)
        self.assertEqual(sum(self._rows(self.average).mapped('loan_count')), 1)

    def test_book_without_loans_has_one_row_with_zero(self):
        """ Ejecuta test book without loans has one row with zero. """
        rows = self._rows(self.never)
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows.loan_id)
        self.assertEqual(rows.loan_count, 0)

    def test_draft_and_cancelled_loans_are_not_counted(self):
        """ Ejecuta test draft and cancelled loans are not counted. """
        self.Loan.create({'book_id': self.never.id, 'member_id': self.member.id})
        cancelled = self.Loan.create({'book_id': self.never.id, 'member_id': self.member.id})
        cancelled.action_cancel()
        self.assertEqual(sum(self._rows(self.never).mapped('loan_count')), 0)

    def test_most_borrowed_book_has_the_better_rank(self):
        """ Ejecuta test most borrowed book has the better rank. """
        for _i in range(3):
            self._returned_loan(self.popular)
        self._returned_loan(self.average)
        popular = self._rows(self.popular)[0]
        average = self._rows(self.average)[0]
        self.assertLess(popular.book_top_rank, average.book_top_rank)

    def test_overdue_loan_is_flagged(self):
        """ Ejecuta test overdue loan is flagged. """
        loan = self.Loan.create({
            'book_id': self.popular.id,
            'member_id': self.member.id,
            'loan_date': self.today - timedelta(days=20),
            'due_date': self.today - timedelta(days=5),
        })
        loan.action_confirm()
        self.env.flush_all()
        row = self.Report.search([('loan_id', '=', loan.id)])
        self.assertEqual(row.overdue_count, 1)
        self.assertEqual(row.days_late, 5)

    def test_report_is_read_only(self):
        """ Ejecuta test report is read only. """
        with self.assertRaises(Exception), mute_logger('odoo.sql_db'), self.cr.savepoint():
            self.Report.create({'book_id': self.popular.id})

    def test_top_ranks_are_unique_so_top_n_shows_exactly_n(self):
        """ Ejecuta test top ranks are unique so top n shows exactly n. """
        self._returned_loan(self.popular)
        self._returned_loan(self.average)
        self.env.flush_all()
        ranks = set(self.Report.search([]).mapped('book_top_rank'))
        total_books = self.env['library.book'].search_count([])
        self.assertEqual(len(ranks), total_books)

    def test_lost_loans_are_counted_without_growing_late_days(self):
        """ Ejecuta test lost loans are counted without growing late days. """
        loan = self.Loan.create({
            'book_id': self.average.id,
            'member_id': self.member.id,
            'loan_date': self.today - timedelta(days=10),
            'due_date': self.today - timedelta(days=3),
        })
        loan.action_confirm()
        self.average.action_mark_lost()
        rows = self._rows(self.average)
        self.assertEqual(sum(rows.mapped('loan_count')), 1)
        self.assertIn('lost', rows.mapped('loan_state'))
