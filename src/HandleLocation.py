## module for handling of RTT positioning measurements
import math
import custom_log as log
from positiong_algorithm import *
import time
import os
import trp_table

def Extract_and_Save_NRPPa_measurements(List_Meas,method):
    List_Meas_extracted=[]
    log.logger_LocAlg.info(f'Number of measuremtns included in this Measuremtn Response: {len(List_Meas)}')
    match method:
        case 'nr-Multi-RTT':
            log.logger_LocAlg.info("Start handle RTT measurements")
            for i,meas in enumerate(List_Meas):
                log.logger_LocAlg.debug(f'Information RTT measurement number: {i}')
                log.logger_LocAlg.debug(meas['measurementResult'][0]['measuredResultsValue'][1]['rxTxTimeDiff'])
                List_Meas_extracted.append( extract_meas_NRPPa(meas['measurementResult'][0]['measuredResultsValue'][1]['rxTxTimeDiff']))
            log.logger_LocAlg.info(f'The RTT measurements are: {List_Meas_extracted}')
        case 'nr-UL-TDOA':
            log.logger_LocAlg.info("Start handle TDOA measurements")
            for i,meas in enumerate(List_Meas):
                log.logger_LocAlg.debug(f'Information UL-RTOA measurement number: {i}')
                log.logger_LocAlg.debug(meas['measurementResult'][0]['measuredResultsValue'][1]['uLRTOAmeas'])
                List_Meas_extracted.append( extract_meas_NRPPa(meas['measurementResult'][0]['measuredResultsValue'][1]['uLRTOAmeas']))
            log.logger_LocAlg.info(f'The UL-RTOA measurements are: {List_Meas_extracted}')

    return List_Meas_extracted

def _latest_per_trp(measurements):
    """Records from parse_measurement_response() -> {trp_id: latest record}."""
    latest = {}
    for m in measurements:
        latest[m['trp_id']] = m
    return latest


def handle_NRPPa_measurements(measurements, method, lmf_instance):
    """measurements: records {'trp_id', 'quantity', 'value_s', 'sfn', 'slot'} from the gNBs."""
    log.logger_LocAlg.info(f'Number of measurements: {len(measurements)}')
    per_trp = _latest_per_trp(measurements)

    match method:
        case 'nr-UL-TDOA':
            if len(per_trp) < 3:
                log.logger_LocAlg.error(f"UL-TDoA needs measurements from at least 3 TRPs, got {sorted(per_trp)}")
                return {}
            # TRP IDs are numbered 1..N in gNB index order (positioning_config TRPIDs), so the
            # position of TRP k is config.gNBPos[k - 1]; the lowest TRP ID is the reference
            reference = min(per_trp)
            rtoa_diff_s = {trp - 1: m['value_s'] - per_trp[reference]['value_s']
                           for trp, m in per_trp.items() if trp != reference}
            log.logger_LocAlg.info(f'UL-RTOA differences (s), by gNB index: {rtoa_diff_s}')
            try:
                ref = per_trp[reference]
                elapsed_s = measurement_elapsed_s(ref['sfn'], ref['slot'], NRPPA_SLOT_DURATION_S[ref['scs']])
                log.logger_LocAlg.info(f"Measurement time: elapsed {elapsed_s:.3f} s (SFN {ref['sfn']}, slot {ref['slot']})")
                return TDOA_positioning_algorithm(rtoa_diff_s, reference - 1, elapsed_s)
            except Exception as e:
                log.logger_LocAlg.error(f'Error in TDOA positioning algorithm with error: {e!r}', exc_info=True)
                return {}

        case 'nr-Multi-RTT':
            log.logger_LocAlg.info(f"Multi-RTT gNB measurements: "
                                   f"{ {t: (m['quantity'], m['value_s']) for t, m in per_trp.items()} }")
            with lmf_instance.rtt_lock:
                lmf_instance.rtt_measurements['gnb'] = per_trp
                ue_side = lmf_instance.rtt_measurements['ue'] 
                gnb_side = lmf_instance.rtt_measurements['gnb']
            if ue_side is not None:
                result = handle_RTT_measurements(ue_side, gnb_side)
                if isinstance(result, str):
                    log.logger_LocAlg.error(f"Multi-RTT computation failed: {result}")
                    return {}
                return result
            return 'waiting'
        case _:
            log.logger_LocAlg.error(f'Unsupported network-based method {method}')
            return {}

