import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from logic.mission_planning import plan_boustrophedon_path, sweep_spacing_from_camera


def test_sweep_spacing_reasonable():
    # 20m Höhe, 60° FOV, 20% Overlap -> Bahnabstand sollte im Bereich
    # weniger Meter bis niedriger zweistelliger Meter liegen
    spacing = sweep_spacing_from_camera(altitude=20.0, fov_deg=60.0, overlap=0.2)
    assert 10.0 < spacing < 25.0


def test_boustrophedon_covers_square():
    square = [(0, 0), (100, 0), (100, 100), (0, 100)]
    waypoints = plan_boustrophedon_path(square, altitude=15.0, lane_spacing=10.0)

    assert len(waypoints) > 0
    # Alle Wegpunkte müssen innerhalb (oder auf dem Rand) des Quadrats liegen
    for wp in waypoints:
        assert -0.5 <= wp.x <= 100.5
        assert -0.5 <= wp.y <= 100.5
        assert wp.altitude == 15.0


def test_boustrophedon_alternates_direction():
    square = [(0, 0), (100, 0), (100, 100), (0, 100)]
    waypoints = plan_boustrophedon_path(square, altitude=15.0, lane_spacing=20.0)

    # Erste Bahn: links -> rechts, zweite Bahn: rechts -> links
    first_lane_start_x = waypoints[0].x
    first_lane_end_x = waypoints[1].x
    second_lane_start_x = waypoints[2].x

    assert first_lane_start_x < first_lane_end_x
    assert second_lane_start_x > first_lane_end_x - 1  # zweite Bahn startet "rechts"


def test_rejects_invalid_polygon():
    import pytest

    with pytest.raises(ValueError):
        plan_boustrophedon_path([(0, 0), (1, 1)], altitude=10.0, lane_spacing=5.0)


import pytest
from shapely.geometry import LineString, Polygon


def test_lanes_cover_whole_height():
    # 100 m hoch, 30 m Bahnabstand: auch der obere Rand muss abgedeckt sein
    square = [(0, 0), (100, 0), (100, 100), (0, 100)]
    spacing = 30.0
    waypoints = plan_boustrophedon_path(square, altitude=30.0, lane_spacing=spacing)
    lane_ys = sorted({round(wp.y, 6) for wp in waypoints})
    for i in range(201):
        y = i * 0.5
        assert min(abs(y - ly) for ly in lane_ys) <= spacing / 2 + 1e-6, f"y={y} nicht abgedeckt"


def test_all_legs_stay_inside_convex_area():
    area = [(0, 0), (120, 10), (140, 90), (30, 110), (-10, 50)]
    waypoints = plan_boustrophedon_path(area, altitude=30.0, lane_spacing=15.0)
    poly = Polygon(area).buffer(0.01)
    for a, b in zip(waypoints, waypoints[1:]):
        assert poly.contains(LineString([(a.x, a.y), (b.x, b.y)]))


def test_rejects_area_where_path_would_leave_it():
    # U-Form: zwischen den Schenkeln liegt Gelände außerhalb des Gebiets
    u_shape = [(0, 0), (100, 0), (100, 100), (60, 100), (60, 40), (40, 40), (40, 100), (0, 100)]
    with pytest.raises(ValueError):
        plan_boustrophedon_path(u_shape, altitude=30.0, lane_spacing=10.0)
