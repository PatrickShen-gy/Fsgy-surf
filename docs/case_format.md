# 算例配置说明

## 文件路径

配置使用 UTF-8 JSON，`schema_version` 为 `"1.0"`。命令行可传入算例目录或 JSON 路径，也可用 `--case` 选择 `cases/` 中的算例。配置内的相对路径以配置文件所在目录为基准。

`results_dir` 和 `cache_dir` 可指定结果和缓存目录。`case.json` 默认使用同目录下的 `results/` 和 `cache/`，其他配置默认在两者下各建一个以配置文件名命名的子目录，省略扩展名。若名称与阶段编号等保留名称冲突，程序在子目录前加一级 `by-config/`。

## 单位与坐标

长度用 m，重量用 t，密度用 t/m³，自由液面矩用 t·m。坐标原点为 AP/CL/BL，X 向艏、Y 向左舷、Z 向上。纵倾取艏吃水减艉吃水，左舷下沉的横倾角为正。图纸适配器将原始绘图坐标转换为母型坐标。

## 母型与目标尺度

`mother_ship.drawings` 中的 `lines`、`general_arrangement`、`typical_section` 分别指向型线图、总布置图和典型横剖面图。三份 DXF 使用不同文件名。`mother_ship_offsets_v1` 适配器读取配套母型的型值表和布置布局。`mother_ship.dimensions` 可补充图中缺失的母型主尺度。

`design.target_dimensions` 支持 `loa_m`、`lbp_m`、`beam_m`、`depth_m`、`design_draft_m` 和 `scantling_draft_m`，单位 m。省略 LBP、B、D 时采用母型值，省略 LOA 时随 LBP 同比缩放，省略 T 或 Ts 时随型深缩放。独立指定 LOA 时，将 `mesh.bow_closure` 设为 `nominal`。基础船型在 AP 到 FP 之间按 LBP 比例缩放，艏艉伸出段按 LOA 与 LBP 之差的比例缩放。球鼻艏拟合区单独按 LBP、B 和设计吃水 T 缩放。该适配器要求 LOA 大于 LBP。钢板和隔板按目标船型重建，板厚取配置值。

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
- `mesh.loft_method` 默认为 `pchip`，沿船长做保形三次插值。`linear` 使用线性放样，供对照复算。
- `mesh.loft_method: "surface"` 从配套母型 DXF 建立可重新取样的主体和基础艏部曲面，需使用 `mesh.bow_closure: "nominal"`。在算例 JSON 的 `mesh` 中填写 `loft_method` 即可切换。
- 分片曲面的插值点、艏部参考线和母型尺度存入 `02/hull_surface.json`，可用 `hull_surface.load_patches` 恢复母型基础插值曲面。主体曲面用纵坐标和半剖参数 `v` 求值，基础艏部采用从接合站到艏缘的参数 `u` 和半剖参数 `v`，两个参数范围均为 0 至 1。启用球鼻艏后，用 `02/bulbous_bow.json` 查询乘积曲面，以最终网格进行出图和计算。
- `mesh.samples` 为半剖采样数，`mesh.subdivisions` 为每两个输入站之间的基础纵向细分数。保形放样根据 `mesh.chord_tolerance_mm` 对纵向曲线的弦差较大处加密，默认 12 mm，半剖和艏部仍按各自的采样数离散。
- `mesh.bow_closure` 取 `nominal` 时，保形放样使用配套母型 DXF 的艏轮廓和水线。关闭球鼻艏参数化且使用 `pchip` 时，可在参考线不适用时按总长补全。取 `station` 时封闭在末站。艏楼作为图纸的参考边线，主体外壳网格长度可小于名义总长。
- `mesh.bulbous_bow` 控制球鼻艏参数化。采用 `pchip` 或 `surface` 且艏部封闭方式为 `nominal` 时默认开启。开启时需要配套母型艏部参考线、至少六条有效的球鼻艏水线和位于最前货舱艏端之前的接合站。
- `mesh` 也配置船壳/横隔板/内舷纵隔板厚度和导出格式。
- `bonjean` 配置 `stations_m`、`drafts_m`，或用 `draft_step_m` 自动生成吃水。
- `hydrostatics` 配置 `drafts_m` / `draft_step_m` 和 `trims_m`。
- `capacity` 配置 `fill_fractions`（0—1）和 `level_samples`。
- `stability` 配置 `angles_deg`（从 0 开始，最大 180°）和 `sides`（`port`、`starboard`）。默认计算 0—180° 曲线，面积按弧度积分。
- `longitudinal.cells` 默认 450，控制纵向积分初始网格，随后加入船体站位及载荷边界。

## 球鼻艏参数化

局部有量纲坐标采用 $x=Y$、$y=Z-h_c$、$z=X-X_{FP}$，单位为 m。中纵剖在设计水线以下的最前点确定中心高度 $h_c$，FP 为纵向零面。程序在 FP 向艏量取该点突出量的 75% 作为截取平面，保留平面前方的母型 DXF 下部水线和中纵剖样点。给定半宽和高度时取沿船长最靠艏的交点。缺测点不参与拟合。

程序以纵向误差平方和最小为目标，联合估计 $z=F(x)G(y)$，固定 $\alpha_0=1$，左右对称时 $\alpha_1=\alpha_3=\alpha_5=0$。两组系数各六项，按常数项至五次项的顺序输出。每条水线均匀取 21 个半宽用于拟合，另取相邻样点中间的 20 个半宽检验。留点与拟合点来自同一组母型 DXF 水线。

取 $\lambda_L=LBP_1/LBP_0$、$\lambda_B=B_1/B_0$、$\lambda_T=T_1/T_0$，其中 $T$ 为设计吃水。程序显式换算 $\alpha_i'=\alpha_i/\lambda_B^i$、$\beta_j'=\lambda_L\beta_j/\lambda_T^j$，采用 $h'_c=\lambda_T h_c$，并加回目标船 FP 和中心高度，得到新船网格坐标。

`02/bulbous_bow.json` 中的 `mother` 和 `target` 分别给出母型与新船的系数、中心和范围。乘积曲面在 `core_height_range_m` 内且有符号横向距离的绝对值不超过对应半宽上限的 75% 时直接生成网格顶点。半宽上限由离散水线高度间线性插值得到。外围过渡带将该曲面接回基础艏部网格。`training` 和 `validation` 分别记录训练与留点的纵向误差，`validation.core` 给出直接求值区域的留点误差。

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
