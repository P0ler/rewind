"""Text recognition with RapidOCR (runs locally)."""
import os

import numpy as np

_engine = None


def read_text(image) -> str:
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        # The default, one thread per core, costs about twice the CPU and is no faster.
        _engine = RapidOCR(intra_op_num_threads=min(8, os.cpu_count() or 1))
    if image.mode != "RGB":  # grey and RGBA would be read as the wrong channels
        image = image.convert("RGB")
    result, _ = _engine(np.array(image)[:, :, ::-1])
    return "\n".join(line[1] for line in result or [])
