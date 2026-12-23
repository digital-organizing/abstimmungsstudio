from django.urls import path

from . import views

app_name = "abst"

urlpatterns = [
    path("vorlagen/", views.index_view, name="vorlagen"),
    path("wahlen/map/", views.wahlen_map_view, name="wahlen_map"),
    path("evaluation/", views.evaluation_view, name="evaluation"),
    path("manual-entry/", views.manual_entry_view, name="manual_entry"),
    path("waehlerwanderung-info/", views.waehlerwanderung_info_view,
         name="waehlerwanderung_info"),
    path("<int:vorlage_id>/map/", views.vorlage_map_view, name="vorlage_map"),
    path("<int:vorlage_id>/table/", views.vorlage_table_view, name="vorlage_table"),
    path(
        "<int:vorlage_id>/analyse/",
        views.vorlage_scatterplot_view,
        name="vorlage_scatterplot",
    ),
    path(
        "<int:vorlage_id>/correlations/",
        views.vorlage_correlations_view,
        name="vorlage_correlations",
    ),
    path(
        "<int:vorlage_id>/behavior/",
        views.vorlage_behavior_view,
        name="vorlage_behavior",
    ),
    path(
        "<int:vorlage_id>/residuals/",
        views.vorlage_residuals_view,
        name="vorlage_residuals",
    ),
    path(
        "<int:vorlage_id>/compare/<int:other_id>/",
        views.vorlage_compare_view,
        name="vorlage_compare",
    ),
    path("geodata/<int:stand_id>/", views.geodata_view, name="geodata"),
    path("<str:date>/", views.abstimmungstag_view, name="abstimmungstag"),
    path("", views.abstimmungstag_view, name="index"),
]
