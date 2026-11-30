# 设计图纸输出

在项目根目录执行以下命令。程序自动准备船体几何和分舱数据。

```powershell
python main.py --case 34000t --tasks drawings
```

在算例的 `results/13/index.html` 预览 SVG 图纸、下载 DXF，并查看主参数和图纸数据。出图使用 Windows 等线字体 `Deng.ttf`。DXF 为 R2010 格式，主图单位为 mm，比例为 1:1。局部图按图中标注的比例绘制。

| 图纸 | `drawings.types` 选项 | 数据表 |
| --- | --- | --- |
| 型线图 | `lines_plan` | `offsets.csv`、`stations.csv`、`section_points.csv` |
| 典型横剖面图 | `typical_section` | |
| 总布置图 | `general_arrangement` | |
| 舱容图 | `capacity_plan` | `capacity_plan.csv` |

默认使用 `mother_35000` 模板生成全部四类图纸。可用 `drawings.types` 选择图种，用 `drawings.revision` 指定输出子目录。主参数表 `principal_particulars.csv` 汇总设计输入与复算值。

[出图配置字段](../../docs/case_format.md#13-设计图纸) · [母型模板说明](templates/mother_35000/README.md)
