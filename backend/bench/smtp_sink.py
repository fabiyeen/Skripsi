"""Local SMTP server that accepts every message and throws it away.

Used by the benchmark so the backend goes through its real SMTP code path
(EMAIL_BACKEND=smtp) without sending mail to the internet. --delay-ms adds an
artificial wait before each message is accepted, to imitate a slower external
mail provider.

    python -m bench.smtp_sink --port 2525 --delay-ms 500
"""

import argparse
import asyncio

from aiosmtpd.controller import Controller


class Sink:
    def __init__(self, delay_ms: int):
        self.delay = delay_ms / 1000
        self.count = 0

    async def handle_DATA(self, server, session, envelope):  # noqa: N802 (aiosmtpd API)
        if self.delay:
            await asyncio.sleep(self.delay)
        self.count += 1
        return "250 OK"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=2525)
    ap.add_argument("--delay-ms", type=int, default=0)
    a = ap.parse_args()
    ctl = Controller(Sink(a.delay_ms), hostname="127.0.0.1", port=a.port)
    ctl.start()
    print(f"smtp sink on 127.0.0.1:{a.port}, delay {a.delay_ms} ms", flush=True)
    loop = asyncio.new_event_loop()
    try:
        loop.run_forever()
    except KeyboardInterrupt:
        pass
    finally:
        ctl.stop()


if __name__ == "__main__":
    main()
