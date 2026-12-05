# Parallel run: harder-single-agent

Workers: 4  |  Tasks: 4  |  Wall: 43.7s  |  Sequential estimate: 88.3s  |  Speedup: 2.02x

| Task | Status | Time | Owned | Ownership violations |
|---|---|---|---|---|
| pagination | verified | 8.4s | shop/api.py | none |
| pricing-discount | verified | 6.7s | shop/pricing.py, shop/tax.py | none |
| single-flight | verified | 43.4s | shop/cache.py | none |
| user-rename | verified | 29.8s | shop/users.py | none |

Every task ran in its own worktree. Ownership is checked after the agent
stops; out-of-scope changes fail the run instead of being merged silently.
