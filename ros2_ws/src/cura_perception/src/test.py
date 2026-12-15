import argparse
import sys
import time
from pathlib import Path

import cv2
from ultralytics import YOLO


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL = BASE_DIR / "best.pt"
CONFIDENCE_THRESHOLD = 0.75
IOU_THRESHOLD = 0.45
IMAGE_SIZE = 640
CONFIRMATION_FRAMES = 2
TRACK_IOU_THRESHOLD = 0.35


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Real-time medicine detection with YOLO")
    parser.add_argument(
        "source",
        nargs="?",
        default="0",
        help="Camera index, image path, video path, or stream URL (default: 0)",
    )
    parser.add_argument("--model", default=str(DEFAULT_MODEL), help="Path to the YOLO model")
    parser.add_argument("--conf", type=float, default=CONFIDENCE_THRESHOLD)
    parser.add_argument("--iou", type=float, default=IOU_THRESHOLD)
    parser.add_argument("--imgsz", type=int, default=IMAGE_SIZE)
    parser.add_argument("--camera-width", type=int, default=1280)
    parser.add_argument("--camera-height", type=int, default=720)
    parser.add_argument("--camera-fps", type=int, default=30)
    parser.add_argument("--device", default=None, help="Inference device, for example cpu, 0, or 0,1")
    parser.add_argument("--confirm", type=int, default=CONFIRMATION_FRAMES)
    parser.add_argument("--track-iou", type=float, default=TRACK_IOU_THRESHOLD)
    parser.add_argument(
        "--allow-uniform",
        action="store_true",
        help="Allow uniform bright boxes; disabled by default to suppress lights and reflections",
    )
    parser.add_argument("--save", action="store_true", help="Save the processed output")
    parser.add_argument("--output", default="detected_output.mp4", help="Output video path")
    parser.add_argument("--tta", action="store_true", help="Enable test-time augmentation (slower)")
    return parser


def resolve_source(source: str):
    if source.isdigit():
        return int(source)
    return source


def box_iou(first, second) -> float:
    x1 = max(first[0], second[0])
    y1 = max(first[1], second[1])
    x2 = min(first[2], second[2])
    y2 = min(first[3], second[3])
    intersection = max(0, x2 - x1) * max(0, y2 - y1)
    first_area = max(0, first[2] - first[0]) * max(0, first[3] - first[1])
    second_area = max(0, second[2] - second[0]) * max(0, second[3] - second[1])
    union = first_area + second_area - intersection
    return intersection / union if union > 0 else 0.0


def is_uniform_bright_box(frame, box) -> bool:
    height, width = frame.shape[:2]
    x1, y1, x2, y2 = map(int, box)
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(width, x2), min(height, y2)
    if x2 <= x1 or y2 <= y1:
        return False

    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return False

    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    gray_mean = float(gray.mean())
    gray_std = float(gray.std())
    saturation_mean = float(hsv[:, :, 1].mean())
    return gray_mean > 220.0 and gray_std < 12.0 and saturation_mean < 20.0


def extract_detections(frame, result, reject_uniform: bool):
    boxes = result.boxes
    if boxes is None or len(boxes) == 0:
        return []

    detections = []
    for box, score, class_id in zip(
        boxes.xyxy.cpu().numpy(),
        boxes.conf.cpu().numpy(),
        boxes.cls.cpu().numpy().astype(int),
    ):
        confidence = float(score)
        box = tuple(map(float, box))
        if reject_uniform and is_uniform_bright_box(frame, box):
            continue
        detections.append((box, confidence, result.names.get(int(class_id), str(int(class_id)))))
    return detections


class StableTracker:
    def __init__(self, confirmation_frames: int, iou_threshold: float):
        self.confirmation_frames = confirmation_frames
        self.iou_threshold = iou_threshold
        self.tracks = []
        self.next_id = 1

    def update(self, detections):
        matched_track_ids = set()

        for box, confidence, label in detections:
            best_track = None
            best_iou = 0.0
            for track in self.tracks:
                iou = box_iou(box, track["box"])
                if iou > best_iou:
                    best_iou = iou
                    best_track = track

            if best_track is not None and best_iou >= self.iou_threshold:
                best_track["box"] = box
                best_track["confidence"] = max(float(confidence), float(best_track["confidence"]))
                best_track["label"] = label
                best_track["hits"] += 1
                best_track["missing"] = 0
                matched_track_ids.add(best_track["id"])
            else:
                self.tracks.append(
                    {
                        "id": self.next_id,
                        "box": box,
                        "confidence": confidence,
                        "label": label,
                        "hits": 1,
                        "missing": 0,
                    }
                )
                matched_track_ids.add(self.next_id)
                self.next_id += 1

        remaining_tracks = []
        for track in self.tracks:
            if track["id"] not in matched_track_ids:
                track["missing"] += 1
            if track["missing"] <= 4:
                remaining_tracks.append(track)
        self.tracks = remaining_tracks

        return [track for track in self.tracks if track["hits"] >= self.confirmation_frames]


