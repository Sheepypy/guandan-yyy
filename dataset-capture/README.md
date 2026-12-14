# 数据采集与迁移

## 数据放在哪里

| 位置 | 内容与状态 |
| --- | --- |
| `train/game_XXXX/` | 自动采集训练图；原图在另一台机器，尚未上传 |
| `test/game_XXXX/` | 按局保存的人工采集图；当前工作树含 `game_0003` |
| `annotations/` | 标注、评测和模板来源报告 |
| `video/` | 采集视频 |
| `game-server/mobile-captures/` | 电脑监控运行时截图，被 Git 忽略 |

缺少原始训练图时，已有 v3 模板仍可使用；从原图重建模板或核验样本需要先恢复训练图。

## 采集和标注

连接 ADB 并授权 USB 调试，运行 `run_manual_capture_ui.bat`。

| 操作 | 时机和结果 |
| --- | --- |
| 开始新局 | 开局前创建按局目录 |
| 开始采集 | 发牌后立即截图，再按设定间隔采样；默认 8 秒，可设为 2–60 秒 |
| 结束采集 | 结算后停止采样并保存最后一张图 |

| 数据 | 位置 |
| --- | --- |
| 人工采集图片 | `test/game_XXXX/` |
| 截图元数据 / 操作事件 | `test/captures.jsonl` / `test/events.jsonl` |
| 开局 / 补充标注 | `annotations/opening-hands-v1.jsonl` / `annotations/hand-glyphs-extra-v1.jsonl` |
| v3 图片来源和牌角 | `annotations/hand-glyphs-v3-distribution.json` |

## 换机器恢复

1. 从原机器复制需要的 `dataset-capture/train/` 原图到同样相对路径，保留文件名和字节内容；按需要另行备份运行时记录，不要覆盖现有数据。
2. 安装 `game-server` 的 Python 依赖。构建 v3 的脚本会用标注里的 SHA-256 校验图像，不匹配时停止；先处理差异，不要直接改标注消除报错。
3. 运行下方 v3 重建与评测命令，并单独比较已保存模型及独立测试结果。重建前可将输出指向新文件，避免覆盖现有模板。
4. 测试集按整局隔离；不要把测试局用于模板挑选。版本、主题、牌面显示大小和不同设备均需额外验证。

仓库不再忽略采集数据目录；另一台机器上的原始训练图仍需复制后加入 Git。`.gitignore` 排除 APK、运行时截图和其他模型下载路径（在用的 ONNX 模型设有例外）；文件是否真实存在要在目标机器单独检查，不能仅凭 Git 状态判断。


## 标注和评测

`opening-hands-v1.jsonl` 每行记录一张由人工对照牌面抄录的开局图。包含原图的仓库相对路径、SHA-256、局号、显示模式、级牌和 27 张手牌。牌面沿用规则引擎的编码，例如 `CJ` 表示梅花 J，`HR` 表示大王，`SB` 表示小王。

每张牌的 `corner` 是原图像素坐标 `[x, y]`，原点在左上角。坐标从参考图目视测量和换算，适合做近似角点匹配，不能当像素级边界框。手牌按同一列从上到下、列与列从左到右排列。相同牌面仍逐张记录。

| 分组 | 图片 | 用途 |
| --- | --- | --- |
| `train` | 5 张正常模式开局图 | 生成模板 |
| `test` | 2 张正常模式开局图 | 整局不得进入训练、自动标注或样本扩增 |
| `validation` | 3 张正常模式开局图 | 验证，未用于字形模板训练 |
| `regression` | 1 张放大模式开局图，含两张梅花 J 和两张方块 J | 单独回归验证 |

`opening-hands-v1-baseline.json` 是现有识别流程的对照结果。`missing` 和 `extra` 按牌面与重复张数计算；识别总数为 27 也可能有错牌。放大模式仅有一张回归图，不能据此估计该模式的整体准确率。

### 字形识别对照

`opening-hands-v1-glyph-benchmark.json` 记录自动牌角匹配、逐张读牌和级牌结果。新版只从 `train` 的人工标注提取字形模板；两种正常模式验证集合和放大回归样本单独报告。已校对的开局样本共 11 张。重跑时，从 `game-server` 目录执行：

```powershell
.\.venv\Scripts\python.exe benchmark_opening_glyphs.py --output ../dataset-capture/annotations/opening-hands-v3-benchmark.json --model ../card-recognition/artifacts/opening-glyph-model-v3.npz
```

`table-plays-v1.jsonl` 是两局的 13 张桌面标注。标签仅表示截图里当时可见的牌或“不出”字样。不同截图间漏掉的行动不能从标签推断。以下命令按座位、牌面和重复张数对照旧识别和新版；任何有未知牌的新版座位整组暂不入账。

```powershell
.\.venv\Scripts\python.exe benchmark_played_glyphs.py --output ../dataset-capture/annotations/table-plays-v3-benchmark.json
```

### 均衡手牌模板 v3

`hand-glyphs-extra-v1.jsonl` 收录补标的 158 张牌，包含牌角、牌面和原图校验值。
候选框由旧识别提出，实际牌面按裁图目视核对。保留训练目录中的对局图；原测试局
和开局验证局没有用于增加模板。黄色红心继续走变体规则。

从仓库根目录运行下面的命令重建。每种普通牌选 4 个来源样本，优先跨局取样；
大小王各选 7 个。普通牌仍分开存为点数和花色模板。
`hand-glyphs-v3-distribution.json` 记录每个模板采用的来源。

```powershell
.\game-server\.venv\Scripts\python.exe card-recognition/scripts/build_balanced_glyph_model.py --output card-recognition/artifacts/opening-glyph-model-v3.npz --report dataset-capture/annotations/hand-glyphs-v3-distribution.json
```

验证使用 `opening-hands-v3-benchmark.json` 和 `table-plays-v3-benchmark.json`。
指定 `CARD_GLYPH_MODEL` 可在后台或桌面出牌验证脚本中选用其他模板模型；
开局验证脚本通过 `--model` 载入指定的模板。
