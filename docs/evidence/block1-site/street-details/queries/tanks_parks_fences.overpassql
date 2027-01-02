[out:json][timeout:180];
(
nwr(1.20,101.15,1.30,101.27)["man_made"~"water_tower|storage_tank|water_tank|water_works|silo|tank|reservoir_covered"];
nwr(1.20,101.15,1.30,101.27)["leisure"="park"];
nwr(1.20,101.15,1.30,101.27)["barrier"="fence"];
nwr(1.20,101.15,1.30,101.27)["barrier"="wall"];
);
out meta center tags;
