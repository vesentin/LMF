import custom_log as log
import config
import re
from prs_config import read_prs_config

# FUNCTIONS FOR GENERATING THE LPP MESSAGES USED BY THE LMF
# GENERATE LPP ABORT MESSAGE
def generate_lpp_abort(type):
    # Type = undefined
    Abort= ("c1", ( "abort", { "criticalExtensions": ( "c1", ("abort-r9", {'commonIEsAbort': {'abortCause': type}}))}))
    return Abort

# GENERATE LPP ERROR MESSAGE
def generate_lpp_error(type):
    Error= ("c1", ( "error", ("error-r9", {'commonIEsError': {'errorCause': type}} )))
    return Error

REQUEST_METHOD = {
     'nr-Multi-RTT': 'nr-Multi-RTT-RequestCapabilities-r16',
     'nr-DL-TDOA': 'nr-DL-TDOA-RequestCapabilities-r16',
}

def _prs_resources_capability(band):
    return {
        'maxNrOfDL-PRS-ResourceSetPerTrpPerFrequencyLayer-r16': 1,
        'maxNrOfTRP-AcrossFreqs-r16': 'n4',
        'maxNrOfPosLayer-r16': 1,
        'dl-PRS-ResourcesCapabilityBandList-r16': [{
            'freqBandIndicatorNR-r16': band,
            'maxNrOfDL-PRS-ResourcesPerResourceSet-r16': 'n8',
            'maxNrOfDL-PRS-ResourcesPerPositioningFrequencylayer-r16': 'n24',
        }],
        'dl-PRS-ResourcesBandCombinationList-r16': [{
            'bandList-r16': [band],
            'maxNrOfDL-PRS-ResourcesAcrossAllFL-TRP-ResourceSet-r16': ('fr1-Only-r16', 'n24'),
        }]
           }

def _prs_qcl_processing_capability(band):
    return {
        'dl-PRS-QCL-ProcessingCapabilityBandList-r16':
            [{
                'freqBandIndicatorNR-r16': band,
            }]
    }

def _prs_processing_capability(band, bandwidth):
    return {
        'prs-ProcessingCapabilityBandList-r16':
            [{
                 'freqBandIndicatorNR-r16': band,
                 'supportedBandwidthPRS-r16': ('fr1', bandwidth),
                 'dl-PRS-BufferType-r16': 'type1',
                 'durationOfPRS-Processing-r16': {'durationOfPRS-ProcessingSymbols-r16': 'n4', 'durationOfPRS-ProcessingSymbolsInEveryTms-r16': 'n8'},
                 'maxNumOfDL-PRS-ResProcessedPerSlot-r16': {}
            }],
        'maxSupportedFreqLayers-r16':1
    }

def _multi_rtt_capabilities(band, bandwidth):
    return {
        'nr-Multi-RTT-PRS-Capability-r16': _prs_resources_capability(band),
        'nr-Multi-RTT-MeasurementCapability-r16': {},
        'nr-DL-PRS-QCL-ProcessingCapability-r16': _prs_qcl_processing_capability(band),
        'nr-DL-PRS-ProcessingCapability-r16': _prs_processing_capability(band, bandwidth),
        'nr-UL-SRS-Capability-r16': {
            'srs-CapabilityBandList-r16': [{'freqBandIndicatorNR-r16': band}]
        }
    }


POSITIONING_MODES = {
    'standalone': (4,3),
    'ue-based': (2,3),
    'ue-assisted': (1,3),
}

def _dl_tdoa_capabilities(band, bandwidth, mode='ue-assisted'):
    pos_mode = POSITIONING_MODES[mode]
    return {
        'nr-DL-TDOA-Mode-r16': {
            'posModes': pos_mode,
        },
        'nr-DL-TDOA-PRS-Capability-r16': _prs_resources_capability(band),
        'nr-DL-TDOA-MeasurementCapability-r16': {
            'dl-RSTD-MeasurementPerPairOfTRP-FR1-r16':1,
            'dl-RSTD-MeasurementPerPairOfTRP-FR2-r16':1,
        },
        'nr-DL-PRS-QCL-ProcessingCapability-r16': _prs_qcl_processing_capability(band),
        'nr-DL-PRS-ProcessingCapability-r16': _prs_processing_capability(band, bandwidth)
    }

def generate_lpp_provide_capabilities(methods, band, bandwidth, mode='ue-assisted'):

    ies={}
    for item in methods:
        if item=='nr-Multi-RTT-ProvideCapabilities-r16':
            ies[item]= _multi_rtt_capabilities(band, bandwidth)
        elif item=='nr-DL-TDOA-ProvideCapabilities-r16':
            ies[item]= _dl_tdoa_capabilities(band, bandwidth, mode)
        else:
            log.logger_LPP.error(f"Unsupported method in generate_lpp_provide_capabilities: {item}")
            return generate_lpp_error("incorrectDataValue")

    return ("c1", ("provideCapabilities", {"criticalExtensions": ("c1", ("provideCapabilities-r9", ies))}))

