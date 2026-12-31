# `twelve-month-pet-clock` 参数与配置说明

本文件规定 `scripts/render.py` 接受的完整 JSON 参数、输入张数策略、表盘几何、错误码与随包字体授权。

## 1. 媒体类型与张数规则

- **仅支持静态图片**（JPEG / PNG / WebP），不适用于视频片段。
- **支持 1～12 张或更多不限张数，自动适配 12 个月刻度**：
  - 12 张照片时按月一一对应，效果最完整；
  - 少于 12 张时自动变换构图焦点与轻缩放平滑补齐 12 个月；
  - 多于 12 张时自动从首图至尾图均匀抽取 12 张，完整覆盖全年节奏。

## 2. JSON 字段规范

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `photos` | `string[]` | 是 | — | 1～N 张图片的工作区相对路径（兼容单张 `photo` 字符串），自动适配 12 个月刻度。 |
| `signature` | `string` | 否 | `"Twelve Months With You"` | 底部手写签名（默认纯英文，仅用户明确要求时支持中文兜底，亦兼容 `text` 字符串或单元素数组）。 |
| `tint_alpha` | `number` | 否 | `0.12` | 底图轻度保护暗化与柔暗角强度（范围 `0.0..0.40`），亮图可调高至 `0.18～0.24` 增强乳白线条对比。 |
| `dial_color` | `string` | 否 | `"#fffdf3"` | 手绘表盘、数字、指针、小狗主体与签名乳白色。 |
| `accent_color` | `string` | 否 | `"#f383ed"` | 中心轴心圆点与小狗腮红点缀色。 |
| `ink_color` | `string` | 否 | `"#2d2727"` | 矢量涂鸦小狗描边、耳朵、眼睛与鼻尖墨黑色。 |
| `focus` | `number[][]` | 否 | 自动错位焦点 | 可选每月裁切焦点 `[[fx, fy], ...]`（0～1 归一化）。 |
| `seed` | `integer` | 否 | `2026` | 确定性随机种子（控制手绘点虚线椭圆和数字微倾抖动）。 |
| `audio_mode` | `string` | 否 | `"reference"` | `"reference"` 优先使用 `bgm_path` 或随包参考音轨，无音轨文件时输出干净无声 MP4（`-an`）；`"mute"` 强制静音。 |
| `bgm_path` | `string` | 否 | `null` | 可选本地背景音乐工作区相对路径（支持 `.m4a` / `.mp3` / `.wav`）。 |

## 3. 画布、节奏与表盘几何（严格还原 `year` 规格）

- **视频规格**：`720×960`（3:4），`30 fps`，`360` 帧（精确 `12.0` 秒），每月 30 帧（`1.0` 秒）硬切 + 轻度推镜（`1.00 → 1.044`）。
- **椭圆表盘**：中心 `(357, 449)`，长短半径 `rx = 256`、`ry = 367`（3× 超采样手绘点虚线 + 轻微正弦手笔扰动）。
- **小狗轨迹**：程序矢量涂鸦小狗沿椭圆外缘顺时针完成完整一圈小跑，带四腿弹跳步态、摇尾与粉红腮红。

## 4. CLI 调用与 stdout 返回

```text
python3 '<包路径>/scripts/render.py' --out 'work_pet_clock' --config-json '{"photos":["inputs/m1.jpg","inputs/m2.jpg"],"signature":"Little Days With You"}'
```

成功时 `stdout` 输出单行 JSON：
- 最终唯一视频：`artifact.relative_path`（`outputs/final.mp4`）
- 私下质检图：`qa.keyframes_relative_path`（`work/qa_keyframes.png`，2×3 六帧联系表）

## 5. 错误码与随包字体许可

- `MISSING_PHOTOS` / `FILE_NOT_FOUND` / `INVALID_PHOTO` / `REMOTE_URL_FORBIDDEN`：核对照片投放与工作区相对路径。
- `INVALID_JSON` / `INVALID_CONFIG`：核对 `--config-json` 合法 JSON 语法。
- `FFMPEG_NOT_FOUND` / `FFMPEG_ENCODE_FAILED`：确认沙箱 `ffmpeg` 与可选音频文件格式有效。
- 随包字体 `assets/fonts/IndieFlower-Regular.ttf`（英文手写主字体）与 `assets/fonts/ZCOOLKuaiLe-Regular.ttf`（仅在用户明确指定中文文案时的字形兜底）均采用 SIL Open Font License 1.1（完整协议见 `assets/fonts/OFL.txt`）。
