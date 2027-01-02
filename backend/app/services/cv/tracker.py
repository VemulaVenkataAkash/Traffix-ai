"""ByteTrack-inspired two-stage multi-object tracker for Indian mixed traffic.

Prevents duplicate counting of the same vehicle across consecutive frames, tracks
direction of movement, estimates queue dwell time, and calculates speed ONLY when
physical camera calibration (pixels_per_meter) is provided.
"""

from dataclasses import dataclass, field
from typing import Optional

from app.services.cv.zone_analyzer import bbox_anchor_point, crossed_stop_line, is_bbox_in_roi


@dataclass
class RawDetection:
    vehicle_class: str
    confidence: float
    bbox: list[float]  # [x1, y1, x2, y2] normalized 0..1


@dataclass
class TrackState:
    track_id: int
    vehicle_class: str
    confidence: float
    bbox: list[float]
    prev_anchor: tuple[float, float]
    curr_anchor: tuple[float, float]
    velocity: tuple[float, float] = (0.0, 0.0)
    age_frames: int = 1
    missed_frames: int = 0
    in_roi: bool = True
    counted_in_roi: bool = False
    crossed_stop: bool = False
    dwell_seconds: float = 0.0
    movement_direction: str = "approaching"
    speed_kmph: Optional[float] = None
    last_ts: float = 0.0
    class_votes: dict[str, int] = field(default_factory=dict)

    def majority_class(self) -> str:
        if not self.class_votes:
            return self.vehicle_class
        return max(self.class_votes.items(), key=lambda kv: kv[1])[0]


def compute_iou(a: list[float], b: list[float]) -> float:
    x1 = max(a[0], b[0])
    y1 = max(a[1], b[1])
    x2 = min(a[2], b[2])
    y2 = min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


def _predict_bbox(track: TrackState) -> list[float]:
    vx, vy = track.velocity
    return [
        track.bbox[0] + vx,
        track.bbox[1] + vy,
        track.bbox[2] + vx,
        track.bbox[3] + vy,
    ]


