import os

import arcpy

arcpy.env.overwriteOutput = True

project_folder = os.path.dirname(os.path.abspath(__file__))
gdb = os.path.join(project_folder, "Data", "Brazos_Wildlife.gdb")
urban = os.path.join(gdb, "Team_Buildings")

species_layers = [
    ("Armadillo", "Armadillo_Team_Road_Results"),
    ("Opossum", "Opossum_Team_Road_Results"),
    ("Raccoon", "Raccoon_Team_Road_Results"),
    ("White_Tailed_Deer", "White_Tailed_Deer_Team_Road_Results")
]

for species, layer_name in species_layers:
    sightings = os.path.join(gdb, layer_name)
    results = os.path.join(gdb, f"{species}_Road_Urban_Results")

    # Keeps the road results and adds urban distance to a copy.
    arcpy.management.CopyFeatures(sightings, results)
    arcpy.analysis.Near(
        results, urban,
        method="GEODESIC",
        distance_unit="Meters",
        field_names=[["NEAR_FID", "URBAN_FID"], ["NEAR_DIST", "urban_m"]]
    )

    # 1 = inside or on the boundary; 0 = outside; blank = no match.
    arcpy.management.CalculateField(
        results, "inside_urban",
        "None if !urban_m! is None or !urban_m! < 0 else int(!urban_m! == 0)",
        "PYTHON3",
        field_type="SHORT"
    )

    print(f"Finished: {species}")