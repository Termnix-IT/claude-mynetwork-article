#!/usr/bin/env python3
"""network.yaml から D2 構成図(物理/論理/サービス)を生成し SVG にレンダリングする。"""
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

# 機器種別ごとの色/形状(ライトテーマ)
DEVICE_STYLE = {
    "router": ("#FFE6CC", "#D79B00"),
    "switch": ("#DAE8FC", "#6C8EBF"),
    "ap":     ("#E1D5E7", "#9673A6"),
    "server": ("#D5E8D4", "#82B366"),
    "nas":    ("#D5E8D4", "#4D7A3A"),
    "pc":     ("#F5F5F5", "#666666"),
    "iot":    ("#F8CECC", "#B85450"),
    "other":  ("#FFFFFF", "#999999"),
}

CABLE_STROKE = {"lan": "#6C8EBF", "fiber": "#FF8000"}

# VLAN 枠の塗り(ライト)
VLAN_FILLS = ["#FFF2CC", "#DAE8FC", "#D5E8D4", "#F8CECC", "#E1D5E7", "#FFE6CC"]


def load_data() -> dict:
    return yaml.safe_load(YAML_PATH.read_text(encoding="utf-8")) or {}


def quote(s: str | int) -> str:
    """D2 識別子として安全に出すため引用符で包む。"""
    return f'"{s}"'


def device_style_block(dtype: str) -> str:
    fill, stroke = DEVICE_STYLE.get(dtype, DEVICE_STYLE["other"])
    return (
        f"  style.fill: \"{fill}\"\n"
        f"  style.stroke: \"{stroke}\"\n"
        f"  style.border-radius: 8\n"
    )


# ---------------------------------------------------------------------------
# 1. 物理配線図
# ---------------------------------------------------------------------------
def render_physical(data: dict) -> str:
    lines: list[str] = [
        "# 物理配線図 (auto-generated)",
        "direction: down",
        "",
    ]
    for d in data.get("devices", []):
        label = f"{d['name']}\\n[{d['type']}]"
        lines.append(f"{quote(d['id'])}: |md\n  **{d['name']}**\n\n  _{d['type']}_\n|")
        lines.append(f"{quote(d['id'])}: {{")
        lines.append(device_style_block(d["type"]))
        lines.append("}")
        lines.append("")

    for c in data.get("cables", []):
        a = quote(c["from"]["device"])
        b = quote(c["to"]["device"])
        stroke = CABLE_STROKE.get(c["type"], "#666666")
        label = f"{c['from']['port']} — {c['to']['port']} ({c['type']})"
        lines.append(
            f"{a} -- {b}: \"{label}\" {{ "
            f"style.stroke: \"{stroke}\"; style.stroke-width: 2 }}"
        )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# 2. L2/L3 論理図
# ---------------------------------------------------------------------------
def vlan_key(v: dict) -> str:
    return str(v["id"]) if "id" in v else v["name"]


