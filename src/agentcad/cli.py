"""agentcad command line."""

from __future__ import annotations

import json
import os
import sys
import time
from importlib import resources

import click

from . import __version__

PRINTER = click.option("--printer", "-p", help="Printer profile (overrides the model file). See `agentcad info`.")
MATERIAL = click.option("--material", "-m", help="Material: pla, petg, abs, asa, tpu, pa-cf.")
JSON = click.option("--json", "as_json", is_flag=True, help="Machine-readable JSON output.")


def _dumps(obj) -> str:
    """Indented JSON with short scalar arrays on one line (fewer tokens for agents)."""
    import re

    text = json.dumps(obj, indent=1, default=str, ensure_ascii=False)
    return re.sub(r"\[\s*([^\[\]{}]*?)\s*\]",
                  lambda mt: "[" + re.sub(r"\s*\n\s*", " ", mt.group(1)) + "]", text)


def _default_out(model: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(model)), "out")


def _load(model, printer, material, extra=(), own=True):
    from .runner import ModelError, load

    try:
        return load(model, printer=printer, material=material, extra=list(extra), own_checks=own)
    except ModelError as e:
        _fail_model(e.info)
    except ValueError as e:  # bad printer/material names
        _fail_model({"error": "ValueError", "message": str(e)})


_as_json = False


def _fail_model(info: dict):
    if _as_json:
        click.echo(_dumps({"ok": False, "model_error": info}))
    else:
        loc = f"{info.get('file')}:{info.get('line')}" if info.get("line") else ""
        click.secho(f"MODEL ERROR {loc}  {info.get('error')}: {info.get('message')}", fg="red", err=False)
        if info.get("code"):
            click.echo(f"  > {info['code']}")
        if info.get("hint"):
            click.echo(f"  hint: {info['hint']}")
    sys.exit(2)


def _simple(v, allow_range: bool = False) -> bool:
    if isinstance(v, (int, float, str, bool)):
        return True
    if isinstance(v, list):
        return len(v) <= 3 and all(isinstance(x, (int, float)) for x in v)
    return allow_range and isinstance(v, dict) and set(v) == {"min", "max"}


def _short(v) -> str:
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, dict) and set(v) == {"min", "max"}:
        lo, hi = v["min"], v["max"]
        if lo is not None and hi is not None:
            return f"{lo:g}..{hi:g}"
        return f">= {lo:g}" if lo is not None else f"<= {hi:g}"
    s = json.dumps(v, default=str) if not isinstance(v, str) else v
    return s if len(s) <= 60 else s[:57] + "..."


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="agentcad")
def main():
    """CAD for AI agents, built for 3D printing.

    \b
    Loop: write requirements -> model -> `agentcad check` -> fix -> `agentcad render` -> export.
    Model files are Python (build123d + agentcad). Units: mm. Z up.
    """


# ------------------------------------------------------------------ new

@main.command()
@click.argument("name")
@click.option("--force", is_flag=True, help="Overwrite an existing file.")
def new(name, force):
    """Create NAME.py from the starter template."""
    path = name if name.endswith(".py") else f"{name}.py"
    if os.path.exists(path) and not force:
        click.echo(f"{path} exists (use --force)")
        sys.exit(1)
    tpl = resources.files("agentcad").joinpath("templates/part.py").read_text()
    with open(path, "w") as f:
        f.write(tpl.replace("{{name}}", os.path.splitext(os.path.basename(path))[0]))
    click.echo(f"created {path}\nnext: edit requirements, then `agentcad check {path}`")


# ------------------------------------------------------------------ check

@main.command()
@click.argument("model", type=click.Path())
@PRINTER
@MATERIAL
@JSON
@click.option("--with", "extra", multiple=True, type=click.Path(exists=True),
              help="Extra requirements file(s) to run against the model (e.g. benchmark checks).")
