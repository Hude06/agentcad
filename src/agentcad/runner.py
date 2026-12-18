"""Load a model file, run its requirements, and turn kernel errors into useful messages."""

from __future__ import annotations

import os
import runpy
import sys
import time
import traceback
import warnings

from . import registry
from .registry import Model, Requirement, Source
from .require import automatic

HINTS = [
    (("fillet", "chamfer"), "fillet/chamfer failed: the radius is probably larger than an adjacent face or edge "
                            "allows. Try a smaller radius, or fillet before cutting nearby features."),
    (("StdFail_NotDone", "command not done", "BRep_API"), "geometry kernel could not finish the operation. Common "
                                                          "causes: fillet too large, coplanar/tangent boolean faces, "
                                                          "zero-thickness result. Offset one body by 0.01 mm or "
                                                          "reduce the radius."),
    (("Null TopoDS_Shape", "null shape", "NoneType"), "an operation produced an empty shape: a cut removed "
                                                      "everything, or an intersection had no overlap."),
    (("no part named",), "register geometry with ac.part(name, shape) before referencing it."),
]


class ModelError(Exception):
    def __init__(self, info: dict):
        super().__init__(info.get("message"))
        self.info = info


def _error_info(exc: BaseException, path: str) -> dict:
    if isinstance(exc, SyntaxError):
        info = {"error": type(exc).__name__, "message": exc.msg, "file": os.path.basename(exc.filename or path),
                "line": exc.lineno, "code": (exc.text or "").rstrip("\n") or None,
                "hint": "Python syntax error: check brackets and quotes on this line and the one before it"}
        return info
    tb = traceback.extract_tb(exc.__traceback__)
    user = [fr for fr in tb if os.path.abspath(fr.filename) == os.path.abspath(path)]
    where = user[-1] if user else (tb[-1] if tb else None)
    msg = f"{type(exc).__name__}: {exc}"
    info = {
        "error": type(exc).__name__,
        "message": str(exc) or type(exc).__name__,
        "file": os.path.basename(where.filename) if where else None,
        "line": where.lineno if where else None,
        "code": where.line if where else None,
    }
    hay = f"{msg} {info['code'] or ''}".lower()
    for keys, hint in HINTS:
        if any(k.lower() in hay for k in keys):
            info["hint"] = hint
            break
    return info


def load(path: str, *, printer: str | None = None, material: str | None = None,
         extra: list[str] | None = None, own_checks: bool = True) -> Model:
    """Execute a model file (and optional extra check files) and return the populated Model."""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise ModelError({"error": "FileNotFoundError", "message": f"no such file: {path}"})
    m = registry.reset(printer=printer, material=material)
    m.file = path
    sys.path.insert(0, os.path.dirname(path))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                runpy.run_path(path, run_name="__agentcad__")
            except SystemExit:
                pass
            except BaseException as exc:  # noqa: BLE001 - report every model failure
                raise ModelError(_error_info(exc, path)) from exc
            if not own_checks:
                m.requirements.clear()
            for x in extra or []:
                xp = os.path.abspath(x)
                before = len(m.requirements)
                try:
                    runpy.run_path(xp, run_name="__agentcad_checks__")
                except BaseException as exc:  # noqa: BLE001
                    raise ModelError(_error_info(exc, xp)) from exc
                for r in m.requirements[before:]:
                    r.origin = xp
    finally:
        sys.path.remove(os.path.dirname(path))
    if not m.parts:
        raise ModelError({"error": "NoParts", "message": "the model registered no parts",
                          "hint": "call agentcad.part('name', shape) for each output part"})
    return m


def run_checks(m: Model, *, auto: bool = True) -> list[dict]:
    reqs: list[Requirement] = (automatic(m) if auto else []) + list(m.requirements)
    results = []
    for r in reqs:
        t0 = time.perf_counter()
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                res = r.fn(m)
        except Exception as exc:  # noqa: BLE001
            res = {"status": "error", "message": f"{type(exc).__name__}: {exc}"}
        res = {"check": r.label, "kind": r.kind, **res}
        if r.source.file not in ("<auto>", "<unknown>"):
            res["source"] = str(r.source)
        if r.origin not in ("model",):
            res["origin"] = r.origin if r.origin == "auto" else os.path.basename(r.origin)
        res["ms"] = round((time.perf_counter() - t0) * 1000)
        results.append(res)
    return results


def summarize(results: list[dict]) -> dict:
    counts = {k: sum(1 for r in results if r["status"] == k) for k in ("pass", "fail", "warn", "error")}
    return {"ok": counts["fail"] == 0 and counts["error"] == 0, **counts}


__all__ = ["load", "run_checks", "summarize", "ModelError", "Source"]
