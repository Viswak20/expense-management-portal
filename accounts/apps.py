from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"

    def ready(self):
        # On sign-in Django saves last_login with user.save() (ORM). Replace it with raw SQL.
        from django.contrib.auth.models import update_last_login
        from django.contrib.auth.signals import user_logged_in

        user_logged_in.disconnect(update_last_login, dispatch_uid="update_last_login")
        user_logged_in.connect(_save_last_login, dispatch_uid="sql_last_login")


def _save_last_login(sender, user, **kwargs):
    from .models import Profile

    Profile.set_last_login(user.pk)
