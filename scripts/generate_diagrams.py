#!/usr/bin/env python3
"""network.yaml から draw.io 風レイアウトの D2 構成図を生成し SVG にレンダリングする。

レイアウト:
  - 物理配線図 (physical): zone をトップレベル swimlane、配線を描画
  - L2/L3 論理図 (logical): zone + VLAN を入れ子 swimlane、固定IP/DHCP表示
  - サービス依存図 (services): ホストごとにグループ、依存矢印
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
YAML_PATH = ROOT / "network.yaml"
OUT_DIR = ROOT / "diagrams"

# ---- 配色(draw.io 既存図に準拠したライトテーマ)----
ZONE_STYLE = {
    "dmz":      {"fill": "#FFF2CC", "stroke": "#D6B656"},
    "internal": {"fill": "#D5E8D4", "stroke": "#82B366"},
}
ZONE_DEFAULT = {"fill": "#F5F5F5", "stroke": "#999999"}

VLAN_STYLES = [
    {"fill": "#DAE8FC", "stroke": "#6C8EBF"},  # clients
    {"fill": "#D5E8D4", "stroke": "#82B366"},  # servers
    {"fill": "#FFF2CC", "stroke": "#D6B656"},  # wifi
    {"fill": "#F8CECC", "stroke": "#B85450"},  # test
    {"fill": "#E1D5E7", "stroke": "#9673A6"},
    {"fill": "#FFE6CC", "stroke": "#D79B00"},
]

DEVICE_VISUAL = {
    # type: (shape, fill, stroke)
    "router": ("hexagon", "#F0A30A", "#BD7000"),
    "switch": ("queue",   "#6C8EBF", "#23445D"),
    "ap":     ("diamond", "#9673A6", "#5B3D6D"),
    "server": ("rectangle", "#82B366", "#4D7A3A"),
    "nas":    ("cylinder", "#82B366", "#4D7A3A"),
    "pc":     ("rectangle", "#CCCCCC", "#666666"),
    "iot":    ("rectangle", "#F8CECC", "#B85450"),
    "other":  ("rectangle", "#FFFFFF", "#999999"),
}

CABLE_COLOR = {"lan": "#6C8EBF", "fiber": "#FF8000"}


# ---------------------------------------------------------------------------
# 共通ユーティリティ
# ---------------------------------------------------------------------------
def load_data() -> dict:
    return yaml.safe_load(YAML_PATH.read_text(encoding="utf-8")) or {}


def q(s) -> str:
    return f'"{s}"'


def esc(s: str) -> str:
    return s.replace('"', '\\"')


def index_by(items, key):
    return {it[key]: it for it in items}


def vlan_key(v: dict):
    return v["id"] if "id" in v else v["name"]


def host_vlan_map(data: dict) -> dict:
    """device id -> 所属 VLAN キー(なければ None)。hosts.static 由来。"""
    m = {}
    for h in data.get("hosts", {}).get("static", []):
        m[h["name"]] = h["vlan"]
    return m


def device_container_path(dev: dict, host_vlans: dict, dmz_vlan_key) -> list:
    """device がどの container パスに入るか。
    例: ["dmz"] / ["internal", "vlan_10"] / ["internal"]
    """
    zone = dev.get("zone")
    if zone is None:
        return []
    path = [zone]
    vlan = host_vlans.get(dev["id"])
    # 同じ意味の "dmz" vlan は zone と重複するため入れ子化しない
    if vlan is not None and vlan != dmz_vlan_key and zone != "dmz":
        path.append(f"vlan_{vlan}")
    return path


def device_full_id(dev_id: str, path: list) -> str:
    return ".".join([*[q(p) for p in path], q(dev_id)])


# ---------------------------------------------------------------------------
# 物理配線図
# ---------------------------------------------------------------------------
def render_physical(data: dict) -> str:
    out: list[str] = ["# 物理配線図 (auto-generated)", "direction: down", ""]

    devices = data.get("devices", [])
    zones = data.get("zones", [])
    devs_by_zone: dict = {}
    standalone: list = []
    for d in devices:
        z = d.get("zone")
        if z:
            devs_by_zone.setdefault(z, []).append(d)
        else:
            standalone.append(d)

    def emit_device(d: dict, indent: str) -> None:
        shape, fill, stroke = DEVICE_VISUAL.get(d["type"], DEVICE_VISUAL["other"])
        label_lines = [f"**{esc(d['name'])}**", f"_{d['type']}_"]
        if d.get("notes"):
            label_lines.append(esc(d["notes"]))
        label = "\\n".join(label_lines)
        out.append(f"{indent}{q(d['id'])}: \"{label}\" {{")
        out.append(f"{indent}  shape: {shape}")
        out.append(f"{indent}  style.fill: \"{fill}\"")
        out.append(f"{indent}  style.stroke: \"{stroke}\"")
        out.append(f"{indent}  style.font-color: \"#000000\"")
        out.append(f"{indent}}}")

    for z in zones:
        zs = ZONE_STYLE.get(z["id"], ZONE_DEFAULT)
        label = z["name"] + (f" ({z['description']})" if z.get("description") else "")
        out.append(f"{q(z['id'])}: \"{esc(label)}\" {{")
        out.append(f"  style.fill: \"{zs['fill']}\"")
        out.append(f"  style.stroke: \"{zs['stroke']}\"")
        out.append(f"  style.border-radius: 12")
        out.append(f"  style.font-size: 16")
        for d in devs_by_zone.get(z["id"], []):
            emit_device(d, "  ")
        out.append("}")
        out.append("")

    for d in standalone:
        emit_device(d, "")
    out.append("")

    # ケーブル
    dev_zone = {d["id"]: d.get("zone") for d in devices}
    for c in data.get("cables", []):
        a_id, b_id = c["from"]["device"], c["to"]["device"]
        a = ".".join(filter(None, [q(dev_zone[a_id]) if dev_zone.get(a_id) else None, q(a_id)]))
        b = ".".join(filter(None, [q(dev_zone[b_id]) if dev_zone.get(b_id) else None, q(b_id)]))
        color = CABLE_COLOR.get(c["type"], "#666666")
        label = f"{c['from']['port']} ↔ {c['to']['port']} ({c['type']})"
        out.append(
            f"{a} -- {b}: \"{label}\" {{ "
            f"style.stroke: \"{color}\"; style.stroke-width: 2 }}"
        )
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# L2/L3 論理図
# ---------------------------------------------------------------------------
def render_logical(data: dict) -> str:
    out: list[str] = ["# L2/L3 論理図 (auto-generated)", "direction: down", ""]

    devices = data.get("devices", [])
    devices_by_id = index_by(devices, "id")
    zones = data.get("zones", [])
    vlans = data.get("vlans", [])
    host_vlans = host_vlan_map(data)

    # DMZ を表す VLAN キー(zone と重複している)
    dmz_vlan_key = None
    for v in vlans:
        if v.get("name") == "dmz" and "id" not in v:
            dmz_vlan_key = vlan_key(v)
            break

    # zone -> [vlan(非dmz)]
    vlans_by_zone: dict = {}
    standalone_vlans: list = []
    for v in vlans:
        if vlan_key(v) == dmz_vlan_key:
            continue
        # 簡易: id 付きの VLAN は internal に配置
        vlans_by_zone.setdefault("internal", []).append(v)

    # zone 直属の device(VLANに属さない / DMZ)
    devs_in_zone_root: dict = {}
    # vlan -> [device]
    devs_in_vlan: dict = {}
    for d in devices:
        path = device_container_path(d, host_vlans, dmz_vlan_key)
        if len(path) == 1:
            devs_in_zone_root.setdefault(path[0], []).append(d)
        elif len(path) == 2:
            devs_in_vlan.setdefault(path[1], []).append(d)

    # hosts.static で zone 配下に追加されないもの (device定義が無い等) はスキップ
    static_hosts = data.get("hosts", {}).get("static", [])
    static_by_name = {h["name"]: h for h in static_hosts}
    dhcp_by_vlan: dict = {}
    for h in data.get("hosts", {}).get("dhcp", []):
        dhcp_by_vlan.setdefault(h["vlan"], []).append(h)

    def emit_device(d: dict, indent: str) -> None:
        shape, fill, stroke = DEVICE_VISUAL.get(d["type"], DEVICE_VISUAL["other"])
        host = static_by_name.get(d["id"])
        ip = host["ip"] if host else ""
        notes_lines = [f"**{esc(d['name'])}**"]
        if ip:
            notes_lines.append(esc(ip))
        if d.get("notes"):
            notes_lines.append(esc(d["notes"]))
        label = "\\n".join(notes_lines)
        out.append(f"{indent}{q(d['id'])}: \"{label}\" {{")
        out.append(f"{indent}  shape: {shape}")
        out.append(f"{indent}  style.fill: \"{fill}\"")
        out.append(f"{indent}  style.stroke: \"{stroke}\"")
        out.append(f"{indent}  style.font-color: \"#000000\"")
        out.append(f"{indent}}}")

    vlan_style_idx = 0
    for z in zones:
        zs = ZONE_STYLE.get(z["id"], ZONE_DEFAULT)
        zlabel = z["name"]
        if z.get("description"):
            zlabel += f" ({z['description']})"
        out.append(f"{q(z['id'])}: \"{esc(zlabel)}\" {{")
        out.append(f"  style.fill: \"{zs['fill']}\"")
        out.append(f"  style.stroke: \"{zs['stroke']}\"")
        out.append(f"  style.border-radius: 12")
        out.append(f"  style.font-size: 16")

        # zone 直下のデバイス
        for d in devs_in_zone_root.get(z["id"], []):
            emit_device(d, "  ")

        # zone 配下の VLAN 群
        for v in vlans_by_zone.get(z["id"], []):
            vk = vlan_key(v)
            vs = VLAN_STYLES[vlan_style_idx % len(VLAN_STYLES)]
            vlan_style_idx += 1
            vlabel_parts = []
            if "id" in v:
                vlabel_parts.append(f"VLAN{v['id']}")
            vlabel_parts.append(v["name"])
            vlabel_parts.append(v["subnet"])
            vlabel = " / ".join(vlabel_parts)

            out.append(f"  {q('vlan_' + str(vk))}: \"{esc(vlabel)}\" {{")
            out.append(f"    style.fill: \"{vs['fill']}\"")
            out.append(f"    style.stroke: \"{vs['stroke']}\"")
            out.append(f"    style.border-radius: 10")
            out.append(f"    style.font-size: 13")

            # この VLAN に居る固定IPデバイス
            for d in devs_in_vlan.get(f"vlan_{vk}", []):
                emit_device(d, "    ")

            # DHCP サマリ
            for h in dhcp_by_vlan.get(vk, []):
                dhcp_id = q(f"dhcp_{vk}_{h['category']}")
                out.append(
                    f"    {dhcp_id}: \"DHCP\\n{esc(h['category'])} x{h['count']}\" {{"
                )
                out.append(f"      style.fill: \"#FAFAFA\"")
                out.append(f"      style.stroke: \"#888888\"")
                out.append(f"      style.stroke-dash: 4")
                out.append(f"      style.font-color: \"#000000\"")
                out.append(f"    }}")

            out.append("  }")

        out.append("}")
        out.append("")

    # 接続(ケーブル基準) — 論理図でもルータ・スイッチの接続線を出す
    dev_zone = {d["id"]: d.get("zone") for d in devices}

    def container_ref(dev_id: str) -> str:
        d = devices_by_id.get(dev_id)
        if not d:
            return q(dev_id)
        path = device_container_path(d, host_vlans, dmz_vlan_key)
        return device_full_id(dev_id, path)

    for c in data.get("cables", []):
        a = container_ref(c["from"]["device"])
        b = container_ref(c["to"]["device"])
        color = CABLE_COLOR.get(c["type"], "#666666")
        out.append(
            f"{a} -- {b} {{ style.stroke: \"{color}\"; style.stroke-width: 2 }}"
        )

    # サービス依存のうち「別ホストへの監視関係」を破線で表す
    svc_by_name = {s["name"]: s for s in data.get("services", [])}
    for s in data.get("services", []):
        for dep in s.get("depends_on", []):
            dep_svc = svc_by_name.get(dep)
            if not dep_svc:
                continue
            if dep_svc["host"] == s["host"]:
                continue
            a = container_ref(s["host"])
            b = container_ref(dep_svc["host"])
            label_bits = [dep]
            if "port" in dep_svc:
                label_bits.append(f":{dep_svc['port']}")
            out.append(
                f"{a} -> {b}: \"{esc(''.join(label_bits))}\" {{ "
                f"style.stroke: \"#666666\"; style.stroke-dash: 4 }}"
            )

    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# サービス依存図
# ---------------------------------------------------------------------------
def render_services(data: dict) -> str:
    out: list[str] = ["# サービス依存図 (auto-generated)", "direction: right", ""]
    devices_by_id = index_by(data.get("devices", []), "id")

    services_by_host: dict = {}
    for s in data.get("services", []):
        services_by_host.setdefault(s["host"], []).append(s)

    for host, svcs in services_by_host.items():
        host_label = devices_by_id.get(host, {}).get("name", host)
        out.append(f"{q('host_' + host)}: \"{esc(host_label)}\" {{")
        out.append("  style.fill: \"#F5F5F5\"")
        out.append("  style.stroke: \"#666666\"")
        out.append("  style.border-radius: 8")
        out.append("  style.font-size: 14")
        for s in svcs:
            port = f"\\n:{s['port']}" if "port" in s else ""
            out.append(f"  {q('svc_' + s['name'])}: \"{esc(s['name'])}{port}\" {{")
            out.append("    shape: hexagon")
            out.append("    style.fill: \"#FFFFFF\"")
            out.append("    style.stroke: \"#82B366\"")
            out.append("  }")
        out.append("}")
        out.append("")

    svc_to_host = {s["name"]: s["host"] for s in data.get("services", [])}
    for s in data.get("services", []):
        for dep in s.get("depends_on", []):
            if dep not in svc_to_host:
                continue
            src = f'{q("host_" + s["host"])}.{q("svc_" + s["name"])}'
            dst = f'{q("host_" + svc_to_host[dep])}.{q("svc_" + dep)}'
            out.append(f"{src} -> {dst}: depends")

    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
TARGETS = {"physical": render_physical, "logical": render_logical, "services": render_services}


def write_and_render(name: str, content: str, render_svg: bool) -> None:
    d2_path = OUT_DIR / f"{name}.d2"
    d2_path.write_text(content, encoding="utf-8")
    print(f"wrote {d2_path.relative_to(ROOT)}")
    if not render_svg:
        return
    if not shutil.which("d2"):
        print("WARN: d2 コマンドが見つかりません。SVG生成はスキップします。", file=sys.stderr)
        return
    svg_path = OUT_DIR / f"{name}.svg"
    result = subprocess.run(
        ["d2", "--theme", "0", "--layout", "elk", str(d2_path), str(svg_path)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(f"ERROR rendering {name}: {result.stderr}", file=sys.stderr)
    else:
        print(f"rendered {svg_path.relative_to(ROOT)}")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("targets", nargs="*", default=["all"])
    p.add_argument("--no-svg", action="store_true")
    args = p.parse_args()

    valid = set(TARGETS) | {"all"}
    for t in args.targets:
        if t not in valid:
            print(f"unknown target: {t}", file=sys.stderr)
            return 2

    OUT_DIR.mkdir(exist_ok=True)
    data = load_data()
    targets = list(TARGETS) if "all" in args.targets or not args.targets else args.targets
    for name in targets:
        write_and_render(name, TARGETS[name](data), render_svg=not args.no_svg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
