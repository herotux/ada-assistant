import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from voice.openwakeword_backend import OpenWakeWordDetector, float32_to_pcm16


class OpenWakeWordBackendTests(unittest.TestCase):
    def test_float_audio_is_converted_to_signed_pcm16(self):
        audio = np.array([-1.0, 0.0, 1.0], dtype="<f4").tobytes()
        result = float32_to_pcm16(audio)
        self.assertEqual(result.dtype, np.dtype("<i2"))
        self.assertEqual(result.tolist(), [-32767, 0, 32767])

    def test_stream_adapter_buffers_40ms_into_80ms_frames_and_confirms(self):
        scores = iter([0.10, 0.80, 0.85])

        class FakeModel:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def predict(self, frame):
                self_frame_sizes.append(frame.size)
                return {"ada": next(scores)}

        self_frame_sizes = []
        package = types.ModuleType("openwakeword")
        model_module = types.ModuleType("openwakeword.model")
        model_module.Model = FakeModel
        package.model = model_module

        with tempfile.TemporaryDirectory() as folder:
            model_path = Path(folder) / "ada.onnx"
            model_path.write_bytes(b"fake-model")
            with patch.dict(sys.modules, {
                "openwakeword": package,
                "openwakeword.model": model_module,
            }):
                detector = OpenWakeWordDetector(model_path, threshold=0.5)
                frame_40ms = np.full(640, 0.1, dtype="<f4").tobytes()

                self.assertFalse(detector.process(frame_40ms))
                self.assertFalse(detector.process(frame_40ms))
                self.assertFalse(detector.process(frame_40ms))
                self.assertTrue(detector.process(frame_40ms))
                self.assertEqual(self_frame_sizes, [1280, 1280])

    def test_missing_model_is_reported(self):
        with self.assertRaises(FileNotFoundError):
            OpenWakeWordDetector("/definitely/missing/ada.onnx")


if __name__ == "__main__":
    unittest.main()