class ByteTrackLite:
    """Two-stage high/low confidence association tracker with duplicate-count prevention."""

    def __init__(
        self,
        high_thresh: float = 0.45,
        low_thresh: float = 0.15,
        match_iou_thresh: float = 0.25,
        max_missed_frames: int = 12,
        roi_polygon: Optional[list[list[float]]] = None,
        stop_line: Optional[list[list[float]]] = None,
        pixels_per_meter: Optional[float] = None,
        frame_width_px: int = 1280,
        frame_height_px: int = 720,
    ) -> None:
        self.high_thresh = high_thresh
        self.low_thresh = low_thresh
        self.match_iou_thresh = match_iou_thresh
        self.max_missed_frames = max_missed_frames
        self.roi_polygon = roi_polygon or [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
        self.stop_line = stop_line or [[0.08, 0.72], [0.92, 0.72]]
        self.pixels_per_meter = pixels_per_meter
        self.frame_width_px = frame_width_px
        self.frame_height_px = frame_height_px

        self._next_id = 1
        self.tracks: dict[int, TrackState] = {}
        self.unique_counted_ids: set[int] = set()
        self.unique_counts_by_class: dict[str, int] = {}
        self.stop_line_crossings: int = 0

    def _greedy_match(
        self,
        track_ids: list[int],
        detections: list[RawDetection],
        iou_thresh: float,
    ) -> tuple[list[tuple[int, int]], set[int], set[int]]:
        if not track_ids or not detections:
            return [], set(track_ids), set(range(len(detections)))

        pairs: list[tuple[float, int, int]] = []
        for tid in track_ids:
            pred_box = _predict_bbox(self.tracks[tid])
            for didx, det in enumerate(detections):
                iou = compute_iou(pred_box, det.bbox)
                if iou >= iou_thresh:
                    pairs.append((iou, tid, didx))

        pairs.sort(key=lambda p: p[0], reverse=True)
        matched: list[tuple[int, int]] = []
        used_tracks: set[int] = set()
        used_dets: set[int] = set()

        for _iou, tid, didx in pairs:
            if tid in used_tracks or didx in used_dets:
                continue
            used_tracks.add(tid)
            used_dets.add(didx)
            matched.append((tid, didx))

        unmatched_tracks = set(track_ids) - used_tracks
        unmatched_dets = set(range(len(detections))) - used_dets
        return matched, unmatched_tracks, unmatched_dets

    def update(self, detections: list[RawDetection], timestamp_sec: float) -> list[TrackState]:
        """Process one frame's detections and return currently active tracks."""
        high_dets = [d for d in detections if d.confidence >= self.high_thresh]
        low_dets = [d for d in detections if self.low_thresh <= d.confidence < self.high_thresh]

        active_ids = list(self.tracks.keys())
        matched_high, unmatched_tids, unmatched_high_idx = self._greedy_match(
            active_ids, high_dets, self.match_iou_thresh
        )

        # Stage 2: Recover occluded/blurry Indian traffic tracks using low-confidence boxes
        matched_low, remaining_tids, _ = self._greedy_match(
            list(unmatched_tids), low_dets, max(0.15, self.match_iou_thresh - 0.1)
        )

        newly_counted_events: list[tuple[int, str]] = []

        for tid, didx in matched_high:
            self._update_track(self.tracks[tid], high_dets[didx], timestamp_sec, newly_counted_events)
        for tid, didx in matched_low:
            self._update_track(self.tracks[tid], low_dets[didx], timestamp_sec, newly_counted_events)

        for tid in remaining_tids:
            tr = self.tracks[tid]
            tr.missed_frames += 1
            tr.bbox = _predict_bbox(tr)
            if tr.missed_frames > self.max_missed_frames:
                del self.tracks[tid]

        # Spawn new tracks only from unmatched high-confidence detections
        for didx in unmatched_high_idx:
            det = high_dets[didx]
            anchor = bbox_anchor_point(det.bbox)
            in_roi = is_bbox_in_roi(det.bbox, self.roi_polygon)
            tr = TrackState(
                track_id=self._next_id,
                vehicle_class=det.vehicle_class,
                confidence=det.confidence,
                bbox=list(det.bbox),
                prev_anchor=anchor,
                curr_anchor=anchor,
                in_roi=in_roi,
                last_ts=timestamp_sec,
                class_votes={det.vehicle_class: 1},
            )
            self._next_id += 1
            if in_roi:
                self._mark_counted(tr, newly_counted_events)
            self.tracks[tr.track_id] = tr

        return list(self.tracks.values())

    def _mark_counted(self, tr: TrackState, events: list[tuple[int, str]]) -> None:
        if tr.track_id not in self.unique_counted_ids:
            self.unique_counted_ids.add(tr.track_id)
            tr.counted_in_roi = True
            cls = tr.majority_class()
            self.unique_counts_by_class[cls] = self.unique_counts_by_class.get(cls, 0) + 1
            events.append((tr.track_id, cls))

    def _update_track(
        self,
        tr: TrackState,
        det: RawDetection,
        timestamp_sec: float,
        events: list[tuple[int, str]],
    ) -> None:
        dt = max(0.01, timestamp_sec - tr.last_ts) if tr.age_frames >= 1 and timestamp_sec > tr.last_ts else 0.2
        new_anchor = bbox_anchor_point(det.bbox)
        dx = new_anchor[0] - tr.curr_anchor[0]
        dy = new_anchor[1] - tr.curr_anchor[1]

        # Smooth velocity estimate (EMA)
        alpha = 0.6
        tr.velocity = (
            alpha * dx + (1.0 - alpha) * tr.velocity[0],
            alpha * dy + (1.0 - alpha) * tr.velocity[1],
        )
        tr.prev_anchor = tr.curr_anchor
        tr.curr_anchor = new_anchor
        tr.bbox = list(det.bbox)
        tr.confidence = det.confidence
        tr.class_votes[det.vehicle_class] = tr.class_votes.get(det.vehicle_class, 0) + 1
        tr.vehicle_class = tr.majority_class()
        tr.age_frames += 1
        tr.missed_frames = 0
        tr.last_ts = timestamp_sec

        # Movement direction from normalized vector
        if abs(dx) < 0.004 and abs(dy) < 0.004:
            tr.movement_direction = "stationary"
            tr.dwell_seconds += dt
        elif abs(dy) >= abs(dx):
            tr.movement_direction = "approaching" if dy > 0 else "departing"
        else:
            tr.movement_direction = "turning_right" if dx > 0 else "turning_left"

        # Speed estimation ONLY when physical camera calibration exists
        if self.pixels_per_meter and self.pixels_per_meter > 0:
            dist_px = ((dx * self.frame_width_px) ** 2 + (dy * self.frame_height_px) ** 2) ** 0.5
            dist_m = dist_px / self.pixels_per_meter
            speed_mps = dist_m / dt
            tr.speed_kmph = round(min(140.0, speed_mps * 3.6), 1)
        else:
            tr.speed_kmph = None

        tr.in_roi = is_bbox_in_roi(tr.bbox, self.roi_polygon)
        if tr.in_roi:
            self._mark_counted(tr, events)

        if not tr.crossed_stop and crossed_stop_line(tr.prev_anchor, tr.curr_anchor, self.stop_line):
            tr.crossed_stop = True
            self.stop_line_crossings += 1
