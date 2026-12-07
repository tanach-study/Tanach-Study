"""Admin for the picture library: the list, the form, and the review queue.

Approving goes through `tssite.images.review`, never through the form: the
review fields are read-only on the form, so a sensitive picture cannot be made
public by editing it (only a member of "Image reviewers" can approve one). Editing
a picture's credit or licence after it was approved sends it back to the queue.
"""

from collections.abc import Callable, Iterable

from django.contrib import admin, messages
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, QuerySet
from django.forms import ModelForm
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import URLPattern, path, reverse
from django.utils.html import format_html
from django.views.decorators.http import require_POST

from tssite.images import review, suggestions
from tssite.images.credit import CreditLine, credit_line
from tssite.images.importer import RIGHTS_FIELDS
from tssite.images.importers import (
    BadSource,
    Fetcher,
    NotFree,
    UrlFetcher,
    import_from_url,
)
from tssite.images.models import Image, ImageSuggestion, ImageUse, Place, PlaceMention
from tssite.images.storage import default_store, image_url


def _staff_user(request: HttpRequest) -> User:
    user = request.user
    if not isinstance(user, User) or not user.is_active or not user.is_staff:
        raise PermissionDenied
    return user


class QueueItem:
    """One card in the review queue."""

    image: Image
    url: str
    credit: CreditLine
    uses: list[ImageUse]
    can_approve: bool

    def __init__(self, image: Image, user: User) -> None:
        self.image = image
        self.url = image_url(image.cdn_key)
        self.credit = credit_line(image)
        self.uses = sorted(
            image.uses.all(), key=lambda u: (u.chapter, u.sort, u.verse_start)
        )
        self.can_approve = review.can_approve(user, image)


class ImageUseInline(admin.TabularInline[ImageUse, Image]):
    model = ImageUse
    extra = 0
    raw_id_fields = ["book"]
    fields = [
        "book",
        "chapter",
        "verse_start",
        "verse_end",
        "word",
        "caption_en",
        "caption_he",
        "sort",
        "status",
    ]


