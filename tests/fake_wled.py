"""A pretend WLED controller. It follows the parts of WLED's json.cpp that matter here:
single lights freeze a segment and clear it once, and a strip that is switched on lets go of all frozen segments."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeWled:
    def __init__(self, count=48, segs=None, port=0, name="Drawer lights"):
        self.name, self.count, self.on, self.bri, self.posts = name, count, True, 128, []
        self.segs = [{"id": i, "start": a, "stop": b, "on": True, "bri": 255, "frz": False, "px": ["EFFECT"] * (b - a)} for i, (a, b) in enumerate(segs or [(0, count)])]
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, body):
                data = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/json/si":
                    return self.reply({"state": {"on": me.on, "bri": me.bri, "seg": [{k: v for k, v in s.items() if k != "px"} for s in me.segs]},
                                       "info": {"name": me.name, "ver": "16.1.0", "leds": {"count": me.count}}})
                self.reply({"lit": me.lit()} if self.path == "/lit" else {})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                me.posts.append(body)
                me.state(body)
                self.reply({"success": True})
        self.server = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.server.daemon_threads = True
        self.host = f"127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def state(self, body):
        was_on = self.on
        self.bri, self.on = body.get("bri", self.bri), body.get("on", self.on)
        if self.on and not was_on:
            for s in self.segs:
                s["frz"] = False
        for e in body.get("seg", []):
            s = next(x for x in self.segs if x["id"] == e["id"])
            s["on"], s["bri"], s["frz"] = e.get("on", s["on"]), e.get("bri", s["bri"]), e.get("frz", s["frz"])
            if "i" in e:
                if not s["frz"]:
                    s["frz"], s["px"] = True, ["000000"] * len(s["px"])
                nums = []
                for x in e["i"]:
                    if isinstance(x, int):
                        nums.append(x)
                        continue
                    start, stop = nums[0], nums[1] if len(nums) > 1 and nums[1] > nums[0] else nums[0] + 1
                    for n in range(start, min(stop, len(s["px"]))):
                        s["px"][n] = x
                    nums = []

    def lit(self):
        """{light: colour} as an eye would see it; 'EFFECT' where WLED shows its own pattern."""
        if not self.on:
            return {}
        return {s["start"] + n: x if s["frz"] else "EFFECT" for s in self.segs if s["on"] for n, x in enumerate(s["px"]) if not s["frz"] or x != "000000"}

    def close(self):
        self.server.shutdown()
        self.server.server_close()


if __name__ == "__main__":
    f = FakeWled(int(sys.argv[2]) if len(sys.argv) > 2 else 48, port=int(sys.argv[1]))
    print("Pretend WLED at", f.host, flush=True)
    threading.Event().wait()
