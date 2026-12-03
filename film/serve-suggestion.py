"""Run the product model and check what reaches it."""

from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product/tagger"))
from serve import LocalModel, make_server


def serve(weights, bitmap, receipt):
    expected = bitmap.read_bytes()
    model = LocalModel(weights)

    def review(picture):
        with receipt.open("a", encoding="ascii") as log:
            log.write("bitmap\n" if picture == expected else "unexpected payload\n")
        return model(picture) if picture == expected else ""

    with make_server(0, review) as server:
        print(f"Listening on {server.server_address[1]}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    serve(*map(Path, sys.argv[1:]))
