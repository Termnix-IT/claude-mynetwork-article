#!/usr/bin/env python3
"""network.yaml をスキーマ + 参照整合性で検証する。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
YAML_PATH = ROOT / "network.yaml"
SCHEMA_PATH = ROOT / "schema" / "network.schema.json"


def load() -> tuple[dict, dict]:
    data = yaml.safe_load(YAML_PATH.read_text(encoding="utf-8")) or {}
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return data, schema


def check_refs(data: dict) -> list[str]:
    """device/port/vlan の参照整合性チェック。"""
    errors: list[str] = []
    devices = {d["id"]: {p["id"] for p in d.get("ports", [])} for d in data.get("devices", [])}
    vlan_keys: set = set()
    for v in data.get("vlans", []):
        if "id" in v:
            vlan_keys.add(v["id"])
        vlan_keys.add(v["name"])

    def check_endpoint(ep: dict, where: str) -> None:
        dev = ep.get("device")
        port = ep.get("port")
        if dev not in devices:
            errors.append(f"{where}: 未定義デバイス '{dev}'")
            return
        if port not in devices[dev]:
            errors.append(f"{where}: デバイス '{dev}' に未定義ポート '{port}'")

    for i, c in enumerate(data.get("cables", [])):
        check_endpoint(c["from"], f"cables[{i}].from")
        check_endpoint(c["to"], f"cables[{i}].to")

    for i, v in enumerate(data.get("vlans", [])):
        for j, ep in enumerate(v.get("ports", [])):
            check_endpoint(ep, f"vlans[{i}].ports[{j}]")

    for i, h in enumerate(data.get("hosts", {}).get("static", [])):
        if h["vlan"] not in vlan_keys:
            errors.append(f"hosts.static[{i}]: 未定義VLAN '{h['vlan']}'")

    for i, h in enumerate(data.get("hosts", {}).get("dhcp", [])):
        if h["vlan"] not in vlan_keys:
            errors.append(f"hosts.dhcp[{i}]: 未定義VLAN '{h['vlan']}'")

    service_names = {s["name"] for s in data.get("services", [])}
    for i, s in enumerate(data.get("services", [])):
        if s["host"] not in devices:
            errors.append(f"services[{i}].host: 未定義デバイス '{s['host']}'")
        for dep in s.get("depends_on", []):
            if dep not in service_names:
                errors.append(f"services[{i}].depends_on: 未定義サービス '{dep}'")

    return errors


def main() -> int:
    data, schema = load()

    validator = Draft202012Validator(schema)
    schema_errors = sorted(validator.iter_errors(data), key=lambda e: e.path)
    ref_errors = check_refs(data)

    if not schema_errors and not ref_errors:
        print("OK: network.yaml は有効です。")
        return 0

    for e in schema_errors:
        path = "/".join(str(p) for p in e.absolute_path) or "<root>"
        print(f"[schema] {path}: {e.message}")
    for msg in ref_errors:
        print(f"[ref]    {msg}")

    return 1


if __name__ == "__main__":
    sys.exit(main())
