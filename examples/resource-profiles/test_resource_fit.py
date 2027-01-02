import unittest

from resource_fit import (
    GB, GIB, Fit, Hardware, MemoryPool, PoolDemand, Tier,
    dense_kv_cache_estimate_bytes, estimate_fit, packed_weight_floor_bytes,
)

ZERO = PoolDemand(0, 0, 0)


def p(total, reserve=0, free=None):
    return MemoryPool(total * GB, reserve * GB, None if free is None else free * GB)


def d(weights=0, context=0, runtime=0):
    return PoolDemand(*(None if x is None else x * GB for x in (weights, context, runtime)))


class ProfileTests(unittest.TestCase):
    def test_exact_standard_boundary(self):
        self.assertEqual(Hardware(p(8), p(0)).profile_target, Tier.STANDARD)

    def test_below_standard_boundary(self):
        self.assertEqual(Hardware(MemoryPool(8*GB-1, 0), p(0)).profile_target, Tier.BELOW_TARGET)

    def test_exact_pro_boundary(self):
        self.assertEqual(Hardware(p(32), p(8)).profile_target, Tier.PRO)

    def test_pro_requires_both_pools(self):
        self.assertEqual(Hardware(p(32), p(7)).profile_target, Tier.STANDARD)
        self.assertEqual(Hardware(p(31), p(8)).profile_target, Tier.STANDARD)

    def test_exact_ultra_boundary(self):
        self.assertEqual(Hardware(p(120), p(64)).profile_target, Tier.ULTRA)

    def test_ultra_requires_both_pools(self):
        self.assertEqual(Hardware(p(119), p(64)).profile_target, Tier.PRO)
        self.assertEqual(Hardware(p(120), p(63)).profile_target, Tier.PRO)

    def test_unknown_vram_no_promotion(self):
        self.assertEqual(Hardware(p(256), None).profile_target, Tier.STANDARD)

    def test_gb_gib_are_distinct(self):
        self.assertGreater(GIB, GB)
        self.assertEqual(Hardware(MemoryPool(8*GIB, 0), p(0)).profile_target, Tier.STANDARD)

    def test_tier_not_fit(self):
        h = Hardware(p(120, 10), p(64, 4))
        self.assertEqual(estimate_fit(h, ram_demand=d(400), vram_demand=ZERO).profile_target, Tier.ULTRA)
        self.assertEqual(estimate_fit(h, ram_demand=d(400), vram_demand=ZERO).status, Fit.OVER_BUDGET)