# GENERATE LPP REQUEST CAPABILITIES FROM THE METHODS
def generate_lpp_request_capabilities(methods):

    RequestCabailities= ("c1", ( "requestCapabilities", { "criticalExtensions": ( "c1", ("requestCapabilities-r9", {}))}))
    checkMethods=['a-gnss-RequestCapabilities','otdoa-RequestCapabilities','ecid-RequestCapabilities','epdu-RequestCapabilities','sensor-RequestCapabilities-r13', 'tbs-RequestCapabilities-r13','wlan-RequestCapabilities-r13','bt-RequestCapabilities-r13','nr-ECID-RequestCapabilities-r16','nr-Multi-RTT-RequestCapabilities-r16','nr-DL-AoD-RequestCapabilities-r16','nr-DL-TDOA-RequestCapabilities-r16','nr-UL-RequestCapabilities-r16']

    commonIE= {'commonIEsRequestCapabilities': {'lpp-message-segmentation-req-r14': (0,2)}}
    RequestCabailities[1][1]['criticalExtensions'][1][1].update(commonIE)
    for item in methods:
        if item in checkMethods:

            if item=='a-gnss-RequestCapabilities':
                new_dict ={item: {'gnss-SupportListReq': True,'assistanceDataSupportListReq':False,'locationVelocityTypesReq':False}}
            else:
                new_dict = {item : {}}
            RequestCabailities[1][1]['criticalExtensions'][1][1].update(new_dict)
        else:    
            log.logger_LPP.error(f"Error during the generating of the request capabilities message - {item}")
            return 'ERROR'
    return RequestCabailities

# GENERATE LPP PROVIDE ASSISTANCE DATA FROM THE METHOD USED
# For the moment the assistance data response is fixed and Multi-RTT and TDOA are supported
# TODO fix the response based on the method and the capabilities of the networks
def _prs_bandwidth(num_rb):
    if num_rb < 24 or num_rb > 272 or (num_rb - 24) % 4 != 0:
        raise ValueError(
            f"PRS NumRB {num_rb} is not representable by "
            "LPP dl-PRS-ResourceBandwidth-r16"
        )

    return (num_rb - 20) // 4

def _prs_comb_size(comb_size):
    return {
        2: 'n2',
        4: 'n4',
        6: 'n6',
        12: 'n12'
    }[comb_size]


def _prs_num_symbols(num_symbols):
    return {
        2: 'n2',
        4: 'n4',
        6: 'n6',
        12: 'n12'
    }[num_symbols]


def _prs_repetition(repetition):
    return {
        2: 'n2',
        4: 'n4',
        6: 'n6',
        8: 'n8',
        16: 'n16',
        32: 'n32'
    }.get(repetition)

def _prs_scs_name(scs):
    return {
        0: 'kHz15',
        1: 'kHz30',
        2: 'kHz60',
        3: 'kHz120'
    }[scs]

def _prs_time_gap(time_gap):
    return {
        1: 'n1',
        2: 'n2',
        4: 'n4',
        8: 'n8',
        16: 'n16',
        32: 'n32'
    }[time_gap]

#unused --------------------------------
def _prs_muting_repetition(repetition):
    return {
        1: 'n1',
        2: 'n2',
        4: 'n4',
        8: 'n8'
    }[repetition]
#---------------------------------------

def read_gnb_cell_info(path):
    """
    Extract PhysCellID, ARFCN (dl_absoluteFrequencyPointA), SCS
    (dl_subcarrierSpacing), and cell identity (PLMN, NR cell identity,
    tracking area code) directly from OAI gNB .conf file -- avoids
    duplicating these into the separate UE-facing prs.conf.

    Comments (#, //, /* */) are stripped before scanning, so a commented-out
    line cannot be mistaken for the real value.

    nr_cell_identity defaults to 0 with a warning if nr_cellid is absent
    """
    with open(path) as f:
        text = f.read()
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    text = re.sub(r'(?m)(^|\s)(#|//).*$', r'\1', text)

    _NO_DEFAULT = object()

    def find_int(key, default=_NO_DEFAULT):
        m = re.search(rf"\b{key}\s*=\s*(0[xX][0-9a-fA-F]+|-?\d+)[lL]?\s*[;,]", text)
        if not m:
            if default is _NO_DEFAULT:
                raise ValueError(f"{key} not found in {path}")
            import warnings
            warnings.warn(f"{key} not found in {path}; using {default}")
            return default
        s = m.group(1)
        return int(s, 16) if s.lower().startswith('0x') else int(s)

    m = re.search(r'\bplmn_list\s*=', text)
    if not m:
        raise ValueError(f"plmn_list not found in {path}")
    chunk = text[m.end():m.end() + 600]
    mcc_m = re.search(r'\bmcc\s*=\s*(\d+)', chunk)
    mnc_m = re.search(r'\bmnc\s*=\s*(\d+)', chunk)
    mnc_len_m = re.search(r'\bmnc_length\s*=\s*(\d+)', chunk)
    if not (mcc_m and mnc_m):
        raise ValueError(f"mcc/mnc not found in plmn_list of {path}")
    mcc = mcc_m.group(1).zfill(3)
    mnc = mnc_m.group(1).zfill(int(mnc_len_m.group(1)) if mnc_len_m else 2)

    return {
        'PhysCellID': find_int('physCellId'),
        'ARFCN': find_int('dl_absoluteFrequencyPointA'),
        'SCS': find_int('dl_subcarrierSpacing'),
        'mcc': mcc,
        'mnc': mnc,
        'nr_cell_identity': find_int('nr_cellid', default=0),
        'tracking_area_code': find_int('tracking_area_code'),
        'gnb_id': find_int('gNB_ID'),
        'SSB_ARFCN': find_int('absoluteFrequencySSB'),
        'dl_frequency_band': find_int('dl_frequencyBand', default=None),
        'dl_carrier_bandwidth': find_int('dl_carrierBandwidth', default=None)
    }

