# Test that cancelling a task that waits on a stream doesn't affect another
# task that waits for the other direction of the same stream.

try:
    import asyncio, io
except ImportError:
    print("SKIP")
    raise SystemExit

try:
    io.IOBase
except AttributeError:
    print("SKIP")
    raise SystemExit

MP_STREAM_POLL = 3
MP_STREAM_POLL_RD = 1
MP_STREAM_POLL_WR = 4


# A stream whose readiness is controlled by the test.
class Stream(io.IOBase):
    def __init__(self):
        self.ready = 0
        self.polled = 0

    def ioctl(self, req, arg):
        if req == MP_STREAM_POLL:
            self.polled = arg
            return self.ready & arg
        return -1

    def read(self, n=-1):
        return b"data"

    def write(self, buf):
        # Accept nothing until writeable, so that drain() has to wait.
        return len(buf) if self.ready & MP_STREAM_POLL_WR else None


async def reader(s):
    print("read", await asyncio.StreamReader(s).read(4))


async def writer(s):
    w = asyncio.StreamWriter(s)
    w.write(b"data")
    await w.drain()
    print("written")


async def cancel(t):
    t.cancel()
    try:
        await t
    except asyncio.CancelledError:
        print("cancelled")


async def test(name, victim, survivor, victim_first, event):
    print(name, "victim first" if victim_first else "survivor first")
    s = Stream()
    if victim_first:
        v = asyncio.create_task(victim(s))
        t = asyncio.create_task(survivor(s))
    else:
        t = asyncio.create_task(survivor(s))
        v = asyncio.create_task(victim(s))
    await asyncio.sleep_ms(10)
    print("polled", s.polled & (MP_STREAM_POLL_RD | MP_STREAM_POLL_WR))

    # The survivor must still be waiting, and only its direction be polled.
    await cancel(v)
    s.polled = 0
    await asyncio.sleep_ms(10)
    print("polled", s.polled & (MP_STREAM_POLL_RD | MP_STREAM_POLL_WR))

    # The survivor must wake up when the stream is ready.
    s.ready = event
    try:
        await asyncio.wait_for_ms(t, 1000)
    except asyncio.TimeoutError:
        print("FAIL: timeout")

    # With no waiter left the stream must not be polled any more.
    s.ready = 0
    t = asyncio.create_task(reader(s))
    await asyncio.sleep_ms(10)
    await cancel(t)
    s.polled = 0
    await asyncio.sleep_ms(10)
    print("polled", s.polled)


async def main():
    for first in (True, False):
        await test("cancel reader", reader, writer, first, MP_STREAM_POLL_WR)
        await test("cancel writer", writer, reader, first, MP_STREAM_POLL_RD)


asyncio.run(main())
