# 算例配置说明

## 文件路径

配置使用 UTF-8 JSON，`schema_version` 为 `"1.0"`。命令行可传入算例目录或 JSON 路径，也可用 `--case` 选择 `cases/` 中的算例。配置内的相对路径以配置文件所在目录为基准。

`results_dir` 和 `cache_dir` 可指定结果和缓存目录。`case.json` 默认使用同目录下的 `results/` 和 `cache/`，其他配置默认在两者下各建一个以配置文件名命名的子目录，省略扩展名。若名称与阶段编号等保留名称冲突，程序在子目录前加一级 `by-config/`。

## 单位与坐标

长度用 m，重量用 t，密度用 t/m³，自由液面矩用 t·m。坐标原点为 AP/CL/BL，X 向艏、Y 向左舷、Z 向上。纵倾取艏吃水减艉吃水，左舷下沉的横倾角为正。图纸适配器将原始绘图坐标转换为母型坐标。

## 母型与目标尺度

`mother_ship.drawings` 中的 `lines`、`general_arrangement`、`typical_section` 分别指向型线图、总布置图和典型横剖面图。三份 DXF 使用不同文件名。`mother_ship_offsets_v1` 适配器读取配套母型的型值表和布置布局。`mother_ship.dimensions` 可补充图中缺失的母型主尺度。

### 02 主尺度确定与方案比较

设置 `design.sizing.mode`。默认 `manual` 直接使用输入值。其余方式均需目标载重量 `design.target_deadweight_t`（t）和 `design.sizing.reference` 中的母型排水量、钢料、舾装、机电重量（t）及水密度（t/m³）。

- `approx` 通过 `design.sizing.method` 选择 A 相似缩放、B 长宽同步调整、C 仅调船长或 D 仅调型宽。保持母型方形系数初估，按排水体积比的立方根、平方根或一次方划分尺度变化，再按重量和实际网格修正。
- `semi` 从 `target_dimensions` 读取 `locked` 列出的锁定项，采用 E 案。A～D 作为对照，按尺度改动、造价、阻力和舱容排序。
- `auto` 使用下述 `design.sizing.search` 搜索，不再限于原 A～D 四案。采用方案更新本次运行的尺度、空船重量及造价钢料量，保留输入文件。

```json
{
  "objective": "balanced",
  "levels": 3,
  "budget": 16,
  "min_freeboard_mm": 50,
  "max_power_kw": 8000,
  "ranges": {
    "lbp_m": [165, 176],
    "beam_m": [28, 29],
    "depth_m": [14.4, 14.8],
    "design_draft_m": [9.83, 9.83],
    "scantling_draft_m": [10.27, 10.27]
  }
}
```

范围和附加限制均可省略。默认以母型主尺度乘初估尺度比为中心，LBP、B、D、T、Ts 分别取 ±3%、±2%、±2.5%、±2%、±2%。总长保留母型艏艉伸出总量。各轴按 `levels` 取 3、5 或 7 点。固定吃水条件下若船长可变，则迭代船长求解载重量并检查上下限。

`budget` 为网格复算上限（1～200），默认 16。搜索补入母型基准和母型改型点，按载重差、空船重量、宽长比和尺度改动交替选择复算点，约四分之一预算留给局部半步长细化。相同尺度组合只复算一次。第 02 阶段的 `search.csv` 记录扫描初值和首项淘汰原因，`comparison.csv` 记录复算结果，`iterations.csv` 记录载重修正过程。

推荐偏好 `objective` 支持 `balanced`、`cost`、`power`、`fuel` 和 `parent`。先按已配置的校核筛选，再按可用指标求非支配方案。综合均衡对造价、设计航速制动功率及尺度改动量分别做极差归一化，取距各项最小值组合最近的方案。缺少机桨或造价数据时，综合均衡仅采用可计算的指标。日油耗优先以主机日油耗替换功率指标，计算式为制动功率（kW）乘对应负荷比油耗（g/kWh）及 24 h，再除以 10⁶，单位 t/d。