FR1_BANDWIDTH_CLASSES = [
    (5, 'mhz5'),
    (10, 'mhz10'),
    (20, 'mhz20'),
    (40, 'mhz40'),
    (50, 'mhz50'),
    (80, 'mhz80'),
    (100, 'mhz100'),
]

def _channel_bandwidth_class(n_prbs, numerology):

    scs = 15*(2**numerology)
    occupied_bandwidth_mhz = (n_prbs * 12 * scs)/1000
    for bandwidth_mhz, asn1_class in FR1_BANDWIDTH_CLASSES:
       if occupied_bandwidth_mhz <= bandwidth_mhz:
           return asn1_class
    raise ValueError(f"No supported FR1 channel bandwidth found for {occupied_bandwidth_mhz} MHz")

def neighbouring_gnb_indices(serving_gnb_conf):
    """
    Given the conf of the gNB a UE is camped on, returns the indices into
    config.GNB_CONF_PATHS of every OTHER gNB -- the "neighbour" set to hand
    to generate_lpp_provide_assistance_data() so the LMF reports serving-area
    TRPs instead of unconditionally reporting every configured TRP.

    Matched by PLMN + NR cell identity.
    """
    serving = read_gnb_cell_info(serving_gnb_conf)
    key = (serving['mcc'], serving['mnc'], serving['nr_cell_identity'])
    indices = []
    for i, path in enumerate(config.GNB_CONF_PATHS):
        cell = read_gnb_cell_info(path)
        if (cell['mcc'], cell['mnc'], cell['nr_cell_identity']) != key:
            indices.append(i)
    if not indices:
        import warnings
        warnings.warn(
            f"neighbouring_gnb_indices: no gNB in GNB_CONF_PATHS differs from "
            f"{serving_gnb_conf}'s cell -- returning the full list")
        return list(range(len(config.GNB_CONF_PATHS)))
    return indices

def neighbouring_gnb_indices_by_pci(phys_cell_id):
    """
    Given a UE-reported PhysCellID (NR-DL-TDOA-RequestAssistanceData-r16's
    nr-PhysCellID-r16 -- the only serving-cell field this standard request
    message carries), returns the indices into config.GNB_CONF_PATHS of every
    OTHER gNB.

    PCI-only matching is what the standard request actually gives us, so it's
    used when it's unambiguous. If more than one entry in GNB_CONF_PATHS shares
    this PCI,PCI alone can't tell them apart, so this falls back to matching by PLMN +
    NR cell identity instead, via neighbouring_gnb_indices(), using whichever
    conf among the PCI-matches has the lowest index as the assumed serving one.
    """
    matches = [i for i, p in enumerate(config.GNB_CONF_PATHS)
               if read_gnb_cell_info(p)['PhysCellID'] == phys_cell_id]

    if len(matches) == 0:
        import warnings
        warnings.warn(
            f"neighbouring_gnb_indices_by_pci: no gNB in GNB_CONF_PATHS has "
            f"PhysCellID {phys_cell_id} -- returning the full list")
        return list(range(len(config.GNB_CONF_PATHS)))

    if len(matches) == 1:
        return [i for i in range(len(config.GNB_CONF_PATHS)) if i != matches[0]]

    import warnings
    warnings.warn(
        f"neighbouring_gnb_indices_by_pci: PhysCellID {phys_cell_id} is not "
        f"unique across GNB_CONF_PATHS (indices {matches}) -- PCI alone can't "
        f"identify the serving cell; falling back to PLMN+NCI matching using "
        f"index {matches[0]}")
    return neighbouring_gnb_indices(config.GNB_CONF_PATHS[matches[0]])

def _effective_prs_bandwidth_rb(configured_num_rb):
    """
    dl-PRS-ResourceBandwidth-r16 can only represent PRB counts of the form
    24, 28, 32, ..., 272 (steps of 4 from 24). If the configured NumRB
    doesn't fall on this grid (e.g. 106, a valid PHY carrier size with no
    valid LPP encoding), round DOWN to the nearest valid value -- staying
    within the configured/real carrier rather than exceeding it.
    """
    if configured_num_rb < 24:
        raise ValueError(
            f"Configured NumRB {configured_num_rb} is below the minimum "
            "LPP-representable PRS bandwidth (24 PRBs)"
        )

    effective = configured_num_rb - ((configured_num_rb - 24) % 4)

    if effective != configured_num_rb:
        log.logger_LPP.warning(
            f"Configured NumRB {configured_num_rb} has no valid "
            f"dl-PRS-ResourceBandwidth-r16 encoding; using {effective} PRBs "
            f"instead (nearest valid value not exceeding the configured carrier)"
        )

    return effective

def _prs_comb_and_re_offset(comb_size, re_offset):
    """
    LPP combines CombSize and REOffset into one CHOICE.
    """
    return (
        f'n{comb_size}-r16',
        re_offset
    )


