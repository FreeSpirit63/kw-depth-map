# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
# IS-Net is credited in THIRD_PARTY_NOTICES.txt, including the ONNX artifact source.
import os

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image


class ForegroundEstimator:
    def __init__(self, model_path):
        if not model_path.is_file():
            raise FileNotFoundError(
                "The background-removal model is missing. Reinstall KW-DepthmapStudio "
                "or follow the source setup in README.md."
            )
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(8, os.cpu_count() or 1)
        self.session = ort.InferenceSession(
            str(model_path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.input_name = self.session.get_inputs()[0].name
        self.output_name = self.session.get_outputs()[0].name

    def predict(self, image):
        resized = image.resize((1024, 1024), Image.Resampling.LANCZOS)
        pixels = np.asarray(resized, dtype=np.float32)
        pixels /= max(1, float(pixels.max()))
        pixels -= 0.5
        inputs = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None, ...])
        scores = self.session.run([self.output_name], {self.input_name: inputs})[0][0, 0]
        if not np.isfinite(scores).all():
            raise RuntimeError("The background-removal model returned invalid values.")
        low, high = float(scores.min()), float(scores.max())
        if high <= low:
            return np.zeros(image.size[::-1], dtype=np.uint8)
        relative_scores = (scores - low) / (high - low)
        scores = cv2.resize(relative_scores, image.size, interpolation=cv2.INTER_LINEAR)
        return cv2.compare(scores, 0.5, cv2.CMP_GE)
