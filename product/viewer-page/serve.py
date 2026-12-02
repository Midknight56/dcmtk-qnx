#!/usr/bin/env python3
"""Serve a local view of the newest hospital archive image."""

import argparse
import html
import re
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from urllib.parse import urlsplit


PAGE = Template(Path(__file__).with_name("index.html").read_text(encoding="utf-8"))
IMAGE_PATH = re.compile(r"/image/([0-9.]{1,64})\.png")
TAGS = {"0008,0018": "instance", "0008,0050": "order", "0010,0010": "patient"}


def read_tags(path):
    command = ["dcmdump", "--quiet", "--convert-to-utf8", "+P", "Rows"]
    for tag in TAGS:
        command.extend(("+P", tag))
    output = subprocess.check_output([*command, str(path)], timeout=5)
    tags = {}
    for line in output.decode("utf-8", errors="replace").splitlines():
        tag = line[1:10]
        if tag == "0028,0010" and re.match(r"^\(0028,0010\) US [1-9][0-9]*\s", line):
            tags["has_rows"] = True
        if tag in TAGS and "[" in line and "]" in line:
            tags[TAGS[tag]] = line.split("[", 1)[1].rsplit("]", 1)[0]
    return tags


def archived_files(archive):
    files = []
    for path in archive.glob("*.dcm"):
        try:
            files.append((path.stat().st_mtime_ns, path))
        except FileNotFoundError:
            continue
    return [path for _, path in sorted(files, reverse=True)]


def latest_image(archive):
    for path in archived_files(archive):
        try:
            tags = read_tags(path)
        except (subprocess.SubprocessError, OSError):
            continue
        if tags.get("has_rows") and re.fullmatch(r"[0-9.]{1,64}", tags.get("instance", "")):
            return tags
    return None


class Viewer(BaseHTTPRequestHandler):
    def send_content(self, content_type, data):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/":
            self.send_index()
            return
        image = IMAGE_PATH.fullmatch(path)
        if image:
            self.send_image(image[1])
            return
        self.send_error(404)

    def send_index(self):
        tags = latest_image(self.server.archive)
        content = "<p>No images stored yet.</p>"
        if tags:
            instance = tags["instance"]
            patient = html.escape(tags.get("patient") or "Unknown")
            order = html.escape(tags.get("order") or "Unknown")
            content = f"""
<section aria-labelledby="latest">
  <figure><img src="/image/{instance}.png" alt="Latest image in the hospital archive"></figure>
  <div>
    <h2 id="latest">Newest stored image</h2>
    <dl>
      <dt>Patient</dt><dd>{patient}</dd>
      <dt>Order</dt><dd>{order}</dd>
      <dt>Instance ID</dt><dd>{instance}</dd>
    </dl>
  </div>
</section>"""
        self.send_content("text/html; charset=utf-8", PAGE.substitute(content=content).encode())

    def send_image(self, instance):
        for path in archived_files(self.server.archive):
            # The archive names each file with the image class followed by its instance ID.
            if path.stem.partition(".")[2] == instance:
                try:
                    data = subprocess.check_output(
                        ["dcmj2pnm", "--quiet", "--write-png", str(path)], timeout=5
                    )
                except (subprocess.SubprocessError, OSError):
                    self.send_error(422, "Image could not be read")
                    return
                self.send_content("image/png", data)
                return
        self.send_error(404)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("port", type=int)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Viewer) as server:
        server.archive = args.archive
        server.serve_forever()


if __name__ == "__main__":
    main()