`condition` 可取 `summer`、`design`、`scantling`。夏季条件先核对结构吃水载重，再反算夏季吃水。另两种条件按指定吃水迭代。启用 `centimetre_design` 时夏季条件下自由尺度按厘米选取，显式锁定值保留输入精度，拟定夏季吃水向上取整到厘米。

`compartments.bulkhead_stations` 按从艉向艏的顺序给出横舱壁中心站号。AP 为 0，FP 为 20，允许分数站。修改时按实际垂线间长换算坐标，并核对相邻油舱、隔板厚度及货舱载荷。第 03 步输出 `theoretical_stations.csv` 和 `bulkhead_stations.csv`。空船分项用 `span_space` 跟随舱段，用 `bulkhead_index` 跟随舱壁。

`layout_reference_m` 为原布置的垂线间长、型宽和型深（m），用于调整液舱、设备和载荷位置。所需散货舱容为目标载重量扣除 `noncargo_t` 后乘以 `stowage_m3_t`。第 02 阶段按已配置项目初筛，具体装载方案由后续阶段复核。

### 整船复核与计算效率

以下字段位于 `design.sizing.search`。只执行输入、主尺度和报告任务时仅初筛。完整计算包含 `criteria` 时默认复核。显式设置复核数或整船约束也会在后续计算前触发复核。复核需要完整配载、干舷、稳性衡准、货舱包络及推进输入。

| 字段 | 含义 |
|---|---|
| `review_count` | 候选数上限，默认 3，可取 1～5。无整船约束时可填 0 关闭 |
| `workers` | 同时运行的候选进程数，默认 2，可取 1～5 |
| `min_draft_margin_mm` | 全部工况的结构吃水最小余量，单位 mm，默认 0 |
| `max_sf_t`、`max_bm_tm` | 静水剪力、弯矩绝对峰值上限，单位 t、t·m，分别选填 |

第 02 阶段的 `review.csv` 列出各方案的最小修正 GM、吃水余量、续航余量、剪力与弯矩峰值及未通过原因。候选先按非支配关系和偏好排序。复核通过者按原偏好取最小值，同值时取结构吃水余量大者。EEDI 仅计算比较。候选文件存入 `cache/candidates`，同一尺度的有效阶段可复用。入选方案的浮态、稳性、纵强度和货舱载荷文件经计算参数与文件摘要核对后复用。

### 空船重量分组

非手动模式可在 `design.sizing.weight_groups` 填写对象。以下编号仅演示分组格式，按实际重量清单确定归属。

```json
{"machinery":["LW_ER1","LW_ER2"],"outfit":["LW_PIPE","LW_SUPER"]}
```

程序按全局 `loading.lightweight_components` 的编号匹配机电和舾装，其余分段作为钢料。每组按原质量比例分摊本轮估算组重，三组质量之和为迭代空船质量。纵、横、垂向重心分别按 `layout_reference_m` 中的长、宽、深比例换算，再以质量一阶矩求合重心。第 07 阶段按实际舱界、舱壁重定位并输出 `lightship_groups.csv`。工况单独指定的空船重量或分段优先。

### 手动参数

`design.target_dimensions` 支持 `loa_m`、`lbp_m`、`beam_m`、`depth_m`、`design_draft_m` 和 `scantling_draft_m`，单位 m。省略 LBP、B、D 时采用母型值，省略 LOA 时随 LBP 同比缩放，省略 T 或 Ts 时随型深缩放。独立指定 LOA 时，将 `mesh.bow_closure` 设为 `nominal`。基础船型在 AP 到 FP 之间按 LBP 比例缩放，艏艉伸出段按 LOA 与 LBP 之差的比例缩放。球鼻艏拟合区单独按 LBP、B 和设计吃水 T 缩放。该适配器要求 LOA 大于 LBP。钢板和隔板按目标船型重建，板厚取配置值。

