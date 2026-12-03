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


def handle_NRPPa_measurements(measurements, method):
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
                return TDOA_positioning_algorithm(rtoa_diff_s, reference - 1)
            except Exception as e:
                log.logger_LocAlg.error(f'Error in TDOA positioning algorithm with error: {e!r}', exc_info=True)
                return {}

        case 'nr-Multi-RTT':
            log.logger_LocAlg.info(f"Multi-RTT gNB measurements: "
                                   f"{ {t: (m['quantity'], m['value_s']) for t, m in per_trp.items()} }")
            log.logger_LocAlg.error("Multi-RTT needs the UE Rx-Tx (LPP) as well: combination not implemented yet")
            return {}

        case _:
            log.logger_LocAlg.error(f'Unsupported network-based method {method}')
            return {}

def handle_TDOA_measurements(prs_id_reference, TDOA_List_Meas):
    """RSTDs keyed by dl-PRS-ID (the reference TRP, if reported, is skipped) -> TDoA position."""
    reference_id = prs_id_reference['dl-PRS-ID-r16']
    rstd_s = {}
    for meas in TDOA_List_Meas:
        prs_id = meas['dl-PRS-ID-r16']
        log.logger_LocAlg.debug(f"TDOA measurement for dl-PRS-ID {prs_id}: {meas['nr-RSTD-r16']}")
        if prs_id != reference_id:
            rstd_s[prs_id] = extract_meas_LPP(meas['nr-RSTD-r16'])
    log.logger_LocAlg.info(f"Reference dl-PRS-ID {reference_id}, RSTDs (s): {rstd_s}")

    try:
        estimation_pos = TDOA_positioning_algorithm(rstd_s, reference_id)
    except Exception as e:
        log.logger_LocAlg.error(f'Error in TDOA positioning algorithm with error: {e!r}', exc_info=True)
        estimation_pos = {}
    if estimation_pos == {}:
        log.logger_LocAlg.error("Error in TDOA positioning algorithm")
        return "error"
    return estimation_pos

def handle_RTT_measurements(RTT_List_Meas):
    
    RTT_measurements=[0] * len(RTT_List_Meas)

    log.logger_LocAlg.info("Start handle RTT measurements")
    for i,meas in enumerate(RTT_List_Meas):
        log.logger_LocAlg.debug(f'Information RTT measurement number: {i}')
        log.logger_LocAlg.debug(meas['nr-UE-RxTxTimeDiff-r16'])
        RTT_measurements[i] = extract_meas_LPP(meas['nr-UE-RxTxTimeDiff-r16'])     


    log.logger_LocAlg.info(f'The RTT measurements are: {RTT_measurements}')
    estimation_pos= RTT_positioning_algorithm(RTT_measurements)

    # call function algoritm
    return  estimation_pos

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
