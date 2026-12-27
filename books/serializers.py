from rest_framework import serializers
from .models import Book, BorrowRecord
from django.utils import timezone

class BookSerializer(serializers.ModelSerializer):
    class Meta:
        model = Book
        fields = '__all__'
    
    def validate_price(self, value):
        if value < 0:
            raise serializers.ValidationError("Price must be a positive number.")
        return value

class BorrowRecordSerializer(serializers.ModelSerializer):

    class Meta:
        model = BorrowRecord
        fields = '__all__'
        read_only_fields = [
            'id',
            'user',
            'borrow_date',
            'status'
        ]

    def validate_due_date(self, value):
        if value < timezone.now().date():
            raise serializers.ValidationError(
                "Due date cannot be in the past"
            )

        return value
        
    def validate(self, data):
        due = data.get('due_date')

        if due:
            today = timezone.now().date()

            if due <= today:
                raise serializers.ValidationError(
                    "Due date must be after today"
                )

        return data