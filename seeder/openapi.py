from django.conf import settings
from django.http import FileResponse
from django.views.decorators.http import require_safe


@require_safe
def schema(request):
    spec = settings.BASE_DIR / "docs" / "openapi.json"
    return FileResponse(spec.open("rb"), content_type="application/json")