@admin.register(Image)
class ImageAdmin(admin.ModelAdmin[Image]):
    change_list_template = "admin/tssite/image/change_list.html"
    # What reads the source's web page (replaced in tests; the real one is the network)
    fetcher: Callable[[], Fetcher] = UrlFetcher
    list_display = [
        "preview",
        "__str__",
        "kind",
        "licence",
        "flag",
        "review_status",
        "use_count",
    ]
    list_display_links = ["preview", "__str__"]
    list_filter = ["review_status", "sensitive", "kind", "licence"]
    search_fields = ["ref", "title_en", "title_he", "author", "rav_flag_type"]
    inlines = [ImageUseInline]
    actions = ["approve_selected", "reject_selected", "send_back_to_pending"]
    readonly_fields = [
        "preview",
        "review_status",
        "reviewed_by",
        "reviewed_at",
        "created_at",
    ]
    fieldsets = [
        (
            "Picture",
            {
                "fields": [
                    "preview",
                    "ref",
                    "kind",
                    "title_en",
                    "title_he",
                    "description",
                    "cdn_key",
                    "width",
                    "height",
                    "thumb_cdn_key",
                    "thumb_width",
                    "thumb_height",
                ]
            },
        ),
        (
            "Credit and licence (shown under the picture)",
            {
                "fields": [
                    "author",
                    "licence",
                    "licence_name",
                    "licence_url",
                    "source_name",
                    "source_url",
                    "attribution",
                    "adaptation_note",
                    "file_url",
                    "rights_note",
                ]
            },
        ),
        (
            "Review",
            {
                "fields": [
                    "sensitive",
                    "rav_flag_type",
                    "rav_flag_note",
                    "review_status",
                    "reviewed_by",
                    "reviewed_at",
                    "review_note",
                    "created_at",
                ],
                "description": (
                    "Approve and reject from the list (actions) or the review "
                    "queue; sensitive pictures need an Image reviewer."
                ),
            },
        ),
    ]

    def get_queryset(self, request: HttpRequest) -> QuerySet[Image]:
        return super().get_queryset(request).annotate(_uses=Count("uses"))

    def get_readonly_fields(
        self, request: HttpRequest, obj: Image | None = None
    ) -> list[str]:
        fields = list(super().get_readonly_fields(request, obj))
        # Only a reviewer may clear the sensitive flag from a flagged picture
        if (
            obj is not None
            and obj.sensitive
            and not review.is_reviewer(_staff_user(request))
        ):
            fields.append("sensitive")
        return fields

    @admin.display(description="Picture")
    def preview(self, obj: Image) -> str:
        if not obj.pk:
            return "-"
        url = image_url(obj.thumb_cdn_key or obj.cdn_key)
        return format_html(
            '<img src="{}" alt="" style="max-height:72px;max-width:120px">', url
        )

    @admin.display(description="Flags")
    def flag(self, obj: Image) -> str:
        if obj.rav_flag_type:
            return f"Rav: {obj.rav_flag_type}"
        return "Sensitive" if obj.sensitive else ""

    @admin.display(description="Uses", ordering="_uses")
    def use_count(self, obj: Image) -> int:
        return int(getattr(obj, "_uses", 0))

    def save_model(
        self,
        request: HttpRequest,
        obj: Image,
        form: ModelForm[Image],
        change: bool,
    ) -> None:
        if obj.kind == Image.Kind.AI:
            obj.sensitive = True
        super().save_model(request, obj, form, change)
        rights_changed = set(form.changed_data) & set(RIGHTS_FIELDS)
        if (
            change
            and rights_changed
            and obj.review_status == Image.ReviewStatus.APPROVED
        ):
            review.reset_to_pending(
                obj, f"Edited in the admin ({', '.join(sorted(rights_changed))})."
            )
            self.message_user(
                request,
                "The credit, licence or flags changed, so this picture is back in "
                "the review queue.",
                messages.WARNING,
            )

    # Actions

    def _review_each(
        self,
        request: HttpRequest,
        queryset: QuerySet[Image],
        verb: str,
        action: Callable[[Image, User], None],
    ) -> None:
        user = _staff_user(request)
        done = 0
        for image in queryset:
            try:
                action(image, user)
            except PermissionDenied as error:
                self.message_user(request, f"{image}: {error}", messages.ERROR)
            else:
                done += 1
        if done:
            self.message_user(request, f"{done} picture(s) {verb}.", messages.SUCCESS)

    @admin.action(description="Approve selected pictures")
    def approve_selected(self, request: HttpRequest, queryset: QuerySet[Image]) -> None:
        self._review_each(request, queryset, "approved", review.approve)

    @admin.action(description="Reject selected pictures")
    def reject_selected(self, request: HttpRequest, queryset: QuerySet[Image]) -> None:
        self._review_each(request, queryset, "rejected", review.reject)

    @admin.action(description="Send selected pictures back to pending")
    def send_back_to_pending(
        self, request: HttpRequest, queryset: QuerySet[Image]
    ) -> None:
        _staff_user(request)
        for image in queryset:
            review.reset_to_pending(image)
        self.message_user(request, f"{len(queryset)} picture(s) sent back to pending.")

    # The review queue

    def get_urls(self) -> list[URLPattern]:
        wrap = self.admin_site.admin_view
        return [
            path("review/", wrap(self.review_queue), name="tssite_image_review"),
            path("import/", wrap(self.import_by_url), name="tssite_image_import"),
            path(
                "review/<int:image_id>/<str:decision>/",
                wrap(require_POST(self.review_decision)),
                name="tssite_image_decide",
            ),
            *super().get_urls(),
        ]

    def import_by_url(self, request: HttpRequest) -> HttpResponse:
        """Paste a Commons, Met or Library of Congress address; the licence and
        author are read from the source. The picture arrives pending."""
        _staff_user(request)
        if not self.has_add_permission(request):
            raise PermissionDenied
        context = {
            **self.admin_site.each_context(request),
            "title": "Import a picture by its web address",
            "url": "",
            "passages": "",
            "image": None,
        }
        if request.method == "POST":
            url = request.POST.get("url", "").strip()
            passages = request.POST.get("passages", "")
            context.update(url=url, passages=passages)
            try:
                image, created = import_from_url(
                    url,
                    self.fetcher(),
                    default_store(),
                    passages=[line for line in passages.splitlines() if line.strip()],
                )
            except (NotFree, BadSource) as error:
                self.message_user(request, str(error), messages.ERROR)
            else:
                self.message_user(
                    request,
                    f"{'Imported' if created else 'Already in the library'}: {image} (pending review).",
                )
                context["image"] = image
                context["credit"] = credit_line(image)
        return TemplateResponse(request, "admin/tssite/image/import.html", context)

    def review_queue(self, request: HttpRequest) -> HttpResponse:
        user = _staff_user(request)
        if not self.has_change_permission(request):
            raise PermissionDenied
        show = request.GET.get("show", "pending")
        images = Image.objects.prefetch_related("uses__book").order_by(
            "-sensitive", "ref"
        )
        match show:
            case "flagged":
                images = images.filter(review_status="pending").exclude(
                    rav_flag_type="", sensitive=False
                )
            case "ordinary":
                images = images.filter(
                    review_status="pending", sensitive=False, rav_flag_type=""
                )
            case "approved" | "rejected":
                images = images.filter(review_status=show)
            case _:
                show = "pending"
                images = images.filter(review_status="pending")
        page = Paginator(images, 12).get_page(request.GET.get("page"))
        items = [QueueItem(image, user) for image in page.object_list]
        counts = {
            "pending": Image.objects.filter(review_status="pending").count(),
            "flagged": Image.objects.filter(review_status="pending")
            .exclude(rav_flag_type="", sensitive=False)
            .count(),
        }
        context = {
            **self.admin_site.each_context(request),
            "title": "Review pictures",
            "items": items,
            "page": page,
            "show": show,
            "counts": counts,
            "is_reviewer": review.is_reviewer(user),
        }
        return TemplateResponse(
            request, "admin/tssite/image/review_queue.html", context
        )

    def review_decision(
        self, request: HttpRequest, image_id: int, decision: str
    ) -> HttpResponse:
        user = _staff_user(request)
        if not self.has_change_permission(request):
            raise PermissionDenied
        image = Image.objects.filter(pk=image_id).first()
        back = HttpResponseRedirect(
            request.POST.get("next") or reverse("admin:tssite_image_review")
        )
        if not back.url.startswith("/admin/"):
            back = HttpResponseRedirect(reverse("admin:tssite_image_review"))
        if image is None:
            self.message_user(request, "No such picture.", messages.ERROR)
            return back
        note = request.POST.get("note", "").strip()
        try:
            if decision == "approve":
                review.approve(image, user, note)
            elif decision == "reject":
                review.reject(image, user, note)
            elif decision == "pending":
                review.reset_to_pending(image, note)
            else:
                self.message_user(request, "Unknown decision.", messages.ERROR)
                return back
        except PermissionDenied as error:
            self.message_user(request, str(error), messages.ERROR)
        else:
            done = {
                "approve": "approved",
                "reject": "rejected",
                "pending": "sent back to pending",
            }[decision]
            self.message_user(request, f"{image}: {done}.")
        return back


