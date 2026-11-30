# 算例配置说明

## 文件路径

配置使用 UTF-8 JSON，`schema_version` 为 `"1.0"`。命令行可传入算例目录或 JSON 路径，也可用 `--case` 选择 `cases/` 中的算例。配置内的相对路径以配置文件所在目录为基准。

`results_dir` 和 `cache_dir` 可指定结果和缓存目录。`case.json` 默认使用同目录下的 `results/` 和 `cache/`，其他配置默认在两者下各建一个以配置文件名命名的子目录，省略扩展名。若名称与阶段编号等保留名称冲突，程序在子目录前加一级 `by-config/`。

## 单位与坐标

长度用 m，重量用 t，密度用 t/m³，自由液面矩用 t·m。坐标原点为 AP/CL/BL，X 向艏、Y 向左舷、Z 向上。纵倾取艏吃水减艉吃水，左舷下沉的横倾角为正。图纸适配器将原始绘图坐标转换为母型坐标。

## 母型与目标尺度

`mother_ship.drawings` 中的 `lines`、`general_arrangement`、`typical_section` 分别指向型线图、总布置图和典型横剖面图。三份 DXF 使用不同文件名。`mother_ship_offsets_v1` 适配器读取配套母型的型值表和布置布局。`mother_ship.dimensions` 可补充图中缺失的母型主尺度。

`design.target_dimensions` 支持 `loa_m`、`lbp_m`、`beam_m`、`depth_m`、`design_draft_m` 和 `scantling_draft_m`，单位 m。省略 LBP、B、D 时采用母型值，省略 LOA 时随 LBP 同比缩放，省略 T 或 Ts 时随型深缩放。独立指定 LOA 时，AP 到 FP 按 LBP 比例缩放，艏艉伸出段按 LOA 与 LBP 之差的比例缩放。该适配器要求 LOA 大于 LBP，完整 LOA 采用 `mesh.bow_closure: "nominal"`。钢板和隔板按目标船型重建，板厚取配置值。

`design.target_parameters` 支持 `displacement_t`、`lightweight_t`、`deadweight_t` 和 `block_coefficient`。Δ、DW 和 Cb 的参考吃水为 Ts，设计输入和网格复算值分别记录。LW0 优先取显式输入，其次取输入的 Δ−DW，最后取全局装载配置。采用的 LW0 会更新全局空船重量，空船分项按比例调整，工况中单独指定的空船输入优先。缺少空船重量来源时，核对表的复算 LW0 和 DW 留空。04 和 13 输出 `principal_particulars.json` 与 `principal_particulars.csv`，差值按复算值减输入值计算。

模型包括 5 个货舱、10 个边舱、5 个双层底空间，以及机舱和艏艉空间。浮力按型线包络计算，高倾角结果标记虚拟甲板浸没状态。钢结构质量按船壳和主隔板计算，整船空船重量由算例输入。

`compartments` 可指定目标船的 `double_bottom_m`、`side_tank_m`、`inner_half_breadth_m`、`upper_half_breadth_m`、`top_slope_start_m` 和 `top_slope_end_m`。`spans` 按 ENGINE_ROOM、HOLD_5 至 HOLD_1 的顺序给出连续舱段，每段填写 `id`、`name`、`start_m`、`end_m`。省略时按母型布置缩放。

## 任务选项

`tasks` 接受下表中的任务名。命令行的 `--tasks` 可临时覆盖配置。

| 阶段 | 任务名 | 功能 |
| --- | --- | --- |
| 01 | `input` | 读取母型图纸 |
| 02 | `geometry` | 重建船体和分舱几何 |
| 03 | `bonjean` | 计算邦戎曲线 |
| 04 | `hydrostatics` | 计算静水力 |
| 05 | `compartments` | 计算舱容和装载曲线 |
| 06 | `weights` | 汇总装载重量和重心 |
| 07 | `equilibrium` | 求解平衡浮态 |
| 08 | `stability` | 计算大倾角稳性 |
| 09 | `criteria` | 计算进水角、风压和稳性限值 |
| 10 | `longitudinal` | 计算静水剪力和弯矩 |
| 11 | `hold_loads` | 核对许用货舱载荷 |
| 12 | `report` | 汇总任务结果 |
| 13 | `drawings` | 生成设计图纸 |

## 计算设置

- `environment.water_density_t_m3` 默认 1.025。
- `environment.hydro_shell_thickness_mm` 默认取 0，按型线包络计算。非零时，排水量按 `ρ × (VOLM + t × WSA)` 作一阶修正，其中 `t` 为换算成 m 的外板厚度，浮心仍按型线包络计算。钢结构板厚由 `mesh.shell_thickness_mm` 指定。
- `mesh` 配置横剖采样数、纵向细分数、船壳/横隔板/内舷纵隔板厚度和导出格式。
- `bonjean` 配置 `stations_m`、`drafts_m`，或用 `draft_step_m` 自动生成吃水。
- `hydrostatics` 配置 `drafts_m` / `draft_step_m` 和 `trims_m`。
- `capacity` 配置 `fill_fractions`（0—1）和 `level_samples`。
- `stability` 配置 `angles_deg`（从 0 开始，最大 180°）和 `sides`（`port`、`starboard`）。默认计算 0—180° 曲线，面积按弧度积分。
- `longitudinal.cells` 默认 450，控制纵向积分初始网格，随后加入船体站位及载荷边界。

## 13 设计图纸

`tasks` 中加入 `drawings` 即可出图，程序自动准备母型及几何数据。同时选择 `report` 时，综合报告会链接到图纸索引。图纸格式和数据表见 [出图说明](../src/13_设计图纸输出/README.md)。