def _build_prs_resource(cfg, resource_id, phys_cell_id):
    return {
        'nr-DL-PRS-ResourceID-r16': resource_id,
        'dl-PRS-SequenceID-r16': cfg['NPRS_ID'][resource_id],
        'dl-PRS-CombSizeN-AndReOffset-r16':
            _prs_comb_and_re_offset(
                cfg['CombSize'],
                cfg['REOffset'][resource_id]
            ),
        'dl-PRS-ResourceSlotOffset-r16':
            cfg['PRSResourceOffset'][resource_id],
        'dl-PRS-ResourceSymbolOffset-r16':
            cfg['SymbolStart'][resource_id],

        #QLC info: mirrors OAI's own gNB-side create_qlc() (lpp_prs.c), which
        #QLCs each PRS resource with the cell's first active SSB. Both current tests (band-78, NTN)
        #use bitmap = 1, so ssb_index = 0 is correct for these deployments; would need to change
        #if a config ever activates a different SSB pattern.

        'dl-PRS-QCL-Info-r16': (
            'ssb-r16',
            {
                'pci-r16': phys_cell_id,
                'ssb-Index-r16': 0,
                'rs-Type-r16': 'typeD'
            }
        )
    }


def _prs_periodicity(period, offset, scs=0):
    if offset >= period:
        raise ValueError(
            f"PRS resource-set offset {offset} must be smaller than period {period}"
        )

    periods = {
        0: {4, 5, 8, 10, 16, 20, 32, 40, 64, 80, 160, 320, 640,
            1280, 2560, 5120, 10240},

        1: {8, 10, 16, 20, 32, 40, 64, 80, 128, 160, 320, 640,
            1280, 2560, 5120, 10240, 20480},

        2: {16, 20, 32, 40, 64, 80, 128, 160, 256, 320, 640,
            1280, 2560, 5120, 10240, 20480, 40960},

        3: {32, 40, 64, 80, 128, 160, 256, 320, 512, 640, 1280,
            2560, 5120, 10240, 20480, 40960},
    }

    scs_names = {
        0: 'scs15-r16',
        1: 'scs30-r16',
        2: 'scs60-r16',
        3: 'scs120-r16',
    }

    if scs not in periods:
        raise ValueError(f"Unsupported PRS SCS value: {scs}")

    if period not in periods[scs]:
        raise ValueError(
            f"PRS period {period} is invalid for SCS value {scs}"
        )

    return (scs_names[scs], (f'n{period}-r16', offset))

def _build_prs_resource_set(cfg, resource_set_id=4, scs=0, phys_cell_id=None):
    """
    Build one LPP NR-DL-PRS ResourceSet from one OAI PRS configuration.
    scs is not read from a config file yet, so must be changed manually
    """

    period = cfg['PRSResourceSetPeriod'][0]
    offset = cfg['PRSResourceSetPeriod'][1]

    resource_set = {
        'nr-DL-PRS-ResourceSetID-r16': resource_set_id,

        'dl-PRS-Periodicity-and-ResourceSetSlotOffset-r16':
            _prs_periodicity(period, offset, scs),

        'dl-PRS-NumSymbols-r16':
            _prs_num_symbols(cfg['NumPRSSymbols'][0]),

        'dl-PRS-ResourcePower-r16': 33,

        'dl-PRS-ResourceList-r16': [
            _build_prs_resource(cfg, i, phys_cell_id)
            for i in range(cfg['NumPRSResources'])
        ]
    }

    repetition = cfg['PRSResourceRepetition']
    if repetition != 1:
        resource_set['dl-PRS-ResourceRepetitionFactor-r16'] = \
            _prs_repetition(repetition)

    time_gap = cfg['PRSResourceTimeGap']
    if time_gap != 1:
        resource_set['dl-PRS-ResourceTimeGap-r16'] = \
            _prs_time_gap(time_gap)

    return resource_set

def _enum_number(name, prefix):
    """Numeric value of an ASN.1 enumeration name as decoded by pycrate, e.g. ('n20', 'n') -> 20."""
    if not name.startswith(prefix):
        raise ValueError(f"unexpected enumeration value {name!r} (expected prefix {prefix!r})")
    return int(name[len(prefix):])


def prs_cfg_from_nrppa(prs):
    """
    Convert a PRS configuration reported over NRPPa (TS 38.455 PRSConfiguration, as decoded by
    pycrate) into the format of read_prs_config(), so the LPP builders can use either source.
    Only the first PRS resource set is used.
    'PointA', 'StartPRB' and 'SCS' are frequency-layer values not present in prs.conf.
    """
    s = prs['pRSResourceSet-List'][0]
    resources = s['pRSResource-List']
    num_symbols = _enum_number(s['resourceNumberofSymbols'], 'n')
    return {
        'NumPRSResources': len(resources),
        'PRSResourceSetPeriod': [_enum_number(s['resourceSetPeriodicity'], 'n'), s['resourceSetSlotOffset']],
        'NumPRSSymbols': [num_symbols] * len(resources),
        'PRSResourceRepetition': _enum_number(s['resourceRepetitionFactor'], 'rf'),
        'PRSResourceTimeGap': _enum_number(s['resourceTimeGap'], 'tg'),
        'NumRB': s['pRSbandwidth'] * 4 + 20,   # inverse of _prs_bandwidth(): 1 -> 24 PRBs
        'RBOffset': s['startPRB'],
        'CombSize': _enum_number(s['combSize'], 'n'),
        'NPRS_ID': [r['sequenceID'] for r in resources],
        'REOffset': [r['rEOffset'] for r in resources],
        'PRSResourceOffset': [r['resourceSlotOffset'] for r in resources],
        'SymbolStart': [r['resourceSymbolOffset'] for r in resources],
        'PointA': s['pointA'],
        'StartPRB': s['startPRB'],
        'SCS': s['subcarrierSpacing'],
    }

