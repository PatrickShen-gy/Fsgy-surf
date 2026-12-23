# 用户操作指南

## 准备算例

安装依赖后即可使用内置算例和配套母型 DXF。运行新方案时，可复制示例 `case.json`，或在浏览器工作台导入已有配置。见 [README](../README.md)。

- 更换母型时，在 `mother_ship.drawings` 中填写三份 DXF 的路径。命令行按配置文件所在目录解析相对路径，工作台按表单中选定的路径基准解析。
- 在 `design.target_dimensions` 中填写 LOA、LBP、型宽、型深、设计吃水和结构吃水，单位均为 m。省略的主尺度由母型参数推算。球鼻艏按 LBP、型宽和设计吃水分别缩放，设计吃水独立于型深时也按输入值计算。
- 在 `design.target_parameters` 中填写结构吃水下的排水量、载重量和方形系数，以及空船重量。静水力与图纸的主参数表分别列出设计输入和复算值。
- 在 `tasks` 中指定计算任务。程序自动执行所需的前置任务。

默认配置从母型 DXF 下部水线和中纵剖提取球鼻艏前表面，拟合两个最高五次的多项式并生成新船球鼻艏。几何重建完成后，查看 `02/bulbous_bow.json` 中的母型与目标船系数、适用范围和误差。需要按原艏部插值进行对照时，在 JSON 配置中设置 `mesh.bulbous_bow` 为 `false`。坐标、取点和变换公式见 [算例配置说明](case_format.md#球鼻艏参数化)。

## 配置装载工况

`loading` 可填写相对于算例配置的 JSON 路径，也可直接写入装载对象。34 000 t 算例提供六个装载工况。[装载工况文件](../cases/34000dwt/loading.json)

- 用 `lightweight` 或 `lightweight_components` 指定空船重量和重心。
- 为每个工况设置唯一的 `case_id`，在 `items` 中填写货物等载荷。纵强度计算可用 `span_m` 指定载荷的纵向范围。
- 用 `ballast` 填写压载舱编号和装载率，`0` 为空舱，`1` 为满舱。可用编号见几何重建生成的 `02/spatial_blocks.json`，其中 `P` 为左舷，`S` 为右舷。
- 重心与载荷区间均采用目标船坐标。修改主尺度后，按目标船更新这些输入。

输入字段、默认值和模型范围见 [算例配置说明](case_format.md)。

## 运行计算

在工作台选择算例、填写参数后点击「开始计算」，也可从终端直接运行。

```powershell
python main.py --case example
python main.py --case 34000dwt
```

按编号选择装载工况，或用 `--tasks` 临时指定任务。

```powershell
python main.py --case 34000dwt --list-loading-cases
python main.py --case 34000dwt --loading-cases FULL_DEP FULL_ARR
python main.py --case 34000dwt --tasks drawings
```

修改输入后执行原命令即可。程序复用有效的缓存，`--force` 可强制重算所选任务及其依赖。

## 查看输出

`case.json` 的结果默认写入算例目录下的 `results/`。以其他配置文件运行时，结果默认写入 `results/<配置文件名去掉扩展名>/`。工作台每次运行使用项目根目录下的 `web-runs/<运行编号>/`。

| 结果目录内的路径 | 内容 |
| --- | --- |
| `report_01_05.html` | 本次包含完整 01—05 阶段时生成，汇总母型输入、三维分舱、邦戎曲线、静水力和舱容 |
| `02/ship.html` | 三维船体与分舱模型 |
| `02/bulbous_bow.json` | 球鼻艏局部坐标、两组升幂系数、尺度比、拟合点数及误差，长度和误差以 m 计 |
| `12/report.html` | 所选任务的综合报告 |
| `13/index.html` | SVG 图纸预览及 DXF 下载，设置 `drawings.revision` 后写入对应子目录 |
| `run.json` | 本次任务、装载工况和缓存使用记录 |

各阶段的数据表保存在同一结果目录中。分享 HTML 报告时，保留对应的结果目录结构，以便页面读取三维模型和数据。
