from django.urls import path

from tssite.feeds import ics_views
from tssite.feeds.all import AtomAllFeed, RSSAllFeed
from tssite.feeds.nach import AtomNachFeed, PodcastNachFeed, RSSNachFeed
from tssite.feeds.playlist import playlist_feed
from tssite.feeds.podcast import (
    MishnaPodcastFeed,
    ParashaPlusPodcastFeed,
    ParashaPodcastFeed,
)
from tssite.feeds.schedule import ScheduleFeed
from tssite.feeds.talmud import AtomTalmudFeed, RSSTalmudFeed

from . import views

urlpatterns = [
    path("all", views.all, name="all"),
    path("feeds/rss/tanach-study", RSSNachFeed()),
    path("feeds/atom/tanach-study", AtomNachFeed()),
    path("feeds/podcast/tanach-study", PodcastNachFeed()),
    path("feeds/podcast/mishna-study", MishnaPodcastFeed()),
    path("feeds/podcast/parasha-study", ParashaPodcastFeed()),
    path("feeds/podcast/parasha-plus-study", ParashaPlusPodcastFeed()),
    # A learner's playlist as a private podcast (spec 58): secret, never cached
    path(
        "feeds/podcast/playlist/<uuid:token>",
        playlist_feed,
        name="playlist_feed",
    ),
    path("feeds/rss/talmud-study", RSSTalmudFeed()),
    path("feeds/atom/talmud-study", AtomTalmudFeed()),
    path("feeds/rss/all", RSSAllFeed()),
    path("feeds/atom/all", AtomAllFeed()),
    path("feeds/rss/schedule/<uuid:schedule_id>", ScheduleFeed()),
    path("feeds/rss/schedule/<slug:slug>", ScheduleFeed()),
    # Calendars (spec 24): a learner's own is secret and never cached
    path(
        "feeds/ics/schedule/<uuid:token>.ics", ics_views.personal, name="ics_personal"
    ),
    path("feeds/ics/featured/<slug:slug>.ics", ics_views.featured, name="ics_featured"),
]
