import numpy as np
from datetime import datetime, timezone
import time
import custom_log as log
import math
import config



SPEED_OF_LIGHT = 299792458.0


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


def TDOA_positioning_algorithm(rstd_s, reference_id):
    """Terrestrial TDoA: TRP positions from config.gNBPos, UE height from config.UE_HEIGHT_M (default 0)."""
    log.logger_LocAlg.info("Positioning algorithm: TDOA")
    trp_pos = trp_positions_from_config(config.gNBPos)
    try:
        x, rms, iterations = solve_tdoa(rstd_s, reference_id, trp_pos,
                                        constraint=('plane', getattr(config, 'UE_HEIGHT_M', 0.0)))
    except Exception as e:
        log.logger_LocAlg.error(f'Error in TDOA least squares: {e!r}', exc_info=True)
        return {}
    log.logger_LocAlg.info(f"TDOA solution x={x.round(2).tolist()} m, RMS residual {rms:.3f} m, "
                           f"{iterations} iterations")

    formatted_timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    try:
        lat, lon = cartesian_to_gps(x[0], x[1], x[2])
    except Exception as e:
        log.logger_LocAlg.error(f'Error in converting cartesian to gps with error: {e}')
        return {}
    result = {'locationEstimate': {'shape': 'POINT', 'point': {'lat': lat, 'lon': lon}},
              'timestampOfLocationEstimate': formatted_timestamp}
    log.logger_LocAlg.info(f"Result of the estimation: {result}")
    return result

def RTT_positioning_algorithm(value):
    log.logger_LocAlg.info("Positioning algorithm: RTT")
    speedofLigth = 299792458

    rtt_dist=[i * speedofLigth for i in value]
    log.logger_LocAlg.debug(f"INPUT are: rtt_dist: {rtt_dist}")
    gNBPos= config.gNBPos
    
    XR2, YR2 = [], []

    for pos in gNBPos:
        XR2.append(pos['x'])
        YR2.append(pos['y'])

    try:
        [x,y] = LS_RTT(XR2,YR2,rtt_dist)
    except Exception as e:
        log.logger_LocAlg.error(f'Error in RTT positioning algorithm with error: {e}')
        return {}
    
    current_datetime = datetime.now(timezone.utc)
    formatted_timestamp = current_datetime.strftime("%Y-%m-%dT%H:%M:%S.%fZ")    
    try:
        lat, lon= cartesian_to_gps(x, y, 0)
    except Exception as e:
        log.logger_LocAlg.error(f'Error in converting cartesian to gps with error: {e}')
        return {}
    result = { 'locationEstimate': {
                            'shape': 'POINT',
                            'point': {
                                        'lat': lat, 
                                        'lon': lon
                                        }
                            }, 
             'timestampOfLocationEstimate': formatted_timestamp
             }
    log.logger_LocAlg.info(f"Result of the estimation: {result}")
    return result


# LEAST SQUARE ALGORITHM BASED ON RTT   
def LS_RTT(XR2, YR2, D2):

    GX, GY = np.meshgrid(np.arange(100, 301, 0.1), np.arange(100, 301, 0.1))
    GPz = np.column_stack((GX.flatten(), GY.flatten()))


    res = []
    res= np.empty((len(GPz),len(XR2)))
    for ii in range(len(XR2)):
        d2 = np.sqrt((XR2[ii] - GPz[:, 0]) ** 2 + (YR2[ii] - GPz[:, 1]) ** 2)
        res[:,ii]= ((d2 - D2[ii]) ** 2)

    res = np.array(res)
    i = np.argmin(np.sum(res, axis=1))
    x = GPz[i]
    return x

# LEAST SQUARE ALGORITHM BASED ON TDOA   
def LS_TDOA(XR1,YR1,D1, XR2, YR2, D2):

    GX, GY = np.meshgrid(np.arange(100, 301, 0.1), np.arange(100, 301, 0.1))
    GPz = np.column_stack((GX.flatten(), GY.flatten()))


    res = []
    res= np.empty((len(GPz),len(XR2)))
    for ii in range(len(XR2)):
        d1= np.sqrt( (XR1- GPz[:,0])**2 + (YR1-GPz[:,1])**2)
        d2 = np.sqrt((XR2[ii] - GPz[:, 0]) ** 2 + (YR2[ii] - GPz[:, 1]) ** 2)

        res[:,ii]= ((d1-d2) - (D1-D2[ii]))**2
        ((d2 - D2[ii]) ** 2)

    res = np.array(res)
    i = np.argmin(np.sum(res, axis=1))
    x = GPz[i]
    return x

def cartesian_to_gps(x, y, z):

    # origin lat and lon are the coordinates of the origin of the cartesian system (0,0,0)
    origin_lat = config.origin_lat 
    origin_lon = config.origin_lon

    earth_radius = 6378137.0 # Earth radius in meters
    lat = origin_lat + (x / earth_radius) * (180 / math.pi)
    lon = origin_lon + (y / earth_radius) * (180 / math.pi) / math.cos(origin_lat * math.pi / 180)
    return lat, lon
