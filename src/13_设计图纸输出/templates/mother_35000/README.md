# 35 000 DWT 母型出图模板

本模板提供型线图、典型横剖面图、总布置图和舱容图的版式。参考图纸及来源校验值记录在 `template.json` 中。

| 文件 | 用途 |
| --- | --- |
| `template.json` | 图框、视图和表格位置、字高、颜色、参考尺度及映射控制点 |
| `typical_section_details.dxf` | 纵骨、开孔、双层底、舷侧及舱口围板等横剖面参考线条 |
| `general_arrangement_details.dxf` | 侧视上层建筑、起货设备、居住甲板及上甲板参考线条 |

## 模板坐标

- `lines` 的图面位置和参考尺度以 m 给出。型值表由目标船横剖面求交生成，图中以 mm 标注，`offsets.csv` 以 m 保存。
- 横剖面 DXF 采用 CL/BL 原点，单位 m。程序用 `source_y_knots_m`、`source_z_knots_m` 将参考构件映射到目标船的内底、内舷、斜壁、甲板和围板。构件示意用于平行货舱段。
- 总布置 DXF 按 `profile`、`accommodation` 和 `deck` 图层分别采用各视图基准点，基准点见 JSON 中的 `views`。侧视和上甲板参考几何按 `source_boundaries_m` 与目标船横舱壁位置分段映射，宽度和高度随型宽、型深缩放。
- 舱容图的空间编号、用途、满舱容积和重心取自当前封闭分舱模型，同时保存至 `capacity_plan.csv`。

## 图面设置

在 `palette` 和 `styles` 中调整配色。程序使用 Windows 等线字体生成 DXF 的中文轮廓和 SVG 的文字轮廓。DXF 的 `TEXT_EDITABLE` 隐藏图层保存原始文字。

`drawings.structure_details` 控制典型横剖面参考构件的显示。参考构件、甲板室和设备用于图示，船体性能按当前计算模型求得。

[出图配置字段](../../../../docs/case_format.md#13-设计图纸)
