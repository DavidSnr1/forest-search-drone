"""
Missionsplanung: berechnet eine flächendeckende Abflugroute (Boustrophedon /
"Mäander"-Muster) für ein gegebenes Suchgebiet.

Reine Geometrie, keine ROS-Abhängigkeit. Nimmt ein Polygon (Liste von
(x, y)-Punkten in Metern, lokales ENU-Koordinatensystem) und gibt eine
geordnete Liste von Wegpunkten zurück, die das Gebiet mit einem gegebenen
Bahnabstand abdeckt.

Später in ROS 2: ein Node liest das Suchgebiet, ruft
`plan_boustrophedon_path()` auf und gibt die Wegpunkte an den Offboard
Controller. Achtung: PX4 rechnet lokal in NED (x = Nord, y = Ost, z = unten),
hier ist ENU (x = Ost, y = Nord). Die Umrechnung passiert an der Node-Grenze.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from shapely.geometry import LineString, Polygon

# Toleranz in Metern für "liegt im Gebiet" (Rundung an den Rändern)
_INSIDE_TOLERANCE_M = 0.01


@dataclass(frozen=True)
class Waypoint:
    x: float
    y: float
    altitude: float


def sweep_spacing_from_camera(altitude: float, fov_deg: float, overlap: float = 0.2) -> float:
    """
    Berechnet den Bahnabstand aus Flughöhe und Kamera-Sichtfeld, mit
    Overlap-Sicherheitsmarge (z.B. 0.2 = 20% Überlappung zwischen
    benachbarten Bahnen, damit nichts durchrutscht).

    fov_deg: horizontales Sichtfeld der Kamera in Grad.
    """
    footprint_width = 2 * altitude * math.tan(math.radians(fov_deg) / 2)
    return footprint_width * (1 - overlap)


def plan_boustrophedon_path(
    polygon_points: list[tuple[float, float]],
    altitude: float,
    lane_spacing: float,
) -> list[Waypoint]:
    """
    Erzeugt ein Mäander-Muster über das gegebene Polygon.

    Ansatz: Über die Höhe des Gebiets werden so viele waagerechte Bahnen
    gelegt, dass der Abstand höchstens `lane_spacing` ist, gleichmäßig
    verteilt (beide Ränder sind damit abgedeckt). Jede Bahn wird mit dem
    Polygon geschnitten, die Flugrichtung wechselt von Bahn zu Bahn.

    Sicherheit: Jede Strecke zwischen zwei Wegpunkten muss im Gebiet liegen.
    Das ist bei konvexen Gebieten immer erfüllt. Bei nicht-konvexen Gebieten
    (z.B. U-Form) würde der Weg über Gelände außerhalb führen; dann gibt es
    einen ValueError, und das Gebiet muss in konvexe Teilgebiete geteilt werden.
    """
    if len(polygon_points) < 3:
        raise ValueError("Ein Polygon braucht mindestens 3 Punkte")
    if lane_spacing <= 0:
        raise ValueError("Bahnabstand muss größer als 0 sein")

    poly = Polygon(polygon_points)
    if not poly.is_valid:
        raise ValueError("Polygon ist ungültig (z.B. selbstüberschneidend)")

    min_x, min_y, max_x, max_y = poly.bounds
    height = max_y - min_y

    # So viele Bahnen, dass der Abstand nie größer als lane_spacing ist,
    # gleichmäßig verteilt: erste Bahn einen halben Abstand über dem unteren
    # Rand, letzte einen halben Abstand unter dem oberen.
    lane_count = max(1, math.ceil(height / lane_spacing))
    actual_spacing = height / lane_count

    waypoints: list[Waypoint] = []
    left_to_right = True

    for i in range(lane_count):
        y = min_y + (i + 0.5) * actual_spacing
        scan_line = LineString([(min_x - 1.0, y), (max_x + 1.0, y)])
        segments = sorted(_extract_segments(poly.intersection(scan_line)))
        if not segments:
            continue

        if not left_to_right:
            segments = [(end, start) for start, end in reversed(segments)]

        for seg_start_x, seg_end_x in segments:
            waypoints.append(Waypoint(seg_start_x, y, altitude))
            waypoints.append(Waypoint(seg_end_x, y, altitude))

        left_to_right = not left_to_right

    _check_path_inside(poly, waypoints)
    return waypoints


def _check_path_inside(poly: Polygon, waypoints: list[Waypoint]) -> None:
    """Wirft ValueError, wenn irgendeine Teilstrecke das Gebiet verlässt."""
    area = poly.buffer(_INSIDE_TOLERANCE_M)
    for a, b in zip(waypoints, waypoints[1:]):
        leg = LineString([(a.x, a.y), (b.x, b.y)])
        if not area.contains(leg):
            raise ValueError(
                "Suchweg würde das Gebiet verlassen (Gebiet nicht konvex). "
                "Bitte in konvexe Teilgebiete aufteilen."
            )


def _extract_segments(intersection) -> list[tuple[float, float]]:
    """Wandelt das Ergebnis von poly.intersection(scan_line) in eine Liste
    von (x_start, x_end)-Paaren um. Robust gegen leere oder mehrteilige
    Schnittmengen (z.B. bei nicht-konvexen Polygonen mit Einbuchtungen)."""
    if intersection.is_empty:
        return []

    geom_type = intersection.geom_type
    if geom_type == "LineString":
        xs = [p[0] for p in intersection.coords]
        return [(min(xs), max(xs))]
    if geom_type == "MultiLineString":
        result = []
        for line in intersection.geoms:
            xs = [p[0] for p in line.coords]
            result.append((min(xs), max(xs)))
        return result
    # Punkt-Berührung (Polygon-Ecke) o.ä. -> ignorieren, kein Flugsegment
    return []
