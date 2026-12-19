import httpx

from tfl import models
from tfl.api._http import get


async def get_all_lines_routes(
    client: httpx.AsyncClient, app_key: str
) -> list[models.Line]:
    url = "/Line/Route"
    _status_code, content = await get(client, url, {"app_key": app_key})
    return models.LinesRoutesResponse.validate_json(content)


async def get_stop_points_by_line(
    client: httpx.AsyncClient, line_id: str, app_key: str
) -> list[models.StopPointDetail]:
    url = f"/Line/{line_id}/StopPoints"
    _status_code, content = await get(client, url, {"app_key": app_key})
    return models.StopPointList.validate_json(content)
