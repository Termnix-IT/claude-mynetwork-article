---
description: network.yaml から D2 構成図を生成し SVG にレンダリングする
argument-hint: "[physical|logical|services|all]"
---

`scripts/generate_diagrams.py` を実行して構成図を生成してください。

引数: `$ARGUMENTS` (未指定なら `all`)

```bash
python scripts/generate_diagrams.py $ARGUMENTS
```

生成物は `diagrams/` に出力されます(`.d2` ソース + `.svg`)。
事前に `/nw-validate` で検証してから実行することを推奨します。
