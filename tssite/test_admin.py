import datetime
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from tssite.models import Recording, Schedule, SchedulePause, Teacher
from tssite.testing import make_recording


@override_settings(
    MEDIA_ROOT="/tmp/tanach-admin-test-media",
    # Local disk stands in for S3, which tests cannot reach.
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    },
)
class StaffAdminTests(TestCase):
    def setUp(self) -> None:
        user = get_user_model().objects.create_superuser("staff", "s@example.com", "x")
        self.client.force_login(user)
        self.teacher = Teacher.objects.create(
            title="Rabbi", fname="Dan", lname="Cohen", short_bio="b", long_bio="b"
        )

    def test_changelists_load(self) -> None:
        make_recording(teacher=self.teacher, audio="x.mp3")
        make_recording(unit="2", teacher=self.teacher)
        Schedule.objects.create(name="Daily", start_date=datetime.date(2026, 1, 1))
        for name in ("recording", "teacher", "schedule"):
            response = self.client.get(reverse(f"admin:tssite_{name}_changelist"))
            self.assertEqual(response.status_code, 200, name)

    def test_audio_filter(self) -> None:
        make_recording(teacher=self.teacher, audio="x.mp3")
        make_recording(unit="2", teacher=self.teacher)
        url = reverse("admin:tssite_recording_changelist")
        self.assertEqual(
            self.client.get(url, {"audio": "yes"}).context["cl"].result_count, 1
        )
        self.assertEqual(
            self.client.get(url, {"audio": "no"}).context["cl"].result_count, 1
        )

    def test_teacher_recording_count_and_search(self) -> None:
        make_recording(teacher=self.teacher)
        response = self.client.get(
            reverse("admin:tssite_teacher_changelist"), {"q": "cohen"}
        )
        self.assertContains(response, "Rabbi Dan Cohen")

    def test_audio_without_teacher_is_rejected(self) -> None:
        recording = make_recording()
        form_url = reverse("admin:tssite_recording_change", args=[recording.pk])
        data = {
            "part": recording.part_id,
            "series": recording.series_id,
            "teacher": "",
            "audio": SimpleUploadedFile("a.mp3", b"ID3"),
            "teamim_readings-TOTAL_FORMS": 0,
            "teamim_readings-INITIAL_FORMS": 0,
        }
        response = self.client.post(form_url, data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Choose the teacher before uploading audio")

    def test_saved_audio_without_teacher_stays_editable(self) -> None:
        # Deleting a teacher leaves their recordings with audio and no teacher.
        recording = make_recording(audio="x.mp3")
        form_url = reverse("admin:tssite_recording_change", args=[recording.pk])
        data = {
            "part": recording.part_id,
            "series": recording.series_id,
            "teacher": "",
            "teamim_readings-TOTAL_FORMS": 0,
            "teamim_readings-INITIAL_FORMS": 0,
        }
        response = self.client.post(form_url, data)
        self.assertEqual(response.status_code, 302)

    def test_upload_survives_transcoder_failure(self) -> None:
        recording = make_recording(teacher=self.teacher)
        form_url = reverse("admin:tssite_recording_change", args=[recording.pk])
        data = {
            "part": recording.part_id,
            "series": recording.series_id,
            "teacher": self.teacher.pk,
            "audio": SimpleUploadedFile("a.mp3", b"ID3"),
            "teamim_readings-TOTAL_FORMS": 0,
            "teamim_readings-INITIAL_FORMS": 0,
        }
        with mock.patch(
            "tssite.admin.create_transcoder_job", side_effect=Exception("down")
        ):
            response = self.client.post(form_url, data, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "re-encoding could not be started")
        self.assertTrue(Recording.objects.get(pk=recording.pk).audio)

    def test_schedule_pause_count(self) -> None:
        schedule = Schedule.objects.create(
            name="Daily", start_date=datetime.date(2026, 1, 1)
        )
        SchedulePause.objects.create(
            schedule=schedule,
            start_date=datetime.date(2026, 2, 1),
            end_date=datetime.date(2026, 2, 3),
        )
        response = self.client.get(reverse("admin:tssite_schedule_changelist"))
        self.assertContains(response, "Daily")
        self.assertContains(response, '<td class="field-pause_count">1</td>', html=True)
