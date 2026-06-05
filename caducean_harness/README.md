# caducean-harness

A/B testing harness for the Caducean engine. Internal research tooling — not for distribution.

## Install

The kernel (`caducean-kernel`) must be installed first.

    pip install -e C:/Users/midas/AGENT/caducean_kernel
    pip install -e C:/Users/midas/AGENT/caducean_harness

This registers a `caducean-harness` shell command.

## Quickstart

    # Run a full synthetic batch (130 runs by default)
    caducean-harness run-batch

    # Run a subset
    caducean-harness run-batch --tier short,mid --policy caducean,counter
    caducean-harness run-batch --tier long --seeds 42,137,256

    # Print the latest progress report
    caducean-harness report

    # Show one run's JSON trace
    caducean-harness show-run output/first-batch/runs/balanced__caducean__seed42.json

## Custom output directory

    caducean-harness run-batch --output my-runs/exp-001 --batch-id exp-001

## What gets written

```
<output-dir>/
├── progress.json          # machine-readable report
├── progress.md            # human-readable report
├── budget_exit_history.json   # trend across batches
├── runs/                  # per-run JSON traces
└── figures/               # matplotlib PNGs
```

## Tests

    cd C:/Users/midas/AGENT
    pytest caducean_harness/tests/

## License

Proprietary — IRISVOICE Research.
