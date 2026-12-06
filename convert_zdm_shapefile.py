import json
from pathlib import Path
from typing import Any

import shapefile
from pyproj import CRS, Transformer

DEFAULT_INPUT = Path("data/zdm_warszawa/repo/rowery_wawa/Warszawa.shp")
DEFAULT_OUTPUT = Path("data/warszawa_infrastruktura.geojson")


def transform_coordinates(
    coordinates: Any, transformer: Transformer
) -> list[Any]:
    if len(coordinates) >= 2 and all(
        isinstance(value, (int, float)) for value in coordinates[:2]
    ):
        longitude, latitude = transformer.transform(
            float(coordinates[0]), float(coordinates[1])
        )
        return [longitude, latitude]
    return [transform_coordinates(item, transformer) for item in coordinates]


def convert_shapefile(input_path: Path, output_path: Path) -> int:
    #plik układu wspolrzednych
    projection_path = input_path.with_suffix(".prj")

    source_crs = CRS.from_wkt(projection_path.read_text(encoding="utf-8"))
    transformer = Transformer.from_crs(source_crs, CRS.from_epsg(4326), always_xy=True)
    reader = shapefile.Reader(str(input_path), encoding="utf-8")
    features: list[dict[str, object]] = []

    for feature_number, shape_record in enumerate(reader.iterShapeRecords(), start=1):
        geometry = shape_record.shape.__geo_interface__
        properties = shape_record.record.as_dict()
        features.append(
            {
                "type": "Feature",
                "id": f"zdm/{feature_number}",
                "properties": properties,
                "geometry": {
                    "type": geometry["type"],
                    "coordinates": transform_coordinates(
                        geometry["coordinates"], transformer
                    ),
                },
            }
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(
            {"type": "FeatureCollection", "features": features},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return len(features)


def main() -> None:
    count = convert_shapefile(DEFAULT_INPUT, DEFAULT_OUTPUT)
    print(f"Przekonwertowano {count} odcinków: {DEFAULT_OUTPUT}")


if __name__ == "__main__":
    main()