可在算例的顶层 `drawings` 对象中设置：

| 字段 | 默认值与含义 |
|---|---|
| `template` | `mother_35000` 使用母型版式。`simple` 为型线图、典型横剖面图和总布置图选用简化版式 |
| `revision` | 可指定 `results/13/` 下的修订子目录，默认为空 |
| `types` | 默认生成 `lines_plan`、`typical_section`、`general_arrangement` 和 `capacity_plan`，可选其中一部分 |
| `structure_details` | 默认为 `true`，在平行货舱典型横剖面上绘制母型参考构件 |
| `stations_m` | 默认使用变换到目标船的母型站位 |
| `waterlines_m` | 默认使用按型深缩放的模板水线及设计、结构吃水。水线需切入船体 |
| `buttocks_m` | 默认按型宽缩放模板纵剖半宽。数值非负且小于 B/2 |
| `section_x_m` | 默认为 3 号货舱中部。自定义剖面位于船体内部并避开横舱壁 |
| `plan_z_m` | 母型版式总布置图默认取内底板上方 0.1 m，简化版式总布置图和舱容图默认取 D/2。自定义值大于 0、小于型深 D |

手动指定的站位、水线和剖面坐标采用目标船坐标。型线、主舱壁及舱容来自 02 计算模型。甲板室、设备和局部构件用于图面参考。舱容图中各空间的体积和容积重心由模型计算，导出到 `capacity_plan.csv`。母型版式的型值表在图中按 mm 取整，`offsets.csv` 以 m 保存未取整数值。模板 JSON 和 DXF 参与第 13 工序的缓存校验。见 [母型出图模板](../src/13_设计图纸输出/templates/mother_35000/README.md)。

## 装载输入

几何重建生成 `results/02/spatial_blocks.json` 和 CSV，记录各封闭空间的编号、用途、舷别、边界、容积和容积重心。载荷引用这些编号时，程序由模型计算液位、重量、重心和自由液面矩。

压载状态可直接在工况中填写：

```json
{
  "ballast": {
    "WBT_3_P": 1,
    "WBT_3_S": 1,
    "WBT_2_P": 0,
    "WBT_2_S": 0
  }
}
```

装载率取 0—1，0 为空舱，1 为满舱。压载水密度取 `environment.water_density_t_m3`。可在 `loading.ballast` 定义公共状态，并在各工况的 `ballast` 中覆盖。省略的舱按空舱处理。同一舱只在 `items` 或 `ballast` 中填写一次。

边舱默认用途为 `ballast_water`，货舱为 `cargo`，双层底和艏艉空间为 `unassigned`。可用 `compartments.purposes` 将已有空间指定为 `ballast_water`、`fresh_water`、`fuel_oil`、`lubricating_oil`、`cargo`、`machinery`、`void` 或 `unassigned`。

`loading` 可为内联对象，也可为独立 JSON 路径。包括公共 `lightweight` 或 `lightweight_components`，以及 `cases`。各工况也可单独覆盖空船输入。

每个工况包含唯一 `case_id`、`description`、`items`。载荷可采用：

1. 直接填写重量和重心时，提供 `id`、`mass_t`、`LCG_m`、`KG_m`。`TCG_m` 和 `FSM_tm` 可省略，默认为 0。
2. 按舱室几何装载时，提供 `id`、`geometry_id`、`fill_fraction` 和 `density_t_m3`。液体的 `free_surface` 设为 `true`，散货设为 `false`。填充几何采用水平面近似。

纵强度计算使用可选的 `span_m: [aft_x, fore_x]` 构造非负指数分布，保持质量和纵向质量矩守恒。省略区间时，点载荷分配到相邻网格。

许用载荷任务以 `hold_id` 或 `geometry_id` 识别载荷所属的货舱，例如 `HOLD_3`。

## 开口与风压输入

启用 `criteria` 时提供 `criteria` 对象。示例结构：

```json
{
  "openings": [{"id": "VENT_P", "x_m": 20.0, "y_m": 8.0, "z_m": 19.0}],
  "weather": {
    "pressure_N_m2": 504.0,
    "bilge_keel_area_m2": 18.0,
    "lwl_m": 175.0,
    "wind_profile": [
      {"T_m": 2.0, "area_m2": 1600.0, "CGZ_m": 19.0},
      {"T_m": 12.0, "area_m2": 900.0, "CGZ_m": 21.0}
    ]
  }
}
```

示例数值用于说明字段。`wind_profile` 可直接给出 `moment_m3`，省略时按 `area_m2 × (CGZ_m − T_m/2)` 估计。省略 `weather` 时，程序计算开口相关结果和基本 KG 限值。`thresholds` 可设置 AREA30、AREA40、AREA3040、GZ、GM、MAXGZ。KG 限值采用冻结浮力曲线近似，峰值角约束按 `kg_scan_m` 给定的 KG 区间扫描，默认 `[-5, 35, 801]`，前两项为上下限，单位 m，第三项为采样点数。

## 许用货舱载荷输入

启用 `hold_loads` 时提供 `hold_loads.envelopes`，每条曲线包含：

```json
{
  "id": "H3_SEA",
  "mode": "seagoing",
  "holds": ["HOLD_3"],
  "draft_m": [0.0, 10.0],
  "minimum_t": [0.0, 1000.0],
  "maximum_t": [6000.0, 12000.0]
}
```

使用实际设计的许用载荷曲线替换示例数据。程序在曲线范围内按吃水线性插值，输出上下限和剩余裕量。超出范围时返回空值。相邻双舱填写两个货舱编号，默认在合并舱段中点计算局部吃水，也可用 `evaluation_x_m` 指定位置。

[运行和结果查看方法](userguide.md)
