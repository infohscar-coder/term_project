"""ResNet-18 (cat vs dog) and YOLOv8 detection. Heavy deps are imported lazily; failures raise VisionUnavailable."""
import base64
import io

from core.config import MODELS_DIR

MAX_BYTES = 10 * 1024 * 1024
_cache: dict = {}


class VisionUnavailable(RuntimeError):
    """Missing dependency / weights / bad image — shown to the user as a clear message."""


def _open_image(data: bytes):
    if not data:
        raise VisionUnavailable("The uploaded image is empty.")
    if len(data) > MAX_BYTES:
        raise VisionUnavailable("Image is too large (max 10 MB).")
    try:
        from PIL import Image

        return Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as e:  # noqa: BLE001
        raise VisionUnavailable(f"Could not read the image: {e}") from e


def _load_resnet():
    if "resnet" in _cache:
        return _cache["resnet"]
    try:
        import torch
        import torchvision
        from torchvision import models
    except ImportError as e:
        raise VisionUnavailable(f"PyTorch/torchvision could not be imported: {e}") from e
    custom = MODELS_DIR / "resnet18_catdog.pt"
    try:
        if custom.exists():  # your fine-tuned 2-class weights: class 0 = cat, 1 = dog
            m = models.resnet18()
            m.fc = torch.nn.Linear(m.fc.in_features, 2)
            m.load_state_dict(torch.load(custom, map_location="cpu"))
            labels, name, tf = ["cat", "dog"], "ResNet-18 (fine-tuned cat/dog)", None
            tf = models.ResNet18_Weights.DEFAULT.transforms()
        else:
            w = models.ResNet18_Weights.DEFAULT
            m, labels, name, tf = models.resnet18(weights=w), list(w.meta["categories"]), "ResNet-18 (ImageNet)", w.transforms()
    except Exception as e:  # noqa: BLE001 - offline download, corrupt weights...
        raise VisionUnavailable(f"ResNet-18 weights could not be loaded: {e}") from e
    m.eval()
    _cache["resnet"] = (m, labels, name, tf, torch)
    return _cache["resnet"]


def classify_image(data: bytes) -> dict:
    img = _open_image(data)
    model, labels, name, tf, torch = _load_resnet()
    with torch.no_grad():
        probs = torch.softmax(model(tf(img).unsqueeze(0))[0], dim=0)
    if len(labels) == 2:
        cat, dog = float(probs[0]), float(probs[1])
    else:  # ImageNet: dog breeds 151-268, domestic/wild cats 281-285
        dog, cat = float(probs[151:269].sum()), float(probs[281:286].sum())
    top = torch.topk(probs, 5)
    top5 = [{"class": labels[int(i)], "probability": round(float(p), 4)} for p, i in zip(top.values, top.indices)]
    best = max(cat, dog)
    label = "Uncertain (neither cat nor dog)" if best < 0.5 else ("Cat" if cat >= dog else "Dog")
    return {"label": label, "confidence": round(best, 4), "cat_probability": round(cat, 4),
            "dog_probability": round(dog, 4), "top5": top5, "model": name}


def detect_objects(data: bytes, conf: float = 0.25) -> dict:
    img = _open_image(data)
    try:
        if "yolo" not in _cache:
            from ultralytics import YOLO

            local = MODELS_DIR / "yolov8n.pt"
            _cache["yolo"] = YOLO(str(local) if local.exists() else "yolov8n.pt")  # auto-downloads if absent
        yolo = _cache["yolo"]
    except ImportError as e:  # often a missing system library (libGL) on hosted Linux, not a missing package
        raise VisionUnavailable(f"ultralytics could not be imported: {e}") from e
    except Exception as e:  # noqa: BLE001
        raise VisionUnavailable(f"YOLOv8 weights could not be loaded: {e}") from e
    try:
        r = yolo.predict(img, conf=conf, verbose=False)[0]
        dets = []
        for b in r.boxes:
            x1, y1, x2, y2 = (round(float(v), 1) for v in b.xyxy[0].tolist())
            dets.append({"class": r.names[int(b.cls[0])], "confidence": round(float(b.conf[0]), 3),
                         "x1": x1, "y1": y1, "x2": x2, "y2": y2})
        annotated = None
        try:
            from PIL import Image

            buf = io.BytesIO()
            Image.fromarray(r.plot()[:, :, ::-1]).save(buf, format="PNG")  # BGR -> RGB
            annotated = base64.b64encode(buf.getvalue()).decode()
        except Exception:  # noqa: BLE001 - table is still useful without the picture
            pass
    except Exception as e:  # noqa: BLE001
        raise VisionUnavailable(f"YOLOv8 inference failed: {e}") from e
    summary = {}
    for d in dets:
        summary[d["class"]] = summary.get(d["class"], 0) + 1
    return {"count": len(dets), "summary": summary, "detections": dets, "annotated_png_b64": annotated, "model": "YOLOv8n"}
