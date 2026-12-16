import datetime
import gzip
import json
import tempfile
from pathlib import Path
from unittest import mock

from django.apps import apps
from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import models
from django.db.models import Field
from django.db.models.fields.reverse_related import ForeignObjectRel
from django.test import SimpleTestCase, TestCase

from tssite import content_export
from tssite.models import Recording, Schedule, SchedulePause, Teacher
from tssite.testing import make_recording

# Fields that could hold a person's contact details
PERSONAL_FIELD_WORDS = ("email", "password", "phone", "token", "secret")

# Content models that may have a field named like the above, with why. Empty:
# adding one here is a decision to publish that field to everyone who can read
# the bucket.
PERSONAL_FIELD_ALLOWLIST: dict[str, str] = {}


def label(model: type[models.Model]) -> str:
    return model._meta.label_lower  # noqa: SLF001  # Django's documented model API


def fields_of(
    model: type[models.Model],
) -> list[Field[object, object] | ForeignObjectRel | GenericForeignKey]:
    return model._meta.get_fields()  # noqa: SLF001  # Django's documented model API


class ExportListTests(SimpleTestCase):
    def test_every_model_is_included_or_excluded_on_purpose(self) -> None:
        installed = {label(m) for m in apps.get_models()}
        listed = set(content_export.CONTENT_MODELS) | set(
            content_export.EXCLUDED_MODELS
        )
        self.assertFalse(
            installed - listed,
            "New model(s) are in neither CONTENT_MODELS nor EXCLUDED_MODELS in "
            "tssite/content_export.py; decide whether they hold user data.",
        )

    def test_no_model_is_both(self) -> None:
        self.assertFalse(
            set(content_export.CONTENT_MODELS) & set(content_export.EXCLUDED_MODELS)
        )

    def test_lists_name_real_models_or_known_absent_ones(self) -> None:
        installed = {label(m) for m in apps.get_models()}
        self.assertLessEqual(set(content_export.CONTENT_MODELS), installed)
        self.assertEqual(
            len(content_export.CONTENT_MODELS), len(set(content_export.CONTENT_MODELS))
        )

    def test_exports_nothing_that_could_hold_a_user(self) -> None:
        included = set(content_export.CONTENT_MODELS)
        user = apps.get_model(settings.AUTH_USER_MODEL)
        for name in included:
            model = apps.get_model(name)
            for field in fields_of(model):
                where = f"{name}.{field.name}"
                if field.is_relation and field.concrete:
                    target = field.related_model
                    assert target is not None
                    assert not isinstance(target, str)
                    self.assertNotEqual(target, user, f"{where} points at a user")
                    self.assertIn(
                        label(target),
                        included,
                        f"{where} points at {label(target)}, which is not exported",
                    )
                if field.concrete and any(
                    word in field.name.lower() for word in PERSONAL_FIELD_WORDS
                ):
                    self.assertIn(where, PERSONAL_FIELD_ALLOWLIST, where)
                if isinstance(field, models.EmailField):
                    self.assertIn(where, PERSONAL_FIELD_ALLOWLIST, where)

    def test_user_tied_models_are_excluded(self) -> None:
        # A model that points at a user (or is one) must be excluded, whoever
        # wrote it. This is the other half of the check above: it catches the
        # model that is wrongly listed under EXCLUDED_MODELS' absence.
        user = apps.get_model(settings.AUTH_USER_MODEL)
        for model in apps.get_models():
            tied = model is user or any(
                f.is_relation and f.concrete and f.related_model is user
                for f in fields_of(model)
            )
            if tied:
                self.assertIn(label(model), content_export.EXCLUDED_MODELS)
                self.assertNotIn(label(model), content_export.CONTENT_MODELS)


class DumpTests(TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        teacher = Teacher.objects.create(
            title="Rabbi", fname="A", lname="B", short_bio="s", long_bio="l"
        )
        make_recording(
            teacher=teacher, date=datetime.datetime(2026, 1, 2, tzinfo=datetime.UTC)
        )
        schedule = Schedule.objects.create(
            name="Pesach", start_date=datetime.date(2026, 4, 1)
        )
        SchedulePause.objects.create(
            schedule=schedule,
            start_date=datetime.date(2026, 4, 5),
            end_date=datetime.date(2026, 4, 6),
        )

    def dump(self) -> tuple[Path, list[dict[str, object]]]:
        path = Path(self.dir.name) / "dump.json.gz"
        call_command("export_content", output=path, stdout=mock.MagicMock())
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return path, json.load(f)

    def test_holds_the_content_and_no_user_data(self) -> None:
        from django.contrib.auth import get_user_model

        get_user_model().objects.create_user("learner", "learner@example.com", "pw")
        _, rows = self.dump()
        models_seen = {str(row["model"]) for row in rows}
        self.assertIn("tssite.recording", models_seen)
        self.assertIn("tssite.schedulepause", models_seen)
        self.assertLessEqual(models_seen, set(content_export.CONTENT_MODELS))
        self.assertNotIn("learner@example.com", json.dumps(rows))

    def test_loads_into_an_empty_database(self) -> None:
        path, rows = self.dump()
        before = {
            name: sorted(apps.get_model(name).objects.values_list("pk", flat=True))
            for name in content_export.CONTENT_MODELS
        }
        # Empty the content tables (children first), as in a fresh database
        for name in reversed(content_export.CONTENT_MODELS):
            apps.get_model(name).objects.all().delete()
        for name in content_export.CONTENT_MODELS:
            self.assertFalse(apps.get_model(name).objects.exists(), name)
        call_command("loaddata", str(path), verbosity=0)
        after = {
            name: sorted(apps.get_model(name).objects.values_list("pk", flat=True))
            for name in content_export.CONTENT_MODELS
        }
        self.assertEqual(before, after)
        self.assertEqual(len(rows), sum(len(pks) for pks in after.values()))
        self.assertTrue(Recording.objects.get().teacher)

    def test_needs_somewhere_to_put_the_file(self) -> None:
        with self.assertRaises(CommandError):
            call_command("export_content")

    def test_upload_puts_a_dated_copy_and_latest_in_the_bucket(self) -> None:
        client = mock.MagicMock()
        with mock.patch("boto3.client", return_value=client):
            call_command("export_content", upload=True, stdout=mock.MagicMock())
        calls = client.upload_file.call_args_list
        keys = [c.args[2] for c in calls]
        self.assertEqual(len(keys), 2)
        self.assertTrue(keys[0].startswith("db-dumps/tanach-study-content-"))
        self.assertEqual(keys[1], "db-dumps/latest.json.gz")
        for c in calls:
            self.assertEqual(c.args[1], "dev.tanachstudy.com")
            self.assertEqual(c.args[3]["ServerSideEncryption"], "AES256")
