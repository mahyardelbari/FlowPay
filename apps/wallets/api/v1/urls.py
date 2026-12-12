from django.urls import path

from .views import AdminWalletStatusView, MyWalletView

urlpatterns = [
    path("me/", MyWalletView.as_view(), name="my-wallet"),
    path("admin/<int:wallet_id>/status/", AdminWalletStatusView.as_view(), name="admin-wallet-status",
    ),
]