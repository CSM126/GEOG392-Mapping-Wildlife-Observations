import os

import arcpy

arcpy.env.overwriteOutput = True

project_folder = os.path.dirname(os.path.abspath(__file__))
gdb = os.path.join(project_folder, "Data", "Brazos_Wildlife.gdb")
roads = os.path.join(gdb, "Brazos_Roadways_ClipFeatures")

species_layers = [
    ("Armadillo", "Armadillosightings_Brazos"),
    ("Opossum", "PossumSighting_Brazos"),
    ("Raccoon", "Raccoonsightings_Brazos"),
    ("White_Tailed_Deer", "White_Tailed_DeerSightings_Brazos")
]

for species, layer_name in species_layers:
    sightings = os.path.join(gdb, layer_name)
    results = os.path.join(gdb, f"{species}_Road_Results")
    buffers = os.path.join(gdb, f"{species}_Buffers")
    counts = os.path.join(gdb, f"{species}_Buffer_Counts")

    # Measures the distance to the closest road on a copy of the points.
    arcpy.management.CopyFeatures(sightings, results)
    arcpy.analysis.Near(
        results, roads, location = "LOCATION",
        method = "GEODESIC", distance_unit = "Meters"
    )

    # Counts road segments in each sighting's 100-meter buffer.
    arcpy.analysis.Buffer(results, buffers, "100 Meters", method = "Geodesic")
    arcpy.analysis.SpatialJoin(
        buffers, roads, counts,
        join_operation = "JOIN_ONE_TO_ONE",
        join_type = "KEEP_ALL",
        match_option = "INTERSECT"
    )

    #Copies the count back to the corresponding sighting
    point_id = arcpy.Describe(results).OIDFieldName
    arcpy.management.JoinField(
        results, point_id, counts, "ORIG_FID", ["Join_Count"]
    )

    print(f"Finished: {species}")