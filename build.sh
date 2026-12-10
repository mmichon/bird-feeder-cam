#!/bin/bash
# Export every printable part of nook_feeder.scad to stl/
cd "$(dirname "$0")"; mkdir -p stl
for p in body roof window pod faceplate sled perch polemount; do
  timeout 600 openscad -o "stl/nook_$p.stl" -D "part=\"$p\"" nook_feeder.scad &
done; wait
