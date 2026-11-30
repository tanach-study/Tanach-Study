"""People: the teachers and readers who record the classes."""

from django.db import models


class Teacher(models.Model):
    id = models.BigAutoField(primary_key=True)
    title = models.CharField(max_length=20)
    fname = models.CharField(max_length=40)
    mname = models.CharField(max_length=10, default=None, null=True, blank=True)
    lname = models.CharField(max_length=40)
    short_bio = models.CharField(max_length=256)
    long_bio = models.TextField()
    image_url = models.CharField(max_length=1024, null=True, blank=True)
    image = models.FileField(upload_to="uploads/", null=True, blank=True)

    def __str__(self) -> str:
        if self.mname:
            return f"{self.title} {self.fname} {self.mname} {self.lname}"
        return f"{self.title} {self.fname} {self.lname}"

    @property
    def teacher_string(self) -> str:
        string = ""
        if self.mname:
            title = self.title.replace(".", "").lower()
            first = self.fname.lower()
            middle = self.mname.replace(".", "").lower()
            last = self.lname.lower()
            string = f"{title}-{first}-{middle}-{last}"
        else:
            title = self.title.replace(".", "").lower()
            first = self.fname.lower()
            last = self.lname.lower()
            string = f"{title}-{first}-{last}"
        return string
