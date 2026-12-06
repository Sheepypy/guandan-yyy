# 开局手牌标注 v1

`opening-hands-v1.jsonl` 每行记录一张由人工对照牌面抄录的开局图。包含原图的仓库相对路径、SHA-256、局号、显示模式、级牌和 27 张手牌。牌面沿用规则引擎的编码，例如 `CJ` 表示梅花 J，`HR` 表示大王，`SB` 表示小王。

每张牌的 `corner` 是原图像素坐标 `[x, y]`，原点在左上角。坐标从参考图目视测量和换算，适合做近似角点匹配，不能当像素级边界框。手牌按同一列从上到下、列与列从左到右排列。相同牌面仍逐张记录。

- `train`：5 张正常模式开局图，可用于训练。
- `test`：2 张正常模式开局图。整局不得进入训练、自动标注训练或样本扩增。
- `validation`：3 张从原训练目录另外留出的正常模式开局图，字形模型不使用这些图训练。
- `regression`：1 张放大模式开局图，包含两张梅花 J 和两张方块 J，单独用于回归验证。

`opening-hands-v1-baseline.json` 是现有识别流程的对照结果。`missing` 和 `extra` 按牌面与重复张数计算；识别总数为 27 也可能有错牌。放大模式仅有一张回归图，不能据此估计该模式的整体准确率。

## 字形识别对照

`opening-hands-v1-glyph-benchmark.json` 记录自动牌角匹配、逐张读牌和级牌结果。新版只从 `train` 的人工标注提取字形模板；两种正常模式验证集合和放大回归样本单独报告。已校对的开局样本共 11 张。重跑时，从 `guandan-nn` 目录执行：

```powershell
.\.venv\Scripts\python.exe benchmark_opening_glyphs.py --output ../dataset-capture/annotations/opening-hands-v1-glyph-benchmark.json --export-model ../guandan-yolov8/artifacts/opening-glyph-model-v1.npz
```

`table-plays-v1.jsonl` 是两局的 13 张桌面标注。标签仅表示截图里当时可见的牌或“不出”字样。不同截图间漏掉的行动不能从标签推断。以下命令按座位、牌面和重复张数对照旧识别和新版；任何有未知牌的新版座位整组暂不入账。

```powershell
.\.venv\Scripts\python.exe benchmark_played_glyphs.py --output ../dataset-capture/annotations/table-plays-v1-glyph-benchmark.json
```

## 均衡手牌模板 v3

`hand-glyphs-extra-v1.jsonl` 收录补标的 158 张牌，包含牌角、牌面和原图校验值。
候选框由旧识别提出，实际牌面按裁图目视核对。保留训练目录中的对局图；原测试局
和开局验证局没有用于增加模板。黄色红心继续走变体规则。

从仓库根目录运行下面的命令重建。每种普通牌选 4 个来源样本，优先跨局取样；
大小王各选 7 个。普通牌仍分开存为点数和花色模板。
`hand-glyphs-v3-distribution.json` 记录每个模板采用的来源。

```powershell
.\guandan-nn\.venv\Scripts\python.exe guandan-yolov8/scripts/build_balanced_glyph_model.py --output guandan-yolov8/artifacts/opening-glyph-model-v3.npz --report dataset-capture/annotations/hand-glyphs-v3-distribution.json
```

验证使用 `opening-hands-v3-benchmark.json` 和 `table-plays-v3-benchmark.json`。
指定 `CARD_GLYPH_MODEL` 可在后台或桌面出牌验证脚本中选用其他模板模型；
开局验证脚本通过 `--model` 载入指定的模板。
