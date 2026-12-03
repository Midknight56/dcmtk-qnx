Gate tables, first check results, before and after logs, captures.

Machine labels were renamed after the runs; the numbers are unchanged.

## Where each row file came from

The gate report [gate-20261203-pair.md](gate-20261203-pair.md) ran at commit 820f8d3. The same run saved one output per row in [rows-820f8d3/](rows-820f8d3/). The longer per-row files below came from earlier runs. Product code is the same at d9669a7 and 820f8d3 except the capture test (`product/outbox/tests/capture/capture_loop.c` and `test.py`) and `scripts/gate.sh` (`git diff --stat d9669a7 820f8d3`).

| Row | Longer file | Saved in commit | Same row at 820f8d3 |
| --- | --- | --- | --- |
| T2 base | [tests-t2-base.txt](tests-t2-base.txt) | a55e6dc | [t2-base.txt](rows-820f8d3/t2-base.txt) |
| T2 image | [tests-t2-image.txt](tests-t2-image.txt) | d3a8ba3 | [t2-image.txt](rows-820f8d3/t2-image.txt) |
| T2 network | [tests-t2-network.txt](tests-t2-network.txt) | a201c86 | [t2-network.txt](rows-820f8d3/t2-network.txt) |
| T3 | [tests-t3.txt](tests-t3.txt) | 3c9e8a1 | [t3.txt](rows-820f8d3/t3.txt) |
| T4 | [tests-t4.txt](tests-t4.txt) | a201c86 | [t4.txt](rows-820f8d3/t4.txt) |
| T5 | [tests-t5.txt](tests-t5.txt) | 99e204f | [t5.txt](rows-820f8d3/t5.txt) |
| T6 | [tests-t6.txt](tests-t6.txt) | 64a121a, from the gate at d9669a7 | [t6.txt](rows-820f8d3/t6.txt) |
| T6 tagger | [tests-t6-tagger.txt](tests-t6-tagger.txt) | 64a121a, from the gate at d9669a7 | [t6-tagger.txt](rows-820f8d3/t6-tagger.txt) |
| T7 | [tests-t7.txt](tests-t7.txt) | a201c86 | [t7.txt](rows-820f8d3/t7.txt) |
| T8 | [tests-capture.txt](tests-capture.txt) | 581d640, from the gate at 820f8d3 | [t8.txt](rows-820f8d3/t8.txt) |
| T9 | [tests-events.txt](tests-events.txt) | a7bf48b | [t9.txt](rows-820f8d3/t9.txt) |
| T10 | [tests-boot.txt](tests-boot.txt) | a7bf48b | [t10.txt](rows-820f8d3/t10.txt) |

The T8 output of the earlier gate at d9669a7 is in [history/tests-capture-d9669a7.txt](history/tests-capture-d9669a7.txt).
