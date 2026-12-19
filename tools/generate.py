"""NexaBuild: pintu masuk generator. Perintah: prep | gen | patch <dir> | collect."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

NEXA_TPL = 8

from nexa.common import fail  # noqa: E402

cmd = sys.argv[1] if len(sys.argv) > 1 else "gen"
try:
    if cmd == "prep":
        from nexa.prep import prep
        prep()
    elif cmd == "patch":
        from nexa.patch import patch
        patch(sys.argv[2])
    elif cmd == "collect":
        from nexa.collect import collect
        collect()
    else:
        from nexa.android import gen
        gen()
except SystemExit:
    raise
except Exception as e:
    import traceback
    print("::group::Detail teknis")
    traceback.print_exc()
    print("::endgroup::")
    fail("%s: %s" % (type(e).__name__, e))