def draw_detections(frame, detections) -> int:
    for box, confidence, label in detections:
        x1, y1, x2, y2 = map(int, box)
        text = f"{label} {confidence:.1%}"

        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
        (text_width, text_height), baseline = cv2.getTextSize(
            text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2
        )
        label_y = max(y1 - text_height - baseline - 4, 0)
        cv2.rectangle(
            frame,
            (x1, label_y),
            (x1 + text_width + 8, label_y + text_height + baseline + 4),
            (0, 255, 0),
            cv2.FILLED,
        )
        cv2.putText(
            frame,
            text,
            (x1 + 4, label_y + text_height + 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (0, 0, 0),
            2,
            cv2.LINE_AA,
        )

    return len(detections)


def open_camera(index: int, args: argparse.Namespace) -> cv2.VideoCapture:
    capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if not capture.isOpened():
        capture.release()
        capture = cv2.VideoCapture(index)

    capture.set(cv2.CAP_PROP_FRAME_WIDTH, args.camera_width)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, args.camera_height)
    capture.set(cv2.CAP_PROP_FPS, args.camera_fps)
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return capture


def main() -> int:
    args = build_parser().parse_args()

    model_path = Path(args.model)
    if not model_path.is_absolute():
        model_path = BASE_DIR / model_path
    if not model_path.is_file():
        print(f"Error: model not found: {model_path}", file=sys.stderr)
        return 1

    if not 0.0 < args.conf <= 1.0:
        print("Error: --conf must be greater than 0 and at most 1", file=sys.stderr)
        return 1
    if not 0.0 < args.iou <= 1.0:
        print("Error: --iou must be greater than 0 and at most 1", file=sys.stderr)
        return 1
    if args.confirm < 1:
        print("Error: --confirm must be at least 1", file=sys.stderr)
        return 1
    if not 0.0 < args.track_iou <= 1.0:
        print("Error: --track-iou must be greater than 0 and at most 1", file=sys.stderr)
        return 1
    if args.imgsz < 32:
        print("Error: --imgsz must be at least 32", file=sys.stderr)
        return 1

    try:
        model = YOLO(str(model_path))
        print(f"Loaded model: {model_path}")
        print(
            f"Confidence: {args.conf:.2f} | IoU: {args.iou:.2f} | "
            f"Image size: {args.imgsz} | Confirmation frames: {args.confirm}"
        )
    except Exception as exc:
        print(f"Error: could not load model: {exc}", file=sys.stderr)
        return 1

    source = resolve_source(args.source)
    is_camera = isinstance(source, int)
    is_image = isinstance(source, str) and Path(source).is_file() and Path(source).suffix.lower() in {
        ".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"
    }

    if is_image:
        frame = cv2.imread(source)
        if frame is None:
            print(f"Error: could not read image: {source}", file=sys.stderr)
            return 1

        results = model.predict(
            frame,
            conf=args.conf,
            iou=args.iou,
            imgsz=args.imgsz,
            device=args.device,
            augment=args.tta,
            verbose=False,
            max_det=100,
        )
        detections = extract_detections(
            frame,
            results[0],
            reject_uniform=not args.allow_uniform,
        )
        detection_count = draw_detections(frame, detections)
        cv2.putText(
            frame,
            f"Detections: {detection_count}",
            (15, 35),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 255, 255),
            2,
            cv2.LINE_AA,
        )
        cv2.imshow("Medicine Detection", frame)
        cv2.waitKey(0)
        cv2.destroyAllWindows()
        print(f"Detected {detection_count} object(s)")
        return 0

    capture = open_camera(source, args) if is_camera else cv2.VideoCapture(source)
    if not capture.isOpened():
        print(f"Error: could not open source: {args.source}", file=sys.stderr)
        capture.release()
        return 1

    if not is_camera:
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    writer = None
    if args.save:
        frame_width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        frame_height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if frame_width == 0 or frame_height == 0:
            frame_width, frame_height = args.camera_width, args.camera_height

        output_path = Path(args.output)
        if not output_path.is_absolute():
            output_path = BASE_DIR / output_path
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(
            str(output_path),
            fourcc,
            args.camera_fps if is_camera else capture.get(cv2.CAP_PROP_FPS),
            (frame_width, frame_height),
        )
        if not writer.isOpened():
            print(f"Error: could not open output: {output_path}", file=sys.stderr)
            capture.release()
            return 1

    tracker = StableTracker(args.confirm, args.track_iou)
    previous_time = time.perf_counter()
    try:
        while True:
            success, frame = capture.read()
            if not success:
                if not is_camera:
                    print("End of input source")
                else:
                    print("Error: camera disconnected or frame unavailable")
                break

            results = model.predict(
                frame,
                conf=args.conf,
                iou=args.iou,
                imgsz=args.imgsz,
                device=args.device,
                augment=args.tta,
                verbose=False,
                max_det=100,
                stream=True,
            )
            result = next(results)
            raw_detections = extract_detections(
                frame,
                result,
                reject_uniform=not args.allow_uniform,
            )
            confirmed_tracks = tracker.update(raw_detections)
            confirmed_detections = [
                (track["box"], track["confidence"], track["label"])
                for track in confirmed_tracks
            ]
            detection_count = draw_detections(frame, confirmed_detections)

            current_time = time.perf_counter()
            elapsed = current_time - previous_time
            previous_time = current_time
            fps = 1.0 / elapsed if elapsed > 0 else 0.0
            cv2.putText(
                frame,
                f"FPS: {fps:.1f}  Detections: {detection_count}",
                (15, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.75,
                (0, 255, 255),
                2,
                cv2.LINE_AA,
            )

            cv2.imshow("Medicine Detection", frame)
            if writer is not None:
                writer.write(frame)

            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("s"):
                filename = BASE_DIR / f"capture_{int(time.time())}.jpg"
                cv2.imwrite(str(filename), frame)
                print(f"Saved frame: {filename}")
    finally:
        capture.release()
        if writer is not None:
            writer.release()
        cv2.destroyAllWindows()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