def _build_dl_prs_assistance_data(label, serving_pci=None, trp_entries=None):
    """
    Build the DL-PRS assistance data shared by DL-TDoA and Multi-RTT: in TS 37.355 both
    NR-DL-TDOA-ProvideAssistanceData-r16 and NR-Multi-RTT-ProvideAssistanceData-r16 carry
    nr-DL-PRS-AssistanceData-r16 and nr-SelectedDL-PRS-IndexList-r16, since in both methods
    the UE measures the same PRS. 'label' only names the method in the logs.
    """
    prs_configs = read_prs_config()

    reference_id = next(iter(prs_configs))
    if serving_pci is not None:
        for i in prs_configs:
            if read_gnb_cell_info(config.GNB_CONF_PATHS[i])['PhysCellID'] == serving_pci:
                reference_id = i
                break
    log.logger_LPP.info(f"{label} assistance data: reference TRP = gNB index {reference_id}")
    assistance_data_per_freq = []
    used_cfgs = []
    ssb_configs = []  # one SSB configuration per reported TRP, the UE does not use this
    for trp_index, cfg in prs_configs.items():
        cell_info = read_gnb_cell_info(config.GNB_CONF_PATHS[trp_index])
        entry = (trp_entries or {}).get(trp_index)

        # PCI and cell global identity: reported by the gNB over NRPPa if available, else gNB .conf
        if entry and entry.pci is not None and entry.nr_cell_id is not None:
            pci, mcc, mnc, nci, source = entry.pci, entry.mcc, entry.mnc, entry.nr_cell_id, "TRP table"
        else:
            pci, mcc, mnc, nci, source = (cell_info['PhysCellID'], cell_info['mcc'], cell_info['mnc'],
                                          cell_info['nr_cell_identity'], ".conf")

        # PRS configuration: reported by the gNB over NRPPa if available, else prs.conf
        if entry and entry.prs:
            cfg, prs_source = prs_cfg_from_nrppa(entry.prs), "TRP table"
        else:
            prs_source = "prs.conf"
        used_cfgs.append(cfg)
        ssb_configs.append({
            'nr-PhysCellID-r16': pci,
            'nr-ARFCN-r16': cell_info['SSB_ARFCN'],   
            'ss-PBCH-BlockPower-r16': -25,
            'halfFrameIndex-r16': 1,
            'ssb-periodicity-r16': 'ms20',
            'ssb-PositionsInBurst-r16': ('mediumBitmap-r16', (1, 8)),
            'ssb-SubcarrierSpacing-r16': _prs_scs_name(cell_info['SCS']),
            'sfn-SSB-Offset-r16': 0
        })

        log.logger_LPP.info(f"{label} assistance data: gNB index {trp_index}, PCI {pci}, "
                            f"cell {nci} (source: {source}), PRS (source: {prs_source})")
        resource_set = _build_prs_resource_set(cfg, resource_set_id=4, scs=cell_info['SCS'],
                                               phys_cell_id=pci)
        assistance_data_per_freq.append({
            'dl-PRS-ID-r16': trp_index,
            'nr-PhysCellID-r16': pci,
            'nr-CellGlobalID-r16': {
                'mcc-r15': [int(d) for d in mcc],
                'mnc-r15': [int(d) for d in mnc],
                'nr-cellidentity-r15': (nci, 36)
            },
            'nr-ARFCN-r16': cell_info['SSB_ARFCN'],
            'nr-DL-PRS-SFN0-Offset-r16': {'sfn-Offset-r16': 0, 'integerSubframeOffset-r16': 0},
            'nr-DL-PRS-ExpectedRSTD-r16': 4,
            'nr-DL-PRS-ExpectedRSTD-Uncertainty-r16': 55,
            'nr-DL-PRS-Info-r16': {'nr-DL-PRS-ResourceSetList-r16': [resource_set]},
            'prs-OnlyTP-r16': 'true'
        })

    first_cfg = used_cfgs[0]
    effective_num_rb = _effective_prs_bandwidth_rb(first_cfg['NumRB'])
    return {
        'nr-DL-PRS-AssistanceData-r16': {
            'nr-DL-PRS-ReferenceInfo-r16': {
                'dl-PRS-ID-r16': reference_id,
                'nr-DL-PRS-ResourceID-List-r16': [0]
            },
            'nr-DL-PRS-AssistanceDataList-r16': [
                {
                    'nr-DL-PRS-PositioningFrequencyLayer-r16': {
                        'dl-PRS-SubcarrierSpacing-r16': first_cfg.get('SCS', 'kHz15'),
                        'dl-PRS-ResourceBandwidth-r16': _prs_bandwidth(effective_num_rb),
                        'dl-PRS-StartPRB-r16': first_cfg.get('StartPRB', 0),
                        'dl-PRS-PointA-r16': first_cfg.get('PointA', cell_info['ARFCN']),
                        'dl-PRS-CombSizeN-r16': _prs_comb_size(first_cfg['CombSize']),
                        'dl-PRS-CyclicPrefix-r16': 'normal'
                    },
                    'nr-DL-PRS-AssistanceDataPerFreq-r16': assistance_data_per_freq
                }
            ],
            'nr-SSB-Config-r16': ssb_configs
        },
        'nr-SelectedDL-PRS-IndexList-r16': [
            {
                'nr-SelectedDL-PRS-FrequencyLayerIndex-r16': 1,
                'nr-SelectedDL-PRS-IndexListPerFreq-r16': [
                    {
                        'nr-SelectedTRP-Index-r16': trp_index + 1,
                        'dl-SelectedPRS-ResourceSetIndexList-r16': [
                            {
                                'nr-DL-SelectedPRS-ResourceSetIndex-r16': 1,
                                'dl-SelectedPRS-ResourceIndexList-r16': [
                                    {'nr-DL-SelectedPRS-ResourceIdIndex-r16': 1}
                                ]
                            }
                        ]
                    }
                    for trp_index in prs_configs
                ]
            }
        ]
    }


