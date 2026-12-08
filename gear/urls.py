from django.urls import path

from . import views

app_name = "gear"

urlpatterns = [
    path("", views.home, name="home"),
    path("browse/", views.BrowseView.as_view(), name="browse"),
    path("saved/", views.saved_list, name="saved"),
    path("dashboard/", views.dashboard, name="dashboard"),

    path("items/new/", views.item_create, name="item_create"),
    path("items/<slug:slug>/", views.item_detail, name="item_detail"),
    path("items/<slug:slug>/edit/", views.item_edit, name="item_edit"),
    path("items/<slug:slug>/delete/", views.item_delete, name="item_delete"),
    path("items/<slug:slug>/request/", views.request_loan, name="request_loan"),
    path("items/<int:pk>/save/", views.toggle_save, name="toggle_save"),
    path("photos/<int:pk>/", views.image_action, name="image_action"),

    path("loans/<int:pk>/", views.loan_detail, name="loan_detail"),
    path("loans/<int:pk>/message/", views.send_message, name="send_message"),
    path("loans/<int:pk>/review/", views.leave_review, name="leave_review"),
    path("loans/<int:pk>/<str:action>/", views.loan_action, name="loan_action"),
]