@click.option("--no-own", is_flag=True, help="Ignore the model file's own requirements (use with --with).")
@click.option("--quiet", "-q", is_flag=True, help="Only print failures and the summary.")
def check(model, printer, material, as_json, extra, no_own, quiet):
    """Run every requirement in MODEL. Exit 0 = all pass, 1 = failures, 2 = model error."""
    global _as_json
    _as_json = as_json
    from .runner import run_checks, summarize

    t0 = time.perf_counter()
    m = _load(model, printer, material, extra, not no_own)
    results = run_checks(m)
    summ = summarize(results)
    summ["seconds"] = round(time.perf_counter() - t0, 2)
    if as_json:
        click.echo(_dumps({**summ, "profile": f"{m.profile.printer}/{m.profile.material}",
                           "parts": list(m.parts), "results": results}))
    else:
        click.echo(f"agentcad check {os.path.basename(model)}  [{m.profile.printer}, {m.profile.material}]  "
                   f"parts: {', '.join(m.parts)}")
        colors = {"pass": "green", "fail": "red", "warn": "yellow", "error": "magenta"}
        for r in results:
            if quiet and r["status"] == "pass":
                continue
            tag = click.style(f"{r['status'].upper():5}", fg=colors[r["status"]], bold=True)
            line = f"{tag} {r['check']}"
            if "measured" in r and r["status"] != "error" and _simple(r["measured"]):
                line += f"  = {_short(r['measured'])}"
                if r.get("expected") not in (None, True) and _simple(r["expected"], allow_range=True):
                    line += f"  (want {_short(r['expected'])})"
            if r.get("source"):
                line += f"  @{r['source']}"
            click.echo(line)
            if r["status"] != "pass" and r.get("message"):
                click.echo(f"      {r['message']}")
        click.echo(f"{summ['pass']} pass, {summ['fail']} fail, {summ['warn']} warn, {summ['error']} error  "
                   f"({summ['seconds']}s)")
        if not m.requirements and not no_own:
            click.secho("note: model has no requirements; add require.* calls so check can verify intent",
                        fg="yellow")
    sys.exit(0 if summ["ok"] else 1)


# ------------------------------------------------------------------ inspect

@main.command(name="inspect")
@click.argument("model", type=click.Path())
@PRINTER
@MATERIAL
@click.option("--part", "parts", multiple=True, help="Limit to these parts.")
@click.option("--fast", is_flag=True, help="Skip wall-thickness and overhang analysis.")
def inspect_cmd(model, printer, material, parts, fast):
    """Measurements as JSON: size, volume, mass, holes, thinnest wall, overhangs, features."""
    global _as_json
    _as_json = True
    from .inspection import inspect_model

    m = _load(model, printer, material)
    click.echo(_dumps(inspect_model(m, parts=list(parts) or None, deep=not fast)))


# ------------------------------------------------------------------ render

@main.command()
@click.argument("model", type=click.Path())
@PRINTER
@MATERIAL
@click.option("--out", "-o", type=click.Path(), help="Output directory (default: out/ next to the model).")
@click.option("--view", "views", default="iso,front,top,right", show_default=True,
              help="Comma list: iso, iso2, front, back, left, right, top, bottom.")
@click.option("--section", "sections", multiple=True, help="Cross-section, e.g. z=5 or x=0. Repeatable.")
@click.option("--part", "parts", multiple=True, help="Only render these parts.")
@click.option("--problems", is_flag=True, help="Run checks and mark failing locations in red.")
@click.option("--no-labels", is_flag=True, help="Hide feature labels.")
@click.option("--no-hidden", is_flag=True, help="Hide dashed hidden lines.")
def render(model, printer, material, out, views, sections, parts, problems, no_labels, no_hidden):
    """Write PNG views (with dimensions and labels) and cross-sections. Prints the file paths."""
    from . import render as R

    m = _load(model, printer, material)
    out = out or _default_out(model)
    os.makedirs(out, exist_ok=True)
    base = os.path.splitext(os.path.basename(model))[0]
    markers = []
    if problems:
        from .runner import run_checks

        for r in run_checks(m):
            if r["status"] in ("fail", "warn"):
                if r.get("at") and not r.get("thin_spots"):
                    markers.append((r["at"], r["check"]))
                for reg in (r.get("regions") or [])[:4]:
                    markers.append((reg["center"], f"{reg['kind']} {reg['max_angle_deg']}°"))
                for t in (r.get("thin_spots") or [])[:4]:
                    markers.append((t["at"], f"wall {t['thickness']}"))
    path = os.path.join(out, f"{base}-views.png")
    R.render(m, path, views=[v.strip() for v in views.split(",") if v.strip()], parts=list(parts) or None,
             labels=not no_labels, markers=markers, hidden=not no_hidden)
    click.echo(path)
    for s in sections:
        axis, val = R.parse_section(s)
        p = os.path.join(out, f"{base}-section-{axis}{val:g}.png")
        info = R.section(m, s, p, parts=list(parts) or None)
        if info.get("empty"):
            click.echo(f"section {s}: plane misses every part")
        else:
            click.echo(f"{p}  {json.dumps(info['parts'])}")


# ------------------------------------------------------------------ export

@main.command()
@click.argument("model", type=click.Path())
@PRINTER
@MATERIAL
@click.option("--format", "-f", "fmts", default="3mf", show_default=True, help="Comma list: 3mf, stl, step.")
@click.option("--out", "-o", type=click.Path(), help="Output directory (default: out/ next to the model).")
@click.option("--part", "parts", multiple=True)
@click.option("--separate", is_flag=True, help="One 3MF per part instead of one combined file.")
@click.option("--check/--no-check", "do_check", default=True, show_default=True,
              help="Refuse to export when checks fail.")