`design.target_parameters` 支持 `displacement_t`、`lightweight_t`、`deadweight_t` 和 `block_coefficient`。Δ、DW 和 Cb 的参考吃水为 Ts，设计输入和网格复算值分别记录。LW0 优先取显式输入，其次取输入的 Δ−DW，最后取全局装载配置。采用的 LW0 会更新全局空船重量，空船分项按比例调整，工况中单独指定的空船输入优先。缺少空船重量来源时，核对表的复算 LW0 和 DW 留空。05 和 13 输出 `principal_particulars.json` 与 `principal_particulars.csv`，差值按复算值减输入值计算。

`design.target_deadweight_t` 是按固定船体反算吃水所用的目标载重量，单位为 t。填写该项并提供全局空船重量后，`hydrostatics` 或 `drawings` 任务按平浮求解 `排水量 = 空船重量 + 目标载重量`。反算使用算例的水密度和外板修正设置，搜索上限取结构吃水及主体甲板入水限制中的较低值。主参数表列出反算吃水、排水量、方形系数和结构吃水载重余量。目标超过上限时，结果记录上限吃水及对应载重量。反算值单独记录，原型线、设计吃水、结构吃水及装载工况继续由算例输入确定。

基础分舱包括 5 个货舱、10 个边舱、5 个双层底空间，以及机舱和艏艉空间。浮力按型线包络计算，高倾角结果标记虚拟甲板浸没状态。钢结构质量按船壳和主隔板计算，整船空船重量按 02 采用方案确定。

`compartments` 可指定目标船的 `double_bottom_m`、`side_tank_m`、`inner_half_breadth_m`、`upper_half_breadth_m`、`top_slope_start_m` 和 `top_slope_end_m`。`spans` 按 ENGINE_ROOM、HOLD_5 至 HOLD_1 的顺序给出连续舱段，每段填写 `id`、`name`、`start_m`、`end_m`。省略时按母型布置缩放。

34 000 t 算例采用以下分舱参数。

- `double_bottom_tunnel_width_m` 设置双层底中心通道宽度，通道两侧各生成独立压载舱。`side_ballast_tops_m` 指定货舱区边压载舱的顶部控制高度。4、5 号舱区取 10.60 m，下方为边压载舱，上方布置顶边燃油舱。
- `tanks` 定义独立舱室，给出编号、用途、所属舱段、纵向起止坐标 `x_m` 和艉端剖面 `profile_m`。剖面点按 `[Y,Z]` 输入，单位 m。省略 `fore_profile_m` 时沿纵向等截面放样，启用 `mirror` 时生成左右对称的两舱。艏艉端和机舱的大包络用于定位，舱容图统计独立的可装载舱室。
- `net_volume_ratios` 按用途从几何容积扣除占位容积。散货取 0.998，液舱取 0.98，参照母型装载手册第 84–85 页。货容以主体甲板以下的货舱模型计算。装载重量按净容积计算，重心和水平自由液面惯性矩由对应装载率下的几何切片求得。
- `drawings.arrangement` 设置舱口尺寸、吊机负荷和回转半径、各甲板铺位及机舱设备预留。吊机覆盖按吊机中心至相邻两舱口四角的最大水平半径核对。总布置图保留母型甲板室底图，舱口、吊机定位和设备预留使用本船参数。

## 任务选项

`tasks` 接受下表中的任务名。命令行的 `--tasks` 可临时覆盖配置。

| 阶段 | 任务名 | 功能 |
| --- | --- | --- |
| 01 | `input` | 读取母型图纸 |
| 02 | `principal_design` | 主尺度确定与方案比较 |
| 03 | `geometry` | 重建船体和分舱几何 |
| 04 | `bonjean` | 计算邦戎曲线 |
| 05 | `hydrostatics` | 计算静水力 |
| 06 | `compartments` | 计算几何容积、净容积和装载曲线 |
| 07 | `weights` | 汇总装载重量和重心 |
| 08 | `equilibrium` | 求解平衡浮态 |
| 09 | `stability` | 计算大倾角稳性 |
| 10 | `criteria` | 校核完整稳性并生成稳性报告 |
| 11 | `longitudinal` | 计算静水剪力和弯矩 |
| 12 | `hold_loads` | 核对许用货舱载荷 |
| 13 | `drawings` | 生成设计图纸 |
| 14 | `powering` | 计算静水阻力、机桨匹配和续航 |
| 15 | `design_assessment` | 计算 EEDI 和建造成本 |
| 16 | `report` | 汇总任务结果 |

