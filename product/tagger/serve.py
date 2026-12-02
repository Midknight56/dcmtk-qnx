"""Suggest a body part from a bitmap on the local host."""

import argparse
import hashlib
import io
from pathlib import Path
import socketserver
import struct


MAX_PICTURE = 16 * 1024 * 1024
MODEL_SHA256 = "ef4822e3c98bea0a68bec3a261c33470c09387cd14490c0174fd9aea185c1dd3"
REGION_TERMS = ("HEAD", "NECK", "CHEST", "ABDOMEN", "PELVIS", "", "", "")
MIN_REGION_SCORE = 0.55


class LocalModel:
    def __init__(self, path):
        import numpy
        import onnxruntime
        from PIL import Image

        with path.open("rb") as file:
            weights = file.read(2_857_383)
        if hashlib.sha256(weights).hexdigest() != MODEL_SHA256:
            raise ValueError("Model checksum differs from the documented download")
        self.numpy = numpy
        self.image = Image
        self.mean = numpy.float32([0.485, 0.456, 0.406])[:, None, None]
        self.std = numpy.float32([0.229, 0.224, 0.225])[:, None, None]
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 1
        self.session = onnxruntime.InferenceSession(weights, sess_options=options,
                                                   providers=["CPUExecutionProvider"])

    def __call__(self, picture):
        with self.image.open(io.BytesIO(picture), formats=("BMP",)) as bitmap:
            width, height = bitmap.size
            if width * height > MAX_PICTURE:
                return ""
            side = min(width, height)
            left, top = (width - side) // 2, (height - side) // 2
            crop = bitmap.crop((left, top, left + side, top + side)).convert("RGB")
            pixels = crop.resize((224, 224), self.image.Resampling.BILINEAR)
        channels = self.numpy.asarray(pixels, self.numpy.float32).transpose(2, 0, 1) / 255
        values = ((channels - self.mean) / self.std)[None]
        logits, = self.session.run(["region_logits"], {"pixel_values": values})
        if logits.shape != (1, len(REGION_TERMS)) or not self.numpy.isfinite(logits).all():
            return ""
        index = int(logits[0].argmax())
        best = float(logits[0, index])
        cutoff = self.numpy.log(MIN_REGION_SCORE / (1 - MIN_REGION_SCORE))
        return REGION_TERMS[index] if best >= cutoff else ""


def make_server(port, model):
    class Handler(socketserver.StreamRequestHandler):
        timeout = 3

        def handle(self):
            try:
                header = self.rfile.read(4)
                if len(header) != 4:
                    return
                length, = struct.unpack("!I", header)
                if not 2 <= length <= MAX_PICTURE:
                    return
                picture = self.rfile.read(length)
                if len(picture) != length or not picture.startswith(b"BM"):
                    return
                term = model(picture)
                if term:
                    self.wfile.write(term.encode("ascii") + b"\n")
            except (OSError, ValueError):
                return

    return socketserver.TCPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("--port", type=int, default=19191)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Use a port from 1 to 65535")
    with make_server(args.port, LocalModel(args.model)) as server:
        print(f"Picture suggestions ready on 127.0.0.1:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
