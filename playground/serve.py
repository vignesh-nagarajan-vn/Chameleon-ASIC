"""Serves a folder for the browser tests: python3 playground/serve.py FOLDER PORT

Python's own `python -m http.server` lets five connections wait. Three browsers at once ask for
more, the kernel drops the rest, and a page then waits for seconds or runs into a timeout.
"""
import functools
import http.server
import sys


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 512
    daemon_threads = True


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


if __name__ == "__main__":
    folder, port = sys.argv[1], int(sys.argv[2])
    Server(("127.0.0.1", port), functools.partial(Quiet, directory=folder)).serve_forever()
