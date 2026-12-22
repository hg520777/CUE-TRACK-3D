# AI Agent 复杂赛事精测手册（Forensic Playbook）

`cue_track/auto_pipeline.py` 适合**固定顶视机位、遮挡少**的视频一键跑通。

面对**职业赛事多机位转播**（如切侧机位、裁判走动遮挡数秒、25→30 fps 转制产生重复帧、极限擦边防穿模）时，推荐让你的 AI 编程助手（Codex / Claude Code / Antigravity / Cursor）调用 **`cue_track/forensic/`** 中的通用数学探针，按以下五步闭环精测。

---

## 第一步：探测重复曝光与切换窗口

- 调用 `detect_duplicate_frames(diffs, threshold=1.2)` 标出 25→30 fps 重复曝光帧，避免将重复帧计入速度拟合与碰撞检测。
- 记录所有机位切换区间（`top` ↔ `side`）与裁判遮挡帧段，填写至参考模板 [match_config_template.json](../examples/match_config_template.json)。

## 第二步：3D 库鼻 PnP 与侧机位联合平差

- **俯视机位**：在清屏基准帧上提取 6 个袋口库鼻像素 `[FL, FR, NR, NL, ML, MR]`，调用：
  ```python
  from cue_track.forensic import calibrate_overhead_pnp
  H_ball, calib = calibrate_overhead_pnp(nose_pts_px)
  assert calib["maxPx"] < 0.5
  ```
- **侧机位**：结合可见库鼻（高度 `H_NOSE_M = 0.0365`）与静止基准球（高度 `BALL_RADIUS_MM / 1000`），调用：
  ```python
  from cue_track.forensic import calibrate_side_pnp
  H_side, side_calib = calibrate_side_pnp(world_xy_mm, heights_m, image_px, sigmas_px=sigmas)
  ```

## 第三步：亚像素锚点测量

- 使用 `fit_ball_center(frame_bgr, init_xy)` 对静止球在多帧清屏画面上做 96 射线径向梯度拟合取中位数作为基准锚点。
- 近库阴影导致下缘缺失的球改用 `fit_upper_arc(frame_bgr, init_xy, radius_px)`。
- 若某段出现裁判遮挡（如 `0:08–0:16`），以遮挡前最后清晰帧与遮挡后清屏静止锚点双向锁定，拒绝凭空猜位。

## 第四步：事件断点拟合与 IRLS 平滑

- 在球碰球、碰库、切镜断点处调用 `fit_rail_impact(...)` 与 `fit_contact_impact(...)` 求解子帧接触点与接触偏移。
- 使用 `smooth_trajectory_irls(raw_xy, timestamps, cut_frames=breaks, anchor_pins=pins)` 对每段自由运动去噪，同时严格保住撞击折点与静止锚点。

## 第五步：四道硬 QA 门禁（缺一不可）

每次修改求解脚本后，必须同时跑通 [qa_gates.py](../cue_track/forensic/qa_gates.py) 中的四项检查：

1. **零穿模（含扫掠检测）**：`check_no_penetration(tracks)` → 最小球心距与最小扫掠距均 `>= 2 * R - 0.05 mm`。
2. **零假斯诺克阻挡**：`check_clear_line(cue_xy, target_xy, others)` → 母球到目标球走廊无误阻挡。
3. **杆间无缝闭合**：`check_shot_closure(prev_tracks, next_tracks)` → 共享静止球跳变 `<= 0.5 mm`（推荐 `< 0.01 mm`）。
4. **重投影精度**：`compute_reprojection_rmse(...)` → 俯视库鼻 `maxPx < 0.5`，动态球轨迹重投影 RMSE `< 3.5 px`。
