"""Harness runner: orchestrates A/B batches and produces the progress report.

CLI:
    python -m caducean_harness.harness run-batch [--tier T] [--policy P] [--seeds N]
    python -m caducean_harness.harness report
    python -m caducean_harness.harness show-run <run_id>

The runner uses caducean_kernel policies (CaduceanPolicy, CounterPolicy) and
synthetic workload generators from caducean_harness.workloads. It captures
per-step trajectory data so plots can be rendered.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Callable, List, Optional

from caducean_kernel import (
    Action,
    CaduceanConfig,
    CaduceanEngine,
    CaduceanPolicy,
    CounterPolicy,
    ExitReason,
    LoopPolicy,
)

from .progress import (
    RunResult,
    build_report,
    write_report,
    write_markdown,
)
from .plots import render_batch_plots
from .workloads import (
    DEFAULT_SEEDS,
    Tier,
    WORKLOADS,
    WorkloadSpec,
    list_workloads,
)


# ── Run a single workload ──────────────────────────────────────────────


def make_policy_factory(
    policy_name: str, session_id_prefix: str
) -> Callable[[int], LoopPolicy]:
    """Return a factory that creates a fresh policy for a given seed.

    The session_id is unique per (workload, seed, policy) combination so
    no state leaks between runs.
    """

    def factory(seed: int) -> LoopPolicy:
        session_id = f"{session_id_prefix}-{seed}"
        if policy_name == "caducean":
            engine = CaduceanEngine(config=CaduceanConfig())
            return CaduceanPolicy(engine, session_id=session_id)
        elif policy_name == "counter":
            return CounterPolicy(max_steps=200)
        else:
            raise ValueError(f"unknown policy: {policy_name}")

    return factory


def run_workload(
    spec: WorkloadSpec,
    seed: int,
    policy_factory: Callable[[int], LoopPolicy],
    max_steps_override: Optional[int] = None,
) -> RunResult:
    """Run one workload with one seed under one policy. Returns a RunResult
    with the full trajectory captured."""
    observations: list[tuple[Action, bool]] = list(spec.generator(seed, spec.length))
    max_steps = max_steps_override or (spec.expected_exit_within_steps + 50)
    policy = policy_factory(seed)

    trajectory: list[dict] = []
    exit_reason_int: int = int(ExitReason.BUDGET)
    last_step = 0

    for step, (action, success) in enumerate(observations, start=1):
        policy.observe(action, success)
        snap = policy.snapshot()
        metrics = policy.policy_specific_metrics()
        trajectory.append(
            {
                "step": step,
                "action": action.name,
                "success": bool(success),
                **snap,
                **metrics,
            }
        )
        should, reason = policy.should_continue(step, max_steps=max_steps)
        last_step = step
        if should:
            exit_reason_int = (
                int(reason) if reason is not None else int(ExitReason.BUDGET)
            )
            break
    else:
        # Loop completed without exit signal (shouldn't happen with these policies)
        # Force a final check
        should, reason = policy.should_continue(last_step + 1, max_steps=max_steps)
        if should and reason is not None:
            exit_reason_int = int(reason)

    # Final snapshot for the result row
    final = policy.snapshot()
    return RunResult(
        workload=spec.name,
        seed=seed,
        policy=final["policy"],
        step_count=last_step,
        exit_reason=exit_reason_int,
        x_count=float(final.get("x", 0.0)),
        y_count=float(final.get("y", 0.0)),
        trajectory=trajectory,
        final_eml=final.get("eml"),
        final_xi=final.get("xi"),
        final_u=final.get("u"),
        max_steps_used=final.get("max_steps"),
    )


# ── Run a full batch ───────────────────────────────────────────────────


def run_batch(
    workload_names: Optional[List[str]] = None,
    policy_names: Optional[List[str]] = None,
    seeds: Optional[List[int]] = None,
    output_dir: Path = Path("output"),
    batch_id: Optional[str] = None,
    verbose: bool = True,
) -> tuple[Path, Path]:
    """Run a full A/B batch and write the progress report.

    Returns (progress_json_path, progress_md_path).
    """
    workload_names = workload_names or list_workloads()
    policy_names = policy_names or ["caducean", "counter"]
    seeds = seeds or DEFAULT_SEEDS

    output_dir.mkdir(parents=True, exist_ok=True)
    runs_dir = output_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)

    runs: list[RunResult] = []
    total = len(workload_names) * len(seeds) * len(policy_names)
    done = 0

    for wname in workload_names:
        spec = WORKLOADS[wname]
        for seed in seeds:
            for pname in policy_names:
                factory = make_policy_factory(pname, session_id_prefix=f"{wname}")
                result = run_workload(spec, seed, factory)
                runs.append(result)
                done += 1
                # Write per-run trace
                trace_path = runs_dir / f"{wname}__{pname}__seed{seed}.json"
                trace_path.write_text(
                    json.dumps(asdict(result), indent=2, default=str),
                    encoding="utf-8",
                )
                if verbose:
                    er = ExitReason(result.exit_reason).name
                    print(
                        f"  [{done}/{total}] {wname:<25} {pname:<8} seed={seed:<5} "
                        f"steps={result.step_count:<4} exit={er}"
                    )

    if verbose:
        print()
        print(f"Building report for {len(runs)} runs...")
    report = build_report(runs, output_dir, batch_id=batch_id)
    json_path = write_report(report, output_dir)
    md_path = write_markdown(report, output_dir)

    # Batch-level plots
    figures_dir = output_dir / "figures"
    history = report.trend.get("budget_exit_history", [])
    plot_paths = render_batch_plots(report, figures_dir, budget_history=history)
    if verbose:
        for p in plot_paths:
            print(f"  -> {p}")

    if verbose:
        print(f"  -> {json_path}")
        print(f"  -> {md_path}")
        print()
        print("Headline:")
        print(
            f"  task_completion_quality: {report.headline.task_completion_quality:.3f}"
        )
        print(f"  natural_exit_rate:       {report.headline.natural_exit_rate:.3f}")
        print(f"  efficiency:              {report.headline.efficiency:.3f}")
        print(f"  budget_exit_rate:        {report.headline.budget_exit_rate:.3f}")
        print()
        print(f"Next focus: {report.next_focus}")
    return json_path, md_path


# ── CLI ────────────────────────────────────────────────────────────────


def cmd_run_batch(args: argparse.Namespace) -> int:
    tiers = []
    if args.tier:
        for t in args.tier.split(","):
            t = t.strip().lower()
            if t in ("short", "mid", "long"):
                tiers.append(Tier[t.upper()])
    workload_names = list_workloads() if not tiers else []
    for t in tiers:
        workload_names.extend(list_workloads(t))

    policy_names = [p.strip() for p in args.policy.split(",")] if args.policy else None
    seeds = [int(s) for s in args.seeds.split(",")] if args.seeds else None

    output_dir = Path(args.output)
    run_batch(
        workload_names=workload_names,
        policy_names=policy_names,
        seeds=seeds,
        output_dir=output_dir,
        batch_id=args.batch_id,
        verbose=True,
    )
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    """Print the latest progress.json (or the specified one) as markdown."""
    output_dir = Path(args.output)
    json_path = output_dir / "progress.json"
    if not json_path.exists():
        print(f"No progress.json found at {json_path}", file=sys.stderr)
        return 1
    data = json.loads(json_path.read_text(encoding="utf-8"))
    md_path = output_dir / "progress.md"
    if md_path.exists():
        print(md_path.read_text(encoding="utf-8"))
    else:
        # Fall back to printing the JSON
        print(json.dumps(data, indent=2))
    return 0


def cmd_show_run(args: argparse.Namespace) -> int:
    """Print one run's JSON trace."""
    trace = Path(args.path)
    if not trace.exists():
        print(f"Not found: {trace}", file=sys.stderr)
        return 1
    print(trace.read_text(encoding="utf-8"))
    return 0


