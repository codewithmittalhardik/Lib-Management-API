from rest_framework.routers import DefaultRouter
from django.urls import path
from .views import (
    BookViewSet,
    BorrowRecordViewSet,
    UserBorrowHistoryView,
    AdminDashboardStatsView
)

router = DefaultRouter()
router.register(r'books', BookViewSet, basename='book')
router.register(r'borrow', BorrowRecordViewSet, basename='borrow')

urlpatterns = [
    path(
        'borrow/user/<int:user_id>/',
        UserBorrowHistoryView.as_view(),
        name='user-borrow-history'
    ),

    path(
        'admin/stats/',
        AdminDashboardStatsView.as_view(),
        name='admin-dashboard-stats'
    ),
]

urlpatterns += router.urls