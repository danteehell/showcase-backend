from django.urls import path

from . import profile_views, views


from .ownership import choose

urlpatterns = [
    path("draft/form-token/", views.form_token, name="form_token"),
    path("draft/choose/<int:pk>/", choose, name="choose_draft"),
    path("draft/", views.draft, name="draft"),
    path("draft/details/", views.save_intake, name="save_intake"),
    path("draft/<int:application_id>/cancel/", views.cancel_draft, name="cancel_draft"),
    path("review/", views.review, name="review"),
    path("review/decision/", views.editing_decision, name="editing_decision"),
    path("profiles/", profile_views.profile_catalog, name="profile_catalog"),
    path("profile-matcher/", profile_views.match_profiles, name="profile_matcher"),
    path("profile-matcher/apply/", profile_views.apply_profile_plan, name="apply_profile_plan"),
    path("submit/", profile_views.submit, name="submit"),
]
