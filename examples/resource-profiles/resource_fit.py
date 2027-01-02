"""Offline AION Community memory-sizing advisory, not a hardware benchmark."""

from dataclasses import dataclass
from enum import Enum
from typing import Optional

GB = 1_000_000_000
GIB = 1_073_741_824


def _nonnegative(name: str, value: int) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer (bytes or count)")


def _positive(name: str, value: int) -> None:
    _nonnegative(name, value)
    if value == 0:
        raise ValueError(f"{name} must be positive")


class Tier(str, Enum):
    BELOW_TARGET = "below-standard-target"
    STANDARD = "standard"
    PRO = "pro"
    ULTRA = "ultra"


class Fit(str, Enum):
    OVER_BUDGET = "over-budget"
    INSUFFICIENT_DATA = "insufficient-data"
    ESTIMATED_FIT = "estimated-fit"


@dataclass(frozen=True)
class MemoryPool:
    installed_bytes: int
    reserve_bytes: int
    available_bytes: Optional[int] = None

    def __post_init__(self) -> None:
        _nonnegative("installed_bytes", self.installed_bytes)
        _nonnegative("reserve_bytes", self.reserve_bytes)
        if self.reserve_bytes > self.installed_bytes:
            raise ValueError("reserve cannot exceed installed memory")
        if self.available_bytes is not None:
            _nonnegative("available_bytes", self.available_bytes)
            if self.available_bytes > self.installed_bytes:
                raise ValueError("available memory cannot exceed installed memory")

    @property
    def budget_bytes(self) -> int:
        # Reserve headroom even if a current available value was provided.
        cap = self.installed_bytes
        if self.available_bytes is not None:
            cap = min(cap, self.available_bytes)
        return max(0, cap - self.reserve_bytes)


@dataclass(frozen=True)
class Hardware:
    ram: MemoryPool
    vram: Optional[MemoryPool]

    def __post_init__(self) -> None:
        if not isinstance(self.ram, MemoryPool):
            raise ValueError("RAM must be a MemoryPool")
        if self.vram is not None and not isinstance(self.vram, MemoryPool):
            raise ValueError("VRAM must be a MemoryPool or None (unknown)")

    @property
    def profile_target(self) -> Tier:
        """Provisional installed-capacity tiers, not capability ratings."""
        ram = self.ram.installed_bytes
        vram = self.vram.installed_bytes if self.vram is not None else 0
        if ram >= 120 * GB and vram >= 64 * GB:
            return Tier.ULTRA
        if ram >= 32 * GB and vram >= 8 * GB:
            return Tier.PRO
        if ram >= 8 * GB:
            return Tier.STANDARD
        return Tier.BELOW_TARGET


@dataclass(frozen=True)
class PoolDemand:
    """Declared workload bytes allocated to ONE pool; None is unknown, 0 is explicit."""

    weights_bytes: Optional[int]
    context_bytes: Optional[int]
    runtime_bytes: Optional[int]

    def __post_init__(self) -> None:
        for name in ("weights_bytes", "context_bytes", "runtime_bytes"):
            value = getattr(self, name)
            if value is not None:
                _nonnegative(name, value)

    @property
    def known_lower_bound_bytes(self) -> int:
        return sum(x for x in (self.weights_bytes, self.context_bytes, self.runtime_bytes) if x is not None)

    @property
    def complete(self) -> bool:
        return all(x is not None for x in (self.weights_bytes, self.context_bytes, self.runtime_bytes))


@dataclass(frozen=True)
class PoolResult:
    status: Fit
    known_lower_bound_bytes: int
    budget_bytes: Optional[int]
    available_bytes_supplied: bool
    demand_complete: bool


@dataclass(frozen=True)
class FitResult:
    status: Fit
    profile_target: Tier
    ram: PoolResult
    vram: PoolResult


def packed_weight_floor_bytes(parameters: int, bits_per_parameter: int) -> int:
    """Ideal packed lower bound only; excludes quantization scales, alignment and metadata."""
    _positive("parameters", parameters)
    _positive("bits_per_parameter", bits_per_parameter)
    return (parameters * bits_per_parameter + 7) // 8


def dense_kv_cache_estimate_bytes(*, layers: int, kv_heads: int, head_dim: int,
                                  context_tokens: int, sequences: int, bytes_per_value: int) -> int:
    """Ideal dense KV cache (key+value); no allocator or engine overhead included."""
    fields = locals()
    for name in ("layers", "kv_heads", "head_dim", "context_tokens", "sequences", "bytes_per_value"):
        _positive(name, fields[name])
    return 2 * layers * kv_heads * head_dim * context_tokens * sequences * bytes_per_value


def _pool_fit(pool: Optional[MemoryPool], demand: PoolDemand) -> PoolResult:
    lower = demand.known_lower_bound_bytes
    if pool is None:
        status = Fit.ESTIMATED_FIT if demand.complete and lower == 0 else Fit.INSUFFICIENT_DATA
        return PoolResult(status, lower, None, False, demand.complete)
    budget = pool.budget_bytes
    if lower > budget:
        status = Fit.OVER_BUDGET
    elif not demand.complete:
        status = Fit.INSUFFICIENT_DATA
    else:
        status = Fit.ESTIMATED_FIT
    return PoolResult(status, lower, budget, pool.available_bytes is not None, demand.complete)


def estimate_fit(hardware: Hardware, *, ram_demand: PoolDemand, vram_demand: PoolDemand) -> FitResult:
    """Compare declared allocations separately; no automatic pooling or offloading."""
    if not isinstance(hardware, Hardware) or not isinstance(ram_demand, PoolDemand) or not isinstance(vram_demand, PoolDemand):
        raise ValueError("expected Hardware and two PoolDemand values")
    ram = _pool_fit(hardware.ram, ram_demand)
    vram = _pool_fit(hardware.vram, vram_demand)
    statuses = (ram.status, vram.status)
    if Fit.OVER_BUDGET in statuses:
        status = Fit.OVER_BUDGET
    elif Fit.INSUFFICIENT_DATA in statuses:
        status = Fit.INSUFFICIENT_DATA
    else:
        status = Fit.ESTIMATED_FIT
    return FitResult(status, hardware.profile_target, ram, vram)
