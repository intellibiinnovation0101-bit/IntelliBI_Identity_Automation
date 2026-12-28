"""HTTPS certificate for the identity service, signed by the SAME private "IntelliBI Internal Root CA" that SalesIntel,
OperationsIntel and HRIntel already use (devices that trust it once trust all four portals; same code as SalesIntel's make-cert).
   python tools/make_cert.py --host id.intellibi.internal --ip 192.168.1.202 --ca-dir <folder with intellibi_root_ca.crt/.key> --out certs"""
from __future__ import annotations

import argparse
import datetime as _dt
import ipaddress
import os
from typing import List

CA_CERT, CA_KEY = "intellibi_root_ca.crt", "intellibi_root_ca.key"
CA_NAME = "IntelliBI Internal Root CA"


def _write(path: str, data: bytes, private: bool = False):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    if private:
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def load_ca(ca_dir: str):
    """The existing root CA only: this tool never creates a second CA (that would break trust on every PC)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    cp, kp = os.path.join(ca_dir, CA_CERT), os.path.join(ca_dir, CA_KEY)
    if not (os.path.exists(cp) and os.path.exists(kp)):
        raise RuntimeError(f"{CA_CERT} and {CA_KEY} are not both in {ca_dir}. Use the folder SalesIntel/OperationsIntel use (never make a second CA).")
    return x509.load_pem_x509_certificate(open(cp, "rb").read()), serialization.load_pem_private_key(open(kp, "rb").read(), password=None)


def make_cert(hosts: List[str], ips: List[str], ca_dir: str, cert_file: str, key_file: str, days: int = 730, ca=None) -> dict:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    if not hosts and not ips:
        raise ValueError("give at least one --host or --ip")
    ca_cert, ca_key = ca or load_ca(ca_dir)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    san = [x509.DNSName(h) for h in hosts] + [x509.IPAddress(ipaddress.ip_address(i)) for i in ips]
    now = _dt.datetime.now(_dt.timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, (hosts or ips)[0]), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "IntelliBI Identity")]))
            .issuer_name(ca_cert.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - _dt.timedelta(minutes=5)).not_valid_after(now + _dt.timedelta(days=days))
            .add_extension(x509.SubjectAlternativeName(san), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=True, content_commitment=False, data_encipherment=False,
                                         key_agreement=False, key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    _write(cert_file, cert.public_bytes(serialization.Encoding.PEM))
    _write(key_file, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()), private=True)
    return {"cert_file": cert_file, "key_file": key_file, "names": hosts + ips}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", action="append", default=[])
    ap.add_argument("--ip", action="append", default=[])
    ap.add_argument("--ca-dir", required=True)
    ap.add_argument("--out", default="certs")
    ap.add_argument("--days", type=int, default=730)
    a = ap.parse_args()
    r = make_cert(a.host, a.ip, a.ca_dir, os.path.join(a.out, "identity.crt"), os.path.join(a.out, "identity.key"), a.days)
    print("Server certificate written for", ", ".join(r["names"]))


if __name__ == "__main__":
    main()
