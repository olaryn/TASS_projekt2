import json
from pathlib import Path
from typing import Any

import osmnx as ox

PLACE_QUERY = "Warszawa, Poland"
STATION_TAGS = {"station": "subway"}
STATIONS_OUTPUT = Path("data/warszawa_stacje_metra.geojson")


def get_tag(row: Any, tag: str) -> str:
    value = row.get(tag)
    return value.strip() if isinstance(value, str) else ""


def download_stations() -> list[dict[str, Any]]:
    features = ox.features_from_place(PLACE_QUERY, tags=STATION_TAGS)
    stations_by_id: dict[str, dict[str, Any]] = {}
    for (osm_type, osm_id), row in features.iterrows():
        if (
            get_tag(row, "station").lower() != "subway"
            or get_tag(row, "railway").lower() != "station"
        ):
            continue

        geometry = row.geometry
        if geometry is None or geometry.is_empty:
            continue
        point = (
            geometry
            if geometry.geom_type == "Point"
            else geometry.representative_point()
        )
        station_id = f"{osm_type}/{osm_id}"
        name = (
            get_tag(row, "name")
            or get_tag(row, "name:pl")
            or f"Stacja {station_id}"
        )
        stations_by_id[station_id] = {
            "type": "Feature",
            "id": station_id,
            "geometry": {
                "type": "Point",
                "coordinates": [float(point.x), float(point.y)],
            },
            "properties": {
                "osm_type": str(osm_type),
                "osm_id": int(osm_id),
                "name": name,
                "station": "subway",
                "railway": "station",
                "public_transport": get_tag(row, "public_transport"),
            },
        }

    stations = sorted(
        stations_by_id.values(),
        key=lambda station: (
            station["properties"]["name"].casefold(),
            station["id"],
        ),
    )

    return stations


def save_stations(stations: list[dict[str, Any]]) -> None:
    STATIONS_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    STATIONS_OUTPUT.write_text(
        json.dumps(
            {"type": "FeatureCollection", "features": stations},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def main() -> None:
    stations = download_stations()
    save_stations(stations)
    print(f"Liczba stacji metra: {len(stations)}")
    print(f"Punkty: {STATIONS_OUTPUT}")


if __name__ == "__main__":
    main()