# Provide Assistance Data field for each method; the content is the same DL-PRS assistance data
_PROVIDE_ASSISTANCE_FIELD = {
    'nr-DL-TDOA-RequestAssistanceData-r16': ('nr-DL-TDOA-ProvideAssistanceData-r16', 'DL-TDoA'),
    'nr-Multi-RTT-RequestAssistanceData-r16': ('nr-Multi-RTT-ProvideAssistanceData-r16', 'Multi-RTT'),
}

def generate_lpp_provide_assistance_data(method, serving_gnb_conf=None, serving_pci=None, trp_entries=None):
    if method not in _PROVIDE_ASSISTANCE_FIELD:
        log.logger_LPP.error(f"Unsupported method in generate_lpp_provide_assistance_data: {method}")
        return generate_lpp_error("incorrectDataValue")

    field, label = _PROVIDE_ASSISTANCE_FIELD[method]
    assistance = _build_dl_prs_assistance_data(label, serving_pci, trp_entries)
    return (
        "c1",
        (
            "provideAssistanceData",
            {"criticalExtensions": ("c1", ("provideAssistanceData-r9", {field: assistance}))}
        )
    )

# GENERATE LPP REQUEST ASSISTANCE DATA FROM THE METHOD USED
# Counterpart to generate_lpp_provide_assistance_data(): this is the UE/SUPL-client
# -> LMF direction (asking for assistance data), not the LMF -> UE response.
# Per RequestAssistanceData-r9-IEs, every field is OPTIONAL, so a minimal,
# spec-compliant request can omit almost everything and still be valid.
AD_TYPE = {
    'nr-DL-TDOA-RequestAssistanceData-r16': (3, 2),
    'nr-Multi-RTT-RequestAssistanceData-r16': (2, 2),
}


def generate_lpp_request_assistance_data(method, phys_cell_id=None):
    if method not in AD_TYPE:
        log.logger_LPP.error(f"Unsupported method in generate_lpp_request_assistance_data: {method}")
        return generate_lpp_error("incorrectDataValue")

    bits = AD_TYPE[method]
    method_request = {'nr-AdType-r16': bits}
    if phys_cell_id is not None:
        method_request['nr-PhysCellID-r16'] = phys_cell_id

    RequestIEs = {method: method_request}

    RequestLPP_Message_body = (
        "c1",
        (
            "requestAssistanceData",
            {
                "criticalExtensions": (
                    "c1",
                    ("requestAssistanceData-r9", RequestIEs)
                )
            }
        )
    )
    return RequestLPP_Message_body

