import logging

from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path, re_path
from django.views.generic import RedirectView

from core.utils import api_not_found

logger = logging.getLogger(__name__)


def safe_include(app_name):
    try:
        return include(f'{app_name}.urls')
    except Exception:
        logger.exception("Failed to load URLs for app: %s", app_name)
        return None


urlpatterns = [
    path('', RedirectView.as_view(pattern_name='expense_list'), name='home'),
]

for app in ['accounts', 'expenses', 'approvals', 'finance', 'reports']:
    url_config = safe_include(app)

    if url_config:
        urlpatterns.append(path('', url_config))

urlpatterns.append(re_path(r'^api/', api_not_found))

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
