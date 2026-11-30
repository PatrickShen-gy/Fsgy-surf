# Fsgy-surf

Fsgy-surf 根据母型 DXF 和目标主尺度生成设计船型，计算邦戎曲线、静水力、舱容、浮态、稳性及纵强度，并输出计算报告和设计图纸。

## 快速开始

在项目根目录安装 Python 依赖。

```powershell
python -m pip install -r requirements.txt
```

将适配的三份母型 DXF 放入本地 `cases/example/drawings/`，两个内置算例共用这组输入。

| 文件名 | 输入图纸 |
| --- | --- |
| `lines.dxf` | 型线图 |
| `arrangement.dxf` | 总布置图 |
| `section.dxf` | 典型横剖面图 |

母型原图存放在本地。算例也支持在 `mother_ship.drawings` 中填写其他路径。当前适配器 `mother_ship_offsets_v1` 按配套母型的型值表和布置图布局读取数据。

### 浏览器工作台

```powershell
python src/js/serve.py
```

服务启动后默认打开 [本地工作台](http://127.0.0.1:8765/)。选择算例并填写母型路径、目标主尺度和装载工况，再勾选任务开始计算。结果页可打开报告、三维船体和图纸。

### 命令行

```powershell
python main.py --list-cases
python main.py --case example
python main.py --case 34000t --tasks drawings
```

- [母型算例](cases/example/case.json) 用于基础性能计算和出图，是命令行默认算例。
- [母型装载示例](cases/example/case.loading.json) 配合 [示例装载文件](cases/example/loading.example.json)，演示重量重心、浮态、稳性和纵强度计算。
- [34 000 t 散货船算例](cases/34000t/case.json) 包含目标主尺度和性能参数，配套 [六个装载工况](cases/34000t/loading.json)。

出图任务生成型线图、典型横剖面图、总布置图和舱容图。该任务需要 Windows 等线字体 `Deng.ttf`。

## 查看结果

命令行结果默认写入算例的 `results/`，浏览器工作台的运行目录为 `cases/web-runs/`。

| 文件 | 内容 |
| --- | --- |
| `results/report_01_05.html` | 母型输入、三维分舱、邦戎曲线、静水力和舱容 |
| `results/12/report.html` | 所选任务的综合报告 |
| `results/13/index.html` | 图纸预览及 DXF 下载 |

`src/` 包含计算、出图和工作台程序，`cases/` 保存算例配置。缓存、计算结果和本地母型原图由 Git 忽略。

[用户操作指南](docs/userguide.md) · [算例配置说明](docs/case_format.md) · [出图说明](src/13_设计图纸输出/README.md)
