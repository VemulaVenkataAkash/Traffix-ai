"""Indian urban traffic vehicle taxonomy, PCU weights, and YOLO class mapping.

PCU (Passenger Car Unit) factors adapted from IRC:106-1990 (Guidelines for
Capacity of Urban Roads in Plain Areas) for mixed Indian urban traffic.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class VehicleClassSpec:
    key: str
    label: str
    pcu: float
    footprint_m2: float  # Approximate road area footprint for occupancy calc
    color_hex: str
    avg_length_m: float


INDIAN_VEHICLE_CLASSES: dict[str, VehicleClassSpec] = {
    "motorcycle": VehicleClassSpec("motorcycle", "Motorcycle", 0.5, 1.8, "#38bdf8", 2.1),
    "scooter": VehicleClassSpec("scooter", "Scooter", 0.5, 1.6, "#818cf8", 1.9),
    "car": VehicleClassSpec("car", "Car / SUV", 1.0, 8.2, "#34d399", 4.4),
    "auto_rickshaw": VehicleClassSpec("auto_rickshaw", "Auto-Rickshaw", 1.0, 3.9, "#fbbf24", 2.7),
    "bus": VehicleClassSpec("bus", "City Bus", 3.0, 29.0, "#f97316", 11.2),
    "truck": VehicleClassSpec("truck", "Truck / HCV", 3.0, 24.0, "#ef4444", 8.8),
    "bicycle": VehicleClassSpec("bicycle", "Bicycle", 0.5, 1.1, "#a3e635", 1.7),
    "pedestrian": VehicleClassSpec("pedestrian", "Pedestrian", 0.2, 0.45, "#f472b6", 0.6),
}

VEHICLE_CLASS_KEYS: tuple[str, ...] = tuple(INDIAN_VEHICLE_CLASSES.keys())

# Standard COCO class ID -> TRAFFIX AI class key (baseline before Indian fine-tuning)
# NOTE: Standard COCO lacks 'auto_rickshaw' and 'scooter' classes. A custom fine-tuned
# Indian traffic YOLO checkpoint (e.g., trained on IDD - India Driving Dataset) should
# expose those classes directly.
COCO_TO_TRAFFIX_CLASS: dict[int, str] = {
    0: "pedestrian",
    1: "bicycle",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
}

# Typical Indian urban junction traffic composition weights (used ONLY in demo mode)
DEFAULT_INDIAN_MIX_WEIGHTS: dict[str, float] = {
    "motorcycle": 0.31,
    "scooter": 0.16,
    "car": 0.20,
    "auto_rickshaw": 0.14,
    "bus": 0.04,
    "truck": 0.03,
    "bicycle": 0.04,
    "pedestrian": 0.08,
}


def get_pcu(vehicle_class: str, custom_weights: dict[str, float] | None = None) -> float:
    if custom_weights and vehicle_class in custom_weights:
        return float(custom_weights[vehicle_class])
    spec = INDIAN_VEHICLE_CLASSES.get(vehicle_class)
    return spec.pcu if spec else 1.0


def get_footprint_m2(vehicle_class: str) -> float:
    spec = INDIAN_VEHICLE_CLASSES.get(vehicle_class)
    return spec.footprint_m2 if spec else 6.0
