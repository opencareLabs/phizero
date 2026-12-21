"""The proof report JSON has the shape in spec/report-shape.yaml (opencareLabs/phizero-dotnet checks its report the same way)."""

from __future__ import annotations

from pathlib import Path

import yaml

from phizero import report
from phizero.leakscan import Secret, scan_files
from phizero.ledger import Ledger
from phizero.transit import check_all as transit_all
from phizero.vendors import check_all as vendor_all

SHAPE = yaml.safe_load((Path(__file__).resolve().parents[1] / "spec" / "report-shape.yaml").read_text(encoding="utf-8"))


def _type_ok(v, t: str) -> bool:
    return {"string": isinstance(v, str), "bool": isinstance(v, bool), "null": v is None,
            "int": isinstance(v, int) and not isinstance(v, bool),
            "number": isinstance(v, (int, float)) and not isinstance(v, bool),
            "object": isinstance(v, dict), "array": isinstance(v, list), "map": isinstance(v, dict)}[t]


def shape_errors(v, shape, path="$", top=False) -> list[str]:
    if isinstance(shape, str):
        return [] if any(_type_ok(v, t) for t in shape.split("|")) else [f"{path}: {type(v).__name__} is not {shape}"]
    types = shape["type"].split("|")
    if v is None and "null" in types:
        return []
    if not any(_type_ok(v, t) for t in types):
        return [f"{path}: {type(v).__name__} is not {shape['type']}"]
    errs = []
    if "object" in types:
        keys = shape.get("keys", {})
        errs += [f"{path}.{k}: missing" for k in keys if k not in v]
        if not top:
            errs += [f"{path}.{k}: not in the shape" for k in v if k not in keys and k not in shape.get("optional", [])]
        for k, s in keys.items():
            if k in v:
                errs += shape_errors(v[k], s, f"{path}.{k}")
    elif "array" in types:
        for i, x in enumerate(v):
            errs += shape_errors(x, shape["items"], f"{path}[{i}]")
    elif "map" in types:
        for k, x in v.items():
            errs += shape_errors(x, shape["values"], f"{path}.{k}")
    return errs


def test_report_has_the_shared_shape(policy, tmp_path):
    led = Ledger()
    led.add("llm", "masked", labels=["NAME", "PHONE"], session="c1")
    led.add("tts", "routed", engine="local-piper", labels=["NAME"], session="c1")
    led.add("tool:send_sms", "blocked", labels=["PHONE"], reason="PHI label not in tool allowlist", session="c1")
    f = tmp_path / "out.txt"
    f.write_text("heard: Marisol called", encoding="utf-8")
    scan = scan_files([f, tmp_path / "missing.txt"], [Secret("Marisol", "NAME"), Secret("5552104491", "PHONE")])
    policy.engines[1].endpoint = "http://llm.example.com"  # a failing hop
    policy.engines[1].settings = {}                         # and a vendor finding
    rep = report.build(policy, led, transit_all(policy.engines, policy.transit), vendor_all(policy.engines), scan,
                       {"demo": {"run": "x"}})
    assert rep["verdict"] == "FAIL" and rep["vendor_findings"] and rep["blocked_events"]
    assert shape_errors(rep, SHAPE, top=True) == []


def test_vendor_map_has_the_shared_shape(policy):
    """v0.8: `phizero map --json` has the shape in spec/map-shape.yaml (phizero-dotnet checks VendorMap the same way)."""
    from phizero import vendor_map

    shape = yaml.safe_load((Path(__file__).resolve().parents[1] / "spec" / "map-shape.yaml").read_text(encoding="utf-8"))
    led = Ledger()
    led.add("llm", "masked", engine="cloud-llm", labels=["NAME"], session="c1")
    led.add("tts", "routed", engine="local-piper", labels=["NAME"], session="c1")
    led.add("tts", "rehydrated", engine="unlisted-tts", labels=["PHONE"], session="c1")
    led.add("log", "scrubbed")
    m = vendor_map.build(policy, led)
    assert any(r["engine"] == "unlisted-tts" for r in m["rows"])
    assert shape_errors(m, shape) == []