## 计算设置

- `environment.water_density_t_m3` 默认 1.025。
- `environment.hydro_shell_thickness_mm` 默认取 0，按型线包络计算。非零时，排水量按 `ρ × (VOLM + t × WSA)` 作一阶修正，其中 `t` 为换算成 m 的外板厚度，浮心仍按型线包络计算。钢结构板厚由 `mesh.shell_thickness_mm` 指定。
- `mesh.loft_method` 取 `adaptive` 时启用双向加密。移站、收敛及出图精度参数见[网格与型线使用说明](mesh_lines.md)。
- `mesh.loft_method` 默认为 `pchip`，沿船长做保形三次插值。`linear` 使用线性放样，供对照复算。
- `mesh.loft_method: "surface"` 从配套母型 DXF 建立可重新取样的主体和基础艏部曲面，需使用 `mesh.bow_closure: "nominal"`。在算例 JSON 的 `mesh` 中填写 `loft_method` 即可切换。
- 分片曲面的插值点、艏部参考线和母型尺度存入 `03_母型计算几何重建/hull_surface.json`，可用 `hull_surface.load_patches` 恢复母型基础插值曲面。主体曲面用纵坐标和半剖参数 `v` 求值，基础艏部采用从接合站到艏缘的参数 `u` 和半剖参数 `v`，两个参数范围均为 0 至 1。启用球鼻艏后，用 `03_母型计算几何重建/bulbous_bow.json` 查询乘积曲面，以最终网格进行出图和计算。
- `mesh.samples` 为半剖采样数，`mesh.subdivisions` 为每两个输入站之间的基础纵向细分数。保形放样根据 `mesh.chord_tolerance_mm` 对纵向曲线的弦差较大处加密，默认 12 mm，半剖和艏部仍按各自的采样数离散。
- `mesh.bow_closure` 取 `nominal` 时，保形放样使用配套母型 DXF 的艏轮廓和水线。关闭球鼻艏参数化且使用 `pchip` 时，可在参考线不适用时按总长补全。取 `station` 时封闭在末站。艏楼作为图纸的参考边线，主体外壳网格长度可小于名义总长。
- `mesh.bulbous_bow` 控制球鼻艏参数化。采用 `pchip` 或 `surface` 且艏部封闭方式为 `nominal` 时默认开启。开启时需要配套母型艏部参考线、至少六条有效的球鼻艏水线和位于最前货舱艏端之前的接合站。
- `mesh` 也配置船壳/横隔板/内舷纵隔板厚度和导出格式。
- `bonjean` 配置 `stations_m`、`drafts_m`，或用 `draft_step_m` 自动生成吃水。
- `hydrostatics` 配置 `drafts_m` / `draft_step_m` 和 `trims_m`。
- `capacity` 配置 `fill_fractions`（0—1）和 `level_samples`。
- `stability` 配置 `angles_deg`（从 0 开始，最大 180°）和 `sides`（`port`、`starboard`）。默认计算 0—180° 曲线，面积按弧度积分。选用第 10 步时，角度列表须含 90°。设定 `consumable_fsm_groups` 可按液体用途列出单舱或左右舷舱对，校核采用该类实配自由液面力矩与最大单舱或舱对力矩中的较大值。
- `longitudinal.cells` 默认 450，控制纵向积分初始网格，随后加入船体站位及载荷边界。

## 球鼻艏参数化

局部有量纲坐标采用 $x=Y$、$y=Z-h_c$、$z=X-X_{FP}$，单位为 m。中纵剖在设计水线以下的最前点确定中心高度 $h_c$，FP 为纵向零面。程序在 FP 向艏量取该点突出量的 75% 作为截取平面，保留平面前方的母型 DXF 下部水线和中纵剖样点。给定半宽和高度时取沿船长最靠艏的交点。缺测点不参与拟合。

