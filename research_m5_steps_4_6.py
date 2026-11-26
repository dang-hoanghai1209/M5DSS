"""Run locked M5 steps 4-6 without overwriting the forecast-only MVP."""
import argparse
from pathlib import Path

from src.data import ROOT
from src.m5_study import StudyPaths, run_study


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', required=True, type=Path)
    parser.add_argument('--mvp-results-dir', required=True, type=Path)
    parser.add_argument('--mvp-models-dir', required=True, type=Path)
    parser.add_argument('--result-dir', type=Path, default=ROOT / 'results_m5_steps_4_6_v1')
    parser.add_argument('--model-dir', type=Path, default=ROOT / 'models_m5_steps_4_6_v1')
    args = parser.parse_args()
    summary = run_study(StudyPaths(
        data_dir=args.data_dir,
        mvp_result_dir=args.mvp_results_dir,
        mvp_model_dir=args.mvp_models_dir,
        result_dir=args.result_dir,
        model_dir=args.model_dir,
    ))
    print(f"Completed {summary['simulation_cases_completed']} simulation cases.")


if __name__ == '__main__':
    main()
