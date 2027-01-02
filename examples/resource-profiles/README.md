# Beta 6 memory sizing advisory (candidate)

Original, dependency-free Python reference. Python 3.8+; offline; it does not inspect hardware, run inference, download models, start an agent, enable tool permissions, or publish anything. It answers only **does a declared workload fit a declared memory budget?** `estimated-fit` is not a benchmark, guarantee, release certification or evidence that a model is available. `over-budget` flags a declared budget excess; `insufficient-data` means a necessary allocation or capacity is unknown.

## Proposed hardware targets

The profile is advisory based on installed capacity, not a product edition or runtime promise. Thresholds use decimal GB (1 GB = 1,000,000,000 bytes), distinct from GiB (1,073,741,824 bytes). Proposed Pro target is 32 GB RAM and 8 GB dedicated VRAM; Ultra target is at least 120 GB RAM and 64 GB dedicated VRAM; Standard is 8 GB RAM and does not require GPU. A CPU-only machine with large RAM may be able to run larger models; this estimator does not infer a GPU or promote it to a GPU-oriented profile. Below 8 GB falls below the stated Standard target. Unknown VRAM never promotes a tier.

```python
from resource_fit import GB, Hardware, MemoryPool, PoolDemand, estimate_fit

# Hypothetical 8GB machine, with 2GB headroom and CPU-only workload.
hardware = Hardware(MemoryPool(8*GB, 2*GB), MemoryPool(0, 0))
result = estimate_fit(hardware, ram_demand=PoolDemand(3*GB, 1*GB, 1*GB),
                      vram_demand=PoolDemand(0, 0, 0))
print(result.profile_target.value, result.status.value)
# standard estimated-fit (hypothetical allocation, not measured inference)
```

RAM and dedicated VRAM are evaluated separately. Provide actual allocation for any explicitly supported offloading; no automatic memory pooling or unified-memory assumptions. Each pool's budget is the installed (or smaller supplied currently available) memory minus reserve, clamped to zero. Reserve is additional headroom after the supplied free memory; account for other applications conservatively. `None` represents an unknown workload component or unknown GPU pool; `0` must be explicit. A known lower bound above budget is rejected even when another item is unknown. A fit without `available_bytes` uses installed capacity only; this is visible in the result. Physical RAM/VRAM may be reported differently by the OS, so use observed bytes where possible.

Weights must be a declared **runtime allocation**, context and runtime overhead must also be declared. Packed parameter bits and dense KV estimates are provided as helpers, not used automatically (quantization metadata, engine allocations, concurrent batches, caches, activation tensors, backend overhead, fragmentation, and file-to-memory expansion may alter requirements). Do not use a model file size alone as total allocation or silently regard its packed weight floor as the measured runtime allocation. Reserve sufficiently for the OS, driver and concurrent use. For real certification, check license/revision and measure peak memory, speed, quality and stability on the exact model/backend/hardware, including startup, context growth, cancellation and repeated runs. This reference neither selects nor approves a model.

## Tests

From this directory, run `python -B -m unittest -v test_resource_fit` using a supported local Python. No network or third-party dependency is needed. Tests cover synthetic integer inputs and profile thresholds only. No tests here establish hardware fit/performance in production.
