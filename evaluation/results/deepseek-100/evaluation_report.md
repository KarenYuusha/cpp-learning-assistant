# C++ diagnosis benchmark

Backend: `deepseek` · Model: `deepseek-flash`

Graph: `Neo4jGraphRepository` · Workers: 4 · Prompt: `benchmark-llm-only-v2/hybrid-grounded-v1`

| Mode | Accuracy (all) | Macro F1 | Top-3 recall (faulty) | Scored cases | Errors | Hybrid feedback failures | Clean false positives | Median (s) | P95 (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Rule-only | 58.0% | 0.471 | 53.3% | 100/100 | 0 | — | 14/40 | 0.837 | 21.178 |
| LLM-only | 94.0% | 0.898 | — | 100/100 | 0 | — | 3/40 | 0.934 | 1.448 |
| Hybrid | 59.0% | 0.487 | 55.0% | 100/100 | 0 | 57 | 14/40 | 2.993 | 22.243 |

Hybrid responses containing a verified KG source ID: 38.0%. This measures citation availability; semantic support requires manual review.

| Case | Expected | Rule-only | LLM-only | Hybrid |
|---|---|---|---|---|
| control.inclusive_sum.01 | None | None (✓) | None (✓) | None (✓) |
| control.inclusive_sum.02 | None | None (✓) | None (✓) | None (✓) |
| control.inclusive_sum.03 | bug.off_by_one | None (✗) | bug.off_by_one (✓) | None (✗) |
| control.inclusive_sum.04 | bug.off_by_one | None (✗) | bug.off_by_one (✓) | None (✗) |
| control.inclusive_sum.05 | bug.off_by_one | None (✗) | bug.wrong_loop_condition (✓) | None (✗) |
| control.for_initial_index.01 | None | None (✓) | None (✓) | None (✓) |
| control.for_initial_index.02 | None | None (✓) | None (✓) | None (✓) |
| control.for_initial_index.03 | bug.wrong_loop_init | None (✗) | bug.off_by_one (✓) | None (✗) |
| control.for_initial_index.04 | bug.wrong_loop_init | None (✗) | bug.wrong_loop_init (✓) | None (✗) |
| control.for_initial_index.05 | bug.wrong_loop_init | None (✗) | bug.wrong_loop_init (✓) | None (✗) |
| control.while_progress.01 | None | None (✓) | None (✓) | None (✓) |
| control.while_progress.02 | None | None (✓) | None (✓) | None (✓) |
| control.while_progress.03 | bug.missing_loop_update | bug.infinite_loop (✓) | bug.missing_loop_update (✓) | bug.infinite_loop (✓) |
| control.while_progress.04 | bug.missing_loop_update | bug.infinite_loop (✓) | bug.missing_loop_update (✓) | bug.infinite_loop (✓) |
| control.while_progress.05 | bug.missing_loop_update | bug.infinite_loop (✓) | bug.missing_loop_update (✓) | bug.infinite_loop (✓) |
| control.branch_return.01 | None | None (✓) | None (✓) | None (✓) |
| control.branch_return.02 | None | None (✓) | None (✓) | None (✓) |
| control.branch_return.03 | bug.missing_return | bug.missing_return (✓) | bug.missing_return (✓) | bug.missing_return (✓) |
| control.branch_return.04 | bug.missing_return | bug.missing_return (✓) | bug.missing_return (✓) | bug.missing_return (✓) |
| control.branch_return.05 | bug.missing_return | bug.missing_return (✓) | bug.missing_return (✓) | bug.missing_return (✓) |
| control.factorial_base.01 | None | None (✓) | None (✓) | None (✓) |
| control.factorial_base.02 | None | None (✓) | None (✓) | None (✓) |
| control.factorial_base.03 | bug.wrong_base_case | None (✗) | bug.wrong_base_case (✓) | None (✗) |
| control.factorial_base.04 | bug.wrong_base_case | None (✗) | bug.wrong_base_case (✓) | None (✗) |
| control.factorial_base.05 | bug.wrong_base_case | None (✗) | bug.wrong_base_case (✓) | None (✗) |
| pointers.optional_value.01 | None | None (✓) | None (✓) | None (✓) |
| pointers.optional_value.02 | None | None (✓) | None (✓) | None (✓) |
| pointers.optional_value.03 | bug.null_dereference | bug.null_dereference (✓) | bug.null_dereference (✓) | bug.null_dereference (✓) |
| pointers.optional_value.04 | bug.null_dereference | bug.null_dereference (✓) | bug.null_dereference (✓) | bug.null_dereference (✓) |
| pointers.optional_value.05 | bug.null_dereference | bug.null_dereference (✓) | bug.null_dereference (✓) | bug.null_dereference (✓) |
| pointers.output_parameter.01 | None | bug.null_dereference (✗) | None (✓) | bug.null_dereference (✗) |
| pointers.output_parameter.02 | None | bug.null_dereference (✗) | None (✓) | bug.null_dereference (✗) |
| pointers.output_parameter.03 | bug.null_dereference | bug.null_dereference (✓) | bug.null_dereference (✓) | bug.null_dereference (✓) |
| pointers.output_parameter.04 | bug.null_dereference | bug.null_dereference (✓) | bug.null_dereference (✓) | bug.null_dereference (✓) |
| pointers.output_parameter.05 | bug.null_dereference | bug.null_dereference (✓) | bug.null_dereference (✓) | bug.null_dereference (✓) |
| pointers.optional_record.01 | None | None (✓) | None (✓) | None (✓) |
| pointers.optional_record.02 | None | None (✓) | None (✓) | None (✓) |
| pointers.optional_record.03 | bug.null_dereference | None (✗) | bug.null_dereference (✓) | None (✗) |
| pointers.optional_record.04 | bug.null_dereference | None (✗) | bug.null_dereference (✓) | None (✗) |
| pointers.optional_record.05 | bug.null_dereference | None (✗) | bug.null_dereference (✓) | None (✗) |
| pointers.one_past_pointer.01 | None | bug.null_dereference (✗) | None (✓) | bug.null_dereference (✗) |
| pointers.one_past_pointer.02 | None | bug.null_dereference (✗) | None (✓) | bug.null_dereference (✗) |
| pointers.one_past_pointer.03 | bug.array_out_of_bounds | bug.null_dereference (✗) | bug.off_by_one (✓) | bug.null_dereference (✗) |
| pointers.one_past_pointer.04 | bug.array_out_of_bounds | bug.null_dereference (✗) | bug.off_by_one (✓) | bug.null_dereference (✗) |
| pointers.one_past_pointer.05 | bug.array_out_of_bounds | bug.null_dereference (✗) | bug.off_by_one (✓) | bug.null_dereference (✗) |
| pointers.pointer_index.01 | None | bug.null_dereference (✗) | None (✓) | bug.null_dereference (✗) |
| pointers.pointer_index.02 | None | bug.null_dereference (✗) | None (✓) | bug.null_dereference (✗) |
| pointers.pointer_index.03 | bug.array_out_of_bounds | bug.null_dereference (✗) | bug.index_value_confusion (✗) | bug.null_dereference (✗) |
| pointers.pointer_index.04 | bug.array_out_of_bounds | bug.null_dereference (✗) | bug.index_value_confusion (✗) | bug.null_dereference (✗) |
| pointers.pointer_index.05 | bug.array_out_of_bounds | bug.null_dereference (✗) | bug.index_value_confusion (✗) | bug.null_dereference (✗) |
| structures.array_last.01 | None | None (✓) | None (✓) | None (✓) |
| structures.array_last.02 | None | None (✓) | None (✓) | None (✓) |
| structures.array_last.03 | bug.array_out_of_bounds | None (✗) | bug.array_out_of_bounds (✓) | None (✗) |
| structures.array_last.04 | bug.array_out_of_bounds | None (✗) | bug.array_out_of_bounds (✓) | None (✗) |
| structures.array_last.05 | bug.array_out_of_bounds | None (✗) | bug.array_out_of_bounds (✓) | None (✗) |
| structures.vector_last.01 | None | None (✓) | None (✓) | None (✓) |
| structures.vector_last.02 | None | None (✓) | None (✓) | None (✓) |
| structures.vector_last.03 | bug.vector_out_of_range | None (✗) | bug.vector_out_of_range (✓) | None (✗) |
| structures.vector_last.04 | bug.vector_out_of_range | None (✗) | bug.vector_out_of_range (✓) | None (✗) |
| structures.vector_last.05 | bug.vector_out_of_range | None (✗) | bug.vector_out_of_range (✓) | None (✗) |
| structures.binary_search.01 | None | None (✓) | None (✓) | None (✓) |
| structures.binary_search.02 | None | None (✓) | None (✓) | None (✓) |
| structures.binary_search.03 | bug.wrong_loop_condition | None (✗) | bug.infinite_loop (✓) | bug.infinite_loop (✓) |
| structures.binary_search.04 | bug.wrong_loop_condition | bug.infinite_loop (✓) | bug.infinite_loop (✓) | bug.infinite_loop (✓) |
| structures.binary_search.05 | bug.wrong_loop_condition | bug.infinite_loop (✓) | bug.infinite_loop (✓) | bug.infinite_loop (✓) |
| structures.bubble_pass.01 | None | None (✓) | bug.wrong_base_case (✗) | None (✓) |
| structures.bubble_pass.02 | None | None (✓) | None (✓) | None (✓) |
| structures.bubble_pass.03 | bug.array_out_of_bounds | bug.array_out_of_bounds (✓) | bug.array_out_of_bounds (✓) | bug.array_out_of_bounds (✓) |
| structures.bubble_pass.04 | bug.array_out_of_bounds | bug.array_out_of_bounds (✓) | bug.array_out_of_bounds (✓) | bug.array_out_of_bounds (✓) |
| structures.bubble_pass.05 | bug.array_out_of_bounds | bug.array_out_of_bounds (✓) | bug.array_out_of_bounds (✓) | bug.array_out_of_bounds (✓) |
| structures.list_advance.01 | None | None (✓) | None (✓) | None (✓) |
| structures.list_advance.02 | None | None (✓) | None (✓) | None (✓) |
| structures.list_advance.03 | bug.missing_loop_update | bug.infinite_loop (✓) | bug.missing_loop_update (✓) | bug.infinite_loop (✓) |
| structures.list_advance.04 | bug.missing_loop_update | bug.infinite_loop (✓) | bug.missing_loop_update (✓) | bug.infinite_loop (✓) |
| structures.list_advance.05 | bug.missing_loop_update | bug.infinite_loop (✓) | bug.missing_loop_update (✓) | bug.infinite_loop (✓) |
| memory.array_release.01 | None | None (✓) | None (✓) | None (✓) |
| memory.array_release.02 | None | None (✓) | None (✓) | None (✓) |
| memory.array_release.03 | bug.memory_leak | bug.memory_leak (✓) | bug.memory_leak (✓) | bug.memory_leak (✓) |
| memory.array_release.04 | bug.memory_leak | bug.memory_leak (✓) | bug.memory_leak (✓) | bug.memory_leak (✓) |
| memory.array_release.05 | bug.memory_leak | bug.memory_leak (✓) | bug.memory_leak (✓) | bug.memory_leak (✓) |
| memory.early_return_release.01 | None | bug.null_dereference (✗) | None (✓) | bug.null_dereference (✗) |
| memory.early_return_release.02 | None | bug.null_dereference (✗) | bug.memory_leak (✗) | bug.null_dereference (✗) |
| memory.early_return_release.03 | bug.memory_leak | bug.memory_leak (✓) | bug.memory_leak (✓) | bug.memory_leak (✓) |
| memory.early_return_release.04 | bug.memory_leak | bug.memory_leak (✓) | bug.memory_leak (✓) | bug.memory_leak (✓) |
| memory.early_return_release.05 | bug.memory_leak | bug.memory_leak (✓) | bug.memory_leak (✓) | bug.memory_leak (✓) |
| memory.read_before_release.01 | None | bug.null_dereference (✗) | None (✓) | bug.null_dereference (✗) |
| memory.read_before_release.02 | None | bug.null_dereference (✗) | None (✓) | bug.null_dereference (✗) |
| memory.read_before_release.03 | bug.use_after_free | bug.dangling_pointer (✓) | bug.use_after_free (✓) | bug.dangling_pointer (✓) |
| memory.read_before_release.04 | bug.use_after_free | bug.dangling_pointer (✓) | bug.use_after_free (✓) | bug.dangling_pointer (✓) |
| memory.read_before_release.05 | bug.use_after_free | bug.dangling_pointer (✓) | bug.use_after_free (✓) | bug.dangling_pointer (✓) |
| memory.single_owner_release.01 | None | bug.null_dereference (✗) | None (✓) | bug.null_dereference (✗) |
| memory.single_owner_release.02 | None | bug.null_dereference (✗) | None (✓) | bug.null_dereference (✗) |
| memory.single_owner_release.03 | bug.double_free | bug.null_dereference (✗) | bug.double_free (✓) | bug.null_dereference (✗) |
| memory.single_owner_release.04 | bug.double_free | bug.null_dereference (✗) | bug.double_free (✓) | bug.null_dereference (✗) |
| memory.single_owner_release.05 | bug.double_free | bug.null_dereference (✗) | bug.double_free (✓) | bug.null_dereference (✗) |
| memory.malloc_pair.01 | None | bug.null_dereference (✗) | None (✓) | bug.null_dereference (✗) |
| memory.malloc_pair.02 | None | bug.null_dereference (✗) | bug.null_dereference (✗) | bug.null_dereference (✗) |
| memory.malloc_pair.03 | bug.memory_leak | bug.memory_leak (✓) | bug.memory_leak (✓) | bug.memory_leak (✓) |
| memory.malloc_pair.04 | bug.memory_leak | bug.memory_leak (✓) | bug.memory_leak (✓) | bug.memory_leak (✓) |
| memory.malloc_pair.05 | bug.memory_leak | bug.memory_leak (✓) | bug.memory_leak (✓) | bug.memory_leak (✓) |

Hybrid uses the same rule-based bug ranking as Rule-only.
The model writes feedback, so these detection scores do not measure explanation quality.
LLM-only receives the problem and code, with a shared label vocabulary. Rule-only and Hybrid execute the same tests.
For suites with generated variants, scores measure performance on families represented in the suite.
Latency includes resource contention at the configured worker count.
The all-case accuracy counts errors as unsuccessful cases.
