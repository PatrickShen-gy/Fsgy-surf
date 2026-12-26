# Fsgy-surf

Fsgy-surf 根据母型 DXF 和目标主尺度生成设计船型，计算邦戎曲线、静水力、舱容、浮态、稳性及纵强度，并输出计算报告和设计图纸。默认从母型水线和中纵剖拟合球鼻艏的两个五次多项式，按垂线间长、型宽和设计吃水生成目标船的球鼻艏。

## 快速开始

在 Windows 上从本目录运行。已用 Python 3.13、MiKTeX 和 AutoCAD 2023 完成 C 组全流程。首次运行后，程序会在算例目录下生成 results 文件夹。

- 完整运行 C 组算例后，`cases/34000dwt/results/交付成果/` 中包含技术规格书、三张 DWG 及配套的 DXF 和 SVG、四本计算书。
- [操作指南](docs/userguide.md)介绍输出环境、工作台和复算方法。[配置说明](docs/case_format.md)列出可修改字段。
- 打开 `cases/34000dwt/results/16_综合报告/report.html` 可查看六个工况和全船校核。EEDI 单列比较，超限不影响课程设计判定。

在项目根目录安装 Python 依赖。

```powershell
python -m pip install -r requirements.txt
```

两个内置算例共用 `cases/example/drawings/` 中的三份母型 DXF。

| 文件名 | 输入图纸 |
| --- | --- |
| `lines.dxf` | 型线图 |
| `arrangement.dxf` | 总布置图 |
| `section.dxf` | 典型横剖面图 |

使用其他图纸时，在 `mother_ship.drawings` 中填写路径。当前适配器 `mother_ship_offsets_v1` 按配套母型的型值表和布置图布局读取数据。

### 网格、船型变形与图纸

工作台的「高级设置」提供双向自适应放样、四级收敛分析及前后体移站。图纸索引支持缩放和分层查看。参数与结果见[网格与型线使用说明](docs/mesh_lines.md)。

### 浏览器工作台

```powershell
python src/js/serve.py
```

服务启动后默认打开 [本地工作台](http://127.0.0.1:8765/)。选择算例，按需调整参数和装载工况，再勾选任务开始计算。结果页可打开报告、三维船体和图纸。

### 命令行

完整生成 C 组成果请执行 `python main.py --case 34000dwt`。只计算数据和网页可加 `--no-export`。加 `--force` 可忽略缓存。首次运行或归档缓存后将重新计算。以下命令用于选择算例和分项调试，分项运行前请另存希望保留的整套结果。

```powershell
python main.py --list-cases
python main.py --case example
python main.py --case 34000dwt --tasks drawings
python main.py --case 34000dwt --tasks powering report
python main.py --case 34000dwt --tasks criteria report
python main.py --case 34000dwt --tasks design_assessment report
```

- [母型算例](cases/example/case.json) 用于基础性能计算和出图，是命令行默认算例。
- [34 000 t 散货船算例](cases/34000dwt/case.json) 按固定船体反算目标载重量对应的平浮吃水，配套六个装载工况。[装载工况](cases/34000dwt/loading.json)

出图任务生成型线图、典型横剖面图、总布置图和舱容图。该任务需要 Windows 等线字体 `Deng.ttf`。

## 查看结果

命令行结果默认写入算例的 `results/`，浏览器工作台的运行目录为项目根目录下的 `web-runs/`。

| 文件 | 内容 |
| --- | --- |
| `results/02_主尺度确定与方案比较/principal_design.html` | 主尺度确定与方案比较，明细见同目录 comparison.csv 和 iterations.csv |
| `results/03_母型计算几何重建/bulbous_bow.json` | 母型和设计船球鼻艏系数、适用区域及母型拟合误差 |
| `results/05_静水力计算/principal_particulars.csv` | 主尺度、目标载重平浮吃水及结构吃水下的载重余量 |
| `results/16_综合报告/report_01_06.html` | 母型输入、三维分舱、邦戎曲线、静水力和舱容 |
| `results/10_风压进水角与稳性限值/intact_stability.html` | 左右舷完整稳性、进水角、风浪衡准和基本 KG 限值 |
| `results/13_设计图纸输出/index.html` | 图纸预览及 DXF 下载 |
| `results/14_机桨匹配与续航/performance.html` | 阻力、机桨匹配、主机选型及满载续航 |
| `results/15_EEDI与建造成本/assessment.html` | EEDI 参考航速、排放、第三阶段限值及建造成本 |
| `results/16_综合报告/report.html` | 所选任务的综合报告 |

`src/` 包含计算、出图和工作台程序，`cases/` 保存算例配置和母型图纸。缓存和计算结果由 Git 忽略。

[用户操作指南](docs/userguide.md) · [算例配置说明](docs/case_format.md) · [出图说明](src/13_设计图纸输出/README.md)

### C 组载重与稳性复核

完整运行 C 组算例后，综合报告首页可打开 `results/16_综合报告/technical_specification.html`。技术规格书按本次选定的计算任务汇总。生成完整内容需同时选择总布置图、基础性能、装载、机桨、能效与成本和综合报告。船型和入级要求取自 `drawings.technical_specification`，分级铺位、舱盖和吊机参数取自 `drawings.arrangement`。机舱设备预留矩形的逐对边距见 `results/13_设计图纸输出/arrangement.json` 中的 `machinery_gaps`。

运行 `python main.py --case 34000dwt`。综合报告第 05 节列出 B 型夏季干舷、艏高、储备浮力和各工况吃水余量。计算明细为 `results/16_综合报告/freeboard.json` 和 `results/16_综合报告/draft_checks.csv`。本算例的干舷表覆盖 166～180 m，按封闭、全宽、标准高度以上的艏艉楼计算。

第 12 节按母型装载手册海上曲线初筛单舱及相邻舱载荷。隔舱装货方案使用艏尖舱和 1 号双层底压载，货量与载重量分别列示。取得设计船许用曲线后更新 `hold_loads.envelopes` 和 `hold_loads.basis`。

第 10 节对经验式范围外的工况单列横摇试算和临界角。取得有依据的替代横摇角后，在 `criteria.weather.alternative_roll` 按工况填写 `angle_deg` 和 `source`，重新运行算例。
