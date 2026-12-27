from django.contrib.auth.models import User
from django.utils import timezone
from datetime import timedelta
from .models import Book, BorrowRecord

from rest_framework.test import APITestCase
from rest_framework import status

class BookAPITest(APITestCase):

    def setUp(self):
        self.future_due_date = (
            timezone.now().date() + timedelta(days=30)
        ).isoformat()
        self.user = User.objects.create_user(
            username='librarian',
            password='pass12345',
            is_staff=True
        )

        self.client.force_authenticate(user=self.user)

    def make_book(self, **overrides):
        book_data = {
            'title': 'Book',
            'author': 'Author',
            'description': 'Description',
            'price': '10.00',
            'published_date': '2024-01-15',
            'is_available': True,
        }
        book_data.update(overrides)
        return Book.objects.create(**book_data)

    def test_get_books(self):
        res = self.client.get('/api/books/')

        self.assertEqual(
            res.status_code,
            status.HTTP_200_OK
        )

    def test_get_books_with_requested_page_size(self):
        Book.objects.bulk_create([
            Book(
                title=f'Book {index}',
                author='Author',
                description='Description',
                price='10.00',
                published_date='2024-01-15',
                is_available=True,
            )
            for index in range(10)
        ])

        res = self.client.get('/api/books/?size=10')

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data['results']), 10)

    def test_book_filters_search_and_ordering(self):
        self.make_book(title='Zebra', author='Alice', price='15.00')
        self.make_book(
            title='Alpha',
            author='Bob',
            price='25.00',
            is_available=False,
        )

        res = self.client.get('/api/books/?is_available=false&size=10')
        self.assertEqual(len(res.data['results']), 1)
        self.assertEqual(res.data['results'][0]['title'], 'Alpha')

        res = self.client.get('/api/books/?search=Zebra&size=10')
        self.assertEqual(len(res.data['results']), 1)
        self.assertEqual(res.data['results'][0]['title'], 'Zebra')

        res = self.client.get('/api/books/?ordering=title&size=10')
        self.assertEqual(
            [book['title'] for book in res.data['results']],
            ['Alpha', 'Zebra'],
        )

    def test_create_book(self):
        data = {
            'title': 'Python Basics',
            'author': 'John',
            'description': 'Learn Python',
            'price': '450.00',
            'published_date': '2024-01-15',
            'is_available': True
        }

        res = self.client.post(
            '/api/books/',
            data,
            format='json'
        )

        self.assertEqual(
            res.status_code,
            status.HTTP_201_CREATED
        )

    def test_book_price_must_not_be_negative(self):
        data = {
            'title': 'Invalid Book',
            'author': 'Author',
            'description': 'Description',
            'price': '-1.00',
            'published_date': '2024-01-15',
            'is_available': True,
        }

        res = self.client.post('/api/books/', data, format='json')

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('price', res.data['errors'])

    def test_get_single_book(self):
        book = Book.objects.create(
            title='Django Basics',
            author='Rahul',
            description='Learn Django',
            price='300.00',
            published_date='2024-01-15',
            is_available=True
        )

        res = self.client.get(
            f'/api/books/{book.id}/'
        )

        self.assertEqual(
            res.status_code,
            status.HTTP_200_OK
        )

    def test_update_book(self):
        book = self.make_book(title='Original')
        data = {
            'title': 'Updated',
            'author': book.author,
            'description': book.description,
            'price': str(book.price),
            'published_date': '2024-01-15',
            'is_available': book.is_available,
        }

        res = self.client.put(
            f'/api/books/{book.id}/',
            data,
            format='json',
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['title'], 'Updated')

        res = self.client.patch(
            f'/api/books/{book.id}/',
            {'is_available': False},
            format='json',
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(res.data['is_available'])


    def test_delete_book(self):
        book = Book.objects.create(
            title='Java Basics',
            author='Amit',
            description='Learn Java',
            price='500.00',
            published_date='2024-01-15',
            is_available=True
        )

        res = self.client.delete(
            f'/api/books/{book.id}/'
        )

        self.assertEqual(
            res.status_code,
            status.HTTP_204_NO_CONTENT
        )


    def test_normal_user_cannot_create_book(self):
        user = User.objects.create_user(
            username='student',
            password='pass12345'
        )

        self.client.force_authenticate(user=user)

        data = {
            'title': 'C++ Basics',
            'author': 'Amit',
            'description': 'Learn C++',
            'price': '400.00',
            'published_date': '2024-01-15',
            'is_available': True
        }

        res = self.client.post(
            '/api/books/',
            data,
            format='json'
        )

        self.assertEqual(
            res.status_code,
            status.HTTP_403_FORBIDDEN
        )

    def test_borrow_records_are_limited_to_the_authenticated_user(self):
        book = self.make_book()
        own_record = BorrowRecord.objects.create(
            user=self.user,
            book=book,
            due_date=self.future_due_date,
        )
        other_user = User.objects.create_user(username='another')
        BorrowRecord.objects.create(
            user=other_user,
            book=book,
            due_date=self.future_due_date,
        )

        res = self.client.get('/api/borrow/')

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual([record['id'] for record in res.data], [own_record.id])

    def test_create_borrow_record_uses_authenticated_user(self):
        book = self.make_book()

        res = self.client.post(
            '/api/borrow/',
            {'book': book.id, 'due_date': self.future_due_date},
            format='json',
        )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['user'], self.user.id)

    def test_borrow_record_retrieve_update_and_delete(self):
        book = self.make_book()
        record = BorrowRecord.objects.create(
            user=self.user,
            book=book,
            due_date=self.future_due_date,
        )

        res = self.client.get(f'/api/borrow/{record.id}/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        res = self.client.patch(
            f'/api/borrow/{record.id}/',
            {'due_date': (
                timezone.now().date() + timedelta(days=60)
            ).isoformat()},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            res.data['due_date'],
            (timezone.now().date() + timedelta(days=60)).isoformat(),
        )

        res = self.client.delete(f'/api/borrow/{record.id}/')
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)

    def test_borrow_records_require_authentication(self):
        self.client.force_authenticate(user=None)

        res = self.client.get('/api/borrow/')

        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_missing_borrow_record_returns_standard_not_found(self):
        res = self.client.get('/api/borrow/9999/')

        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            res.data,
            {
                'success': False,
                'message': 'Request failed',
                'errors': {'detail': 'Not found.'},
            },
        )
