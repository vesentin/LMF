import numpy as np
from datetime import datetime, timezone
import time
import custom_log as log
import math
import config
from trace_positions import trp_positions_at


SPEED_OF_LIGHT = 299792458.0
EARTH_RADIUS_M = 6378137.0
WGS84_A = 6378137.0
WGS84_F = 1 / 298.257223563

def trp_positions_from_config(gnb_pos):
    """config.gNBPos ([{'x','y'[,'z']}], in gNB index order = dl-PRS-ID) -> {dl-PRS-ID: np.array([x,y,z])}."""
    return {i: np.array([p['x'], p['y'], p.get('z', 0.0)], dtype=float) for i, p in enumerate(gnb_pos)}


def solve_tdoa(rstd_s, reference_id, trp_pos, constraint=('plane', 0.0), x0=None, max_iter=50, tol=1e-4):
    """
    Least-squares UE position from TDoA measurements (Gauss-Newton).

    rstd_s:       {TRP id: time difference in seconds} for the non-reference TRPs, ToA_k - ToA_ref
    reference_id: id of the reference TRP
    trp_pos:      {TRP id: np.array([x, y, z])}, metres, all in the same Cartesian frame
    constraint:   extra equation fixing the third degree of freedom:
                  ('plane', z0)   -> UE height z = z0              (terrestrial, local frame)
                  ('sphere', r0)  -> UE distance from origin = r0  (NTN, ECEF frame)

    Residual for TRP k: c*RSTD_k - (||p_k - x|| - ||p_ref - x||).
    Returns (x, rms_residual_m, iterations).
    """
    ids = [k for k in rstd_s if k != reference_id and k in trp_pos]
    if len(ids) < 2:
        raise ValueError(f"need time differences from at least 2 non-reference TRPs with known positions, got {ids}")
    p_ref = trp_pos[reference_id]
    P = np.array([trp_pos[k] for k in ids])
    meas = SPEED_OF_LIGHT * np.array([rstd_s[k] for k in ids])

    kind, value = constraint
    if x0 is None:
        centroid = np.mean(np.vstack([P, p_ref]), axis=0)
        x0 = (np.array([centroid[0], centroid[1], value]) if kind == 'plane'
              else value * centroid / np.linalg.norm(centroid))
    x = np.array(x0, dtype=float)

    for it in range(1, max_iter + 1):
        d_k = np.linalg.norm(P - x, axis=1)
        d_ref = np.linalg.norm(p_ref - x)
        res = meas - (d_k - d_ref)
        # d(d_k - d_ref)/dx = (x - p_k)/d_k - (x - p_ref)/d_ref
        J = (x - P) / d_k[:, None] - (x - p_ref) / d_ref
        if kind == 'plane':
            c_res, c_jac = value - x[2], np.array([0.0, 0.0, 1.0])
        else:
            c_res, c_jac = value - np.linalg.norm(x), x / np.linalg.norm(x)
        dx = np.linalg.lstsq(np.vstack([J, c_jac]), np.append(res, c_res), rcond=None)[0]
        x = x + dx
        if np.linalg.norm(dx) < tol:
            break

    d_k = np.linalg.norm(P - x, axis=1)
    rms = float(np.sqrt(np.mean((meas - (d_k - np.linalg.norm(p_ref - x))) ** 2)))
    return x, rms, it

def solve_rtt(rtt_s, trp_pos, constraint=None, x0=None, max_iter=50, tol=1e-4):
    """
    Least-squares UE position from RTT measurements (Gauss-Newton).

    rtt_s:      {TRP id: round-trip time in seconds}
    trp_pos:    {TRP id: np.array([x, y, z])}, metres, all in the same Cartesian frame
    constraint: None, ('plane', z0) or ('sphere', r0), as in solve_tdoa

    Residual for TRP k: c*RTT_k/2 - ||p_k - x||.
    Returns (x, rms_residual_m, iterations).
    """
    ids = sorted(k for k in rtt_s if k in trp_pos)
    needed = 3 if constraint is not None else 4
    if len(ids) < needed:
        raise ValueError(f"need RTTs from at least {needed} TRPs with known positions, got {ids}")
    P = np.array([trp_pos[k] for k in ids])
    meas = SPEED_OF_LIGHT * np.array([rtt_s[k] for k in ids]) / 2

    if x0 is None:
        centroid = np.mean(P, axis=0)
        if constraint is None:
            x0 = centroid
        elif constraint[0] == 'plane':
            x0 = np.array([centroid[0], centroid[1], constraint[1]])
        else:
            x0 = constraint[1] * centroid / np.linalg.norm(centroid)
    x = np.array(x0, dtype=float)

    for it in range(1, max_iter + 1):
        d = np.linalg.norm(P - x, axis=1)
        res = meas - d
        J = (x - P) / d[:, None]
        if constraint is not None:
            kind, value = constraint
            if kind == 'plane':
                c_res, c_jac = value - x[2], np.array([0.0, 0.0, 1.0])
            else:
                c_res, c_jac = value - np.linalg.norm(x), x / np.linalg.norm(x)
            J = np.vstack([J, c_jac])
            res = np.append(res, c_res)
        dx = np.linalg.lstsq(J, res, rcond=None)[0]
        x = x + dx
        if np.linalg.norm(dx) < tol:
            break

    rms = float(np.sqrt(np.mean((meas - np.linalg.norm(P - x, axis=1)) ** 2)))
    return x, rms, it

