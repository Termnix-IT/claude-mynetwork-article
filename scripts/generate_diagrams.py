#!/usr/bin/env python3
"""network.yaml から構成図 (D2 -> SVG) を生成する。

メイン: `network` (統合1枚, ダーク×テクニカルドキュメント風)
サブ視点: physical / logical / services (開発・デバッグ用)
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

# ============================================================================
# ダーク×テクニカル パレット (ポートフォリオの indigo/cyan アクセントを継承)
# ============================================================================
T = {
    "bg":             "#0D1117",
    "surface":        "#161B22",
    "surface_alt":    "#1F2937",
    "border":         "#30363D",

    "text":           "#E6EDF3",
    "text_dim":       "#94A3B8",

    "indigo":         "#818CF8",  # ER605 / 内部zone
    "cyan":           "#22D3EE",  # VLAN強調・switch
    "amber":          "#F59E0B",  # router / DMZ枠
    "emerald":        "#34D399",  # server
    "rose":           "#F87171",  # test VLAN
    "violet":         "#A78BFA",  # 監視ライン
    "slate":          "#64748B",  # 一般ライン

    "lan":            "#60A5FA",
    "fiber":          "#FB923C",
}

ZONE_BORDER = {
    "dmz":      T["amber"],
    "internal": T["indigo"],
}

VLAN_BORDERS = [T["cyan"], T["emerald"], T["amber"], T["rose"], T["violet"]]

DEVICE_VISUAL = {
    # type: (shape, border_color)
    "router": ("hexagon",    T["amber"]),
    "switch": ("queue",      T["cyan"]),
    "ap":     ("diamond",    T["violet"]),
    "server": ("rectangle",  T["emerald"]),
    "nas":    ("cylinder",   T["emerald"]),
    "pc":     ("rectangle",  T["text_dim"]),
    "iot":    ("rectangle",  T["rose"]),
    "other":  ("rectangle",  T["text_dim"]),
}

FONT_MONO = "Space Mono"


# ============================================================================
# 共通
# ============================================================================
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
    return {h["name"]: h["vlan"] for h in data.get("hosts", {}).get("static", [])}


def device_container_path(dev: dict, host_vlans: dict, dmz_vlan_key) -> list:
    """device の D2 コンテナパス。
    internal の VLAN 内デバイスは `internal.vlans.vlan_<key>` の下に置く。
    """
    zone = dev.get("zone")
    if zone is None:
        return []
    path = [zone]
    v = host_vlans.get(dev["id"])
    if v is not None and v != dmz_vlan_key and zone != "dmz":
        path.extend(["vlans", f"vlan_{v}"])
    return path


# ============================================================================
# 統合図 (メイン)
# ============================================================================
def render_unified(data: dict) -> str:
    devices = data.get("devices", [])
    devices_by_id = index_by(devices, "id")
    zones = data.get("zones", [])
    vlans = data.get("vlans", [])
    host_vlans = host_vlan_map(data)
    static_by_name = {h["name"]: h for h in data.get("hosts", {}).get("static", [])}
    dhcp_by_vlan: dict = {}
    for h in data.get("hosts", {}).get("dhcp", []):
        dhcp_by_vlan.setdefault(h["vlan"], []).append(h)
    services_by_host: dict = {}
    for s in data.get("services", []):
        services_by_host.setdefault(s["host"], []).append(s)
    svc_by_name = {s["name"]: s for s in data.get("services", [])}

    # dmz の untagged VLAN キー(zone と重複)
    dmz_vk = None
    for v in vlans:
        if v.get("name") == "dmz" and "id" not in v:
            dmz_vk = vlan_key(v)
            break

    # zone 配下の VLAN
    vlans_in_internal = [v for v in vlans if vlan_key(v) != dmz_vk]

    # 配置振り分け
    devs_zone_root: dict = {}
    devs_in_vlan: dict = {}
    for d in devices:
        path = device_container_path(d, host_vlans, dmz_vk)
        if len(path) == 1:
            devs_zone_root.setdefault(path[0], []).append(d)
        elif len(path) == 2:
            devs_in_vlan.setdefault(path[1], []).append(d)

    out: list[str] = []
    out.append("# 自宅ネットワーク構成図 (auto-generated)")
    out.append("# Source: network.yaml")
    out.append("")
    # 比率 4:3 (横長) を狙う:
    # 比率 4:3 (横長) を狙う:
    #   top : direction: down  -> DMZ を上、Internal を下に積む
    #   DMZ 内 : direction: right (ax1800, ubuntu を横並び)
    #   Internal 内 : direction: down (er605 → VLANs)
    #   VLANs はサブコンテナで grid 4 列に並べて 1 行で配置 → 全体を横長に
    out.append("direction: down")
    out.append("")
    # キャンバス背景
    out.append("classes: {")
    out.append("  zone: {")
    out.append(f"    style.fill: \"{T['surface']}\"")
    out.append(f"    style.font-color: \"{T['text']}\"")
    out.append(f"    style.stroke-width: 1")
    out.append(f"    style.border-radius: 6")
    out.append(f"    style.font-size: 18")
    out.append("  }")
    out.append("  vlan: {")
    out.append(f"    style.fill: \"{T['surface_alt']}\"")
    out.append(f"    style.font-color: \"{T['text']}\"")
    out.append(f"    style.stroke-width: 1")
    out.append(f"    style.border-radius: 4")
    out.append(f"    style.font-size: 13")
    out.append("  }")
    out.append("  device: {")
    out.append(f"    style.fill: \"{T['bg']}\"")
    out.append(f"    style.font-color: \"{T['text']}\"")
    out.append(f"    style.stroke-width: 2")
    out.append("  }")
    out.append("  dhcp: {")
    out.append(f"    style.fill: \"{T['surface']}\"")
    out.append(f"    style.stroke: \"{T['text_dim']}\"")
    out.append(f"    style.stroke-dash: 3")
    out.append(f"    style.font-color: \"{T['text_dim']}\"")
    out.append(f"    style.font-size: 12")
    out.append(f"    style.border-radius: 4")
    out.append("  }")
    out.append("}")
    out.append("")

    # 監視系サービスは別ホストへのエッジで表現するため、デバイスラベルからは除外して圧縮
    MON_SVC = {"zabbix_agent", "zabbix_server", "snmp_er605", "snmp"}

    def emit_device(d: dict, indent: str) -> None:
        shape, border = DEVICE_VISUAL.get(d["type"], DEVICE_VISUAL["other"])
        host = static_by_name.get(d["id"])
        svcs = [s for s in services_by_host.get(d["id"], []) if s["name"] not in MON_SVC]
        lines = [f"**{esc(d['name'])}**"]
        if host:
            lines.append(esc(host["ip"]))
        if svcs:
            # サービスが具体的にあるならそれを優先(notes はしばしば重複するため省略)
            # 2 個ずつで改行して横幅膨張を防ぐ
            svc_parts = [s["name"] for s in svcs]
            chunked = [" · ".join(svc_parts[i:i + 2]) for i in range(0, len(svc_parts), 2)]
            lines.append("— " + chunked[0])
            for c in chunked[1:]:
                lines.append("   " + c)
        elif d.get("notes"):
            lines.append(esc(d["notes"]))
        label = "\\n".join(lines)
        out.append(f"{indent}{q(d['id'])}: \"{label}\" {{")
        out.append(f"{indent}  class: device")
        out.append(f"{indent}  shape: {shape}")
        out.append(f"{indent}  style.stroke: \"{border}\"")
        out.append(f"{indent}}}")

    # zone ループ
    vlan_color_idx = 0
    for z in zones:
        zb = ZONE_BORDER.get(z["id"], T["slate"])
        zlabel = f"{z['name']}"
        if z.get("description"):
            zlabel += f"  {z['description']}"
        out.append(f"{q(z['id'])}: \"{esc(zlabel)}\" {{")
        out.append("  class: zone")
        out.append(f"  style.stroke: \"{zb}\"")
        # DMZ は ax1800/ubuntu を横並び、Internal は er605 を上にして VLAN を grid で下に
        out.append("  direction: " + ("right" if z["id"] == "dmz" else "down"))

        for d in devs_zone_root.get(z["id"], []):
            emit_device(d, "  ")

        # internal zone 内の VLAN — grid で 2 列に並べて 4:3 比率に寄せる
        if z["id"] == "internal" and vlans_in_internal:
            out.append('  "vlans": "" {')
            out.append("    grid-columns: 4")
            out.append("    grid-gap: 24")
            out.append("    style.fill: \"transparent\"")
            out.append("    style.stroke-width: 0")
            for v in vlans_in_internal:
                vk = vlan_key(v)
                vb = VLAN_BORDERS[vlan_color_idx % len(VLAN_BORDERS)]
                vlan_color_idx += 1
                parts = []
                if "id" in v:
                    parts.append(f"VLAN{v['id']}")
                parts.append(v["name"])
                parts.append(v["subnet"])
                vlabel = "  ·  ".join(parts)

                out.append(f"    {q('vlan_' + str(vk))}: \"{esc(vlabel)}\" {{")
                out.append("      class: vlan")
                out.append(f"      style.stroke: \"{vb}\"")

                for d in devs_in_vlan.get(f"vlan_{vk}", []):
                    emit_device(d, "      ")

                for h in dhcp_by_vlan.get(vk, []):
                    did = q(f"dhcp_{vk}_{h['category']}")
                    out.append(f"      {did}: \"DHCP\\n{esc(h['category'])} ×{h['count']}\" {{")
                    out.append("        class: dhcp")
                    out.append(f"        shape: rectangle")
                    out.append("      }")

                out.append("    }")
            out.append("  }")

        out.append("}")
        out.append("")

    # === エッジ ===
    def ref(dev_id: str) -> str:
        d = devices_by_id.get(dev_id)
        if not d:
            return q(dev_id)
        path = device_container_path(d, host_vlans, dmz_vk)
        return ".".join([*[q(p) for p in path], q(dev_id)])

    # 物理配線
    for c in data.get("cables", []):
        a = ref(c["from"]["device"])
        b = ref(c["to"]["device"])
        color = T["lan"] if c["type"] == "lan" else T["fiber"]
        label = f"{c['from']['port']} ↔ {c['to']['port']}"
        out.append(
            f"{a} -- {b}: \"{label}\" {{ "
            f"style.stroke: \"{color}\"; style.stroke-width: 2; "
            f"style.font-color: \"{T['text_dim']}\"; style.font-size: 10 }}"
        )

    # 監視系(別ホストへのサービス依存) — host ペアごとに集約して破線で1本に。
    # ラベルは "Zabbix" / "SNMP" のように雑め(ポート省略)。
    MON_LABEL = {
        "zabbix_agent":  "Zabbix",
        "zabbix_server": "Zabbix",
        "snmp_er605":    "SNMP",
        "snmp":          "SNMP",
    }
    mon_edges: dict = {}  # (src_host, dst_host) -> set[label]
    for s in data.get("services", []):
        for dep in s.get("depends_on", []):
            dep_svc = svc_by_name.get(dep)
            if not dep_svc or dep_svc["host"] == s["host"]:
                continue
            key = (s["host"], dep_svc["host"])
            mon_edges.setdefault(key, []).append(MON_LABEL.get(dep, dep))
    for (src, dst), labels in mon_edges.items():
        seen = list(dict.fromkeys(labels))  # 重複排除しつつ順序維持
        label = " / ".join(seen) + " 監視"
        out.append(
            f"{ref(src)} -> {ref(dst)}: \"{esc(label)}\" {{ "
            f"style.stroke: \"{T['violet']}\"; style.stroke-dash: 4; "
            f"style.stroke-width: 1; "
            f"style.font-color: \"{T['text_dim']}\"; style.font-size: 10 }}"
        )

    return "\n".join(out) + "\n"


# ============================================================================
# サブ視点: 簡易版 (開発確認用、ダークパレット流用)
# ============================================================================
def render_physical(data: dict) -> str:
    """ケーブリングだけのシンプル図。"""
    devices = data.get("devices", [])
    devices_by_id = index_by(devices, "id")
    zones = data.get("zones", [])
    out = ["# 物理配線図", "direction: down", ""]

    devs_by_zone: dict = {}
    for d in devices:
        devs_by_zone.setdefault(d.get("zone", "_"), []).append(d)

    def emit(d, indent):
        shape, border = DEVICE_VISUAL.get(d["type"], DEVICE_VISUAL["other"])
        out.append(f"{indent}{q(d['id'])}: \"{esc(d['name'])}\" {{")
        out.append(f"{indent}  shape: {shape}")
        out.append(f"{indent}  style.fill: \"{T['bg']}\"")
        out.append(f"{indent}  style.stroke: \"{border}\"")
        out.append(f"{indent}  style.font-color: \"{T['text']}\"")
        out.append(f"{indent}}}")

    for z in zones:
        out.append(f"{q(z['id'])}: \"{esc(z['name'])}\" {{")
        out.append(f"  style.fill: \"{T['surface']}\"")
        out.append(f"  style.stroke: \"{ZONE_BORDER.get(z['id'], T['slate'])}\"")
        out.append(f"  style.font-color: \"{T['text']}\"")
        for d in devs_by_zone.get(z["id"], []):
            emit(d, "  ")
        out.append("}")

    dev_zone = {d["id"]: d.get("zone") for d in devices}
    for c in data.get("cables", []):
        a = ".".join(filter(None, [q(dev_zone[c["from"]["device"]]) if dev_zone.get(c["from"]["device"]) else None, q(c["from"]["device"])]))
        b = ".".join(filter(None, [q(dev_zone[c["to"]["device"]]) if dev_zone.get(c["to"]["device"]) else None, q(c["to"]["device"])]))
        color = T["lan"] if c["type"] == "lan" else T["fiber"]
        out.append(f"{a} -- {b}: \"{c['from']['port']}↔{c['to']['port']}\" {{ "
                   f"style.stroke: \"{color}\"; style.font-color: \"{T['text_dim']}\" }}")
    return "\n".join(out) + "\n"


def render_logical(data: dict) -> str:
    """unified と同じだが配線/監視を省略した骨格版。"""
    return render_unified(data)  # 統合図と同等


def render_services(data: dict) -> str:
    """サービス依存だけにフォーカス。"""
    devices_by_id = index_by(data.get("devices", []), "id")
    services_by_host: dict = {}
    for s in data.get("services", []):
        services_by_host.setdefault(s["host"], []).append(s)
    out = ["# サービス依存図", "direction: right", ""]
    for host, svcs in services_by_host.items():
        name = devices_by_id.get(host, {}).get("name", host)
        out.append(f"{q('host_' + host)}: \"{esc(name)}\" {{")
        out.append(f"  style.fill: \"{T['surface']}\"")
        out.append(f"  style.stroke: \"{T['indigo']}\"")
        out.append(f"  style.font-color: \"{T['text']}\"")
        for s in svcs:
            port = f"\\n:{s['port']}" if "port" in s else ""
            out.append(f"  {q('svc_' + s['name'])}: \"{esc(s['name'])}{port}\" {{")
            out.append("    shape: hexagon")
            out.append(f"    style.fill: \"{T['bg']}\"")
            out.append(f"    style.stroke: \"{T['emerald']}\"")
            out.append(f"    style.font-color: \"{T['text']}\"")
            out.append("  }")
        out.append("}")
    svc_to_host = {s["name"]: s["host"] for s in data.get("services", [])}
    for s in data.get("services", []):
        for dep in s.get("depends_on", []):
            if dep not in svc_to_host:
                continue
            src = f'{q("host_" + s["host"])}.{q("svc_" + s["name"])}'
            dst = f'{q("host_" + svc_to_host[dep])}.{q("svc_" + dep)}'
            out.append(f"{src} -> {dst}: depends {{ style.stroke: \"{T['violet']}\" }}")
    return "\n".join(out) + "\n"


# ============================================================================
# CLI
# ============================================================================
TARGETS = {
    "network":  render_unified,
    "physical": render_physical,
    "logical":  render_logical,
    "services": render_services,
}

DEFAULT_TARGETS = ["network"]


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
        ["d2", "--theme", "200", "--dark-theme", "200",
         "--layout", "elk", "--pad", "32",
         "--font-regular", FONT_MONO,
         str(d2_path), str(svg_path)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        # フォント引数なしで再試行
        result = subprocess.run(
            ["d2", "--theme", "200", "--layout", "elk", "--pad", "32",
             str(d2_path), str(svg_path)],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            print(f"ERROR rendering {name}: {result.stderr}", file=sys.stderr)
            return
    print(f"rendered {svg_path.relative_to(ROOT)}")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("targets", nargs="*", default=DEFAULT_TARGETS,
                   help="network(default) / physical / logical / services / all")
    p.add_argument("--no-svg", action="store_true")
    args = p.parse_args()

    OUT_DIR.mkdir(exist_ok=True)
    data = load_data()
    targets = list(TARGETS) if "all" in args.targets else (args.targets or DEFAULT_TARGETS)

    for name in targets:
        if name not in TARGETS:
            print(f"unknown target: {name}", file=sys.stderr)
            return 2
        write_and_render(name, TARGETS[name](data), render_svg=not args.no_svg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