程序以纵向误差平方和最小为目标，联合估计 $z=F(x)G(y)$，固定 $\alpha_0=1$，左右对称时 $\alpha_1=\alpha_3=\alpha_5=0$。两组系数各六项，按常数项至五次项的顺序输出。每条水线均匀取 21 个半宽用于拟合，另取相邻样点中间的 20 个半宽检验。留点与拟合点来自同一组母型 DXF 水线。

取 $\lambda_L=LBP_1/LBP_0$、$\lambda_B=B_1/B_0$、$\lambda_T=T_1/T_0$，其中 $T$ 为设计吃水。程序显式换算 $\alpha_i'=\alpha_i/\lambda_B^i$、$\beta_j'=\lambda_L\beta_j/\lambda_T^j$，采用 $h'_c=\lambda_T h_c$，并加回目标船 FP 和中心高度，得到新船网格坐标。

`03_母型计算几何重建/bulbous_bow.json` 中的 `mother` 和 `target` 分别给出母型与新船的系数、中心和范围。乘积曲面在 `core_height_range_m` 内且有符号横向距离的绝对值不超过对应半宽上限的 75% 时直接生成网格顶点。半宽上限由离散水线高度间线性插值得到。外围过渡带将该曲面接回基础艏部网格。`training` 和 `validation` 分别记录训练与留点的纵向误差，`validation.core` 给出直接求值区域的留点误差。

## 13 设计图纸

`tasks` 中加入 `drawings` 即可出图，程序自动准备母型及几何数据。同时选择 `report` 时，综合报告会链接到图纸索引。图纸格式和数据表见 [出图说明](../src/13_设计图纸输出/README.md)。

可在算例的顶层 `drawings` 对象中设置：

| 字段 | 默认值与含义 |
|---|---|
| `template` | `mother_35000` 使用母型版式。`simple` 为型线图、典型横剖面图和总布置图选用简化版式 |
| `revision` | 可指定 `results/13_设计图纸输出/` 下的修订子目录，默认为空 |
| `types` | 默认生成 `lines_plan`、`typical_section`、`general_arrangement` 和 `capacity_plan`，可选其中一部分 |
| `structure_details` | 默认为 `true`，在平行货舱典型横剖面上绘制母型参考构件 |
| `stations_m` | 默认使用变换到目标船的母型站位 |
| `waterlines_m` | 默认使用按型深缩放的模板水线及设计、结构吃水。水线需切入船体 |
| `buttocks_m` | 默认按型宽缩放模板纵剖半宽。数值非负且小于 B/2 |
| `section_x_m` | 默认为 3 号货舱中部。自定义剖面位于船体内部并避开横舱壁 |
| `plan_z_m` | 母型版式总布置图默认取内底板上方 0.1 m，简化版式总布置图和舱容图默认取 D/2。自定义值大于 0、小于型深 D |

手动指定的站位、水线和剖面坐标采用目标船坐标。型线、主舱壁及舱容来自 03 计算模型。甲板室、设备和局部构件用于图面参考。舱容图中各空间的体积和容积重心由模型计算，导出到 `capacity_plan.csv`。母型版式的型值表在图中按 mm 取整，`offsets.csv` 以 m 保存未取整数值。模板 JSON 和 DXF 参与第 13 工序的缓存校验。见 [母型出图模板](../src/13_设计图纸输出/templates/mother_35000/README.md)。

## 装载输入

C 组在 [loading.json](../cases/34000dwt/loading.json) 中预先定义五舱满载、正常压载、隔舱重货的出港和到港状态。修改货量、密度或各舱液位后，重新计算 07～16 并检查排水量和纵倾。出到港分别给定，程序不自动配载。本算例按普通散货处理，不计算谷物移位。课程判定单列 EEDI，即使 `meets_required` 为假也保留其实际数值和超限幅度。

