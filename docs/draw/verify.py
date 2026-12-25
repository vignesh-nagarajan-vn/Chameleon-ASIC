"""Check the signature of the drawn round against the public key of the beacon.

    pip install py_ecc
    python docs/draw/verify.py

With this check nobody has to trust a relay: only the drand network, acting
together, can sign a round. Scheme bls-unchained-g1-rfc9380: the message is
the SHA-256 of the round number (8 bytes, big endian), the signature is on G1
and the key on G2 of BLS12-381. draw.py checks that the randomness is the
SHA-256 of the signature.
"""
import hashlib
import json
import os
import sys

from py_ecc.bls.hash_to_curve import hash_to_G1
from py_ecc.bls.point_compression import decompress_G1, decompress_G2
from py_ecc.optimized_bls12_381 import G2, pairing

HERE = os.path.dirname(os.path.abspath(__file__))
# https://api.drand.sh/<chain>/info, read on 2026-12-25
KEY = ('83cf0f2896adee7eb8b5f01fcad3912212c437e0073e911fb90022d3e760183c8c4b450b6a0a6c3ac6a5776a'
       '2d1064510d1fec758c921cc22b0e17e63aaf4bcb5ed66304de9cf809bd274ca73bab4af5a6e9c76a4bc09e76'
       'eae8991ef5ece45a')
DST = b'BLS_SIG_BLS12381G1_XMD:SHA-256_SSWU_RO_NUL_'


def signed(number, signature):
    point = decompress_G1(int(signature, 16))
    key = decompress_G2((int(KEY[:96], 16), int(KEY[96:], 16)))
    message = hash_to_G1(hashlib.sha256(number.to_bytes(8, 'big')).digest(), DST, hashlib.sha256)
    return pairing(G2, point) == pairing(key, message)


if __name__ == '__main__':
    with open(os.path.join(HERE, 'beacon.json')) as f:
        beacon = json.load(f)
    if not signed(beacon['round'], beacon['signature']):
        sys.exit('the signature does not belong to this round')
    print(f"round {beacon['round']}: the signature is valid")
