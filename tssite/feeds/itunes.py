from django.utils.feedgenerator import Rss201rev2Feed
from django.utils.xmlutils import SimplerXMLGenerator

PODCAST_NAMESPACE = "https://podcastindex.org/namespace/1.0"


class iTunesFeed(Rss201rev2Feed):
    def rss_attributes(self) -> dict[str, str]:
        attributes = {
            "version": "2.0",
            "xmlns:atom": "http://www.w3.org/2005/Atom",
            "xmlns:itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
            "xmlns:content": "http://purl.org/rss/1.0/modules/content/",
        }
        # Podcasting 2.0 (spec 49): declared only when an episode uses it, so a
        # feed with no transcripts or chapters is unchanged
        if any(
            item.get("podcast_transcript") or item.get("podcast_chapters")
            for item in self.items
        ):
            attributes["xmlns:podcast"] = PODCAST_NAMESPACE
        return attributes

    def add_root_elements(self, handler: SimplerXMLGenerator) -> None:
        super().add_root_elements(handler)
        handler.addQuickElement("itunes:subtitle", self.feed["subtitle"])
        handler.addQuickElement("itunes:author", self.feed["author_name"])
        handler.addQuickElement("itunes:summary", self.feed["description"])
        for category in self.feed["itunes_categories"]:
            if isinstance(category, tuple):
                # Handle nested subcategories
                parent, sub = category
                handler.startElement("itunes:category", {"text": parent})  # type: ignore[arg-type]  # Django passes a plain dict
                handler.addQuickElement("itunes:category", "", {"text": sub})
                handler.endElement("itunes:category")
            else:
                handler.addQuickElement("itunes:category", "", {"text": category})

        handler.addQuickElement(
            "itunes:explicit", "true" if self.feed["itunes_explicit"] else "false"
        )
        handler.startElement("itunes:owner", {})  # type: ignore[arg-type]  # Django passes a plain dict
        handler.addQuickElement("itunes:name", self.feed["author_name"])
        handler.addQuickElement("itunes:email", self.feed["author_email"])
        handler.endElement("itunes:owner")
        handler.addQuickElement(
            "itunes:image", "", {"href": self.feed["itunes_image_url"]}
        )

    def add_item_elements(
        self, handler: SimplerXMLGenerator, item: dict[str, object]
    ) -> None:
        super().add_item_elements(handler, item)
        transcript = item.get("podcast_transcript")
        if isinstance(transcript, str) and transcript:
            handler.addQuickElement(
                "podcast:transcript",
                "",
                {"url": transcript, "type": "text/vtt", "language": "en"},
            )
        chapters = item.get("podcast_chapters")
        if isinstance(chapters, str) and chapters:
            handler.addQuickElement(
                "podcast:chapters",
                "",
                {"url": chapters, "type": "application/json+chapters"},
            )