# GENERATE LPP REQUEST LOCATION INFORMATION BASED ON METHOD, MODE
def generate_lpp_request_location_request(method,mode,configuration):
    

    QoS= configuration['QoS']

    LocationIEs={}
    match mode:
        case 'UE-Based':
            LocationIEs.update({'commonIEsRequestLocationInformation': {'locationInformationType': 'locationEstimateRequired'},})
        case 'UE-Assisted':
            LocationIEs.update({'commonIEsRequestLocationInformation': {'locationInformationType': 'locationMeasurementsRequired',
                                                                        'triggeredReporting': {'cellChange': True, 'reportingDuration': 0},
                                                                        'segmentationInfo-r14': 'noMoreMessages',
                                                                        'qos': QoS,
                                                                        'environment': 'mixedArea',
                                                                        'messageSizeLimitNB-r14': {'measurementLimit-r14':100},
                                                                        'targetIntegrityRisk-r17': 12,
                                                                        'scheduledLocationTime-r17': {
                                                                            'networkTime-r17': ('nrTime-r17', {
                                                                                'nr-PhysCellID-r17'	:	500,
                                                                                'nr-ARFCN-r17'		:	632628,
                                                                                'nr-CellGlobalID-r17':	{
                                                                                    'mcc-r15': [int(config.mcc[0]), int(config.mcc[1]), int(config.mcc[2])],
                                                                                    'mnc-r15': [int(config.mnc[0]), int(config.mnc[1])],
                                                                                    'nr-cellidentity-r15': (5,36) 
                                                                                                          },
                                                                                'nr-SFN-r17'		:	1,
                                                                                'nr-Slot-r17': ('scs30-r17',1)})
                                                                                }
                                                                                }
                                })
        case 'Standalone':
            LocationIEs.update({'commonIEsRequestLocationInformation': {'locationInformationType': 'locationEstimateRequired',
                                                                        'qos': QoS,
                                                                        'segmentationInfo-r14': 'noMoreMessages',
                                                                        'locationCoordinateTypes': {
                                                                                'ellipsoidPoint': True,
                                                                                'ellipsoidPointWithUncertaintyCircle': True,
                                                                                'ellipsoidPointWithUncertaintyEllipse': True,
                                                                                'polygon': False,
                                                                                'ellipsoidPointWithAltitude': True,
                                                                                'ellipsoidPointWithAltitudeAndUncertaintyEllipsoid': True,
                                                                                'ellipsoidArc': False
                                                                        },
                                                                        "velocityTypes" : {
                                                                                'horizontalVelocity': True,
                                                                                'horizontalWithVerticalVelocity': True,
                                                                                'horizontalVelocityWithUncertainty': True,
                                                                                'horizontalWithVerticalVelocityAndUncertainty': True
                                                                        }
                                                                        }})

    match method:
        case 'a-gnss':
            Val={
                'gnss-Methods': {'gnss-ids': (1,16)}, # GPS requested
                'fineTimeAssistanceMeasReq' : False,
                'adrMeasReq': False,
                'multiFreqMeasReq': False,
                'assistanceAvailability':False }
            LocationIEs.update({'a-gnss-RequestLocationInformation': {'gnss-PositioningInstructions': Val}})
        case 'otdoa':
            LocationIEs.update({'otdoa-RequestLocationInformation': {'assistanceAvailability': False}}) 
        case 'ecid':
            LocationIEs.update({'ecid-RequestLocationInformation': {'requestedMeasurements': (1,4)}})
        case 'sensor':
            log.logger_LocAlg.error(f' NOT SUPPORTED {method} METHOD')
            ResponseLPP_Message_body= generate_lpp_error("incorrectDataValue")
        case 'tbs':
            log.logger_LocAlg.error(f' NOT SUPPORTED {method} METHOD')
            ResponseLPP_Message_body= generate_lpp_error("incorrectDataValue")
        case 'wlan':
            log.logger_LPP.error(f' NOT SUPPORTED {method} METHOD')
            ResponseLPP_Message_body= generate_lpp_error("incorrectDataValue")
        case 'bt':
            log.logger_LPP.error(f' NOT SUPPORTED {method} METHOD')
            ResponseLPP_Message_body= generate_lpp_error("incorrectDataValue")
        case 'nr-ECID':
            LocationIEs.update({'nr-ECID-RequestLocationInformation-r16': {'requestedMeasurements-r16': (1,8)}})
        case 'nr-Multi-RTT':
            LocationIEs.update({'nr-Multi-RTT-RequestLocationInformation-r16': {   
                                                        'nr-UE-RxTxTimeDiffMeasurementInfoRequest-r16': 'true',
                                                        'nr-RequestedMeasurements-r16': (1,8),
                                                        'nr-AssistanceAvailability-r16': True,
                                                        'nr-Multi-RTT-ReportConfig-r16':  {'maxDL-PRS-RxTxTimeDiffMeasPerTRP-r16': 1,'timingReportingGranularityFactor-r16':1}}})                                            
        case 'nr-DL-AoD':
            log.logger_LPP.error(f' NOT SUPPORTED {method} METHOD')
            ResponseLPP_Message_body= generate_lpp_error("incorrectDataValue")
        case 'nr-DL-TDOA':      
            LocationIEs.update({ 'nr-DL-TDOA-RequestLocationInformation-r16': {
                'nr-DL-PRS-RstdMeasurementInfoRequest-r16': 'true',
                'nr-RequestedMeasurements-r16': (0,8),
                'nr-AssistanceAvailability-r16': False
                    }
                    })
        case _:
            log.logger_LPP.error('INTERNAL ERROR Methods non valid ')
            ResponseLPP_Message_body= generate_lpp_error("incorrectDataValue")



    RequestLocationInformation= ("c1", ( "requestLocationInformation", { "criticalExtensions": ( "c1", ("requestLocationInformation-r9", LocationIEs  ))}))
    ResponseLPP_Message_body = RequestLocationInformation
    return ResponseLPP_Message_body    


# FUNCTION TO GENERATE THE WHOLE LPP MESSAGE FROM THE MAIN VALUE
def generate_LPP_MESSAGE(transaction_number, end_transaction, sequence_number, lpp_message_body=None, initiator='locationServer'):
    if lpp_message_body==None:
        lpp_msg = {
            "transactionID": {
                "initiator": initiator,
                "transactionNumber": transaction_number % 255 
            },
            'acknowledgement':{'ackRequested':True},
            "endTransaction": end_transaction,
            "sequenceNumber": sequence_number  % 255 
        }
    else:
        lpp_msg = {
            "transactionID": {
                "initiator": initiator,
                "transactionNumber": transaction_number % 255 
            },
            'acknowledgement':{'ackRequested':True},
            "endTransaction": end_transaction,
            "sequenceNumber": sequence_number  % 255 ,
            "lpp-MessageBody": lpp_message_body
        }
    return lpp_msg