几何重建生成 `results/03_母型计算几何重建/spatial_blocks.json` 和 CSV，记录各封闭空间的编号、用途、舷别、边界、容积和容积重心。载荷引用这些编号时，程序由模型计算液位、重量、重心和自由液面矩。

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
  "openings": [{"id": "VENT_P", "x_m": 20.0, "y_m": 8.0, "z_m": 19.0, "closure":"open"}],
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

示例数值用于说明字段。

- `openings` 填开口下缘最低点坐标，或用 `points_m` 填多个边缘点。能引起渐进进水的常开开口取 `closure: "open"`，风雨密关闭的开口取 `"weathertight"`，不会引起渐进进水的小开口取 `"no_progressive_flooding"`。若已确认全部开口均满足关闭条件，可设 `opening_inventory_complete: true`。首个进水角按第 09 步的自由纵倾斜水线确定。
- `weather.wind_profile` 可提供平浮风压表。表中可直接给出 `moment_m3`，省略时按 `area_m2 × (CGZ_m − T_m/2)` 估计。省略该表时，程序将船体、艏艉楼、舷墙和布置轮廓投影到船体侧面，按工况纵倾水线求受风面积。甲板室轮廓由 `deckhouse_boxes_m` 给出，单条记录为 `[艉端 x, 艏端 x, 底部 z, 顶部 z]`。可用 `stowed_crane` 的 `height_m`、`pedestal_width_m`、`boom_span_m` 和 `boom_height_m` 加入吊机收拢轮廓。省略 `lwl_m` 时，水线长从对应工况求得。
- 风浪衡准核对稳态风倾角和动力面积比，并报告横摇经验公式的适用性。超出范围时，可在 `weather.alternative_roll` 按工况编号输入 `{"angle_deg": 18.0, "source": "依据"}`，或在工况下按 `PS`、`SB` 分别填写。应输入该工况经认可的方法或试验确定的横摇角。无该输入且超出经验公式适用范围时，程序标明超出经验式范围的参数，按表外系数取端值计算课程试算角。字段 `weather_status` 表示规范结果，缺少认可角时保留 `pending`。字段 `course_weather_status` 和 `course_stability_status` 分别记录课程风浪与课程稳性综合判定。
- `thresholds` 可设置 AREA30、AREA40、AREA3040、GZ、GM、MAXGZ。基本 KG 限值采用固定浮力曲线近似，峰值角约束按 `kg_scan_m` 给定的 KG 区间扫描，默认 `[-5, 35, 801]`，前两项为上下限，单位 m，第三项为采样点数。

第 10 步输出 `intact_stability.html`、`criteria.csv`、`basic_checks.csv`、`openings.csv`、`weather.csv` 和 `criteria.json`。34 000 t 算例按左右舷分别判定，工况结论取较不利结果。逐舷横摇角、积分上下限、面积、进水情况和判定见同目录的 `风浪衡准逐舷校核.csv`。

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

## 14 机桨匹配与续航

启用 `powering` 需要配置目标航速、持续服务功率比例及 `ballast_case_id`、`voyage_departure_case_id`、`voyage_arrival_case_id`。主流程自动准备船体、静水力、舱容、重量和浮态。阻力曲线分别采用设计吃水平浮、结构吃水平浮、压载出港实际纵倾、满载出港实际纵倾。

