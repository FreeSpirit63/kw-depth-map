# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
import errno
import os
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import cv2
from huggingface_hub import snapshot_download
from huggingface_hub.errors import LocalEntryNotFoundError
import numpy as np
from PIL import Image
import torch
from transformers import AutoImageProcessor, AutoModelForDepthEstimation

from depth_quality import AUTO_QUALITY, correct_photo, evaluate_depth

PATCH_SIZE = 14


def checkpoint_path(spec, on_download, cache_dir=None):
    if spec.engine == "da3":
        files = (spec.weights, f"{spec.weights}_data")
    elif spec.engine == "da3-mono":
        files = (spec.weights,)
    else:
        files = ("config.json", "preprocessor_config.json", spec.weights)
    local_cache = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "DepthMapStudio" / "checkpoints"
    roots = (Path(cache_dir) / "files", local_cache) if cache_dir else (local_cache,)
    package = f"{spec.repo.replace('/', '--')}--{spec.revision}"
    for root in roots:
        destination = root / package
        if checkpoint_ready(destination, files):
            return destination

    cached = None
    for cache in (cache_dir, None) if cache_dir else (None,):
        try:
            path = Path(snapshot_download(
                spec.repo, revision=spec.revision, cache_dir=cache, local_files_only=True,
            ))
        except (LocalEntryNotFoundError, OSError):
            # The shared cache is only an optimization. Windows can reject
            # a snapshot link as either an untrusted mount or an invalid path.
            continue
        if checkpoint_ready(path, files):
            cached = path
            break

    problem = None
    for root in roots:
        destination = root / package
        try:
            root.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=root, prefix="model-") as directory:
                work = Path(directory)
                plain_files = work / "files"
                plain_files.mkdir()
                if cached is not None:
                    try:
                        for name in files:
                            target = plain_files / name
                            target.parent.mkdir(parents=True, exist_ok=True)
                            copyfile(cached / name, target)
                    except OSError as error:
                        if not cache_path_error(error):
                            raise
                        cached = None
                if cached is None:
                    on_download()
                    snapshot_download(
                        spec.repo, revision=spec.revision, local_dir=plain_files,
                        cache_dir=work / "hub", allow_patterns=list(files),
                    )
                if not checkpoint_ready(plain_files, files):
                    raise ValueError(f"The download for {spec.repo} is incomplete.")
                try:
                    plain_files.rename(destination)
                except OSError:
                    if not checkpoint_ready(destination, files):
                        raise
            return destination
        except OSError as error:
            if not cache_path_error(error):
                raise
            problem = error
    raise RuntimeError("Windows blocked access to the model folder. Choose a writable local install folder.") from problem


def checkpoint_ready(directory, files):
    try:
        for name in files:
            with (directory / name).open("rb") as file:
                if not file.read(1):
                    return False
        return True
    except OSError as error:
        if cache_path_error(error):
            return False
        raise


def cache_path_error(error):
    return (
        error.errno in (errno.EINVAL, errno.ENOENT, errno.ENOTDIR, errno.EACCES, errno.EPERM, errno.ELOOP)
        or getattr(error, "winerror", None) in (123, 448)
    )