def derive_slot_duration(scs):
    match scs:
        case 'scs15-r16':
            return 0.001
        case 'scs30-r16':
            return 0.0005
        case 'scs60-r16':
            return 0.00025
        case 'scs120-r16':
            return 0.000125
        case _:
            raise ValueError(f'Unsupported SCS {scs}')

NRPPA_SLOT_DURATION_S = {'sCS-15': 1e-3, 'sCS-30': 0.5e-3, 'sCS-60': 0.25e-3, 'sCS-120': 0.125e-3}

def measurement_elapsed_s(sfn, slot, slot_duration_s):
    wc_epoch_zero = float(os.environ.get('WALL_CLOCK_EPOCH_ZERO', '0'))
    if wc_epoch_zero == 0:
        log.logger_LocAlg.error(f'Unsupported WALL_CLOCK_EPOCH_ZERO value')
        raise ValueError(f'Unsupported epoch {wc_epoch_zero}')
    t_cycle = sfn * 0.010 + slot * slot_duration_s
    coarse = time.time() - wc_epoch_zero
    n = round((coarse - t_cycle) / 10.24)
    return t_cycle + n * 10.24

def handle_TDOA_measurements(prs_id_reference, TDOA_List_Meas):
    """RSTDs keyed by dl-PRS-ID (the reference TRP, if reported, is skipped) -> TDoA position."""
    reference_id = prs_id_reference['dl-PRS-ID-r16']
    rstd_s = {}
    sfn = TDOA_List_Meas[0]['nr-TimeStamp-r16']['nr-SFN-r16']
    slot = TDOA_List_Meas[0]['nr-TimeStamp-r16']['nr-Slot-r16'][1]
    scs = TDOA_List_Meas[0]['nr-TimeStamp-r16']['nr-Slot-r16'][0]
    elapsed_s = measurement_elapsed_s(sfn, slot, derive_slot_duration(scs))
    for meas in TDOA_List_Meas:
        prs_id = meas['dl-PRS-ID-r16']
        log.logger_LocAlg.debug(f"TDOA measurement for dl-PRS-ID {prs_id}: {meas['nr-RSTD-r16']}")
        if prs_id != reference_id:
            rstd_s[prs_id] = extract_meas_LPP(meas['nr-RSTD-r16'])
    log.logger_LocAlg.info(f"Measurement time: elapsed {elapsed_s:.3f} s (SFN {sfn}, slot {slot})")
    trp_pos = trp_positions_at(elapsed_s, [reference_id, *rstd_s])
    ue_approx = np.array(config.UE_APPROX_ECEF, dtype=float)
    d_ref = np.linalg.norm(trp_pos[reference_id] - ue_approx)
    for prs_id, reported in rstd_s.items():
        expected = (np.linalg.norm(trp_pos[prs_id] - ue_approx) - d_ref) / 299792458.0
        n_sf = round((expected - reported) / 1e-3)
        rstd_s[prs_id] = reported + n_sf * 1e-3
        log.logger_LocAlg.info(f"dl-PRS-ID {prs_id}: reported {reported * 1e6:.3f} us, expected {expected * 1e6:.3f} us, "
                               f"unfolded {rstd_s[prs_id] * 1e6:.3f} us ({n_sf:+d} subframes)")
    log.logger_LocAlg.info(f"Reference dl-PRS-ID {reference_id}, RSTDs (s): {rstd_s}")

    try:
        estimation_pos = TDOA_positioning_algorithm(rstd_s, reference_id, elapsed_s)
    except Exception as e:
        log.logger_LocAlg.error(f'Error in TDOA positioning algorithm with error: {e!r}', exc_info=True)
        estimation_pos = {}
    if estimation_pos == {}:
        log.logger_LocAlg.error("Error in TDOA positioning algorithm")
        return "error"
    return estimation_pos