- `resistance` 设置运动黏度、艉型系数和舵、舭龙骨的参考面积及阻力系数乘数。采用 Holtrop–Mennen 1982 方法和 ITTC-1957 摩擦线，水线长、湿表面积、浮心及其他船型系数由当前几何计算。球鼻艏面积取艏垂线下浸剖面，艉板面积取网格艉端内侧 1 mm 处的浸没剖面。压载等纵倾工况按水面交线计算，横倾取零。曲线计算限制在弗劳德数小于 0.4 的范围。 [Holtrop–Mennen 1982](https://doi.org/10.3233/ISP-1982-2933501)
- `shaft` 设置轴线位置、伴流分数、推力减额、相对旋转效率和轴系效率。34 000 t 算例沿用课程 R2 初估参数，所有吃水使用相同的系数。推进求解用 `(1 − t) × 推力 = 总阻力` 求转速，再用桨扭矩换算主机制动功率。
- `propeller_ids` 选择内置敞水曲线。曲线文件包含课程 DMAU 的 MAU4 结果和从 Wageningen B 系列相关式采样的 B4 曲线。列为 J、K_T、K_Q，K_Q 采用原值。求解在原 J 范围内插值，记录 Keller 初筛所需最小盘面比和静态桨尖浸深。 [内置桨谱](../src/14_机桨匹配与续航/open_water.json)
- `engine` 设置制造商额定选型图、可选缸数、SMCR 取整步长和比油耗曲线。先根据目标航速所需的制动功率及 CSR 比例求 SMCR，再核对 SMCR 对应的转速、制造商选型范围，以及设计吃水的 CSR 和 SMCR 盘面比。34 000 t 方案的比油耗参考手册的 HPSCR Tier III 名义 L1 值，以所选负荷插值。 [Everllence 2026 主机手册](https://www.everllence.com/docs/default-source/marine-documents/everllence-marine-engine-programme-2026.pdf)
- `endurance` 设置目标航程、辅机电负荷、发电机效率、辅机比油耗及航行用量裕度。以满载出港浮态和 CSR 预测航速计算航时，主机燃油和辅机柴油分别核算。出港需油量等于名义航行耗油量、航行用量裕度及到港留油之和。到港留油和实际出港装油取自 06 工序，舱室最大储油由净容积、规定装载率和密度计算。以两类燃油中较短的可用航程作为续航结果。

输出包括一份专题 HTML、四组吃水与几何参数、阻力和功率曲线、机桨候选、额定点核对、逐油种供油余量和逐舱装油表。几何与性能数据取自同一次复算。

## 15 EEDI 与建造成本

启用 `design_assessment` 自动执行所需的机桨匹配与续航任务。EEDI 按常规单机机械推进散货船第三阶段计算。

- `design_assessment.eedi.summer_draft_m` 指定夏季载重线吃水。34 000 t 算例留空，程序按目标载重量、空船重量和 1.025 t/m³ 海水密度反算平浮吃水，再向上取至厘米，按选定水线重新积分求夏季载重量。程序使用同一平浮状态计算容量和 75% SMCR 下的参考航速。
- `main_fuel` 和 `auxiliary_fuel` 取 `HFO`、`LFO` 或 `MDO`，与比油耗数据的燃料口径对应。`main_sfoc_g_kWh` 和 `auxiliary_sfoc_g_kWh` 可分别填写按 ISO 参考条件修正后的主机 75% MCR、辅机 50% MCR 比油耗，来源写入对应的 `main_sfoc_basis` 和 `auxiliary_sfoc_basis`。留空时沿用第 14 步主机曲线和辅机估算数据。
- `apply_csr_correction` 默认关闭。具备 CSR 船级符号和相应重量依据时可启用 `fᵢ` 修正。轻质散货船的货舱容积修正 `f꜀` 按载重量与货舱总容积之比计算。
- `design_assessment.cost` 设置价格年份、预算范围、钢料重量、不可预见费率和逐项人民币单价。分项工程量可填写数值和单位，也可用 `quantity_ref` 引用 `steel_mass_t`、`engine_smcr_kW`、`hatch_count` 或 `crane_count`。34 000 t 算例采用课程 R2 钢料估算和预算单价，主发电机及应急发电机数量按指导书填写。

`results/15_EEDI与建造成本/` 中的 `assessment.html` 汇总计算状态和成本，`eedi.csv` 记录达到值和限值，`eedi_emissions.csv` 记录主辅机排放分项，`construction_cost.csv` 记录成本分项及汇总，`assessment.json` 另含参考航速工作点和船型参数。选择 `report` 时，综合报告显示 EEDI 和造价结果。

[运行和结果查看方法](userguide.md)

## 16 综合报告

选择 `report` 时，程序按编号运行所选阶段和依赖阶段，最后将本次结果汇总到 `results/16_综合报告/report.html`。仅更新综合报告的排版和内容时，前序计算可复用缓存。各阶段结果目录与相应源码目录同名。
