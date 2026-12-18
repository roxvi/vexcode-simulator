"""Mesh every solid of the submitted STEP in assembly coordinates (mm)."""
import argparse
import hashlib
import json
from pathlib import Path

from OCP.Bnd import Bnd_Box
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from shapely import constrained_delaunay_triangles, make_valid
from shapely.geometry import Polygon
from OCP.BRep import BRep_Tool
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID, TopAbs_WIRE
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

EXPECTED_SHA = "adb395a5550db146e28458dd8dc00dcd47efe69a9482f32352d6a043a70d5246"
PARTS = {
    # Solid order after Open CASCADE applies the STEP assembly occurrences.
    0: ("feed_motor", "Hopper Smart Motor", "hopper", True),
    1: ("side_sensor", "Side V5 Optical Sensor", "optics", True),
    2: ("top_sensor", "Top V5 Optical Sensor", "optics", True),
    3: ("disk_motor", "Disk Smart Motor", "index", True),
    64: ("outlet_plate", "Lower outlet plate", "base", True),
    72: ("lamp_base", "Flashlight base", "lamp", True),
    75: ("outlet_motor", "Legacy outlet motor", "base", True),
    77: ("middle_frame", "Station floor and disk housing", "shell", True),
    78: ("outlet_motor_top", "Legacy motor cover", "base", True),
    79: ("lamp_leds", "Four flashlight LEDs", "lamp", True),
    80: ("drive_gear", "33-tooth drive gear", "index", True),
    81: ("disk_gear", "20-tooth disk gear", "index", True),
    82: ("light_sensor", "3-Wire light sensor face", "optics", True),
    83: ("bin_base", "Compartmented collection base", "base", True),
    85: ("ramp", "Hopper discharge ramp", "hopper", True),
    87: ("gear_mount", "Gear mount", "index", True),
    90: ("load_guide", "Marble inlet guide", "guide", True),
    93: ("feed_wheel", "Four-pocket feeder wheel", "hopper", True),
    94: ("disk", "Single-pocket inspection disk", "index", True),
    95: ("ramp_mount", "Ramp mount", "hopper", True),
    96: ("disk_cover", "Inspection disk cover", "shell", True),
    97: ("lamp_top", "Flashlight housing", "lamp", True),
    104: ("light_base", "3-Wire light sensor back", "optics", True),
    107: ("funnel", "Funnel", "hopper", True),
    108: ("hopper_frame", "Hopper and upper platform", "hopper", True),
}
# All STEP solids, including small parts in the sensor and motor housings.
# Retain the original order of the functional mesh list to keep replay stable.
for index in range(109):
    if index in PARTS:
        continue
    if 4 <= index <= 63:
        group, label = "shell", "Rear hardware"
    elif index in (65, 67, 70, 76):
        group, label = "shell", "Housing panel"
    elif index in (69, 71, 84):
        group, label = "lamp", "Flashlight hardware"
    elif index in (89, 105):
        group, label = "optics", "Photocell hardware"
    else:
        group, label = "base", "Outlet motor hardware"
    PARTS[index] = ("detail_%d" % index, "%s %d" % (label, index), group, True)
# Stable B-rep locations. Lens roles are a documented optical model assumption.
DISK_CENTER = (0.0, 40.014398, -92.021922)
FEED_CENTER = (0.0, -5.759021, 46.307895)
STATIONS = {
    "load": (0.0, 75.014398, -98.80),
    "beam": (-35.0, 40.014398, -98.80),
    "optical": (0.0, 5.014398, -98.80),
    "drop": (35.0, 40.014398, -98.80),
}
OUTLETS = ((0.002387613, 74.995601998), (30.313387606, 57.495601987),
           (30.313387594, 22.495601987))
LED_CENTERS = [(x, y, -111.34) for x in (-37.5, -32.5) for y in (37.514, 42.514)]
RECEIVER = (-35, 40.014398, -88.54)


def solids(shape):
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        yield TopoDS.Solid(explorer.Current())
        explorer.Next()


def fallback_triangles(face, bounds, deflection):
    # The station floor has a flat B-rep face OCCT's default mesher skips.
    # Tessellate its original outer wire and inner holes in the plane.
    if abs(bounds[5] - bounds[2]) > 0.00001:
        raise ValueError("An unmeshed face was not planar in XY.")
    z = (bounds[5] + bounds[2]) / 2
    boundary = BRepTools.OuterWire_s(face)
    wire_iterator = TopExp_Explorer(face, TopAbs_WIRE)
    outer, inner = None, []
    while wire_iterator.More():
        wire = TopoDS.Wire(wire_iterator.Current())
        edge_iterator = BRepTools_WireExplorer(wire, face)
        ring = []
        while edge_iterator.More():
            edge = edge_iterator.Current()
            curve = BRepAdaptor_Curve(edge)
            points = GCPnts_QuasiUniformDeflection(curve, deflection / 2)
            if not points.IsDone():
                raise ValueError("Unable to sample station floor edge.")
            nodes = [points.Value(i).Coord()[:2] for i in range(1, points.NbPoints() + 1)]
            if edge.Orientation() == TopAbs_REVERSED:
                nodes.reverse()
            ring.extend(nodes[:-1])
            edge_iterator.Next()
        if wire.IsSame(boundary):
            outer = ring
        elif len(ring) >= 3:
            inner.append(ring)
        wire_iterator.Next()
    if outer is None:
        raise ValueError("Station floor did not provide an outer wire.")
    polygon = make_valid(Polygon(outer, inner))
    triangles = constrained_delaunay_triangles(polygon)
    for piece in triangles.geoms:
        ring = list(piece.exterior.coords)[:3]
        if not piece.exterior.is_ccw:
            ring.reverse()
        yield [(*point, z) for point in ring]


