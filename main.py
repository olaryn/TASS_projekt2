from convert_zdm_shapefile import DEFAULT_INPUT as ZDM_SHAPEFILE
from convert_zdm_shapefile import DEFAULT_OUTPUT as INFRASTRUCTURE_GEOJSON
from convert_zdm_shapefile import convert_shapefile
from download_bike_traffic import TRAFFIC_OUTPUT, download_bike_traffic
from download_metro_reference_points import download_stations, save_stations
from download_osm_street_network import download_street_network
from visualize_bike_data import main as create_visualizations


def main() -> None:
    print("1/5 Wczytywanie i konwersja danych ZDM...")
    feature_count = convert_shapefile(ZDM_SHAPEFILE, INFRASTRUCTURE_GEOJSON)
    print(f"Przekonwertowano {feature_count} obiektów: {INFRASTRUCTURE_GEOJSON}")

    print("\n2/5 Pobieranie publicznej sieci drogowej z OSM...")
    node_count, edge_count = download_street_network()
    print("Graf zapisany: data/warszawa_siec_uliczna.graphml")
    print(f"Węzły: {node_count}; krawędzie: {edge_count}")

    print("\n3/5 Pobieranie punktów stacji metra z OSM...")
    stations = download_stations()
    save_stations(stations)
    print(f"Zapisano {len(stations)} stacji: data/warszawa_stacje_metra.geojson")

    print("\n4/5 Pobieranie natężenia ruchu rowerowego z panelu ZDM...")
    measurement_count = download_bike_traffic()
    print(
        f"Zapisano {measurement_count} przekrojów pomiarowych: {TRAFFIC_OUTPUT}"
    )

    print("\n5/5 Wizualizacja danych i obliczanie długości...")
    create_visualizations()

    print("\nGotowe. Dane, tabele i mapy zapisano w katalogu data/.")


if __name__ == "__main__":
    main()
