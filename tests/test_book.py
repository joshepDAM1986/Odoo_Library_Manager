from psycopg2 import IntegrityError
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase
from odoo.tools import mute_logger

class TestBookStates(TransactionCase):
    @classmethod

    def setUpClass(cls):
        """ Ejecuta setUpClass. """
        super().setUpClass()
        cls.Book = cls.env['library.book']

    def test_cannot_borrow_unavailable_book(self):
        """ Ejecuta test cannot borrow unavailable book. """
        book = self.Book.create({'name': 'Test book', 'state': 'borrowed'})
        with self.assertRaises(UserError):
            book.action_borrow()

    def test_borrow_and_return(self):
        """ Ejecuta test borrow and return. """
        book = self.Book.create({'name': 'Test book'})
        self.assertEqual(book.state, 'available')
        book.action_borrow()
        self.assertEqual(book.state, 'borrowed')
        book.action_return()
        self.assertEqual(book.state, 'available')

    def test_cannot_return_available_book(self):
        """ Ejecuta test cannot return available book. """
        book = self.Book.create({'name': 'Test book'})
        with self.assertRaises(UserError):
            book.action_return()

    def test_mark_lost_and_recover(self):
        """ Ejecuta test mark lost and recover. """
        book = self.Book.create({'name': 'Test book'})
        book.action_mark_lost()
        self.assertEqual(book.state, 'lost')
        book.action_recover()
        self.assertEqual(book.state, 'available')

    def test_cannot_mark_lost_twice(self):
        """ Ejecuta test cannot mark lost twice. """
        book = self.Book.create({'name': 'Test book', 'state': 'lost'})
        with self.assertRaises(UserError):
            book.action_mark_lost()

    def test_cannot_recover_available_book(self):
        """ Ejecuta test cannot recover available book. """
        book = self.Book.create({'name': 'Test book'})
        with self.assertRaises(UserError):
            book.action_recover()

    def test_publication_year_in_the_future(self):
        """ Ejecuta test publication year in the future. """
        with self.assertRaises(ValidationError):
            self.Book.create({'name': 'Future book', 'publication_year': 3000})

    def test_publication_year_valid(self):
        """ Ejecuta test publication year valid. """
        book = self.Book.create({'name': 'Old book', 'publication_year': 1605})
        self.assertEqual(book.publication_year, 1605)

    def test_isbn_must_be_unique(self):
        """ Ejecuta test isbn must be unique. """
        self.Book.create({'name': 'Book A', 'isbn': '1234567890'})
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'), self.cr.savepoint():
            self.Book.create({'name': 'Book B', 'isbn': '1234567890'})

    def test_pages_cannot_be_negative(self):
        """ Ejecuta test pages cannot be negative. """
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'), self.cr.savepoint():
            self.Book.create({'name': 'Negative book', 'pages': -5})

    def test_ancient_publication_year_is_accepted(self):
        """ Ejecuta test ancient publication year is accepted. """
        book = self.Book.create({'name': 'Ancient epic', 'publication_year': -800})
        self.assertEqual(book.publication_year, -800)
