"""Text recognition with RapidOCR (runs locally)."""
import numpy as np

_engine = None


def read_text(image) -> str:
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR()
    result, _ = _engine(np.array(image)[:, :, ::-1])
    return "\n".join(line[1] for line in result or [])
