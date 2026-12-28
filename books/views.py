
from datetime import timedelta

from django.utils import timezone
from django.db import transaction
from django.http import Http404
from django.contrib.auth import get_user_model

from rest_framework import filters, serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet
from rest_framework.permissions import IsAuthenticated, IsAdminUser
from rest_framework.generics import ListAPIView
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

from django_filters.rest_framework import DjangoFilterBackend

from .permission import IsLibrarianOrReadOnly
from .models import Book, BorrowRecord
from .serializers import BookSerializer, BorrowRecordSerializer
from .pagination import BookPagination


User = get_user_model()


class BookViewSet(ModelViewSet):
    queryset = Book.objects.all()
    serializer_class = BookSerializer
    permission_classes = [IsLibrarianOrReadOnly]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    filterset_fields = {
        'is_available': ['exact'],
        'author': ['exact'],
        'price': ['exact', 'gte', 'lte'],
    }

    search_fields = ['title', 'author', 'description']
    ordering_fields = ['title', 'price', 'published_date']
    ordering = ['title']

    pagination_class = BookPagination


class BorrowRecordViewSet(ModelViewSet):
    serializer_class = BorrowRecordSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    http_method_names = [
        'get', 'post', 'patch', 'put', 'delete', 'head', 'options'
    ]

    def get_queryset(self):
        if self.request.user.is_staff:
            return BorrowRecord.objects.all()

        return BorrowRecord.objects.filter(
            user=self.request.user
        )

    def get_object(self):
        try:
            return super().get_object()
        except Http404:
            raise NotFound("Not found.")

    @transaction.atomic
    def perform_create(self, serializer):
        user = self.request.user

        cnt = BorrowRecord.objects.filter(
            user=user,
            status='borrowed'
        ).count()

        if cnt >= 3:
            raise serializers.ValidationError(
                {"error": "You can borrow only 3 books at a time"}
            )

        book = Book.objects.select_for_update().get(
            id=serializer.validated_data['book'].id
        )

        if not book.is_available:
            raise serializers.ValidationError(
                {"error": "Book is not available"}
            )

        book.is_available = False
        book.save()

        if not user.is_staff:
            serializer.save(
                user=user,
                book=book,
                due_date=timezone.localdate() + timedelta(days=10),
            )
        else:
            serializer.save(user=user, book=book)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def return_book(self, request, pk=None):
        record = self.get_object()

        if not request.user.is_staff and record.user != request.user:
            return Response(
                {"error": "You cannot return another user's book"},
                status=status.HTTP_403_FORBIDDEN
            )

        if record.status == 'returned':
            return Response(
                {"error": "Book already returned"},
                status=status.HTTP_400_BAD_REQUEST
            )

        book = Book.objects.select_for_update().get(
            id=record.book_id
        )

        record.status = 'returned'
        record.return_date = timezone.now().date()
        record.save()

        book.is_available = True
        book.save()

        return Response(
            {"message": "Book returned successfully"}
        )


class UserBorrowHistoryView(ListAPIView):
    serializer_class = BorrowRecordSerializer
    permission_classes = [IsAuthenticated, IsAdminUser]

    def get_queryset(self):
        uid = self.kwargs['user_id']

        return BorrowRecord.objects.filter(
            user_id=uid
        ).select_related('user', 'book')


class AdminDashboardStatsView(APIView):
    permission_classes = [IsAuthenticated, IsAdminUser]

    def get(self, request):
        data = {
            "total_users": User.objects.count(),

            "total_books": Book.objects.count(),

            "available_books": Book.objects.filter(
                is_available=True
            ).count(),

            "borrowed_books": BorrowRecord.objects.filter(
                status="borrowed"
            ).count(),

            "returned_books": BorrowRecord.objects.filter(
                status="returned"
            ).count()
        }

        return Response(data)