def render_logical(data: dict) -> str:
    lines: list[str] = [
        "# L2/L3 論理図 (auto-generated)",
        "direction: down",
        "",
    ]

    # VLAN ごとにグルーピング(コンテナ)
    static_by_vlan: dict = {}
    for h in data.get("hosts", {}).get("static", []):
        static_by_vlan.setdefault(h["vlan"], []).append(h)

    dhcp_by_vlan: dict = {}
    for h in data.get("hosts", {}).get("dhcp", []):
        dhcp_by_vlan.setdefault(h["vlan"], []).append(h)

    devices_by_id = {d["id"]: d for d in data.get("devices", [])}

    for idx, v in enumerate(data.get("vlans", [])):
        key = vlan_key(v)
        vlan_id = quote(f"vlan_{key}")
        label_parts = []
        if "id" in v:
            label_parts.append(f"VLAN{v['id']}")
        label_parts.append(v["name"])
        label_parts.append(v["subnet"])
        label = " / ".join(label_parts)

        fill = VLAN_FILLS[idx % len(VLAN_FILLS)]
        lines.append(f"{vlan_id}: \"{label}\" {{")
        lines.append(f"  style.fill: \"{fill}\"")
        lines.append(f"  style.stroke: \"#666666\"")
        lines.append(f"  style.border-radius: 8")

        # 固定IPホスト
        for h in static_by_vlan.get(key, []) + static_by_vlan.get(v.get("id"), []) \
                if False else static_by_vlan.get(key, []):
            dtype = devices_by_id.get(h["name"], {}).get("type", h.get("type", "other"))
            fill2, stroke2 = DEVICE_STYLE.get(dtype, DEVICE_STYLE["other"])
            host_id = quote(f"h_{h['name']}")
            host_label = f"{h['name']}\\n{h['ip']}"
            lines.append(f"  {host_id}: \"{host_label}\" {{")
            lines.append(f"    style.fill: \"{fill2}\"")
            lines.append(f"    style.stroke: \"{stroke2}\"")
            lines.append(f"    style.border-radius: 6")
            lines.append("  }")

        # DHCPサマリ
        dhcp_entries = dhcp_by_vlan.get(key, [])
        if dhcp_entries:
            summary = "\\n".join(f"{d['category']} x{d['count']}" for d in dhcp_entries)
            dhcp_id = quote(f"dhcp_{key}")
            lines.append(f"  {dhcp_id}: \"DHCP\\n{summary}\" {{")
            lines.append(f"    style.fill: \"#FAFAFA\"")
            lines.append(f"    style.stroke: \"#AAAAAA\"")
            lines.append(f"    style.stroke-dash: 4")
            lines.append("  }")

        lines.append("}")
        lines.append("")

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# 3. サービス依存図
# ---------------------------------------------------------------------------
def render_services(data: dict) -> str:
    lines: list[str] = [
        "# サービス依存図 (auto-generated)",
        "direction: right",
        "",
    ]
    devices_by_id = {d["id"]: d for d in data.get("devices", [])}

    # ホストごとにグルーピング
    services_by_host: dict = {}
    for s in data.get("services", []):
        services_by_host.setdefault(s["host"], []).append(s)

    for host, svcs in services_by_host.items():
        host_label = devices_by_id.get(host, {}).get("name", host)
        host_id = quote(f"host_{host}")
        lines.append(f"{host_id}: \"{host_label}\" {{")
        lines.append("  style.fill: \"#F5F5F5\"")
        lines.append("  style.stroke: \"#666666\"")
        lines.append("  style.border-radius: 8")
        for s in svcs:
            port = f":{s['port']}" if "port" in s else ""
            svc_id = quote(f"svc_{s['name']}")
            lines.append(f"  {svc_id}: \"{s['name']}{port}\" {{")
            lines.append("    style.fill: \"#FFFFFF\"")
            lines.append("    style.stroke: \"#82B366\"")
            lines.append("    style.border-radius: 6")
            lines.append("  }")
        lines.append("}")
        lines.append("")

    # 依存矢印 (フルパスで参照)
    svc_to_host = {s["name"]: s["host"] for s in data.get("services", [])}
    for s in data.get("services", []):
        for dep in s.get("depends_on", []):
            if dep not in svc_to_host:
                continue
            src = f'"host_{s["host"]}"."svc_{s["name"]}"'
            dst = f'"host_{svc_to_host[dep]}"."svc_{dep}"'
            lines.append(f"{src} -> {dst}: depends")

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
TARGETS = {
    "physical": render_physical,
    "logical":  render_logical,
    "services": render_services,
}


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
        ["d2", "--theme", "0", str(d2_path), str(svg_path)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(f"ERROR rendering {name}: {result.stderr}", file=sys.stderr)
    else:
        print(f"rendered {svg_path.relative_to(ROOT)}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "targets", nargs="*", choices=list(TARGETS.keys()) + ["all"], default=["all"],
    )
    parser.add_argument("--no-svg", action="store_true", help="SVGレンダリングをスキップ")
    args = parser.parse_args()

    OUT_DIR.mkdir(exist_ok=True)
    data = load_data()

    targets = list(TARGETS.keys()) if "all" in args.targets or not args.targets else args.targets
    for name in targets:
        write_and_render(name, TARGETS[name](data), render_svg=not args.no_svg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