class FitTests(unittest.TestCase):
    def test_8gb_cpu_example(self):
        result = estimate_fit(Hardware(p(8, 2), p(0)), ram_demand=d(3, 1, 1), vram_demand=ZERO)
        self.assertEqual(result.status, Fit.ESTIMATED_FIT)
        self.assertEqual(result.ram.budget_bytes, 6*GB)
        self.assertFalse(result.ram.available_bytes_supplied)

    def test_exact_budget(self):
        result = estimate_fit(Hardware(p(8, 2), p(0)), ram_demand=d(3, 1, 2), vram_demand=ZERO)
        self.assertEqual(result.status, Fit.ESTIMATED_FIT)

    def test_one_byte_over_budget(self):
        result = estimate_fit(Hardware(p(8, 2), p(0)), ram_demand=PoolDemand(6*GB+1, 0, 0), vram_demand=ZERO)
        self.assertEqual(result.status, Fit.OVER_BUDGET)

    def test_no_automatic_pooling(self):
        result = estimate_fit(Hardware(p(64, 4), p(8, 1)), ram_demand=d(1), vram_demand=d(8))
        self.assertEqual(result.status, Fit.OVER_BUDGET)
        self.assertEqual(result.vram.status, Fit.OVER_BUDGET)

    def test_declared_split(self):
        result = estimate_fit(Hardware(p(32, 4), p(8, 1)), ram_demand=d(10, 2, 1), vram_demand=d(5, 1, 1))
        self.assertEqual(result.status, Fit.ESTIMATED_FIT)

    def test_free_capacity_limits_budget(self):
        result = estimate_fit(Hardware(p(32, 2, 5), p(0)), ram_demand=d(3, 0, 1), vram_demand=ZERO)
        self.assertEqual(result.status, Fit.OVER_BUDGET)
        self.assertEqual(result.ram.budget_bytes, 3*GB)
        self.assertTrue(result.ram.available_bytes_supplied)

    def test_reserve_cannot_make_budget_negative(self):
        self.assertEqual(p(8, 3, 1).budget_bytes, 0)

    def test_unknown_context(self):
        result = estimate_fit(Hardware(p(32, 4), p(0)), ram_demand=d(3, None, 1), vram_demand=ZERO)
        self.assertEqual(result.status, Fit.INSUFFICIENT_DATA)
        self.assertFalse(result.ram.demand_complete)
        self.assertEqual(result.ram.known_lower_bound_bytes, 4*GB)

    def test_known_lower_bound_overrides_unknown(self):
        result = estimate_fit(Hardware(p(8, 2), p(0)), ram_demand=d(7, None, None), vram_demand=ZERO)
        self.assertEqual(result.status, Fit.OVER_BUDGET)

    def test_unknown_vram_with_nonzero_demand(self):
        result = estimate_fit(Hardware(p(32, 4), None), ram_demand=d(3), vram_demand=d(1))
        self.assertEqual(result.status, Fit.INSUFFICIENT_DATA)
        self.assertIsNone(result.vram.budget_bytes)

    def test_unknown_vram_with_explicit_zero_demand(self):
        self.assertEqual(estimate_fit(Hardware(p(32, 4), None), ram_demand=d(3), vram_demand=ZERO).status, Fit.ESTIMATED_FIT)

    def test_unknown_gpu_demand_not_treated_as_zero(self):
        self.assertEqual(estimate_fit(Hardware(p(32, 4), None), ram_demand=d(3), vram_demand=d(None)).status, Fit.INSUFFICIENT_DATA)

    def test_zero_gpu_capacity_rejects_nonzero_demand(self):
        self.assertEqual(estimate_fit(Hardware(p(32, 4), p(0)), ram_demand=d(3), vram_demand=d(1)).status, Fit.OVER_BUDGET)

    def test_over_budget_precedence_across_pools(self):
        self.assertEqual(estimate_fit(Hardware(p(8, 2), None), ram_demand=d(7), vram_demand=d(None)).status, Fit.OVER_BUDGET)


class FormulaAndValidationTests(unittest.TestCase):
    def test_packed_floor_rounds_up_bits(self):
        self.assertEqual(packed_weight_floor_bytes(3, 4), 2)

    def test_4b_4bit_floor(self):
        self.assertEqual(packed_weight_floor_bytes(4_000_000_000, 4), 2*GB)

    def test_kv_dense_formula(self):
        self.assertEqual(dense_kv_cache_estimate_bytes(layers=32, kv_heads=8, head_dim=128, context_tokens=4096, sequences=1, bytes_per_value=2), 536_870_912)

    def test_kv_doubles_for_two_sequences(self):
        values = dict(layers=32, kv_heads=8, head_dim=128, context_tokens=4096, bytes_per_value=2)
        self.assertEqual(dense_kv_cache_estimate_bytes(**values, sequences=2), 2*dense_kv_cache_estimate_bytes(**values, sequences=1))

    def test_negative_and_non_integer_pool_values(self):
        for value in (True, -1, 1.5, '8', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                MemoryPool(value, 0)

    def test_reserve_and_available_bounds(self):
        for args in ((8, 9), (8, -1), (8, 0, 9), (8, 0, -1), (8, 0, True)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                MemoryPool(*args)

    def test_demand_values_strict(self):
        for value in (True, -1, 1.5, '8'):
            for i in range(3):
                args = [0, 0, 0]
                args[i] = value
                with self.subTest(args=args), self.assertRaises(ValueError):
                    PoolDemand(*args)

    def test_formula_requires_positive_integers(self):
        for value in (True, 0, -1, 1.5, '4'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                packed_weight_floor_bytes(value, 4)
            with self.subTest(value=value), self.assertRaises(ValueError):
                packed_weight_floor_bytes(4, value)
            with self.subTest(value=value), self.assertRaises(ValueError):
                dense_kv_cache_estimate_bytes(layers=32, kv_heads=8, head_dim=128, context_tokens=value, sequences=1, bytes_per_value=2)

    def test_no_implicit_hardware_structure(self):
        with self.assertRaises(ValueError):
            Hardware(p(8), 0)
        with self.assertRaises(ValueError):
            Hardware(8, p(0))
        with self.assertRaises(ValueError):
            estimate_fit(Hardware(p(8), p(0)), ram_demand=ZERO, vram_demand=None)


if __name__ == '__main__':
    unittest.main()