def tessellate(shape, deflection):
    BRepMesh_IncrementalMesh(shape, deflection, False, 0.26, True)
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    vertices, indices, index = [], [], {}
    planar_fallback = []

    def add(point):
        key = tuple(round(value, 5) for value in point)
        if key not in index:
            index[key] = len(vertices) // 3
            vertices.extend(key)
        return index[key]

    while explorer.More():
        face = TopoDS.Face(explorer.Current())
        location = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(face, location)
        reversed_face = face.Orientation() == TopAbs_REVERSED
        if mesh is None:
            box = Bnd_Box()
            BRepBndLib.AddOptimal_s(face, box)
            bounds = [*box.CornerMin().Coord(), *box.CornerMax().Coord()]
            planar_fallback.append(bounds)
            for points in fallback_triangles(face, bounds, deflection):
                a, b, c = (add(point) for point in points)
                indices.extend((a, c, b) if reversed_face else (a, b, c))
        else:
            nodes = [add(mesh.Node(i).Transformed(location.Transformation()).Coord())
                     for i in range(1, mesh.NbNodes() + 1)]
            for i in range(1, mesh.NbTriangles() + 1):
                a, b, c = (nodes[j - 1] for j in mesh.Triangle(i).Get())
                if len({a, b, c}) == 3:
                    indices.extend((a, c, b) if reversed_face else (a, b, c))
        explorer.Next()
    return vertices, indices, planar_fallback


def vertical_hits(shape, x, y):
    probe = IntCurvesFace_ShapeIntersector()
    probe.Load(shape, 0.00001)
    probe.Perform(gp_Lin(gp_Pnt(x, y, 0), gp_Dir(0, 0, 1)), -220, -70)
    return sorted({round(probe.Pnt(i).Z(), 4) for i in range(1, probe.NbPnt() + 1)})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("step", type=Path)
    cli.add_argument("--output", type=Path, default=Path(__file__).with_name("model.json"))
    cli.add_argument("--deflection", type=float, default=0.085)
    args = cli.parse_args()
    digest = hashlib.sha256(args.step.read_bytes()).hexdigest()
    if digest != EXPECTED_SHA:
        cli.error("The working-part map is keyed to the exact submitted Assembly 69.step SHA-256.")
    reader = STEPControl_Reader()
    reader.ReadFile(str(args.step))
    reader.TransferRoots()
    assembly = list(solids(reader.OneShape()))
    if len(assembly) != 109:
        raise ValueError("The STEP importer returned an unexpected solid count.")
    parts = []
    for index, (key, label, group, collidable) in PARTS.items():
        shape = assembly[index]
        box = Bnd_Box()
        BRepBndLib.AddOptimal_s(shape, box)
        vertices, indices, planar_fallback = tessellate(shape, args.deflection)
        parts.append(dict(key=key, label=label, group=group, solid=index, collision=collidable,
                          bounds=[*box.CornerMin().Coord(), *box.CornerMax().Coord()],
                          vertices=vertices, indices=indices, planarFallback=planar_fallback))
    probes = {}
    for name, (x, y, _) in STATIONS.items():
        probes[name] = {PARTS[index][0]: vertical_hits(assembly[index], x, y)
                        for index in (77, 64, 83, 96)}
    probes["outlets"] = [vertical_hits(assembly[64], x, y) for x, y in OUTLETS]
    model = dict(step="Assembly 69.step", sha256=digest, solids=len(assembly),
                 units="mm", deflection=args.deflection, parts=parts, probes=probes,
                 diskCenter=DISK_CENTER, feedCenter=FEED_CENTER, stations=STATIONS,
                 lamps=LED_CENTERS, photocell=RECEIVER, exits=OUTLETS)
    args.output.write_text(json.dumps(model, separators=(",", ":")) + "\n")
    print(f"{len(assembly)} CAD solids, {len(parts)} assembly meshes, "
          f"{sum(len(p['indices']) // 3 for p in parts):,} triangles")
    print(json.dumps(probes, indent=2))


if __name__ == "__main__":
    main()