def TDOA_positioning_algorithm(rstd_s, reference_id, elapsed_s):
    """Terrestrial TDoA: TRP positions from config.gNBPos, UE height from config.UE_HEIGHT_M (default 0)."""
    log.logger_LocAlg.info("Positioning algorithm: TDOA")
    try:
        trp_pos = trp_positions_at(elapsed_s)
        x, rms, iterations = solve_tdoa(rstd_s, reference_id, trp_pos,
                                        constraint=('sphere', 6378137.0))
    except Exception as e:
        log.logger_LocAlg.error(f'Error in TDOA least squares: {e!r}', exc_info=True)
        return {}
    log.logger_LocAlg.info(f"TDOA solution x={x.round(2).tolist()} m, RMS residual {rms:.3f} m, "
                           f"{iterations} iterations")

    formatted_timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    try:
        lat, lon, h = ecef_to_geodetic(x[0], x[1], x[2])
    except Exception as e:
        log.logger_LocAlg.error(f'Error in converting cartesian to gps with error: {e}')
        return {}
    result = {'locationEstimate': {'shape': 'POINT', 'point': {'lat': lat, 'lon': lon}},
              'timestampOfLocationEstimate': formatted_timestamp}
    log.logger_LocAlg.info(f"Result of the estimation: {result}")
    return result

def RTT_positioning_algorithm(rtt_s, elapsed_s):
    """
    Multi-RTT: rtt_s = {gNB index (= dl-PRS-ID): RTT in seconds}, TRP positions at elapsed_s.
    With 3 RTTs the UE is constrained to the Earth sphere; with 4 or more the height is estimated.
    """
    log.logger_LocAlg.info("Positioning algorithm: RTT")
    try:
        trp_pos = trp_positions_at(elapsed_s)
        usable = [k for k in rtt_s if k in trp_pos]
        constraint = ('sphere', EARTH_RADIUS_M) if len(usable) < 4 else None
        x, rms, iterations = solve_rtt(rtt_s, trp_pos, constraint=constraint)
    except Exception as e:
        log.logger_LocAlg.error(f'Error in RTT least squares: {e!r}', exc_info=True)
        return {}
    log.logger_LocAlg.info(f"RTT solution x={x.round(2).tolist()} m, RMS residual {rms:.3f} m, "
                           f"{iterations} iterations, constraint {constraint}")

    formatted_timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    try:
        lat, lon, h = ecef_to_geodetic(x[0], x[1], x[2])
    except Exception as e:
        log.logger_LocAlg.error(f'Error in converting ECEF to geodetic with error: {e}')
        return {}
    log.logger_LocAlg.info(f"RTT solution geodetic: lat {lat:.6f}, lon {lon:.6f}, h {h:.1f} m")
    result = {'locationEstimate': {'shape': 'POINT', 'point': {'lat': lat, 'lon': lon}},
              'timestampOfLocationEstimate': formatted_timestamp}
    log.logger_LocAlg.info(f"Result of the estimation: {result}")
    return result

def ecef_to_geodetic(x, y, z):
    """ECEF (m) -> WGS84 geodetic latitude, longitude (degrees) and ellipsoidal height (m), Bowring's method."""
    a = WGS84_A
    b = a * (1 - WGS84_F)
    e2 = WGS84_F * (2 - WGS84_F)
    ep2 = (a ** 2 - b ** 2) / b ** 2
    p = math.hypot(x, y)
    theta = math.atan2(z * a, p * b)
    lat = math.atan2(z + ep2 * b * math.sin(theta) ** 3, p - e2 * a * math.cos(theta) ** 3)
    lon = math.atan2(y, x)
    h = p * math.cos(lat) + z * math.sin(lat) - a * math.sqrt(1 - e2 * math.sin(lat) ** 2)
    return math.degrees(lat), math.degrees(lon), h