# FUNCTION TO GENERATE THE WHOLE LPP MESSAGE FROM THE MAIN VALUE
def generate_LPP__with_ACK(transaction_number, end_transaction, sequence_number, resp_ACK, lpp_message_body=None):
    
    if lpp_message_body==None:
        lpp_msg = {
            "transactionID": {
                "initiator": "locationServer",
                "transactionNumber": transaction_number % 255 
            },
            'acknowledgement':{'ackRequested': False,'ackIndicator': resp_ACK},
            "endTransaction": end_transaction,
            "sequenceNumber": sequence_number  % 255 ,
        }
    else:
        lpp_msg = {
            "transactionID": {
                "initiator": "locationServer",
                "transactionNumber": transaction_number % 255 
            },
            'acknowledgement':{'ackRequested':True,'ackIndicator':resp_ACK},
            "endTransaction": end_transaction,
            "sequenceNumber": sequence_number  % 255 ,
            "lpp-MessageBody": lpp_message_body

        } 
    return lpp_msg

# GENERATE LPP PROVIDE LOCATION INFORMATION (UE / SUPL-client -> LMF direction)
# Counterpart to generate_lpp_request_location_request(). Built by the SUPL client on behalf of
# the UE, from the raw measurements the UE returns over its socket (see ue_stub.py for the format).
import math

_TC = 1 / (480000 * 4096)   # basic NR time unit Tc, seconds

_SLOT_CHOICE = {15: 'scs15-r16', 30: 'scs30-r16', 60: 'scs60-r16', 120: 'scs120-r16'}


def _encode_timing_value(value_s, k=0):
    """
    Seconds -> (CHOICE name, reported value) for nr-RSTD-r16 / nr-UE-RxTxTimeDiff-r16 at
    resolution 2^k Tc. Inverse of HandleLocation.extract_meas_LPP(): the range is about
    +-985024 Tc (+-0.5 ms), values outside it saturate at 0 / max.
    """
    factor = 2 ** k
    max_value = math.ceil(1970049 / factor)
    v = math.floor((value_s / _TC + 985024) / factor) + 1
    return (f'k{k}-r16', min(max(v, 0), max_value))


def _meas_common(m):
    """Fields shared by DL-TDoA and Multi-RTT measurement elements."""
    element = {
        'dl-PRS-ID-r16': m['dl_prs_id'],
        'nr-TimeStamp-r16': {
            'dl-PRS-ID-r16': m['dl_prs_id'],
            'nr-SFN-r16': m['sfn'] % 1024,
            'nr-Slot-r16': (_SLOT_CHOICE[m.get('scs_khz', 15)], m['slot']),
        },
        # placeholder: timing quality is not estimated by the UE yet
        'nr-TimingQuality-r16': {'timingQualityValue-r16': 1, 'timingQualityResolution-r16': 'm1'},
    }
    if 'pci' in m:
        element['nr-PhysCellID-r16'] = m['pci']
    if 'rsrp' in m:
        element['nr-DL-PRS-RSRP-Result-r16'] = m['rsrp']
    return element


def generate_lpp_provide_location_information(method, report, k=0):
    """
    method: 'nr-DL-TDOA' or 'nr-Multi-RTT'.
    report: {'reference': dl-PRS-ID of the reference TRP (DL-TDoA only),
             'meas': [{'dl_prs_id', 'sfn', 'slot', optional 'scs_khz', 'pci', 'rsrp',
                       'toa_ns' (DL-TDoA) or 'rx_tx_ns' (Multi-RTT)}, ...]}
    """
    meas = report['meas']
    match method:
        case 'nr-DL-TDOA':
            ref = report['reference']
            toa = {m['dl_prs_id']: m['toa_ns'] for m in meas}
            # The LMF (HandleLocation.handle_TDOA_measurements) expects the reference TRP
            # first in the list, with RSTD 0
            ordered = sorted(meas, key=lambda m: m['dl_prs_id'] != ref)
            elements = []
            for m in ordered:
                element = _meas_common(m)
                element['nr-RSTD-r16'] = _encode_timing_value((m['toa_ns'] - toa[ref]) * 1e-9, k)
                elements.append(element)
            ies = {'nr-DL-TDOA-ProvideLocationInformation-r16': {
                'nr-DL-TDOA-SignalMeasurementInformation-r16': {
                    'dl-PRS-ReferenceInfo-r16': {'dl-PRS-ID-r16': ref},
                    'nr-DL-TDOA-MeasList-r16': elements}}}

        case 'nr-Multi-RTT':
            elements = []
            for m in meas:
                element = _meas_common(m)
                element['nr-UE-RxTxTimeDiff-r16'] = _encode_timing_value(m['rx_tx_ns'] * 1e-9, k)
                elements.append(element)
            signal = {'nr-Multi-RTT-MeasList-r16': elements}
            if 'nta_offset' in report:      # 'nTA1'..'nTA4', see TS 37.355
                signal['nr-NTA-Offset-r16'] = report['nta_offset']
            ies = {'nr-Multi-RTT-ProvideLocationInformation-r16': {
                'nr-Multi-RTT-SignalMeasurementInformation-r16': signal}}

        case _:
            log.logger_LPP.error(f"Unsupported method in generate_lpp_provide_location_information: {method}")
            return generate_lpp_error("incorrectDataValue")

    return ("c1", ("provideLocationInformation",
                   {"criticalExtensions": ("c1", ("provideLocationInformation-r9", ies))}))