@click.option("--hardware", is_flag=True, help="Include parts registered with printed=False.")
def export(model, printer, material, fmts, out, parts, separate, do_check, hardware):
    """Write 3MF / STL / STEP files for printed parts."""
    from .inspection import export as do_export
    from .runner import run_checks, summarize

    m = _load(model, printer, material)
    if do_check:
        res = run_checks(m)
        s = summarize(res)
        if not s["ok"]:
            click.secho(f"not exporting: {s['fail']} check(s) fail, {s['error']} error(s). "
                        "Run `agentcad check` or pass --no-check.", fg="red")
            sys.exit(1)
    out = out or _default_out(model)
    fmt_list = [f.strip().lower() for f in fmts.split(",") if f.strip()]
    if "3mf" in fmt_list and not separate:
        from .inspection import _units, plate_layout

        names = list(parts) or [n for n, p in m.parts.items() if p.printed or hardware]
        lay = plate_layout(m, _units(m, names))
        if not lay["fits"]:
            w, d = lay["size"]
            bx, by = m.profile.bed[:2]
            click.secho(f"not exporting: the parts need {w:.0f} x {d:.0f} mm side by side, more than the "
                        f"{bx} x {by} bed. Use --separate (one 3MF per part) or --part to pick some.", fg="red")
            sys.exit(1)
    for fmt in fmt_list:
        for p in do_export(m, out, fmt, parts=list(parts) or None, combined=not separate, include_hardware=hardware):
            click.echo(p)


# ------------------------------------------------------------------ diff

@main.command()
@click.argument("old", type=click.Path(exists=True))
@click.argument("new_", metavar="NEW", type=click.Path(exists=True))
@PRINTER
@MATERIAL
def diff(old, new_, printer, material):
    """Compare two versions of a model: size, volume, walls, holes, features, overhangs (JSON)."""
    global _as_json
    _as_json = True
    from .inspection import diff as do_diff, inspect_model

    a = inspect_model(_load(old, printer, material))
    b = inspect_model(_load(new_, printer, material))
    click.echo(_dumps(do_diff(a, b)))


# ------------------------------------------------------------------ info

@main.command()
@click.argument("topic", required=False,
                type=click.Choice(["printers", "materials", "screws", "inserts", "bearings", "profile"]))
@PRINTER
@MATERIAL
def info(topic, printer, material):
    """Reference tables: printers, materials, screws, inserts, bearings, or the active profile."""
    from dataclasses import asdict

    from . import lib
    from .profiles import MATERIALS, PRINTERS, make_profile

    data = {
        "printers": {k: {"bed_mm": list(v)} for k, v in PRINTERS.items()},
        "materials": {k: asdict(v) for k, v in MATERIALS.items()},
        "screws": {k: asdict(v) for k, v in lib.SCREWS.items()},
        "inserts": {k: asdict(v) for k, v in lib.INSERTS.items()},
        "bearings": {k: asdict(v) for k, v in lib.BEARINGS.items()},
        "profile": make_profile(**{k: v for k, v in (("printer", printer), ("material", material)) if v}).to_dict(),
    }
    if topic is None or topic == "profile":
        note = ("profile shown for --printer/--material" if printer or material else
                "profile shown is the default (generic, pla); a model's ac.printer(...) is not read here. "
                "Pass -p/-m to see another")
        click.echo(f"# {note}", err=True)
    click.echo(_dumps(data[topic] if topic else {k: list(v) if k != "profile" else v for k, v in data.items()}))


# ------------------------------------------------------------------ skill

@main.group()
def skill():
    """Install the agent skill that teaches the agentcad workflow."""


@skill.command("install")
@click.option("--dir", "target", type=click.Path(), help="Skills directory (default: ~/.claude/skills).")
@click.option("--project", is_flag=True, help="Install into ./.claude/skills instead of your home directory.")
def skill_install(target, project):
    """Copy the agentcad skill into a Claude Code skills directory."""
    if project:
        target = os.path.join(os.getcwd(), ".claude", "skills")
    target = target or os.path.join(os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")), "skills")
    dest = os.path.join(target, "agentcad")
    src = resources.files("agentcad").joinpath("skill")
    os.makedirs(dest, exist_ok=True)
    for entry in src.iterdir():
        if entry.is_file():
            with open(os.path.join(dest, entry.name), "w") as f:
                f.write(entry.read_text())
    click.echo(f"installed skill to {dest}")


@skill.command("print")
def skill_print():
    """Print the skill text (for agents that take instructions from a file or prompt)."""
    click.echo(resources.files("agentcad").joinpath("skill/SKILL.md").read_text())


if __name__ == "__main__":
    main()
