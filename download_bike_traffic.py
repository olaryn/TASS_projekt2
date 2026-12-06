import csv
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

TRAFFIC_LAYER_URL = (
    "https://services7.arcgis.com/gpQ1tnydOYYnGpcS/arcgis/rest/services/"
    "pomiary_rowerowe_pkt/FeatureServer/0/query"
)
TRAFFIC_OUTPUT = Path("data/natezenie_ruchu_rowerowego_2026.csv")
TRAFFIC_FIELDS = (
    "Nr",
    "Nazwa_pkt",
    "Rodzaj_pomiaru",
    "Czy_ekran_mostowy",
    "Szacunkowe_dobowe_natezenie_ruchu",
    "Godzina_szczytu_porannego",
    "Natezenie_szczytu_porannego",
    "Godzina_szczytu_popoludniowego",
    "Natezenie_szczytu_popoludniowego",
)
CSV_FIELDS = (
    "point_number",
    "name",
    "survey_type",
    "measurement_area",
    "latitude",
    "longitude",
    "estimated_daily_traffic",
    "morning_peak_hour",
    "morning_peak_count",
    "afternoon_peak_hour",
    "afternoon_peak_count",
)


def fetch_traffic_features() -> list[dict[str, Any]]:
    query = urlencode(
        {
            "where": "1=1",
            "outFields": ",".join(TRAFFIC_FIELDS),
            "returnGeometry": "true",
            "outSR": "4326",
            "f": "geojson",
            "resultRecordCount": "1000",
        }
    )
    request = Request(
        f"{TRAFFIC_LAYER_URL}?{query}",
        headers={"User-Agent": "WarsawBikeInfrastructureProject/1.0"},
    )
    with urlopen(request, timeout=60) as response:
        result = json.load(response)

    features = result.get("features")
    return features


def convert_feature(feature: dict[str, Any]) -> dict[str, object]:
    properties = feature.get("properties") or {}
    geometry = feature.get("geometry") or {}
    coordinates = geometry.get("coordinates")
    count = properties.get("Szacunkowe_dobowe_natezenie_ruchu")

    return {
        "point_number": properties["Nr"],
        "name": properties["Nazwa_pkt"],
        "survey_type": properties["Rodzaj_pomiaru"],
        "measurement_area": properties["Czy_ekran_mostowy"],
        "latitude": coordinates[1],
        "longitude": coordinates[0],
        "estimated_daily_traffic": int(count),
        "morning_peak_hour": properties["Godzina_szczytu_porannego"],
        "morning_peak_count": properties["Natezenie_szczytu_porannego"],
        "afternoon_peak_hour": properties["Godzina_szczytu_popoludniowego"],
        "afternoon_peak_count": properties["Natezenie_szczytu_popoludniowego"],
    }


def download_bike_traffic(output_path: Path = TRAFFIC_OUTPUT) -> int:
    rows = [convert_feature(feature) for feature in fetch_traffic_features()]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def main() -> None:
    count = download_bike_traffic()
    print(f"Pobrano {count} przekrojów pomiarowych: {TRAFFIC_OUTPUT}")


if __name__ == "__main__":
    main()
