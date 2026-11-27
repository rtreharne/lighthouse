from django.contrib import admin
from django.urls import path, re_path

from tool import views

urlpatterns = [
    path("", views.home, name="home"),
    # LTI 1.3
    path("lti/login/", views.lti_login, name="lti_login"),
    path("lti/launch/", views.lti_launch, name="lti_launch"),
    path("lti/jwks/", views.jwks, name="lti_jwks"),
    re_path(r"^lti/register/canvas/?$", views.register_canvas, name="lti_register_canvas"),
    # Staff pages, per Canvas (platform)
    path("p/<int:platform_id>/c/<int:course_id>/", views.course, name="course"),
    path("p/<int:platform_id>/c/<int:course_id>/a/<int:assignment_id>/", views.assignment, name="assignment"),
    path("p/<int:platform_id>/account/<int:account_id>/", views.account, name="account"),
    path("p/<int:platform_id>/settings/", views.settings_view, name="settings"),
    # Connecting to Canvas (OAuth2)
    path("p/<int:platform_id>/connection/", views.connection_status, name="connection_status"),
    path("p/<int:platform_id>/disconnect/", views.disconnect, name="disconnect"),
    path("oauth/start/", views.oauth_start, name="oauth_start"),
    path("oauth/callback/", views.oauth_callback, name="oauth_callback"),
    # Local development only
    path("dev/launch/<str:placement>/", views.dev_launch, name="dev_launch"),
    path("admin/", admin.site.urls),
]
