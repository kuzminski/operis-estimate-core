from django.urls import path

from estimate import views

urlpatterns = [
    path("", views.estimate_list, name="estimate-list"),
    path("estimates/new/", views.estimate_create, name="estimate-create"),
    path("estimates/<int:estimate_id>/", views.estimate_detail, name="estimate-detail"),
    path("estimates/<int:estimate_id>/correct/", views.estimate_correct, name="estimate-correct"),
    path("estimates/<int:estimate_id>/control.xlsx", views.export_control_xlsx, name="export-control-xlsx"),
    path("estimates/<int:estimate_id>/norma.csv", views.export_norma_candidate, name="export-norma-candidate"),
]
