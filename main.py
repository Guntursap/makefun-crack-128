#!/usr/bin/env python3
"""Fastest Python factorer for up to 128 integers < 2^62.

Strategy:
  1. Trial division by all primes <= 1000 (strips small factors fast).
  2. Deterministic Miller-Rabin for 64-bit integers (known 7-base set).
  3. Pollard's rho, Brent's variant with batched gcd, for hard composites.
  4. Perfect-square shortcut via math.isqrt.
  5. Duplicate inputs factored once; batches of >= 12 hard composites are
     spread over forked workers (sequential fallback on any failure).

Modes:
  - File mode: read every <id>.in in $MAKEFUN_INPUT_DIR (default /input),
    write <id>.out in $MAKEFUN_OUTPUT_DIR (default /output).
  - Pipe mode: if no .in files exist, read stdin and write stdout.
    Input: line 1 = N, then N integers. Output: N lines of prime factors,
    non-decreasing, single-space separated.
"""

import os
import random
import sys
from math import gcd, isqrt

# --------------------------------------------------------------------------
# Small primes (sieve to 1000) for trial division
# --------------------------------------------------------------------------

def _sieve(limit=1000):
    bs = bytearray(b"\x01") * (limit + 1)
    bs[0:2] = b"\x00\x00"
    for i in range(2, isqrt(limit) + 1):
        if bs[i]:
            step = i
            start = i * i
            bs[start:limit + 1:step] = b"\x00" * ((limit - start) // step + 1)
    return [i for i, v in enumerate(bs) if v]

SMALL_PRIMES = _sieve()

# --------------------------------------------------------------------------
# Deterministic Miller-Rabin for n < 2^64
# Base set proven by Jim Sinclair / Sorenson-Webster for the full 64-bit range.
# --------------------------------------------------------------------------

_MR_BASES = (2, 325, 9375, 28178, 450775, 9780504, 1795265022)

def is_prime(n):
    if n < 2:
        return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % p == 0:
            return n == p
    d = n - 1
    s = 0
    while d & 1 == 0:
        d >>= 1
        s += 1
    for a in _MR_BASES:
        a %= n
        if a == 0:
            continue
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = (x * x) % n
            if x == n - 1:
                break
        else:
            return False
    return True

# --------------------------------------------------------------------------
# Pollard's rho — Brent's cycle-finding variant with batched gcd.
# Batching (m=128 products between gcd calls) is the big constant-factor win:
# gcd is far more expensive than a modular multiply.
# --------------------------------------------------------------------------

_rng = random.Random(0xC0FFEE)

def pollard_rho(n):
    if n & 1 == 0:
        return 2
    if n % 3 == 0:
        return 3
    randrange = _rng.randrange
    _gcd = gcd
    while True:
        y = randrange(1, n)
        c = randrange(1, n)
        m = 128
        g = 1
        r = 1
        q = 1
        x = ys = 0
        while g == 1:
            x = y
            for _ in range(r):
                y = (y * y + c) % n
            k = 0
            while k < r and g == 1:
                ys = y
                lim = m if m < r - k else r - k
                # No abs(): % and gcd both handle negative operands, and
                # dropping the branch measurably tightens this hot loop.
                for _ in range(lim):
                    y = (y * y + c) % n
                    q = (q * (x - y)) % n
                g = _gcd(q, n)
                k += m
            r <<= 1
        if g == n:
            # Batch overshot: replay the last block one step at a time.
            g = 1
            while g == 1:
                ys = (ys * ys + c) % n
                g = _gcd(x - ys, n)
            if g == n:
                continue  # unlucky polynomial; retry with fresh y, c
        return g

# --------------------------------------------------------------------------
# Factorisation driver (iterative stack, avoids recursion overhead)
# --------------------------------------------------------------------------

def _factor_into(n, out):
    stack = [n]
    while stack:
        n = stack.pop()
        if n == 1:
            continue
        if is_prime(n):
            out.append(n)
            continue
        # Perfect-square shortcut: factor the root twice.
        r = isqrt(n)
        if r * r == n:
            stack.append(r)
            stack.append(r)
            continue
        d = pollard_rho(n)
        stack.append(d)
        stack.append(n // d)

def _prepare(x):
    """Strip small factors. Return (small_factors, residual).

    Residual is 1, prime, or a hard composite needing Pollard's rho —
    splitting the cheap phase out lets solve_text count hard cases before
    deciding whether parallelising is worth it.
    """
    out = []
    n = x
    for p in SMALL_PRIMES:
        if p * p > n:
            break
        while n % p == 0:
            out.append(p)
            n //= p
        if n == 1:
            break
    return out, n

def factorize(x):
    """Return sorted list of prime factors of x (x >= 2)."""
    if x < 2:
        return [x] if x == 1 else []
    out, n = _prepare(x)
    if n > 1:
        _factor_into(n, out)
    out.sort()
    return out

# --------------------------------------------------------------------------
# Optional fork-based parallelism for batches of hard composites.
# A single hard semiprime costs ~20 ms of rho iterations; 128 of them
# sequentially would blow a sub-second budget, while easy inputs finish
# in milliseconds and must not pay fork overhead. So: only fork when at
# least _PARALLEL_MIN hard residuals remain, and fall back to sequential
# on any failure. Set MAKEFUN_NO_PARALLEL=1 to disable.
# --------------------------------------------------------------------------

_PARALLEL_MIN = 12

def _parallel_factor(residuals):
    """Factor each residual in forked workers; None on any failure."""
    if os.environ.get("MAKEFUN_NO_PARALLEL"):
        return None
    try:
        workers = min(os.cpu_count() or 1, 8, len(residuals))
    except Exception:
        return None
    if workers < 2 or not hasattr(os, "fork"):
        return None
    # Round-robin chunks balance rho's high per-number variance.
    chunks = [residuals[i::workers] for i in range(workers)]
    readers = []
    pids = []
    try:
        for chunk in chunks:
            r_fd, w_fd = os.pipe()
            pid = os.fork()
            if pid == 0:  # child
                try:
                    os.close(r_fd)
                    results = []
                    for n in chunk:
                        facs = []
                        _factor_into(n, facs)
                        results.append(facs)
                    payload = repr(results).encode()
                    while payload:
                        sent = os.write(w_fd, payload)
                        payload = payload[sent:]
                except BaseException:
                    os._exit(1)
                os._exit(0)
            os.close(w_fd)
            readers.append(r_fd)
            pids.append(pid)
        import ast
        import select
        buffers = {fd: b"" for fd in readers}
        open_fds = list(readers)
        while open_fds:
            ready, _, _ = select.select(open_fds, [], [])
            for fd in ready:
                data = os.read(fd, 65536)
                if data:
                    buffers[fd] += data
                else:
                    os.close(fd)
                    open_fds.remove(fd)
        ok = True
        for pid in pids:
            _, status = os.waitpid(pid, 0)
            if not os.WIFEXITED(status) or os.WEXITSTATUS(status) != 0:
                ok = False
        if not ok:
            return None
        chunk_results = [ast.literal_eval(buffers[fd].decode())
                         for fd in readers]
    except Exception:
        for pid in pids:
            try:
                os.waitpid(pid, 0)
            except Exception:
                pass
        return None
    # Undo the round-robin split.
    results = [None] * len(residuals)
    for i, chunk_res in enumerate(chunk_results):
        for j, facs in enumerate(chunk_res):
            results[i + j * workers] = facs
    if any(facs is None for facs in results):
        return None
    return results

# --------------------------------------------------------------------------
# I/O
# --------------------------------------------------------------------------

def solve_text(data):
    nums = data.split()
    if not nums:
        return ""
    n = int(nums[0])
    vals = [int(tok) for tok in nums[1:1 + n]]
    # Cache duplicates: repeated inputs are factored once.
    distinct = list(dict.fromkeys(vals))
    prepared = {}
    hard = []
    for x in distinct:
        if x < 2:
            prepared[x] = ([x] if x == 1 else [], 1)
            continue
        small, residual = _prepare(x)
        prepared[x] = (small, residual)
        if residual > 1 and not is_prime(residual):
            hard.append(x)
    hard_factors = {}
    if len(hard) >= _PARALLEL_MIN:
        parallel = _parallel_factor([prepared[x][1] for x in hard])
        if parallel is not None:
            hard_factors = dict(zip(hard, parallel))
    hard_set = set(hard)
    solved = {}
    for x in distinct:
        small, residual = prepared[x]
        out = list(small)
        if residual > 1:
            if x in hard_factors:
                out.extend(hard_factors[x])
            elif x in hard_set:
                _factor_into(residual, out)
            else:
                out.append(residual)  # residual is prime
        out.sort()
        solved[x] = " ".join(map(str, out))
    lines = [solved[x] for x in vals]
    return "\n".join(lines) + ("\n" if lines else "")

def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    files = []
    if os.path.isdir(in_dir):
        files = sorted(f for f in os.listdir(in_dir) if f.endswith(".in"))
    if files:
        os.makedirs(out_dir, exist_ok=True)
        for name in files:
            with open(os.path.join(in_dir, name), "r") as fh:
                result = solve_text(fh.read())
            out_name = name[:-3] + ".out"
            with open(os.path.join(out_dir, out_name), "w") as fh:
                fh.write(result)
    else:
        sys.stdout.write(solve_text(sys.stdin.read()))

if __name__ == "__main__":
    main()
