# ADR-008: Freeze the initial feature set

Status: Accepted for the starter implementation.

Features are trailing/session-close OHLCV transforms: volume z-score (20 sessions), 5/20/60-session returns, volume-price divergence, range expansion, turnover spike, short-return acceleration, close-in-range proxy, consecutive up-days, and a 5-session volume z-score. Reference windows use only observations before the as-of date. Feature changes require an updated version and should be recorded before benchmark evaluation.
