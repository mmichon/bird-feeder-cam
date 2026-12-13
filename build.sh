#!/bin/bash
# Export every printable part of bird_feeder.scad to stl/
cd "$(dirname "$0")"; mkdir -p stl
for p in body roof window pod faceplate sled perch polemount; do
  timeout 600 openscad -o "stl/feeder_$p.stl" -D "part=\"$p\"" bird_feeder.scad &
done; wait
