"""OpenCASCADE's full check (shape.check(True): faces that cross themselves, edges off their faces) in a process of
its own, with a time limit. On some files it never ends (the user's gas fill valve, a STEP from a parts catalogue:
28 faces, still checking after 4 minutes) and the whole program stood still: "a new user opens his own file first,
and after such a hang he deletes the program" (the user, 2026-12-09). A check that runs out of time takes the shape
as it is: the step goes on, the log says so.

One worker process (freecadcmd) stays open and takes one shape after another, so a check costs a file written and
read, not a program started. A worker that ran out of time is killed; the next check starts a new one. Without
freecadcmd (it is not there) the check runs here, as before."""
import os
import time

import FreeCAD as App
import Part

LIMIT = 5.0  # seconds a check may take
IDLE = 1800.0  # seconds the worker waits for work before it closes itself (left behind by a program that crashed)

_WORKER = """
import os, sys, time
import Part
box = os.environ["INCAD_CHECK_DIR"]
idle = float(os.environ["INCAD_CHECK_IDLE"])
last = time.monotonic()
while True:
    if os.path.exists(os.path.join(box, "stop")) or time.monotonic() - last > idle:
        break
    jobs = sorted(n for n in os.listdir(box) if n.endswith(".go"))
    if not jobs:
        time.sleep(0.01)
        continue
    name = jobs[0][:-3]
    os.remove(os.path.join(box, jobs[0]))
    try:
        s = Part.read(os.path.join(box, name + ".brep"))
        s.check(True)
        answer = "sound"
    except Exception:
        answer = "faulty"
    with open(os.path.join(box, name + ".tmp"), "w") as fh:
        fh.write(answer)
    os.replace(os.path.join(box, name + ".tmp"), os.path.join(box, name + ".ans"))
    last = time.monotonic()
"""

_worker = {"proc": None, "box": None, "n": 0}


def _here(shape):
    try:
        shape.check(True)
        return False
    except Exception:
        return True


def _start():
    import subprocess
    import tempfile
    from incad import host
    exe = host.freecadcmd(App.getHomePath())
    if exe is None:
        return None
    box = tempfile.mkdtemp(prefix="incad-check-")
    script = os.path.join(box, "worker.py")
    with open(script, "w") as fh:
        fh.write(_WORKER)
    env = dict(os.environ, INCAD_CHECK_DIR=box, INCAD_CHECK_IDLE=repr(IDLE))
    try:
        proc = subprocess.Popen([exe, "-u", os.path.join(box, "user.cfg"), script], env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=host.quiet_process_flags())
    except Exception:
        return None
    _worker.update(proc=proc, box=box)
    return proc


def _close():
    proc, box = _worker["proc"], _worker["box"]
    _worker.update(proc=None, box=None)
    if proc is not None:
        try:
            proc.kill()
            proc.wait(timeout=5)
        except Exception:
            pass
    if box:
        import shutil
        shutil.rmtree(box, ignore_errors=True)


def faulty(shape, limit=None):
    """True when the full check finds faults in `shape`, False when it finds none; None when it did not end within
    `limit` seconds or the worker stopped on it (the shape taken as it is: None reads as "not faulty"). Esc stops the step it is part of (safe.Stopped)."""
    proc = _worker["proc"]
    if proc is None or proc.poll() is not None:
        _close()
        proc = _start()
        if proc is None:
            return _here(shape)
    box = _worker["box"]
    _worker["n"] += 1
    name = "job%06d" % _worker["n"]
    brep, answer = os.path.join(box, name + ".brep"), os.path.join(box, name + ".ans")
    try:
        shape.exportBrep(brep)
        open(os.path.join(box, name + ".go"), "w").close()
    except Exception:
        _close()
        return _here(shape)
    limit = LIMIT if limit is None else limit
    end = time.monotonic() + limit
    from incad.core import safe
    while not os.path.exists(answer):
        if proc.poll() is not None:  # the worker itself crashed on the shape: OCC could not check it
            _close()
            from incad.core import log
            log.report("info", "Full check: the checking process stopped on this shape; taken as it is")
            return None
        if time.monotonic() > end:
            _close()
            from incad.core import log
            log.report("info", "Full check stopped after %g s: the shape taken as it is" % limit)
            return None
        try:
            safe.stop_if_esc("the check")
        except BaseException:
            _close()
            raise
        time.sleep(0.005)
    try:
        with open(answer) as fh:
            bad = fh.read().strip() == "faulty"
    except OSError:
        bad = False
    for path in (brep, answer):
        try:
            os.remove(path)
        except OSError:
            pass
    return bad


def shut():
    """The worker closed (the program quits)."""
    box = _worker["box"]
    if box:
        try:
            open(os.path.join(box, "stop"), "w").close()
        except OSError:
            pass
    _close()


import atexit  # noqa: E402
atexit.register(shut)
