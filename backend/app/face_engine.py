"""Server-side face recognition (demo): InsightFace `buffalo_l` = SCRFD-10G detector + ArcFace ResNet-50
(WebFace600K), producing 512-d L2-normalised embeddings.

The mobile app does detection + liveness on-device (ML Kit) and uploads one JPEG; this module turns it into an
embedding that the existing template store (`biometric.py`) encrypts / compares by cosine similarity.

LICENSE NOTE: the buffalo_l weights are released for non-commercial research use only. Fine for a demo; production
needs a commercially licensed model (see SOW: "commercially licensed SDK or Targeticon-trained model").
"""
import base64
import binascii
import logging
import threading

import numpy as np

from app.config import settings

logger = logging.getLogger("hrms.face_engine")

MODEL_NAME = "buffalo_l"
EMBEDDING_DIMS = 512
MIN_DET_SCORE = 0.6
MIN_FACE_PX = 80          # shorter side of the face box in the uploaded image
MAX_IMAGE_BYTES = 3_000_000

_app = None
_lock = threading.Lock()


class FaceImageError(ValueError):
    """The image cannot be used (no face, several faces, too small, not a JPEG...). Maps to HTTP 422."""


def _engine():
    global _app
    if _app is None:
        with _lock:
            if _app is None:
                from insightface.app import FaceAnalysis  # heavy import, only when first needed
                a = FaceAnalysis(name=MODEL_NAME, root=settings.face_model_dir,
                                 allowed_modules=["detection", "recognition"], providers=["CPUExecutionProvider"])
                a.prepare(ctx_id=-1, det_size=(640, 640))
                _app = a
                logger.info("Face engine %s loaded from %s", MODEL_NAME, settings.face_model_dir)
    return _app


def warm_up() -> None:
    try:
        _engine()
    except Exception:  # never block startup; the first request will retry and surface the error
        logger.exception("Face engine failed to load")


def decode_image(image_base64: str) -> np.ndarray:
    import cv2
    if "," in image_base64[:64]:  # tolerate data URLs
        image_base64 = image_base64.split(",", 1)[1]
    try:
        raw = base64.b64decode(image_base64, validate=True)
    except (binascii.Error, ValueError):
        raise FaceImageError("image_base64 is not valid base64")
    if len(raw) > MAX_IMAGE_BYTES:
        raise FaceImageError("Image too large (max 3 MB)")
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise FaceImageError("Image could not be decoded (send a JPEG or PNG)")
    return img


def embed(image_base64: str) -> tuple[list[float], dict]:
    """Returns (512-d normalised embedding, info). Exactly one usable face is required."""
    img = decode_image(image_base64)
    with _lock:  # one inference at a time keeps CPU use predictable on a small server
        faces = _engine().get(img)
    faces = [f for f in faces if float(f.det_score) >= MIN_DET_SCORE]
    if not faces:
        raise FaceImageError("No face found in the photo")
    if len(faces) > 1:
        faces.sort(key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]), reverse=True)
        a0 = (faces[0].bbox[2] - faces[0].bbox[0]) * (faces[0].bbox[3] - faces[0].bbox[1])
        a1 = (faces[1].bbox[2] - faces[1].bbox[0]) * (faces[1].bbox[3] - faces[1].bbox[1])
        if a1 > a0 * 0.4:  # a second face of similar size: ambiguous, refuse
            raise FaceImageError("More than one face in the photo")
    f = faces[0]
    w, h = f.bbox[2] - f.bbox[0], f.bbox[3] - f.bbox[1]
    if min(w, h) < MIN_FACE_PX:
        raise FaceImageError("Face is too small - move closer to the camera")
    return f.normed_embedding.astype(float).tolist(), {"det_score": round(float(f.det_score), 3), "face_px": int(min(w, h)),
                                                       "model": MODEL_NAME}
