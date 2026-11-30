import mimetypes
import shutil
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils._os import safe_join
from django.views.decorators.http import require_POST
from django.views.generic import DetailView, ListView
from django.views.static import serve

from .models import AppPreference, Category, Channel, Video
from .media_paths import get_media_path, get_media_path_label, resolve_media_path


def serve_media(request, path):
    range_header = request.headers.get("Range")
    if range_header and range_header.startswith("bytes="):
        file_path = Path(safe_join(get_media_path(), path))
        file_size = file_path.stat().st_size
        start_text, end_text = range_header.removeprefix("bytes=").split("-", 1)
        if start_text:
            start = int(start_text)
            end = min(int(end_text), file_size - 1) if end_text else file_size - 1
        else:
            start = max(0, file_size - int(end_text))
            end = file_size - 1

        if start >= file_size or start > end:
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{file_size}"
            return response

        length = end - start + 1

        def read_range():
            with open(file_path, "rb") as media_file:
                media_file.seek(start)
                remaining = length
                while remaining:
                    chunk = media_file.read(min(65536, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk

        content_type = mimetypes.guess_type(file_path)[0] or "application/octet-stream"
        response = StreamingHttpResponse(
            read_range(), status=206, content_type=content_type
        )
        response["Accept-Ranges"] = "bytes"
        response["Content-Length"] = str(length)
        response["Content-Range"] = f"bytes {start}-{end}/{file_size}"
        return response

    return serve(request, path, document_root=get_media_path())


class VideoListView(ListView):
    model = Video
    template_name = "videos/video_list.html"
    paginate_by = 24
    listing_type = "home"
    listing_title = ""
    listing_id = None

    def get_listing_queryset(self):
        return super().get_queryset()

    def get_queryset(self):
        videos = self.get_listing_queryset()

        self.search_query = self.request.GET.get("q", "")
        self.sort_order = self.request.GET.get("sort", "latest")
        if self.search_query:
            videos = videos.filter(
                Q(title__icontains=self.search_query)
                | Q(channel__name__icontains=self.search_query)
            )

        order_by = {
            "popular": ("-view_count", "-upload_date", "-pk"),
            "oldest": ("upload_date", "pk"),
            "shortest": ("duration", "pk"),
            "longest": ("-duration", "pk"),
        }.get(self.sort_order, ("-upload_date", "-pk"))

        return videos.select_related("channel").order_by(*order_by)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            media_path_label=get_media_path_label(),
            search_query=self.search_query,
            sort_order=self.sort_order,
            listing_title=self.listing_title,
            listing_type=self.listing_type,
            listing_id=self.listing_id,
            sidebar_categories=Category.objects.filter(video__isnull=False)
            .filter(owner__isnull=True)
            .distinct()
            .order_by("name"),
            sidebar_channels=Channel.objects.filter(video__isnull=False)
            .distinct()
            .order_by("name"),
        )
        return context


class CategoryVideosView(VideoListView):
    listing_type = "category"

    def get_listing_queryset(self):
        category = get_object_or_404(Category, owner__isnull=True, pk=self.kwargs["pk"])
        self.listing_title = category.name
        self.listing_id = category.pk
        self.category = category
        return Video.objects.filter(categories=category).distinct()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        videos = self.category.video_set.all()
        context["category_stats"] = videos.aggregate(
            video_count=Count("pk"), total_seconds=Sum("duration"),
            watched_count=Count("pk", filter=Q(watch_status="watched")),
            watched_seconds=Sum("duration", filter=Q(watch_status="watched")),
        )
        context["custom_category"] = self.category.owner_id is not None
        return context


@require_POST
def index_search_category(request):
    name = request.POST.get("q", "").strip()
    if not name:
        messages.error(request, "Enter a name for this category.")
        return redirect("home")
    name = name[:100]
    query = name
    if not query:
        messages.error(request, "Search for a word before indexing a category.")
        return redirect("home")
    category, created = Category.objects.get_or_create(owner=None, name=name)
    matching = Video.objects.filter(Q(title__icontains=query) | Q(channel__name__icontains=query))
    category.video_set.set(matching)
    messages.success(request, f'{"Created" if created else "Updated"} “{name}” with {matching.count()} videos.')
    return redirect("category-videos", pk=category.pk)


@require_POST
def delete_user_category(request, pk):
    category = get_object_or_404(Category, pk=pk, owner__isnull=True)
    category.delete()
    messages.success(request, "Category deleted. Your videos and files were not changed.")
    return redirect("home")


@require_POST
def remove_video_from_category(request, pk, video_pk):
    category = get_object_or_404(Category, pk=pk, owner__isnull=True)
    category.video_set.remove(get_object_or_404(Video, pk=video_pk))
    messages.success(request, "Video removed from this category.")
    return redirect("category-videos", pk=category.pk)


class ChannelVideosView(VideoListView):
    listing_type = "channel"

    def get_listing_queryset(self):
        channel = get_object_or_404(Channel, pk=self.kwargs["pk"])
        self.listing_title = channel.name
        self.listing_id = channel.pk
        return Video.objects.filter(channel=channel)


class VideoDetailView(DetailView):
    model = Video

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related("channel")
            .prefetch_related("categories")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        video = self.object
        context["media_path_label"] = get_media_path_label()
        context["video_status"] = video.watch_status
        context["video_favorite"] = video.is_fav
        return context


@require_POST
def set_video_status(request, pk):
    video = get_object_or_404(Video, pk=pk)
    status = request.POST.get("status", "none") or "none"
    if status not in dict(Video.WATCH_STATUS_CHOICES):
        return JsonResponse({"error": "Invalid status"}, status=400)
    video.watch_status = status
    video.save()
    return JsonResponse({"status": status})


@require_POST
def toggle_video_favorite(request, pk):
    video = get_object_or_404(Video, pk=pk)
    video.is_fav = not video.is_fav
    video.save()
    return JsonResponse({"favorited": video.is_fav})


@require_POST
def delete_video(request, pk):
    video = get_object_or_404(Video, pk=pk)

    media_root = get_media_path().resolve()
    path = (media_root / video.video_loc).resolve()
    if path.is_relative_to(media_root) and path.is_file():
        delete_path = path.parent if path.parent != media_root else path
        try:
            if delete_path.is_dir():
                shutil.rmtree(delete_path)
            else:
                delete_path.unlink()
        except OSError as error:
            return JsonResponse(
                {"error": f"Could not delete video files: {error}"}, status=400
            )

    video.delete()
    return JsonResponse({"deleted": True})


@require_POST
def set_media_path(request):
    supplied_path = request.POST.get("media_path", "").strip()
    if not supplied_path:
        return JsonResponse({"error": "Enter a media folder path."}, status=400)
    host_root = getattr(settings, "HOST_MEDIA_ROOT", None)
    candidate = Path(supplied_path).expanduser()
    if host_root:
        host_root = Path(host_root).expanduser().resolve()
        candidate = candidate.resolve()
        if candidate != host_root and not candidate.is_relative_to(host_root):
            return JsonResponse({"error": f"Choose a folder inside {host_root}."}, status=400)
    resolved = resolve_media_path(candidate)
    if not resolved.is_dir():
        return JsonResponse({"error": "That folder is not available to YourTube."}, status=400)
    AppPreference.objects.update_or_create(pk=1, defaults={"media_path": str(candidate)})
    try:
        call_command("sync_library")
    except Exception as error:
        return JsonResponse({"error": f"Folder saved, but the library scan failed: {error}"}, status=400)
    return JsonResponse({"media_path": str(candidate), "saved": True})
