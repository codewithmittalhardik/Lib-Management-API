from rest_framework import serializers
from .models import Book, BorrowRecord
from django.utils import timezone

class BookSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(allow_null=True, required=False)

    class Meta:
        model = Book
        fields = '__all__'

    def validate_price(self, value):
        if value < 0:
            raise serializers.ValidationError("Price must be a positive number.")
        return value

    def update(self, instance, validated_data):
        if 'image' in validated_data:
            new_image = validated_data.get('image')
            old_image = instance.image
            if old_image and (new_image is None or new_image != old_image):
                old_image.delete(save=False)

        return super().update(instance, validated_data)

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
        extra_kwargs = {
            'due_date': {
                'required': False,
                'allow_null': True,
            }
        }

    def _is_non_staff_create(self):
        request = self.context.get('request')
        return bool(
            self.instance is None
            and request
            and request.user
            and request.user.is_authenticated
            and not request.user.is_staff
        )

    def validate_due_date(self, value):
        if self._is_non_staff_create():
            return value

        if value is not None and value < timezone.localdate():
            raise serializers.ValidationError(
                "Due date cannot be in the past"
            )

        return value

    def validate(self, data):
        if self._is_non_staff_create():
            return data

        due = data.get('due_date')

        if self.instance is None and not due:
            raise serializers.ValidationError(
                {"due_date": "This field is required."}
            )

        if due is not None:
            today = timezone.localdate()

            if due <= today:
                raise serializers.ValidationError(
                    "Due date must be after today"
                )

        return data