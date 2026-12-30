import datetime
import gzip
import importlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import types
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, cast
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
        # Schedules can belong to a learner, so none is exported
        self.assertNotIn("tssite.schedule", models_seen)
        self.assertNotIn("tssite.schedulepause", models_seen)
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


class StateFileTests(SimpleTestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        env = mock.patch.dict(
            "os.environ", {content_export.STATE_DIR_ENV: self.dir.name}
        )
        env.start()
        self.addCleanup(env.stop)
        self.folder = Path(self.dir.name)

    def test_records_a_success_then_keeps_it_through_a_failure(self) -> None:
        content_export.record_result(success=True, started=100, finished=130, size=5)
        state = content_export.read_state(self.folder)
        assert state is not None
        self.assertEqual(
            (state.status, state.last_success, state.duration_seconds, state.bytes),
            ("success", 130, 30, 5),
        )
        content_export.record_result(success=False, started=200, finished=210)
        state = content_export.read_state(self.folder)
        assert state is not None
        self.assertEqual(
            (state.status, state.last_success, state.last_attempt),
            ("failure", 130, 210),
        )

    def test_writes_nothing_without_a_state_directory(self) -> None:
        with mock.patch.dict("os.environ", clear=True):
            content_export.record_result(success=True, started=1, finished=2)
        self.assertFalse((self.folder / content_export.STATE_FILE).exists())

    def test_an_unwritable_directory_does_not_raise(self) -> None:
        with mock.patch.dict(
            "os.environ", {content_export.STATE_DIR_ENV: "/nonexistent/x"}
        ):
            content_export.record_result(success=True, started=1, finished=2)


class ExportStateInCommandTests(TestCase):
    def test_a_failed_upload_is_recorded_and_still_raises(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            client = mock.MagicMock()
            client.upload_file.side_effect = RuntimeError("no network")
            env = {content_export.STATE_DIR_ENV: folder}
            with (
                mock.patch.dict("os.environ", env),
                mock.patch("boto3.client", return_value=client),
                self.assertRaises(RuntimeError),
            ):
                call_command("export_content", upload=True, stdout=mock.MagicMock())
            state = content_export.read_state(Path(folder))
            assert state is not None
            self.assertEqual((state.status, state.last_success), ("failure", None))

    def test_a_good_upload_is_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            env = {content_export.STATE_DIR_ENV: folder}
            with (
                mock.patch.dict("os.environ", env),
                mock.patch("boto3.client", return_value=mock.MagicMock()),
            ):
                call_command("export_content", upload=True, stdout=mock.MagicMock())
            state = content_export.read_state(Path(folder))
            assert state is not None
            self.assertEqual(state.status, "success")
            self.assertIsNotNone(state.last_success)
            self.assertGreater(state.bytes, 0)


class CheckLike(Protocol):
    gauges: dict[str, float]

    def check(self, instance: dict[str, str]) -> None: ...


class AgentCheckTests(SimpleTestCase):
    """The Agent's check, imported from the repository against a stub AgentCheck."""

    def load_check(self) -> Callable[[], CheckLike]:
        class AgentCheck:
            def __init__(self) -> None:
                self.gauges: dict[str, float] = {}

            def gauge(self, name: str, value: float, tags: list[str]) -> None:
                self.gauges[name] = value

        base = types.ModuleType("datadog_checks.base")
        base.AgentCheck = AgentCheck  # type: ignore[attr-defined]  # a stub module
        with mock.patch.dict(
            sys.modules,
            {
                "datadog_checks": types.ModuleType("datadog_checks"),
                "datadog_checks.base": base,
            },
        ):
            sys.modules.pop("tssite.agent_checks.tanach_content_export", None)
            module = importlib.import_module(
                "tssite.agent_checks.tanach_content_export"
            )
        sys.modules.pop("tssite.agent_checks.tanach_content_export", None)
        return cast("Callable[[], CheckLike]", module.TanachContentExportCheck)

    def test_reads_the_file_the_export_writes(self) -> None:
        module_source = Path(
            settings.BASE_DIR, "tssite/agent_checks/tanach_content_export.py"
        ).read_text()
        self.assertIn(f'STATE_FILE = "{content_export.STATE_FILE}"', module_source)
        self.assertIn('STATE_DIR = "/var/lib/tanach-export"', module_source)

    def run_check(self, folder: Path) -> dict[str, float]:
        check = self.load_check()()
        check.check({"state_dir": str(folder)})
        return check.gauges

    def test_reports_the_age_of_the_last_success(self) -> None:
        with (
            tempfile.TemporaryDirectory() as name,
            mock.patch.dict("os.environ", {content_export.STATE_DIR_ENV: name}),
        ):
            now = time.time()
            content_export.record_result(
                success=True, started=now - 2000, finished=now - 1000
            )
            gauges = self.run_check(Path(name))
        self.assertAlmostEqual(
            gauges["tanach_study.content_export.age_seconds"], 1000, delta=5
        )
        self.assertEqual(gauges["tanach_study.content_export.last_status"], 1)

    def test_a_failure_keeps_the_age_of_the_last_success_and_reports_zero(self) -> None:
        with (
            tempfile.TemporaryDirectory() as name,
            mock.patch.dict("os.environ", {content_export.STATE_DIR_ENV: name}),
        ):
            now = time.time()
            content_export.record_result(
                success=True, started=now - 90000, finished=now - 90000
            )
            content_export.record_result(
                success=False, started=now - 5, finished=now - 4
            )
            gauges = self.run_check(Path(name))
        self.assertAlmostEqual(
            gauges["tanach_study.content_export.age_seconds"], 90000, delta=5
        )
        self.assertEqual(gauges["tanach_study.content_export.last_status"], 0)

    def test_before_any_export_the_age_counts_from_the_install_marker(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            marker = Path(name) / "installed"
            marker.touch()
            os.utime(marker, (time.time() - 600, time.time() - 600))
            gauges = self.run_check(Path(name))
        self.assertAlmostEqual(
            gauges["tanach_study.content_export.age_seconds"], 600, delta=5
        )
        self.assertNotIn("tanach_study.content_export.last_status", gauges)

    def test_with_no_state_at_all_it_reports_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            self.assertEqual(self.run_check(Path(name)), {})


class ExportTimerFilesTests(SimpleTestCase):
    """The files tanach-deploy copies out of the image to run the export."""

    FOLDER = Path(settings.BASE_DIR) / "tssite" / "export_timer"

    def test_the_timer_is_outside_six_to_nine_pacific(self) -> None:
        timer = (self.FOLDER / "tanach-export-content.timer").read_text()
        match = re.search(
            r"^OnCalendar=\*-\*-\* (\d\d):\d\d:\d\d UTC$", timer, re.MULTILINE
        )
        assert match is not None
        # 6-9am Pacific is 13:00-18:00 UTC across summer and winter time
        self.assertNotIn(int(match.group(1)), range(13, 18))

    def test_the_service_runs_the_installed_script(self) -> None:
        service = (self.FOLDER / "tanach-export-content.service").read_text()
        self.assertIn("ExecStart=/usr/local/bin/tanach-export-content\n", service)

    def test_the_wrapper_is_valid_shell(self) -> None:
        script = self.FOLDER / "tanach-export-content"
        subprocess.run(["bash", "-n", str(script)], check=True)
