"""Tests for CV tracking, duplicate-count prevention, ROI polygons, and PCU density."""

from app.services.cv.indian_classes import get_pcu
from app.services.cv.tracker import ByteTrackLite, RawDetection
from app.services.cv.zone_analyzer import (
    crossed_stop_line,
    estimate_bbox_occupancy_pct,
    is_bbox_in_roi,
    point_in_polygon,
)
from app.services.density import calculate_density, classify_congestion


def test_roi_polygon_irregular_lane_support():
    roi = [[0.15, 0.2], [0.85, 0.2], [0.95, 0.95], [0.05, 0.95]]
    assert point_in_polygon(0.5, 0.5, roi) is True
    assert point_in_polygon(0.02, 0.1, roi) is False
    assert is_bbox_in_roi([0.4, 0.4, 0.55, 0.65], roi) is True
    assert is_bbox_in_roi([0.01, 0.01, 0.08, 0.12], roi) is False


def test_stop_line_crossing_detection():
    stop_line = [[0.1, 0.7], [0.9, 0.7]]
    assert crossed_stop_line((0.5, 0.65), (0.5, 0.75), stop_line) is True
    assert crossed_stop_line((0.5, 0.40), (0.5, 0.60), stop_line) is False


def test_bbox_occupancy_handles_overlap_without_double_count():
    roi = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
    single_occ = estimate_bbox_occupancy_pct([[0.2, 0.2, 0.6, 0.6]], roi, grid_res=25)
    overlap_occ = estimate_bbox_occupancy_pct(
        [[0.2, 0.2, 0.6, 0.6], [0.2, 0.2, 0.6, 0.6]], roi, grid_res=25
    )
    assert abs(single_occ - overlap_occ) < 0.01
    assert 12.0 <= single_occ <= 20.0


def test_bytetrack_prevents_duplicate_vehicle_counting():
    tracker = ByteTrackLite(
        high_thresh=0.45,
        low_thresh=0.15,
        roi_polygon=[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]],
        pixels_per_meter=None,  # Uncalibrated -> speed must stay None
    )
    # Same motorcycle moving slowly down frame across 6 frames
    for i in range(6):
        y = 0.25 + i * 0.04
        dets = [RawDetection("motorcycle", 0.85, [0.40, y, 0.48, y + 0.10])]
        tracks = tracker.update(dets, timestamp_sec=float(i) * 0.2)

    assert len(tracks) == 1
    assert tracks[0].speed_kmph is None  # Honest: no fake speed when uncalibrated
    assert tracker.unique_counts_by_class.get("motorcycle", 0) == 1
    assert len(tracker.unique_counted_ids) == 1


def test_bytetrack_computes_speed_when_calibrated():
    tracker = ByteTrackLite(pixels_per_meter=10.0, frame_width_px=1000, frame_height_px=1000)
    tracker.update([RawDetection("car", 0.9, [0.4, 0.2, 0.5, 0.3])], timestamp_sec=0.0)
    # Move 20 px vertically in 1.0 sec = 2.0 m/s = 7.2 km/h
    tracks = tracker.update([RawDetection("car", 0.9, [0.4, 0.22, 0.5, 0.32])], timestamp_sec=1.0)
    assert tracks[0].speed_kmph is not None
    assert 6.5 <= tracks[0].speed_kmph <= 8.0


def test_indian_pcu_density_and_congestion_levels():
    assert get_pcu("motorcycle") == 0.5
    assert get_pcu("auto_rickshaw") == 1.0
    assert get_pcu("bus") == 3.0

    low = calculate_density({"motorcycle": 3, "car": 1}, arrival_rate_per_min=3.0)
    assert low.congestion_level == "LOW"
    assert low.total_vehicles == 4

    # Mixed heavy Indian peak load (buses + trucks + autos + motorcycles)
    heavy = calculate_density(
        {"motorcycle": 24, "scooter": 14, "car": 16, "auto_rickshaw": 12, "bus": 5, "truck": 4, "pedestrian": 10},
        arrival_rate_per_min=38.0,
        prev_score=65.0,
    )
    assert heavy.total_vehicles == 75  # pedestrians excluded from motorized count
    assert heavy.pcu_total > 70.0
    assert heavy.congestion_level in {"HIGH", "SEVERE"}
    assert classify_congestion(85.0) == "SEVERE"
    assert classify_congestion(15.0) == "LOW"
