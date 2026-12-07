# C++ diagnosis benchmark

Backend: `gemini` · Model: `gemini-3.1-flash-lite`

| Mode | Accuracy (all cases) | Accuracy (scored) | Scored cases | Errors | Hybrid feedback failures | Grading unavailable | Mean time (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Rule-only | 100.0% | 100.0% | 13/13 | 0 | — | 0 | 6.044 |
| LLM-only | 76.9% | 76.9% | 13/13 | 0 | — | — | 3.294 |
| Hybrid | 100.0% | 100.0% | 13/13 | 0 | 1 | 0 | 14.519 |

| Case | Expected | Rule-only | LLM-only | Hybrid |
|---|---|---|---|---|
| off_by_one_01 | bug.off_by_one | bug.array_out_of_bounds (✓) | bug.off_by_one (✓) | bug.array_out_of_bounds (✓) |
| off_by_one_02 | bug.off_by_one | bug.array_out_of_bounds (✓) | bug.array_out_of_bounds (✓) | bug.array_out_of_bounds (✓) |
| null_deref_01 | bug.null_dereference | bug.null_dereference (✓) | bug.null_dereference (✓) | bug.null_dereference (✓) |
| memory_leak_01 | bug.memory_leak | bug.memory_leak (✓) | bug.memory_leak (✓) | bug.memory_leak (✓) |
| missing_return_01 | bug.missing_return | bug.missing_return (✓) | bug.missing_return (✓) | bug.missing_return (✓) |
| array_oob_01 | bug.array_out_of_bounds | bug.array_out_of_bounds (✓) | bug.off_by_one (✗) | bug.array_out_of_bounds (✓) |
| infinite_loop_01 | bug.wrong_loop_condition | bug.wrong_loop_condition (✓) | bug.missing_loop_update (✗) | bug.wrong_loop_condition (✓) |
| use_after_free_01 | bug.use_after_free | bug.use_after_free (✓) | bug.use_after_free (✓) | bug.use_after_free (✓) |
| recursion_no_progress_01 | bug.no_recursive_progress | bug.no_recursive_progress (✓) | bug.wrong_base_case (✗) | bug.no_recursive_progress (✓) |
| correct_sum_01 | None | None (✓) | None (✓) | None (✓) |
| bubble_sort_oob_01 | bug.off_by_one | bug.array_out_of_bounds (✓) | bug.array_out_of_bounds (✓) | bug.array_out_of_bounds (✓) |
| binary_search_wrong_01 | bug.wrong_loop_condition | bug.infinite_loop (✓) | bug.infinite_loop (✓) | bug.infinite_loop (✓) |
| factorial_rec_missing_return_01 | bug.missing_return | bug.missing_return (✓) | bug.missing_return (✓) | bug.missing_return (✓) |

Hybrid uses the same rule-based bug ranking as Rule-only.
The model writes feedback, so these detection scores do not measure explanation quality.
All modes receive the sample test specification. Only rule-based modes execute tests and collect evidence.
The all-case accuracy counts errors as unsuccessful cases.
