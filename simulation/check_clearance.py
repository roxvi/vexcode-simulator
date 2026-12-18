"""Measure hard stops directly on the supplied STEP, independent of dynamics."""
import argparse
import hashlib
import json
import math
from pathlib import Path

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Line, GeomAbs_Plane
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE, TopAbs_WIRE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from shapely.geometry import Polygon, box

from mesh_from_step import EXPECTED_SHA, PARTS, STATIONS, solids

HERE = Path(__file__).resolve().parent


def cylinders(shape, nominal_radius):
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    result = []
    while explorer.More():
        surface = BRepAdaptor_Surface(TopoDS.Face(explorer.Current()))
        if surface.GetType() == GeomAbs_Cylinder:
            c = surface.Cylinder()
            extent = surface.LastUParameter() - surface.FirstUParameter()
            if (abs(c.Radius() - nominal_radius) < 0.001 and extent > 6.28
                    and abs(c.Axis().Direction().Z()) > 0.99999):
                levels = [surface.Value(surface.FirstUParameter(), v).Z()
                          for v in [surface.FirstVParameter(), surface.LastVParameter()]]
                result.append({"xy": list(c.Location().Coord()[:2]), "radius": c.Radius(),
                               "bottom": min(levels), "top": max(levels)})
        explorer.Next()
    return result


def vertical(shape, x, y, lower=-150, upper=100):
    probe = IntCurvesFace_ShapeIntersector()
    probe.Load(shape, 0.00001)
    probe.Perform(gp_Lin(gp_Pnt(x, y, 0), gp_Dir(0, 0, 1)), lower, upper)
    return sorted({round(probe.Pnt(i).Z(), 7) for i in range(1, probe.NbPnt() + 1)})


def measure(parts):
    # Assembly 69 has a sloped chute with a rectangular downstream lip.
    # Measure above the track center, 0.02 mm inside the lip.
    radius = 6.35
    x, edge_y = 0.0, 36.7618
    floor = parts[95]
    edge_floor = max(vertical(floor, x, edge_y))
    ceiling = min(vertical(parts[108], x, edge_y))
    gap = ceiling - edge_floor
    slope = (max(vertical(floor, x, edge_y+1))-edge_floor)
    normal_gap = gap / math.hypot(slope,1)
    print("Lip",ceiling,"Track",edge_floor,"Vertical",gap,"Normal",normal_gap)
    # Check a stationary release and a vertical approach to the hand guide.
    drop = min(cylinders(parts[77], 7.5), key=lambda c: math.dist(c["xy"], STATIONS["drop"][:2]))
    exits = cylinders(parts[64], 7.25)
    assert len(exits) == 3
    closest = min(math.dist(h["xy"], drop["xy"]) for h in exits)
    at_drop = vertical(parts[64], *drop["xy"])
    assert len(at_drop) == 2 and closest > 18
    above = {}
    for i in [108, 95, 85, 90, 96]:
        values = vertical(parts[i], *STATIONS["load"][:2], lower=-78)
        if values:
            above[PARTS[i][0]] = values
    return dict(diameter=2*radius,downstreamGap=gap,normalGap=normal_gap,trackSlope=slope,
                downstreamProbe=[x, edge_y, edge_floor, ceiling],
                handCenterlineAboveZMinus78=above, upperDrop=drop, lowerPlateAtDrop=at_drop,
                lowerExits=exits, nearestExitOffset=closest)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("step", type=Path)
    args = cli.parse_args()
    digest = hashlib.sha256(args.step.read_bytes()).hexdigest()
    if digest != EXPECTED_SHA:
        cli.error("Expected the submitted Assembly 69.step.")
    reader = STEPControl_Reader()
    reader.ReadFile(str(args.step))
    reader.TransferRoots()
    parts = list(solids(reader.OneShape()))
    assert len(parts) == 109
    report = dict(source=digest, units="mm", **measure(parts))
    (HERE / "clearance-results.json").write_text(json.dumps(report, indent=2) + "\n")
    for key in ["normalGap", "downstreamGap", "nearestExitOffset"]:
        print(key, round(report[key], 4), "mm")
