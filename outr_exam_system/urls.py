from django.contrib import admin
from django.urls import path, include

# 🔥 For media (uploaded images like student photo)
from django.conf import settings
from django.conf.urls.static import static


urlpatterns = [
    # Admin panel
    path('admin/', admin.site.urls),

    # Connect core app
    path('', include('core.urls')),
]


# 🔥 Serve media files (IMPORTANT for photo, signatures, certificates)
# Serve in both development AND production (Render ephemeral filesystem)
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)