def cmd_mock_e2e(args: argparse.Namespace) -> int:
    """Run Gate 3: mock TaskKernel end-to-end tests."""
    from .mock_taskkernel import run_gate3

    passed, log = run_gate3()
    print("\n".join(log))
    print()
    print("=" * 60)
    if passed:
        print("Gate 3: PASS")
        return 0
    else:
        print("Gate 3: FAIL")
        return 1


def cmd_run_benchmark(args: argparse.Namespace) -> int:
    """Run external benchmark A/B (HumanEval, SWE-bench-lite).

    Per caducean-researcher-experimenter skill:
      - Anti-bias rule: standard benchmarks only.
      - Pairing rule: engine vs counter on identical (model, problem_id).
      - Mode A/B: --mode tags|function_calling (the headline comparison).

    Usage:
        python _run.py run-benchmark --benchmark humaneval --num-problems 5
        python _run.py run-benchmark --benchmark swebench --ab-modes
        python _run.py run-benchmark --benchmark both --mode function_calling
    """
    from .benchmarks.run_benchmarks import (
        _build_llm_config,
        _build_engine_config,
        run_humaneval_ab,
        run_swebench_ab,
    )
    import json
    from datetime import datetime

    llm_config = _build_llm_config(args)
    engine_config = _build_engine_config(args)

    all_results = {
        "timestamp": datetime.now().isoformat(),
        "model": args.model,
        "engine_config": {
            "winding_l": engine_config.winding_l,
            "winding_m": engine_config.winding_m,
            "adaptive_safety_net": engine_config.adaptive_safety_net,
        },
    }

    if args.ab_modes:
        # Full 2x2 A/B: tags + function_calling, engine + counter, each benchmark
        all_results["ab_modes"] = {}
        modes = ["tags", "function_calling"]
        if args.benchmark in ["humaneval", "both"]:
            all_results["ab_modes"]["humaneval"] = {
                m: run_humaneval_ab(
                    llm_config, engine_config, args.num_problems, mode=m
                )
                for m in modes
            }
        if args.benchmark in ["swebench", "both"]:
            all_results["ab_modes"]["swebench"] = {
                m: run_swebench_ab(
                    llm_config,
                    engine_config,
                    min(args.num_problems, 5),
                    mode=m,
                    docker=args.docker,
                )
                for m in modes
            }
    else:
        if args.benchmark in ["humaneval", "both"]:
            all_results["humaneval"] = run_humaneval_ab(
                llm_config, engine_config, args.num_problems, mode=args.mode
            )
        if args.benchmark in ["swebench", "both"]:
            all_results["swebench"] = run_swebench_ab(
                llm_config,
                engine_config,
                min(args.num_problems, 5),
                mode=args.mode,
                docker=args.docker,
            )

    import os

    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    with open(args.output, "w") as f:
        json.dump(all_results, f, indent=2)
    print(f"\nResults saved to {args.output}")
    return 0


