from django.apps import AppConfig
from django.db.models.signals import post_migrate


class TssiteConfig(AppConfig):
    name = "tssite"

    def ready(self) -> None:
        post_migrate.connect(_ensure_image_reviewers, sender=self)


def _ensure_image_reviewers(sender: AppConfig, **kwargs: object) -> None:
    """Make sure the "Image reviewers" group exists and can use the picture admin."""
    from django.contrib.auth.management import create_permissions
    from django.contrib.auth.models import Permission

    from tssite.images.api import ensure_reviewers_group

    create_permissions(sender, verbosity=0)
    group = ensure_reviewers_group()
    group.permissions.add(
        *Permission.objects.filter(
            content_type__app_label="tssite",
            codename__in=[
                "view_image",
                "change_image",
                "view_imageuse",
                "change_imageuse",
            ],
        )
    )
