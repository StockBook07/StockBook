"""Phones at work in many made-up pharmacies at the same time (see make_shops.py).

    python load.py FOLDER PHONES SECONDS [URL]

Each phone keeps the "tell me when something changes" request open, as the app does, and every so often its person
types a medicine, adds an item to the shortage list, opens the list, or writes a payment. Two phones work in each
shop, so one sees the other's changes: how long that takes is "a change seen on the other phone"."""
import asyncio
import json
import random
import statistics
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

base, phones, seconds = Path(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
url = urlsplit(sys.argv[4] if len(sys.argv) > 4 else "http://127.0.0.1:8170")
if url.hostname not in ("127.0.0.1", "localhost"):
    sys.exit("Only for a test copy on this computer")
logins = json.loads((base / "logins.json").read_text())
took, errors, saved_at, total = {}, {}, {}, [0]
end = 0.0


class Line:
    """One kept-open connection, as a browser has."""
    def __init__(self, token):
        self.token, self.r, self.w = token, None, None

    async def _send(self, method, path, data):
        if self.w is None:
            self.r, self.w = await asyncio.open_connection(url.hostname, url.port)
        self.w.write(f"{method} /api{path} HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {self.token}\r\nX-Stockbook-Sync: 2\r\n"
                     f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\n\r\n".encode() + data)
        head = (await self.r.readuntil(b"\r\n\r\n")).decode("latin-1").lower()
        return head, await self.r.readexactly(int(head.split("content-length:")[1].split("\r\n")[0]))

    async def ask(self, kind, method, path, body=None, wait=30):
        data = json.dumps(body).encode() if body is not None else b""
        t = time.perf_counter()
        total[0] += 1
        try:
            again = self.w is not None
            try:
                head, answer = await asyncio.wait_for(self._send(method, path, data), wait)
            except (asyncio.IncompleteReadError, ConnectionError) as e:
                if not again or getattr(e, "partial", b""):
                    raise
                self.close()  # the server had closed the quiet line: a browser opens a new one
                head, answer = await asyncio.wait_for(self._send(method, path, data), wait)
            code = int(head.split(" ", 2)[1])
            if "connection: close" in head:
                self.close()
        except Exception as e:
            self.close()
            errors[f"{kind}: {type(e).__name__}"] = errors.get(f"{kind}: {type(e).__name__}", 0) + 1
            return None
        if code >= 400:
            errors[f"{kind}: {code}"] = errors.get(f"{kind}: {code}", 0) + 1
            return None
        took.setdefault(kind, []).append(time.perf_counter() - t)
        return json.loads(answer)

    def close(self):
        if self.w is not None:
            self.w.close()
        self.w = None


async def watch(me):
    line, stamp, names = Line(me["token"]), None, ""
    await asyncio.sleep(random.random() * 8)  # people don't open the app in the same second
    while time.time() < end:
        got = await line.ask("first look", "GET", "/changes") if stamp is None else \
            await line.ask("waiting", "GET", f"/changes/wait?since={quote(stamp)}", wait=40)
        if got is None:
            await asyncio.sleep(1.5)
            continue
        if stamp and got["stamp"] != stamp and me["shop"] in saved_at:
            took.setdefault("a change seen on the other phone", []).append(time.perf_counter() - saved_at[me["shop"]])
        if stamp and got["stamp"] != stamp:  # the open screen loads its list again
            await line.ask("open the list", "GET", "/logs")
            await line.ask("medicine list: anything new?", "GET", f"/medicines/names?v={quote(names)}")
        elif not stamp:
            names = ((await line.ask("whole medicine list", "GET", "/medicines/names")) or {}).get("v", "")
        stamp = got["stamp"]
    line.close()


async def work(me, r):
    line = Line(me["token"])
    await asyncio.sleep(r.random() * 10)
    while time.time() < end:
        what = r.random()
        if what < .6:
            word = r.choice("AZITHRAL PARACEMOL DOLOPACIN CEFIXITIN MONTELUK TELMISAR ROSUVATIN PANTOPZOL OMEPRARAZ LEVOCETAM".split())
            if r.random() < .4:  # mostly the phone finds it in its own list; else it asks for near spellings, MRP and packing
                for n in (4, 7):
                    await line.ask(f"search, {me['size']} shop", "GET", f"/medicines/suggest?q={word[:n]}")
                    await asyncio.sleep(.5)
        elif what < .75:
            saved_at[me["shop"]] = time.perf_counter()  # from pressing Save
            await line.ask("add an item", "POST", "/logs", {"medicine_name": f"LOAD {r.randrange(10 ** 9)}", "quantity": "Nil", "category": "ethical"})
        elif what < .85:
            saved_at[me["shop"]] = time.perf_counter()  # from pressing Save
            await line.ask("write a payment", "POST", "/credit/entries", {"customer_id": f"c{r.randrange(40)}", "kind": "got", "amount": 1})
        else:
            await line.ask("open the list", "GET", "/logs")
        await asyncio.sleep(min(r.uniform(5, 15), max(0, end - time.time())))
    line.close()


async def main():
    global end
    end = time.time() + seconds
    people = [logins[i // 2 % len(logins)] for i in range(phones)]
    watching = [asyncio.create_task(watch(p)) for p in people]
    await asyncio.gather(*(work(p, random.Random(i)) for i, p in enumerate(people)))
    for w in watching:  # their last "anything new?" need not be answered
        w.cancel()
    await asyncio.gather(*watching, return_exceptions=True)

asyncio.run(main())
took.pop("waiting", None)
ms = lambda x: round(x * 1000)  # noqa: E731
print(json.dumps({"phones": phones, "shops at work": min(len(logins), (phones + 1) // 2), "requests a second": round(total[0] / seconds, 1), "errors": errors,
                  **{k: {"n": len(v), "median ms": ms(statistics.median(v)), "p95 ms": ms(sorted(v)[int(len(v) * .95)]), "slowest ms": ms(max(v))}
                     for k, v in sorted(took.items())}}, indent=1))