def handle_RTT_measurements(UE_Rx_Tx = None, gNB_Rx_Tx = None):
    if UE_Rx_Tx is None:
        log.logger_LocAlg.error("UE_Rx_Tx measurements missing")
        return "error"

    log.logger_LocAlg.info("UE Rx-Tx per TRP: " + ", ".join(
        f"dl-PRS-ID {m['dl-PRS-ID-r16']}: {extract_meas_LPP(m['nr-UE-RxTxTimeDiff-r16']) * 1e6:.3f} µs" for m in UE_Rx_Tx))

    if gNB_Rx_Tx is None:
        log.logger_LocAlg.warning("gNB Rx-Tx measurements missing: Multi-RTT positioning needs them (not implemented yet), no position computed")
        return "incomplete"

    ue_meas = {ue['dl-PRS-ID-r16']: ue for ue in UE_Rx_Tx if ue.get('dl-PRS-ID-r16') is not None}

    trps = trp_table.snapshot()
    RTT_List_Meas = {}

    for entry in trps:
        ue_entry = ue_meas.get(entry.gnb_index)
        gnb_entry = gNB_Rx_Tx.get(entry.trp_id)

        if ue_entry is not None:
            if gnb_entry is not None:
                ue_value = extract_meas_LPP(ue_entry['nr-UE-RxTxTimeDiff-r16'])
                gnb_value = gnb_entry['value_s']
                rtt = ue_value + gnb_value
                ue_ts = ue_entry['nr-TimeStamp-r16']
                ue_scs, ue_slot = ue_ts['nr-Slot-r16']
                ue_t = measurement_elapsed_s(ue_ts['nr-SFN-r16'], ue_slot, derive_slot_duration(ue_scs))
                gnb_t = measurement_elapsed_s(gnb_entry['sfn'], gnb_entry['slot'], NRPPA_SLOT_DURATION_S[gnb_entry['scs']])
                dt = ue_t - gnb_t
                log.logger_LocAlg.info(f"dl-PRS-ID {entry.gnb_index} / TRP {entry.trp_id}: RTT {rtt * 1e9:.1f} ns, "
                                       f"UE-gNB measurement time difference {dt * 1e3:.3f} ms")
                RTT_List_Meas[entry.gnb_index] = {'rtt':rtt, 'time_diff':dt, 'timestamp':gnb_t}
            else:
                log.logger_LocAlg.warning(f"No gNB measurement found for TRP: {entry.trp_id}")
        else:
            log.logger_LocAlg.warning(f"No UE measurement found for gNB index: {entry.gnb_index}")

    log.logger_LocAlg.info(f'The RTT measurements with their time difference are: {RTT_List_Meas}')
    
    if len(RTT_List_Meas) >= 3:
        RTT_Values = {gnb_index: data['rtt'] for gnb_index, data in RTT_List_Meas.items()}
        gnb_times = [data['timestamp'] for data in RTT_List_Meas.values()]
        if gnb_times:
            mean_gnb_time = sum(gnb_times) / len(gnb_times)
        else:
            mean_gnb_time = None
        if mean_gnb_time is not None: 
            estimation_pos= RTT_positioning_algorithm(RTT_Values, mean_gnb_time)
            return  estimation_pos
        else:
            log.logger_LocAlg.error("Error: no timestamp was computed")
            return 'error'
    else:
        log.logger_LocAlg.error(f"Error: not enough RTT measurements, at least 3 are required and {len(RTT_List_Meas)} were found")
        return 'error'

def extract_meas_LPP(meas):
    delta_fmax = 480000
    Nf= 4096
    Tc=1/(delta_fmax*Nf)

    match meas[0]:
        case 'k0-r16':
            factor=1
        case 'k1-r16':
            factor=2
        case 'k2-r16':
            factor=4         
        case 'k3-r16':
            factor=8
        case 'k4-r16':
            factor= 16
        case 'k5-r16':
            factor=32

    max_value= math.ceil(1970049/factor)
    if meas[1]== 0:
        value= -985025  
    elif meas[1]== max_value:
        value= 985025
    else:
        value= ((meas[1]*factor - (985024) )*2-factor)/2 # Tc  

    return value * Tc #sec

def extract_meas_NRPPa(meas):
    delta_fmax = 480000
    Nf= 4096
    Tc=1/(delta_fmax*Nf)

    match meas[0]:
        case 'k0':
            factor=1
        case 'k1':
            factor=2
        case 'k2':
            factor=4         
        case 'k3':
            factor=8
        case 'k4':
            factor= 16
        case 'k5':
            factor=32

    max_value= math.ceil(1970049/factor)
    if meas[1]== 0:
        value= -985025  
    elif meas[1]== max_value:
        value= 985025
    else:
        value= ((meas[1]*factor - (985024) )*2-factor)/2 # Tc  

    return value * Tc #sec
