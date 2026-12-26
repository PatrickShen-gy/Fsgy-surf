"""运行 Fsgy-surf 算例。"""
from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))
from fsgy_surf import PROJECT
from fsgy_surf.config.case import read_loading, resolve_case_path
from fsgy_surf.io.files import read_json
from fsgy_surf.workflow.pipeline import run_case
from basic_report import generate_report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case', nargs='?', type=Path, help='算例目录或 JSON 配置路径')
    parser.add_argument('--case', '-c', dest='case_name', help='cases 下的算例名，默认为 example')
    parser.add_argument('--list-cases', action='store_true', help='列出内置算例')
    parser.add_argument('--no-export', action='store_true', help='只计算数据和网页，跳过课程交付文件')
    parser.add_argument('--force' , action='store_true', help='强制重算所选任务及其依赖')
    parser.add_argument('--tasks', nargs='+', metavar='任务', help='临时指定本次计算任务')
    loading_options = parser.add_mutually_exclusive_group()
    loading_options.add_argument('--list-loading-cases', action='store_true',
                                 help='列出所选算例的装载工况')
    loading_options.add_argument('--loading-cases', nargs='+', metavar='工况编号',
                                 help='只计算指定的装载工况，默认计算全部')
    parser.add_argument('--optimize-operations', action='store_true', help='完整计算后自动配载并比较营运航速')
    args = parser.parse_args()
    cases = {path.parent.name: path for path in sorted((PROJECT / 'cases').glob('*/case.json'))}
    if args.list_cases:
        for name, path in cases.items():
            print(f'{name}: {path}')
        return
    if args.case is not None and args.case_name is not None:
        parser.error('算例路径与 --case 算例名只能选择一种')
    case_path = args.case
    if case_path is None:
        name = args.case_name or 'example'
        if name not in cases:
            parser.error(f'找不到算例 {name}，可用算例为 {", ".join(cases)}')
        case_path = cases[name]
    try:
        if args.list_loading_cases:
            config_path = resolve_case_path(case_path)
            loading = read_loading(config_path, read_json(config_path).get('loading'))
            if loading is None:
                print('该算例未配置装载工况。')
            else:
                for case in loading['cases']:
                    print(f"{case['case_id']}\t{case.get('description', '')}")
            return
        context = run_case(case_path, force=args.force, tasks=args.tasks, loading_cases=args.loading_cases,
                           optimize_operations=args.optimize_operations)
        if all(number in context.data for number in range(1, 7)):
            report = generate_report(context.config_path)
            print(f'01-06 report: {report}', flush=True)
        if not args.no_export and len(context.data)==16 and (context.result_root/'16_综合报告'/'technical_specification.html').exists():
            from publication import export
            export(context.result_root)
            if context.config.get('operations', {}).get('enabled'):
                export(context.result_root/'17_营运优化'/'trial'/'results')
    except (ValueError, KeyError, FileNotFoundError, RuntimeError) as error:
        parser.exit(1, f'Calculation failed: {error}\n')


if __name__ == '__main__':
    main()