@admin.register(ImageUse)
class ImageUseAdmin(admin.ModelAdmin[ImageUse]):
    list_display = ["image", "book", "chapter", "verse_start", "verse_end", "status"]
    list_filter = ["status", "book"]
    list_select_related = ["image", "book"]
    search_fields = ["image__title_en", "image__ref", "caption_en", "word"]
    raw_id_fields = ["image", "book"]
    readonly_fields = ["confirmed_by"]


@admin.register(ImageSuggestion)
class ImageSuggestionAdmin(admin.ModelAdmin[ImageSuggestion]):
    """Suggested matches. Nothing here shows to the public: a person confirms (spec 43)."""

    list_filter = ["status", "method", "book"]
    list_select_related = ["image", "book"]
    search_fields = ["image__title_en", "image__ref", "note"]
    raw_id_fields = ["image", "book"]
    readonly_fields = ["decided_by", "created_at"]
    actions = ["confirm_selected", "reject_selected"]
    list_display = [
        "image",
        "book",
        "chapter",
        "verse",
        "method",
        "score",
        "note",
        "status",
    ]

    def _decide(
        self,
        request: HttpRequest,
        queryset: QuerySet[ImageSuggestion],
        decide: Callable[[Iterable[ImageSuggestion], User], suggestions.Decided],
        verb: str,
    ) -> None:
        user = _staff_user(request)
        result = decide(queryset.select_related("image", "book"), user)
        text = f"{result.done} suggestion(s) {verb}."
        if result.not_allowed:
            text += (
                f" {result.not_allowed} left for a reviewer (a sensitive picture"
                " can only be confirmed by the Image reviewers)."
            )
        if result.already_decided:
            text += f" {result.already_decided} had already been decided."
        self.message_user(
            request, text, messages.WARNING if result.not_allowed else messages.SUCCESS
        )

    @admin.action(
        description="Confirm selected suggestions (attach the picture to the pasuk)"
    )
    def confirm_selected(
        self, request: HttpRequest, queryset: QuerySet[ImageSuggestion]
    ) -> None:
        self._decide(request, queryset, suggestions.confirm_suggestions, "confirmed")

    @admin.action(
        description="Reject selected suggestions (they will not be offered again)"
    )
    def reject_selected(
        self, request: HttpRequest, queryset: QuerySet[ImageSuggestion]
    ) -> None:
        self._decide(request, queryset, suggestions.reject_suggestions, "rejected")


class PlaceMentionInline(admin.TabularInline[PlaceMention, Place]):
    model = PlaceMention
    extra = 0
    raw_id_fields = ["book"]


@admin.register(Place)
class PlaceAdmin(admin.ModelAdmin[Place]):
    list_display = ["name_en", "name_he", "lat", "lon", "confidence", "openbible_id"]
    search_fields = ["name_en", "name_he", "slug", "openbible_id"]
    list_filter = ["confidence"]
    raw_id_fields = ["image"]
    prepopulated_fields = {"slug": ("name_en",)}
    inlines = [PlaceMentionInline]
