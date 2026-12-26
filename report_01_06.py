"""用已有的 01—06 阶段结果生成 HTML 报告。"""
from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent/'src'))
import fsgy_surf
from basic_report import generate_report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case', type=Path, help='算例目录或 JSON 配置路径')
    parser.add_argument('--output', type=Path, help='HTML 输出路径，默认写入结果目录下的 16_综合报告')
    args = parser.parse_args()
    try:
        path = generate_report(args.case, args.output)
    except (ValueError, KeyError, FileNotFoundError) as error:
        parser.exit(1, f'Report generation failed: {error}\n')
    print(f'Report: {path}')


if __name__ == '__main__':
    main()
