# 牌面识别与记牌

## 识别流程

电脑端入口为 `game-server/src/api/mobile_assist.py` 的 `recognize_frame`。它读取级牌，调用上游 `card_model.onnx` 获取牌面检测候选，再通过手牌、桌面牌角定位和 v3 模板读取牌面。手牌定位可复用开局保存的间距，仍要在当前画面重新定位手牌位置。

| 职责 | 代码或资源 |
| --- | --- |
| YOLO/ONNX 预处理及解码 | `card-recognition/scripts/infer_onnx.py`；模型 `artifacts/card_model.onnx` |
| 手牌和出牌定位 | `scripts/card_corners.py`、`scripts/played_card_corners.py` |
| 字形及大小王模板 | `scripts/hand_glyph_model.py`、`artifacts/opening-glyph-model-v3.npz` |
| 级牌文字 | `mobile_assist.py` 中 `read_levels`；电脑使用 RapidOCR |
| 级牌红桃特殊外观 | `scripts/card_glyphs.py` 和 `hand_glyph_model.py` |
| 被遮挡牌补全 | `mobile_assist.py` 中 `legal_occluded_cards`，调用规则引擎 |
| 出牌历史和记牌 | `game-server/src/api/card_tracking.py` |

上游 ONNX 模型基于《天天爱掼蛋》；v3 基于用户采集的腾讯《大掼蛋》截图。v3 是点数、花色和小丑插画的模板库，不是重新训练的 YOLO 网络。上游来源见[项目说明](../README.md)。

## 记牌时序

| 时机或情况 | 记牌处理 |
| --- | --- |
| 开局 | 确认 27 张手牌和级牌后初始化 |
| 四家可见动作 | 直接识别各自出牌区域；自己待出牌时不新增动作记录 |
| 同一座位的“不出”留在桌面 | 只记一次；提示清除后且已观察到其他座位轮转，才把再次出现的提示记为新过牌 |
| 无法可靠定位或读牌 | 保留未知状态 |
| 桌面牌被遮挡 | 仅在现有规则约束能确定时补全 |

`dataset-capture/annotations/` 保存标注与历史评测。测试数据规模有限，历史结果不能直接作为当前实战准确率。原始训练截图未随仓库上传，见[数据采集模块](../dataset-capture/README.md)。
