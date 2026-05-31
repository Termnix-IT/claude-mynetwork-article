# 自宅ネットワーク構成ハーネス 要件定義

## 1. 目的

自宅ネットワークの構成を構造化データ(YAML)で一元管理し、D2 によって複数視点の構成図を自動生成する Claude Code ハーネス。**ポートフォリオ用途**のため、認証情報・グローバルIP等の秘匿情報は一切含めない。

## 2. ハーネス形態

- Claude Code のスラッシュコマンド(スキル)として実装
- 運用フロー: **会話で構造ファイル(YAML)を更新 → 明示コマンドで図を生成**

### コマンド(案)

| コマンド | 機能 |
|---|---|
| `/nw-diagram` | D2 から構成図を生成(視点指定 or 全視点) |
| `/nw-validate` | YAML のスキーマ検証 |

## 3. データ形式

- 単一の YAML ファイル(`network.yaml`)で全構成を表現
- 秘匿情報(パスワード, PSK, グローバルIP, MACアドレス 等)は含めない

## 4. 記録対象

| カテゴリ | 含める | 含めない |
|---|---|---|
| 物理層 | 機器, ケーブル種別(LAN/光), ポート番号 | ケーブル長等の詳細 |
| L2 | VLAN(ID, 名前, 所属ポート) | — |
| L3 | サブネット, 固定IP端末 | — |
| 端末(固定) | ホスト名, IP, VLAN, 種別 | MACアドレス |
| 端末(DHCP) | VLAN, 種別, 台数 | 個別端末情報 |
| サービス | 動作ホスト, 待受ポート, 依存関係 | — |
| 対象外 | WiFi(SSID/暗号/チャネル), 外部接続(ISP/回線/VPN), 認証情報 | |

## 5. 出力

### 視点

D2 で以下 3 視点を生成:

1. **物理配線図** — 機器とケーブル接続(LAN/光で色分け)
2. **L2/L3 論理図** — VLAN/サブネットを枠でグルーピング、固定IP端末を配置、DHCP端末はサマリブロックで表示
3. **サービス依存図** — サービスノードと依存関係

### 出力先・形式

- ディレクトリ: `diagrams/`
- 形式: D2 ソース(`.d2`)+ レンダリング済み SVG
- テーマ: **ライト**

## 6. YAML スキーマ

```yaml
devices:
  - id: router1
    name: メインルータ
    type: router        # router / switch / ap / server / nas / pc / iot ...
    ports:
      - { id: wan,  type: fiber }
      - { id: lan1, type: lan }

cables:
  - from: { device: onu,     port: lan1 }
    to:   { device: router1, port: wan }
    type: fiber           # lan / fiber

vlans:
  - id: 10
    name: home
    subnet: 192.168.10.0/24
    ports:
      - { device: sw1, port: 1 }

hosts:
  static:
    - { name: nas, ip: 192.168.10.10, vlan: 10, type: nas }
  dhcp:
    - { vlan: 10, category: pc,  count: 3 }
    - { vlan: 10, category: iot, count: 8 }

services:
  - name: Samba
    host: nas
    port: 445
    depends_on: []
  - name: DLNA
    host: nas
    depends_on: [Samba]
```

## 7. 前提・除外事項

- WiFi 関連情報は記録対象外
- 外部接続(ISP, 回線種別, グローバルIP, VPN)は記録対象外
- パスワード, プリシェアードキー等の認証情報は記録対象外
- MAC アドレスは小規模環境のため記録対象外
