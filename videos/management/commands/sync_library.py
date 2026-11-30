import json
from datetime import date, datetime, timezone as utc

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from videos.models import Category, Channel, Video
from videos.media_paths import get_media_path


VIDEO_EXTENSIONS = {".mp4", ".m4v", ".webm", ".mov", ".mkv", ".avi"}
THUMBNAIL_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")
INFO_KEYS = (
    "title", "thumbnail", "description", "duration", "view_count", "webpage_url",
    "comment_count", "like_count", "channel", "channel_follower_count",
    "channel_is_verified", "uploader_id", "uploader_url", "upload_date",
    "resolution", "categories",
)


def number(value):
    try:
        return max(0, int(value)) if value is not None else None
    except (TypeError, ValueError):
        return None


def upload_day(info):
    for value in (info.get("upload_date"), info.get("release_date"), info.get("timestamp")):
        if isinstance(value, (int, float)):
            try:
                return datetime.fromtimestamp(value, utc.utc).date()
            except (OverflowError, OSError, ValueError):
                continue
        try:
            return date.fromisoformat(str(value)[:10])
        except (TypeError, ValueError):
            try:
                return datetime.strptime(str(value)[:8], "%Y%m%d").date()
            except (TypeError, ValueError):
                continue


def clean_info(raw):
    info = {key: raw.get(key) for key in INFO_KEYS}
    info["categories"] = [name for name in raw.get("categories") or [] if isinstance(name, str)]
    info["title"] = raw.get("title") or ""
    info["thumbnail"] = raw.get("thumbnail") or ""
    info["description"] = raw.get("description") or ""
    info["duration"] = number(raw.get("duration"))
    info["view_count"] = number(raw.get("view_count"))
    info["webpage_url"] = raw.get("webpage_url") or ""
    info["comment_count"] = number(raw.get("comment_count"))
    if info["comment_count"] is None:
        info["comment_count"] = 0
    info["like_count"] = number(raw.get("like_count"))
    info["channel"] = raw.get("channel") or raw.get("uploader") or ""
    info["channel_follower_count"] = number(raw.get("channel_follower_count"))
    info["uploader_id"] = raw.get("uploader_id") or ""
    info["uploader_url"] = raw.get("uploader_url") or ""
    day = upload_day(raw)
    info["upload_date"] = day.isoformat() if day else None
    info["resolution"] = raw.get("resolution") or ""
    if not info["resolution"] and raw.get("width") and raw.get("height"):
        info["resolution"] = f"{raw['width']}x{raw['height']}"
    return info


def info_for(video, info_by_file, by_folder):
    path = video.with_suffix(".info.json")
    if path not in info_by_file:
        siblings = by_folder.get(video.parent, [])
        path = siblings[0] if len(siblings) == 1 else None
    return path, info_by_file.get(path, {})


def thumbnail_for(video, info_file):
    for base in (video, info_file):
        if base is not None:
            stem = base.name.removesuffix(".info.json") if base == info_file else base.stem
            for ext in THUMBNAIL_EXTENSIONS:
                path = base.with_name(stem + ext)
                if path.is_file():
                    return path


def get_channel(info, channels):
    name = (info.get("channel") or "YourTube Library")[:200]
    if name not in channels:
        channel = Channel.objects.filter(owner__isnull=True, name=name).first()
        if channel is None:
            channel = Channel.objects.create(
                name=name, follower_count=0, is_verified=False, url=""
            )
        channel.name = name
        if info.get("channel_follower_count") is not None:
            channel.follower_count = info["channel_follower_count"]
        if info.get("channel_is_verified") is not None:
            channel.is_verified = info["channel_is_verified"] is True
        channel.url = info.get("uploader_url") or channel.url or ""
        channel.save()
        channels[name] = channel
    return channels[name]


class Command(BaseCommand):
    help = "Sync videos and metadata from the selected media folder."

    @transaction.atomic
    def handle(self, *args, **options):
        root = get_media_path()
        if not root.is_dir():
            raise CommandError(f"Media folder not found: {root}")

        info_by_file = {}
        for path in root.rglob("*.info.json"):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    info = clean_info(raw)
                    info_by_file[path] = info
            except (OSError, json.JSONDecodeError) as error:
                raise CommandError(f"Could not sync {path}: {error}") from error

        videos = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS]
        by_folder = {}
        for path in info_by_file:
            by_folder.setdefault(path.parent, []).append(path)
        infos = [info_for(path, info_by_file, by_folder) for path in videos]
        channels, categories = {}, {}
        added = 0
        seen_video_paths = []
        for path, (info_file, info) in zip(videos, infos):
            rel = path.relative_to(root).as_posix()
            seen_video_paths.append(rel)
            channel = get_channel(info, channels)
            video = Video.objects.filter(video_loc=rel).first()
            if video is None and info.get("webpage_url"):
                video = Video.objects.filter(video_url=info["webpage_url"]).first()
            created = video is None
            if created:
                video = Video(channel=channel)

            thumb = thumbnail_for(path, info_file)
            video.title = (info.get("title") or path.stem)[:200]
            video.video_loc = rel
            video.thumbnail_loc = thumb.relative_to(root).as_posix() if thumb else ""
            video.thumbnail_url = info.get("thumbnail") or video.thumbnail_url or ""
            video.description = info.get("description") or video.description or ""
            for field in ("duration", "view_count", "comment_count", "like_count"):
                value = info.get(field)
                if value is not None:
                    setattr(video, field, value)
            video.duration = 0 if video.duration is None else video.duration
            video.view_count = 0 if video.view_count is None else video.view_count
            video.comment_count = len(info.get("comments", [])) if video.comment_count is None else video.comment_count
            video.like_count = 0 if video.like_count is None else video.like_count
            video.video_url = info.get("webpage_url") or video.video_url or ""
            video.channel = channel
            video.upload_date = upload_day(info) or video.upload_date or date.fromtimestamp(path.stat().st_mtime)
            video.resolution = info.get("resolution") or video.resolution or ""
            video.save()

            linked = []
            for name in info.get("categories", []):
                if name not in categories:
                    categories[name], _ = Category.objects.get_or_create(name=name[:100])
                linked.append(categories[name])
            video.categories.set(linked)
            added += created

        if seen_video_paths:
            Video.objects.exclude(video_loc__in=seen_video_paths).delete()
        else:
            Video.objects.all().delete()

        self.stdout.write(
            f"Scanned {len(info_by_file)} metadata files; added {added} videos from {root}."
        )
