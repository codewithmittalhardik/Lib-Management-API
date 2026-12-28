import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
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

    def test_normal_user_cannot_update_or_delete_book(self):
        book = self.make_book(title='Protected Book')
        student = User.objects.create_user(
            username='student_readonly',
            password='pass12345',
        )
        self.client.force_authenticate(user=student)

        get_res = self.client.get(f'/api/books/{book.id}/')
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)

        patch_res = self.client.patch(
            f'/api/books/{book.id}/',
            {'title': 'Hacked'},
            format='json',
        )
        self.assertEqual(patch_res.status_code, status.HTTP_403_FORBIDDEN)

        put_res = self.client.put(
            f'/api/books/{book.id}/',
            {
                'title': 'Hacked',
                'author': book.author,
                'description': book.description,
                'price': str(book.price),
                'published_date': '2024-01-15',
                'is_available': True,
            },
            format='json',
        )
        self.assertEqual(put_res.status_code, status.HTTP_403_FORBIDDEN)

        delete_res = self.client.delete(f'/api/books/{book.id}/')
        self.assertEqual(delete_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(Book.objects.filter(id=book.id).exists())

    def test_non_staff_borrow_overrides_due_date_to_10_days(self):
        book1 = self.make_book(title='Book 1')
        book2 = self.make_book(title='Book 2')
        student = User.objects.create_user(
            username='student_borrower',
            password='pass12345',
            is_staff=False,
        )
        self.client.force_authenticate(user=student)

        expected_due_date = (
            timezone.localdate() + timedelta(days=10)
        ).isoformat()

        res_with_custom_due = self.client.post(
            '/api/borrow/',
            {
                'book': book1.id,
                'due_date': (timezone.localdate() + timedelta(days=90)).isoformat(),
            },
            format='json',
        )
        self.assertEqual(res_with_custom_due.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_with_custom_due.data['due_date'], expected_due_date)

        res_without_due = self.client.post(
            '/api/borrow/',
            {'book': book2.id},
            format='json',
        )
        self.assertEqual(res_without_due.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_without_due.data['due_date'], expected_due_date)

    def test_staff_borrow_keeps_provided_due_date(self):
        book = self.make_book(title='Staff Book')
        custom_due = (timezone.localdate() + timedelta(days=45)).isoformat()

        res = self.client.post(
            '/api/borrow/',
            {'book': book.id, 'due_date': custom_due},
            format='json',
        )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['due_date'], custom_due)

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

    def test_book_image_upload_retrieve_replace_and_clear(self):
        temp_media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, temp_media, ignore_errors=True)

        gif_bytes = (
            b'GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00'
            b'\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00'
            b'\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'
        )
        first_image = SimpleUploadedFile(
            'cover1.gif',
            gif_bytes,
            content_type='image/gif',
        )
        second_image = SimpleUploadedFile(
            'cover2.gif',
            gif_bytes,
            content_type='image/gif',
        )

        with override_settings(MEDIA_ROOT=temp_media):
            create_res = self.client.post(
                '/api/books/',
                {
                    'title': 'Illustrated Book',
                    'author': 'Artist',
                    'description': 'Book with image',
                    'price': '29.99',
                    'published_date': '2024-05-01',
                    'is_available': True,
                    'image': first_image,
                },
                format='multipart',
            )
            self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
            self.assertIsNotNone(create_res.data['image'])
            self.assertIn('/media/books/', create_res.data['image'])

            book = Book.objects.get(id=create_res.data['id'])
            first_name = book.image.name
            self.assertTrue(first_name.startswith('books/'))
            self.assertTrue(book.image.storage.exists(first_name))

            list_res = self.client.get('/api/books/')
            self.assertEqual(list_res.status_code, status.HTTP_200_OK)
            self.assertEqual(
                list_res.data['results'][0]['image'],
                create_res.data['image'],
            )

            detail_res = self.client.get(f'/api/books/{book.id}/')
            self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
            self.assertEqual(detail_res.data['image'], create_res.data['image'])

            replace_res = self.client.patch(
                f'/api/books/{book.id}/',
                {'image': second_image},
                format='multipart',
            )
            self.assertEqual(replace_res.status_code, status.HTTP_200_OK)
            book.refresh_from_db()
            second_name = book.image.name
            self.assertNotEqual(second_name, first_name)
            self.assertFalse(book.image.storage.exists(first_name))
            self.assertTrue(book.image.storage.exists(second_name))

            clear_res = self.client.patch(
                f'/api/books/{book.id}/',
                {'image': None},
                format='json',
            )
            self.assertEqual(clear_res.status_code, status.HTTP_200_OK)
            self.assertIsNone(clear_res.data['image'])
            book.refresh_from_db()
            self.assertFalse(book.image)
            self.assertFalse(book.image.storage.exists(second_name))
