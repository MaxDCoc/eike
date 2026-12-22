from django.conf import settings


def general(request):
    return {"NOMBRE_APP": settings.NOMBRE_APP, "EN_DESARROLLO": settings.EN_DESARROLLO}
