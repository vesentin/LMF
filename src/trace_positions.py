"""
TRP positions from the satellite orbital traces used by the gNBs (RFsim NTN).

Each trace is a CSV with a header and one row per second:
    time_s,pos_x,pos_y,pos_z,vel_x,vel_y,vel_z
with positions in ECEF (metres). The gNBs index it with their elapsed RFsim time
plus an optional per-satellite offset (sat_trace_offset_s in the NTN topology) and
interpolate linearly between rows (sat_interp_zoh = 0); this module does the same.

Configuration (config.py):
    TRACE_DIR  = '/LMF/gnb_traces'      # container path of the mounted trace directory
    TRP_TRACES = {                      # dl-PRS-ID -> trace file name and offset (s)
        0: {'file': 'orbital_trace_gnb0.csv', 'offset_s': 0.0},
        1: {'file': 'orbital_trace_gnb1.csv', 'offset_s': 0.0},
        2: {'file': 'orbital_trace_gnb2.csv', 'offset_s': 0.0},
    }
"""

import os

import numpy as np

import config

_DEFAULT_TRACE_DIR = '/LMF/gnb_traces'
_DEFAULT_TRP_TRACES = {
    0: {'file': 'orbital_trace_gnb0.csv', 'offset_s': 0.0},
    1: {'file': 'orbital_trace_gnb1.csv', 'offset_s': 0.0},
    2: {'file': 'orbital_trace_gnb2.csv', 'offset_s': 0.0},
}

_cache = {}


def _trace_config():
    return (getattr(config, 'TRACE_DIR', _DEFAULT_TRACE_DIR),
            getattr(config, 'TRP_TRACES', _DEFAULT_TRP_TRACES))


def _load(trp_id):
    """Load (once) the trace of a TRP: returns (time_s, positions[N, 3], offset_s)."""
    if trp_id in _cache:
        return _cache[trp_id]
    trace_dir, traces = _trace_config()
    if trp_id not in traces:
        raise KeyError(f"no orbital trace configured for dl-PRS-ID {trp_id}")
    entry = traces[trp_id]
    path = os.path.join(trace_dir, entry['file'])
    data = np.genfromtxt(path, delimiter=',', names=True)
    t = np.asarray(data['time_s'], dtype=float)
    pos = np.column_stack([data['pos_x'], data['pos_y'], data['pos_z']]).astype(float)
    if t.size < 2 or np.any(np.diff(t) <= 0):
        raise ValueError(f"{path}: need at least 2 rows with strictly increasing time_s")
    _cache[trp_id] = (t, pos, float(entry.get('offset_s', 0.0)))
    return _cache[trp_id]


def position_at(trp_id, elapsed_s):
    """
    ECEF position (np.array([x, y, z]), metres) of a TRP at elapsed RFsim time elapsed_s,
    linearly interpolated between trace rows. Raises ValueError outside the trace.
    """
    t, pos, offset_s = _load(trp_id)
    trace_t = elapsed_s + offset_s
    if trace_t < t[0] or trace_t > t[-1]:
        raise ValueError(f"dl-PRS-ID {trp_id}: trace time {trace_t:.6f} s outside the trace "
                         f"[{t[0]:.0f}, {t[-1]:.0f}] s")
    return np.array([np.interp(trace_t, t, pos[:, axis]) for axis in range(3)])


def trp_positions_at(elapsed_s, trp_ids=None):
    """
    {dl-PRS-ID: np.array([x, y, z])} at elapsed RFsim time elapsed_s, in the format
    expected by solve_tdoa(). trp_ids defaults to all configured TRPs.
    """
    if trp_ids is None:
        trp_ids = _trace_config()[1].keys()
    return {trp_id: position_at(trp_id, elapsed_s) for trp_id in trp_ids}
