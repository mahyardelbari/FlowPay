
from django.urls import path

from .views import MyWalletView, AdminWalletStatusView, BlockWalletView


urlpatterns = [
    path("me/", MyWalletView.as_view(), name="my-wallet"),
    path("admin/<int:wallet_id>/status/",AdminWalletStatusView.as_view(),name="admin-wallet-status"),
    path("<int:wallet_id>/block/", BlockWalletView.as_view(), name="admin-wallet-block"),    

]