def cmd_gate4(args: argparse.Namespace) -> int:
    """Run Gate 4: real LLM A/B experiment.

    Delegates to gate4_runner.main(), forwarding argv minus the subcommand name.
    Usage:
        python _run.py gate4 --smoke
        python _run.py gate4 --condition caducean_m25 --scenario happy_path
        python _run.py gate4 --seeds 3
    """
    from . import gate4_runner

    # Rebuild argv for gate4_runner.main()
    runner_argv: list[str] = []
    if args.gate4_smoke:
        runner_argv.append("--smoke")
    if args.condition:
        runner_argv.extend(["--condition", args.condition])
    if args.scenario:
        runner_argv.extend(["--scenario", args.scenario])
    if args.seeds is not None:
        runner_argv.extend(["--seeds", str(args.seeds)])
    if args.out:
        runner_argv.extend(["--out", args.out])
    return gate4_runner.main(runner_argv)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="caducean-harness",
        description="Run Caducean engine A/B batches on synthetic workloads.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("run-batch", help="Run an A/B batch on synthetic workloads")
    p1.add_argument(
        "--tier", help="Comma-separated tiers: short,mid,long (default: all)"
    )
    p1.add_argument(
        "--policy", help="Comma-separated policies: caducean,counter (default: both)"
    )
    p1.add_argument(
        "--seeds", help="Comma-separated seeds (default: 42,137,256,1024,7777)"
    )
    p1.add_argument("--output", default="output", help="Output directory")
    p1.add_argument("--batch-id", help="Custom batch ID")
    p1.set_defaults(func=cmd_run_batch)

    p2 = sub.add_parser("report", help="Print the latest progress report")
    p2.add_argument("--output", default="output", help="Output directory")
    p2.set_defaults(func=cmd_report)

    p3 = sub.add_parser("show-run", help="Print a run's JSON trace")
    p3.add_argument("path", help="Path to a run JSON file")
    p3.set_defaults(func=cmd_show_run)

    p4 = sub.add_parser("mock-e2e", help="Run Gate 3 mock TaskKernel e2e tests")
    p4.set_defaults(func=cmd_mock_e2e)

    p5 = sub.add_parser("gate4", help="Run Gate 4 real-LLM A/B experiment")
    p5.add_argument(
        "--smoke",
        dest="gate4_smoke",
        action="store_true",
        help="Run 1 trial only (plumbing check).",
    )
    p5.add_argument(
        "--condition",
        default=None,
        help="Limit to one condition id (e.g. caducean_m25).",
    )
    p5.add_argument(
        "--scenario", default=None, help="Limit to one scenario name (e.g. happy_path)."
    )
    p5.add_argument(
        "--seeds", type=int, default=None, help="Number of seeds per cell (default 1)."
    )
    p5.add_argument(
        "--out",
        default=None,
        help="Output JSONL path (default output/gate4_results.jsonl).",
    )
    p5.set_defaults(func=cmd_gate4)

    # External benchmark runner (HumanEval, SWE-bench-lite).
    # Per caducean-researcher-experimenter skill: standard benchmarks only.
    p6 = sub.add_parser(
        "run-benchmark",
        help="Run external benchmark A/B (HumanEval, SWE-bench-lite)",
    )
    p6.add_argument(
        "--benchmark",
        choices=["humaneval", "swebench", "both"],
        default="both",
    )
    p6.add_argument("--num-problems", type=int, default=10)
    p6.add_argument("--model", default="moonshotai/Kimi-K2.5-TEE")
    p6.add_argument(
        "--mode",
        choices=["tags", "function_calling"],
        default="tags",
        help="Step-fn mode. The A/B between tags and function_calling IS the headline comparison.",
    )
    p6.add_argument(
        "--ab-modes",
        action="store_true",
        help="Run full paired A/B across both modes and both policies (4 runs per benchmark).",
    )
    p6.add_argument(
        "--docker",
        action="store_true",
        help="Use Docker for SWE-bench (requires pre-built images). Default: offline structural.",
    )
    p6.add_argument("--winding-l", type=int, default=1)
    p6.add_argument("--winding-m", type=int, default=1)
    p6.add_argument("--max-tokens", type=int, default=400)
    p6.add_argument("--max-retries", type=int, default=2)
    p6.add_argument("--timeout", type=float, default=60.0)
    p6.add_argument(
        "--output",
        default="output/benchmark_results.json",
        help="Output JSON path",
    )
    p6.set_defaults(func=cmd_run_benchmark)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
