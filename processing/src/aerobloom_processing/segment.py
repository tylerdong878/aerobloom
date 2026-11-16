"""Find the plants in a frame with SAM 3.

SAM 3 segments every object matching a short text prompt, with no training. Its weights
are gated on Hugging Face: accept the licence at https://huggingface.co/facebook/sam3,
then run `uv run hf auth login` once. The first run downloads about 3.5 GB.
"""

import threading
from dataclasses import dataclass

import cv2
import numpy as np
import torch
from transformers import Sam3Model, Sam3Processor

CHECKPOINT = "facebook/sam3"
DEFAULT_PROMPT = "plant"
MIN_CONFIDENCE = 0.5  # drop detections SAM 3 is less sure of than this
MASK_THRESHOLD = 0.5  # per-pixel probability above which a pixel is part of the mask


@dataclass(frozen=True)
class Detection:
    mask: np.ndarray  # bool, same size as the frame
    confidence: float  # 0-1, how sure SAM 3 is that this matches the prompt


def find_plants(image: np.ndarray, prompt: str = DEFAULT_PROMPT) -> list[Detection]:
    """Every object in a BGR image that matches `prompt`, a short noun phrase such as
    "plant" or "tomato plant"."""
    model, processor = load()
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    inputs = processor(images=rgb, text=prompt, return_tensors="pt").to(model.device)
    with torch.inference_mode():
        outputs = model(**inputs)
    result = processor.post_process_instance_segmentation(
        outputs,
        threshold=MIN_CONFIDENCE,
        mask_threshold=MASK_THRESHOLD,
        target_sizes=inputs["original_sizes"].tolist(),
    )[0]
    return [
        Detection(mask.cpu().numpy().astype(bool), float(score))
        for mask, score in zip(result["masks"], result["scores"], strict=True)
    ]


_model: tuple[Sam3Model, Sam3Processor] | None = None
_load_lock = threading.Lock()


def load() -> tuple[Sam3Model, Sam3Processor]:
    """The model and processor, loaded on first use and then reused.

    Call it at startup to avoid a slow first request. The lock stops concurrent requests
    from loading the model twice.
    """
    global _model
    with _load_lock:
        if _model is None:
            model = Sam3Model.from_pretrained(CHECKPOINT).eval()
            torch.nn.Module.to(model, device())
            _model = model, Sam3Processor.from_pretrained(CHECKPOINT)
    return _model


def is_loaded() -> bool:
    """Whether the model is in memory, so the next frame won't wait for it to load."""
    return _model is not None


def device() -> str:
    """Where the model runs: "cuda" (NVIDIA), "mps" (Apple Silicon) or "cpu"."""
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():  # Apple Silicon GPU
        return "mps"
    return "cpu"
