import argparse
import json
import random
import socket
import sys

from LPP_message_gen import (generate_LPP_MESSAGE, generate_lpp_request_assistance_data,
                             generate_lpp_provide_location_information, read_gnb_cell_info)
import config
from LPP_handler import encodeLPP, decodeLPP
from supl_message import (
    build_set_session_id,
    encode_supl_start,
    encode_supl_pos_init,
    encode_supl_pos,
    encode_supl_end,
    recv_ulp_pdu,
    send_prs_payload_to_ue,
    recv_ue_payload,
)

#SUPL server
HOST = "127.0.0.1"
PORT = 65001

#OAI side socket listener
UE_HOST = "127.0.0.1"
UE_PORT = 65000
UE_REPLY_TIMEOUT_S = 10

# Positioning method the LMF requests after the assistance data (same setting as the server):
# None = assistance data only, the client ends the session itself (original behaviour)
POS_METHOD = getattr(config, 'SUPL_POS_METHOD', None)

# Request Location Information field -> method name used by generate_lpp_provide_location_information
REQUESTED_METHODS = {
    'nr-DL-TDOA-RequestLocationInformation-r16': 'nr-DL-TDOA',
    'nr-Multi-RTT-RequestLocationInformation-r16': 'nr-Multi-RTT',
}

ASSISTANCE_FIELD = {
    'dltdoa': 'nr-DL-TDOA-RequestAssistanceData-r16',
    'multirtt': 'nr-Multi-RTT-RequestAssistanceData-r16',
}

transaction_id = random.randint(1, 200)
sequence_number = 0

session_id_value = {'setSessionID': build_set_session_id(session_id=transaction_id, client_name='oai-ue-sim')}

parser = argparse.ArgumentParser(formatter_class=argparse.ArgumentDefaultsHelpFormatter)
parser.add_argument("-m", "--method", choices=["dltdoa", "multirtt", "netinit"], default="netinit", help="Positioning method: dltdoa or multirtt or netinit")
args = parser.parse_args()

if args.method not in ASSISTANCE_FIELD:
    sys.exit('Network-initiated mode is not supported yet')
assistance_field = ASSISTANCE_FIELD[args.method]

serving_pci = read_gnb_cell_info(config.GNB_CONF_PATHS[0])['PhysCellID']
body = generate_lpp_request_assistance_data(assistance_field, phys_cell_id=serving_pci)
full_msg = generate_LPP_MESSAGE(transaction_id, True, sequence_number, lpp_message_body=body)
lpp_bytes = encodeLPP(full_msg)


def lpp_from_supl_pos(msg_value):
    return msg_value['posPayLoad'][1]['lPPPayload'][0]


def ue_exchange(lpp_message_bytes, expect_reply=False):
    """Forward a full LPP message to the UE; if expect_reply, return its JSON report."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as ue_sock:
        ue_sock.connect((UE_HOST, UE_PORT))
        send_prs_payload_to_ue(ue_sock, lpp_message_bytes)
        print(f"Sent {len(lpp_message_bytes)}-byte full LPP message to UE")
        if expect_reply:
            ue_sock.settimeout(UE_REPLY_TIMEOUT_S)
            return json.loads(recv_ue_payload(ue_sock))
    return None


def answer_request_location_information(lpp_request, decoded):
    """Ask the UE for its measurements and build the LPP Provide Location Information."""
    global sequence_number
    ies = decoded['lpp-MessageBody'][1][1]['criticalExtensions'][1][1]
    method = next((REQUESTED_METHODS[k] for k in ies if k in REQUESTED_METHODS), None)
    if method is None:
        print(f"Unsupported Request Location Information: {list(ies)}")
        return None
    report = ue_exchange(lpp_request, expect_reply=True)
    print(f"UE report ({method}): {report}")
    sequence_number += 1
    reply = generate_LPP_MESSAGE(decoded['transactionID']['transactionNumber'], True, sequence_number,
                                 lpp_message_body=generate_lpp_provide_location_information(method, report))
    return encodeLPP(reply)


with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client_sock:
    client_sock.connect((HOST, PORT))

    state = 'START'
    while state != 'DONE':

        if state == 'START':
            request_pdu = encode_supl_start(session_id_value)
            client_sock.sendall(request_pdu)
            print(f"Sent SUPLSTART ({len(request_pdu)} bytes)")

            msg_type, msg_value, session_id_value = recv_ulp_pdu(client_sock)
            print(f"Received: {msg_type}")

            if msg_type == 'SUPLRESPONSE':
                state = 'POS_INIT'
            else:
                print(f"ERROR: expected SUPLRESPONSE, got {msg_type}. Aborting session.")
                state = 'DONE'

        elif state == 'POS_INIT':
            request_pdu = encode_supl_pos_init(session_id_value, lpp_bytes)
            client_sock.sendall(request_pdu)
            print(f"Sent SUPLPOSINIT ({len(request_pdu)} bytes)")

            msg_type, msg_value, session_id_value = recv_ulp_pdu(client_sock)
            print(f"Received: {msg_type}")

            if msg_type == 'SUPLPOS':
                response_lpp_bytes = lpp_from_supl_pos(msg_value)
                print(f"Embedded LPP message: {len(response_lpp_bytes)} bytes")
                ue_exchange(response_lpp_bytes)
                # with a positioning method configured, the LMF continues the session
                state = 'POSITIONING' if POS_METHOD else 'END'
            else:
                print(f"ERROR: expected SUPLPOS, got {msg_type}. Aborting session.")
                state = 'END'

        elif state == 'POSITIONING':
            # The LMF drives the session from here: Request Location Information, acks, SUPL END
            msg_type, msg_value, session_id_value = recv_ulp_pdu(client_sock)
            print(f"Received: {msg_type}")

            if msg_type == 'SUPLEND':
                print("SUPL session ended by the LMF.")
                state = 'DONE'
            elif msg_type == 'SUPLPOS':
                lpp_in = lpp_from_supl_pos(msg_value)
                decoded = decodeLPP(lpp_in)
                body_type = decoded['lpp-MessageBody'][1][0] if 'lpp-MessageBody' in decoded else None
                print(f"Embedded LPP message: {body_type or 'acknowledgement only'}")
                if body_type == 'requestLocationInformation':
                    reply = answer_request_location_information(lpp_in, decoded)
                    if reply is None:
                        state = 'END'
                    else:
                        client_sock.sendall(encode_supl_pos(session_id_value, reply))
                        print(f"Sent SUPLPOS with Provide Location Information ({len(reply)} bytes)")
            else:
                print(f"Unexpected SUPL message {msg_type}, ending session.")
                state = 'END'

        elif state == 'END':
            request_pdu = encode_supl_end(session_id_value)
            client_sock.sendall(request_pdu)
            print(f"Sent SUPLEND ({len(request_pdu)} bytes), session complete.")
            state = 'DONE'

print("Client finished.")
