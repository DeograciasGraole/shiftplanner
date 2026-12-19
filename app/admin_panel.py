# L'admin panel web (dossier admin_web), ouvert sur /admin par le même serveur que l'API.
# Ce sont des fichiers sans donnée : tout passe par l'API, qui vérifie le compte manager.
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

FOLDER = Path(__file__).resolve().parents[1] / "admin_web"
HEADERS = {
    # Scripts : les nôtres, les graphiques et la carte, jamais du code écrit dans la page.
    # Les données ne partent que vers notre API ; les images de la carte viennent d'OpenStreetMap.
    "Content-Security-Policy": "default-src 'self'; "
                               "script-src 'self' https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/ https://unpkg.com/leaflet@1.9.4/; "
                               "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://unpkg.com/leaflet@1.9.4/; "
                               "font-src https://fonts.gstatic.com; img-src 'self' data: https://tile.openstreetmap.org; "
                               "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}


class AdminFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers.update(HEADERS)
        return response


def mount_admin_panel(app: FastAPI) -> None:
    app.mount("/admin", AdminFiles(directory=FOLDER, html=True), name="admin")
