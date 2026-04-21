"""Custodial crypto wallet generation for each user.

- Polygon & Base: EVM-compatible, same private key & address works on both.
- Solana: ed25519 keypair via PyNaCl.

Private keys are encrypted with Fernet (symmetric) using WALLET_MASTER_KEY.
Only deposit addresses are exposed; private keys never leave the backend.
"""
import os
import base64
import hashlib
import base58
from cryptography.fernet import Fernet
from eth_account import Account
from nacl.signing import SigningKey


def _fernet() -> Fernet:
    master = os.environ["WALLET_MASTER_KEY"]
    # derive 32-byte key from master
    key = hashlib.sha256(master.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: str) -> str:
    return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")


def generate_evm_wallet() -> dict:
    """Generates a single EVM wallet (usable for Polygon, Base, Ethereum, etc.)."""
    acct = Account.create()
    return {
        "address": acct.address,
        "private_key": acct.key.hex(),
    }


def generate_solana_wallet() -> dict:
    """Generates a Solana ed25519 keypair."""
    signing_key = SigningKey.generate()
    verify_key = signing_key.verify_key
    # Solana addresses are base58-encoded public keys (32 bytes)
    address = base58.b58encode(bytes(verify_key)).decode("utf-8")
    # Solana private key format (64 bytes = seed + pubkey) stored as base58
    secret_bytes = bytes(signing_key) + bytes(verify_key)
    private_key = base58.b58encode(secret_bytes).decode("utf-8")
    return {
        "address": address,
        "private_key": private_key,
    }


def generate_user_wallets() -> dict:
    """Generate all chain wallets for a new user. Returns structure with encrypted keys."""
    evm = generate_evm_wallet()
    sol = generate_solana_wallet()
    return {
        "polygon": {
            "address": evm["address"],
            "private_key_enc": encrypt_secret(evm["private_key"]),
            "chain_id": 137,
        },
        "base": {
            "address": evm["address"],  # same EVM address works on Base
            "private_key_enc": encrypt_secret(evm["private_key"]),
            "chain_id": 8453,
        },
        "solana": {
            "address": sol["address"],
            "private_key_enc": encrypt_secret(sol["private_key"]),
            "chain_id": "mainnet-beta",
        },
    }


def public_wallet_view(wallets: dict) -> dict:
    """Strip private keys before sending to frontend."""
    return {
        chain: {"address": w["address"], "chain_id": w.get("chain_id")}
        for chain, w in (wallets or {}).items()
    }
