# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
# See THIRD_PARTY_NOTICES.txt for checkpoint authors, conversions and license references.
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelSpec:
    repo: str
    download_size: str
    description: str
    engine: str = "depth-anything"
    revision: str = "main"
    weights: str = "model.safetensors"

    @property
    def custom_resolution(self):
        return self.engine == "depth-anything"


DEFAULT_MODEL = "Depth Anything V2 · Relative · Small"
DA3_SMALL = "Depth Anything 3 · Small"
DA3_MONO_LARGE = "Depth Anything 3 · Mono Large"
MODELS = {
    DA3_SMALL: ModelSpec(
        repo="onnx-community/depth-anything-v3-small",
        download_size="105 MB",
        description="Apache 2.0 Depth Anything 3 for single photos. Native 504 px inference on CPU.",
        engine="da3",
        revision="0b6a7f3bf5595f9950b91389e0da3a0de130324c",
        weights="onnx/model.onnx",
    ),
    DA3_MONO_LARGE: ModelSpec(
        repo="ohaiibuzzle/DA3-ONNX",
        download_size="1.34 GB",
        description="Apache 2.0 model for detailed single-photo depth. Runs locally on CPU at 504 × 378.",
        engine="da3-mono",
        revision="9a652222e52fb5fff14cffe1347271a766dee88f",
        weights="da3mono_l_504x378.onnx",
    ),
}
for scene, suffix, description in (
    ("Relative", "", "General-purpose depth for any photo."),
    ("Indoor", "-Metric-Indoor", "Metric model tuned for rooms and interiors."),
    ("Outdoor", "-Metric-Outdoor", "Metric model tuned for road and outdoor scenes."),
):
    for tier, size in (("Small", "99 MB"), ("Base", "390 MB"), ("Large", "1.34 GB")):
        label = f"Depth Anything V2 · {scene} · {tier}"
        terms = " Base/Large backbone weights are non-commercial." if tier != "Small" else ""
        MODELS[label] = ModelSpec(
            repo=f"depth-anything/Depth-Anything-V2{suffix}-{tier}-hf",
            download_size=size,
            description=description + terms,
        )

MODELS["MiDaS · DPT Hybrid"] = ModelSpec(
    repo="Intel/dpt-hybrid-midas",
    download_size="490 MB",
    description="Alternative relative-depth model for comparing results. Apache 2.0.",
    engine="midas",
    revision="11eaf7a1cf4bd70740697dbc216f98980c0aeb03",
    weights="pytorch_model.bin",
)
MODELS["ZoeDepth · NYU + KITTI"] = ModelSpec(
    repo="Intel/zoedepth-nyu-kitti",
    download_size="1.38 GB",
    description="Metric-depth alternative trained on indoor and outdoor scenes. MIT.",
    engine="zoedepth",
    revision="f364d4c7936e91f465abba182208dd68142bf0ca",
)
