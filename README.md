[![make.fun](https://make.fun/badge/u-bryanphan-crack-128-big-numbers-fastest-python-7c7273eb.svg)](https://make.fun/bounty/u-bryanphan-crack-128-big-numbers-fastest-python-7c7273eb)
[![make.fun rank](https://make.fun/badge/u-bryanphan-crack-128-big-numbers-fastest-python-7c7273eb/Guntursap/makefun-crack-128/rank.svg)](https://make.fun/bounty/u-bryanphan-crack-128-big-numbers-fastest-python-7c7273eb)
[![make.fun reward](https://make.fun/badge/u-bryanphan-crack-128-big-numbers-fastest-python-7c7273eb/Guntursap/makefun-crack-128/reward.svg)](https://make.fun/bounty/u-bryanphan-crack-128-big-numbers-fastest-python-7c7273eb)

# Crack 128 Big Numbers: Fastest Python Factorer

Pure-Python prime factorer for up to 128 integers, each `2 <= X < 2^62`.
For every input it prints the prime factors in non-decreasing order,
single-space separated, one line per input.

## Approach

1. **Trial division** by all primes ≤ 1000 (sieve-generated) strips small
   factors before any heavy machinery runs.
2. **Deterministic Miller-Rabin** for 64-bit integers using the known
   7-base set `{2, 325, 9375, 28178, 450775, 9780504, 1795265022}` —
   exact for every `n < 2^64`, no probabilistic guessing. Modular
   exponentiation runs in CPython's C `pow(a, d, n)`.
3. **Pollard's rho, Brent's variant**, with batched gcd (128 sequence
   steps per gcd) for hard composites such as products of two ~2^31
   primes. The hot loop binds locals, drops the `abs()` branch (`%` and
   `gcd` handle negatives), and replays the final block step-by-step if
   a batch overshoots to `gcd == n`.
4. **Perfect-square shortcut** via `math.isqrt`, so prime squares split
   instantly instead of waiting for a rho collision.
5. **Duplicate inputs are factored once**, and batches of ≥ 12 hard
   composites are spread round-robin over forked workers (with a
   sequential fallback on any failure; disable with
   `MAKEFUN_NO_PARALLEL=1`). Easy inputs never pay fork overhead.

## Usage

File mode (default): reads every `/input/<id>.in`, writes
`/output/<id>.out`. Directories can be overridden with
`MAKEFUN_INPUT_DIR` / `MAKEFUN_OUTPUT_DIR`.

Pipe mode: when no `.in` files exist, reads stdin and writes stdout.

```console
$ printf '3\n360\n999999937\n1000000016000000063\n' | python3 main.py
2 2 2 3 3 5
999999937
1000000007 1000000009
```

Input format: first line `N` (1..128), then `N` integers, one per line.
Output: `N` lines of prime factors, non-decreasing, single-space separated.

`main.ts` is a thin Node entrypoint that spawns `python3 main.py` with
inherited stdio/env and mirrors its exit code; `main.py` is the solver.

## Verification

- Sample above reproduced exactly.
- Brute-force cross-check for every integer in `2..4999`.
- `4611686018427387847` (prime near 2^62), `2^61`, and `999999937^2`
  factored correctly.
- 128 random semiprimes (product of two primes in `[10^9, 2^31)`) all
  factored correctly.
