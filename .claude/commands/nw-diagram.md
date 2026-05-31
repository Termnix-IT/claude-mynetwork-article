---
description: network.yaml から統合構成図(ダーク×テクニカル)を生成
argument-hint: "[network|physical|logical|services|all]"
---

`scripts/generate_diagrams.py` を実行して構成図を生成してください。

引数: `$ARGUMENTS` (未指定なら `network` = 統合1枚)

```bash
python scripts/generate_diagrams.py $ARGUMENTS
```

生成物は `diagrams/` に出力されます(`.d2` ソース + `.svg`)。
ポートフォリオ掲載用は `diagrams/network.svg` を使用してください。
事前に `/nw-validate` で検証してから実行することを推奨します。