class DepthEstimator:
    def __init__(self, spec, directory):
        self.engine = spec.engine
        if self.engine in ("da3", "da3-mono"):
            import onnxruntime as ort

            options = ort.SessionOptions()
            options.intra_op_num_threads = min(8, os.cpu_count() or 1)
            self.device = torch.device("cpu")
            self.session = ort.InferenceSession(str(directory / spec.weights), sess_options=options,
                                                providers=["CPUExecutionProvider"])
            self.metric = False
            return
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.processor = AutoImageProcessor.from_pretrained(directory, use_fast=False)
        self.model = AutoModelForDepthEstimation.from_pretrained(
            directory, use_safetensors=spec.weights.endswith(".safetensors"), weights_only=True
        ).to(self.device)
        self.model.eval()
        self.metric = (
            self.engine == "zoedepth"
            or getattr(self.model.config, "depth_estimation_type", None) == "metric"
        )

    @torch.inference_mode()
    def predict(self, image, size, passes):
        self.quality_note = ""
        if self.engine == "zoedepth":
            scale = min(1, 768 / max(image.size))
            native_size = tuple(max(24, round(edge * scale)) for edge in image.size)
            image = image.resize(native_size, Image.Resampling.BICUBIC)
        reference = self.predict_at_size(image, size)
        if passes == AUTO_QUALITY:
            reference = self.auto_quality(image, size, reference)
        elif passes == "Tiled high detail" and size is not None:
            from tiled_depth import tiled_depth

            reference = tiled_depth(image, size, reference, self.predict_at_size)
        elif passes != "Single pass":
            reference = self.ensemble(image, size, passes, reference)
        if not np.isfinite(reference).all():
            raise RuntimeError("The model returned invalid depth values.")
        # Metric models predict greater values for farther objects. All exports
        # use the same near-is-lighter convention unless the user inverts it.
        return -reference if self.metric or self.engine in ("da3", "da3-mono") else reference

    def auto_quality(self, image, size, reference):
        flipped = self.predict_at_size(image.transpose(Image.Transpose.FLIP_LEFT_RIGHT), size)
        flipped = self.align(np.ascontiguousarray(flipped[:, ::-1]), reference)
        corrected = correct_photo(image)
        alternate_size = max(350, round(size * 0.72 / PATCH_SIZE) * PATCH_SIZE) if size else None
        alternate = self.predict_at_size(corrected, alternate_size) if size or corrected is not image else (
            (reference + flipped) * 0.5
        )
        alternate = self.align(cv2.resize(alternate, reference.shape[::-1], interpolation=cv2.INTER_CUBIC),
                               reference)
        tiled = None
        if size and max(image.size) > size * 1.2 and min(image.size) >= 320:
            from tiled_depth import tiled_depth

            try:
                tiled = tiled_depth(image, size, reference, self.predict_at_size)
            except torch.cuda.OutOfMemoryError:
                pass
        depth, self.quality_note = evaluate_depth(image, reference, flipped, alternate, tiled)
        if corrected is not image:
            self.quality_note += " · Exposure variant checked"
        return depth

    def ensemble(self, image, size, passes, reference):
        flipped = self.predict_at_size(image.transpose(Image.Transpose.FLIP_LEFT_RIGHT), size)
        flip_aligned = self.align(flipped[:, ::-1], reference)
        if passes == "Flip ensemble" or size is None:
            return 0.5 * reference + 0.5 * flip_aligned

        second_size = max(350, round(size * 0.72 / PATCH_SIZE) * PATCH_SIZE)
        second = self.predict_at_size(image, second_size)
        second = cv2.resize(second, reference.shape[::-1], interpolation=cv2.INTER_CUBIC)
        return 0.45 * reference + 0.35 * flip_aligned + 0.20 * self.align(second, reference)

    def predict_at_size(self, image, size):
        if self.engine in ("da3", "da3-mono"):
            return self.predict_da3(image)
        if size is not None:
            scale = size / max(image.size)
            model_size = tuple(
                max(PATCH_SIZE, round(edge * scale / PATCH_SIZE) * PATCH_SIZE)
                for edge in image.size
            )
            image = image.resize(model_size, Image.Resampling.BICUBIC)
        inputs = self.processor(images=image, do_resize=size is None, return_tensors="pt")
        outputs = self.model(**inputs.to(self.device))
        if self.engine == "zoedepth":
            processed = self.processor.post_process_depth_estimation(
                outputs, source_sizes=[(image.height, image.width)]
            )
            return processed[0]["predicted_depth"].float().cpu().numpy()
        return outputs.predicted_depth[0].float().cpu().numpy()

    def predict_da3(self, image):
        mono = self.engine == "da3-mono"
        if mono:
            # The fixed-shape export takes 504×378. Pad by repeating edge
            # pixels and remove the padding from the prediction so portraits
            # and wide photos keep their geometry and orientation.
            ratio = min(504 / image.width, 378 / image.height)
            width, height = (max(1, round(edge * ratio)) for edge in image.size)
        else:
            ratio = 504 / max(image.size)
            width, height = (max(PATCH_SIZE, round(edge * ratio / PATCH_SIZE) * PATCH_SIZE)
                             for edge in image.size)
        interpolation = cv2.INTER_AREA if ratio <= 1 else cv2.INTER_CUBIC
        pixels = cv2.resize(np.asarray(image), (width, height), interpolation=interpolation)
        if mono:
            top, left = (378 - height) // 2, (504 - width) // 2
            pixels = cv2.copyMakeBorder(pixels, top, 378 - height - top, left, 504 - width - left,
                                        cv2.BORDER_REPLICATE)
        pixels = pixels.astype(np.float32) / 255
        pixels -= np.array((0.485, 0.456, 0.406), dtype=np.float32)
        pixels /= np.array((0.229, 0.224, 0.225), dtype=np.float32)
        tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])
        if mono:
            depth = self.session.run(["depth"], {"image": tensor})[0][0]
            return np.ascontiguousarray(depth[top:top + height, left:left + width])
        return self.session.run(["predicted_depth"], {"pixel_values": tensor[:, None]})[0][0, 0]

    def align(self, candidate, reference):
        if self.metric:
            return candidate
        # Relative-depth passes can disagree on scale and offset.
        low, high = np.percentile(candidate, (10, 90))
        ref_low, ref_high = np.percentile(reference, (10, 90))
        if high <= low or ref_high <= ref_low:
            return reference
        scale = float((ref_high - ref_low) / (high - low))
        return (candidate - float(low)) * scale + float(ref_low)
