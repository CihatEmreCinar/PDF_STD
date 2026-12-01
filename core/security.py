import datetime
import importlib.util
import time

from pypdf import PdfReader, PdfWriter
from pypdf.constants import UserAccessPermissions


def pyhanko_available() -> bool:
    return importlib.util.find_spec("pyhanko") is not None


def protect(src, dst, password, owner_password=None, allow_print=True, allow_copy=True,
            source_password=None):
    """Create an AES-256 protected copy with explicit print and extraction permissions."""
    reader = PdfReader(src)
    if reader.is_encrypted and not reader.decrypt(source_password or ""):
        raise ValueError("The PDF is encrypted; provide its known input password.")
    w = PdfWriter(clone_from=reader)
    permissions = UserAccessPermissions(0)
    if allow_print:
        permissions |= UserAccessPermissions.PRINT | UserAccessPermissions.PRINT_TO_REPRESENTATION
    if allow_copy:
        permissions |= (UserAccessPermissions.EXTRACT |
                        UserAccessPermissions.EXTRACT_TEXT_AND_GRAPHICS)
    w.encrypt(user_password=password, owner_password=owner_password or password,
              permissions_flag=permissions, algorithm="AES-256")
    with open(dst, "wb") as f:
        w.write(f)


def unlock_copy(src, dst, password):
    """Remove encryption only with the supplied, valid password and write a new PDF."""
    reader = PdfReader(src)
    if not reader.is_encrypted:
        raise ValueError("This PDF is not password-protected.")
    if not reader.decrypt(password):
        raise ValueError("Incorrect PDF password.")
    writer = PdfWriter(clone_from=reader)
    with open(dst, "wb") as stream:
        writer.write(stream)
    check = PdfReader(dst, strict=True)
    if check.is_encrypted or not check.pages:
        raise ValueError("The unlocked copy failed validation.")


def create_self_signed_pfx(dst, name, password):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(subject).issuer_name(subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=True,
                                         key_encipherment=False, data_encipherment=False,
                                         key_agreement=False, key_cert_sign=False, crl_sign=False,
                                         encipher_only=False, decipher_only=False), critical=True)
            .sign(key, hashes.SHA256()))
    enc = (serialization.BestAvailableEncryption(password.encode()) if password
           else serialization.NoEncryption())
    data = pkcs12.serialize_key_and_certificates(name.encode(), key, cert, None, enc)
    with open(dst, "wb") as f:
        f.write(data)


def sign_pdf(src, dst, pfx, password, reason="", location="", box=None, page=0):
    """Digital signature. box=(x0, y0, x1, y1) in page user space makes the signature visible."""
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import fields, signers

    signer = signers.SimpleSigner.load_pkcs12(pfx_file=pfx, passphrase=password.encode() if password else None)
    if signer is None:
        raise ValueError("Could not load the certificate (wrong password or invalid file).")
    name = f"Signature{int(time.time())}"
    meta = signers.PdfSignatureMetadata(field_name=name, reason=reason or None, location=location or None)
    with open(src, "rb") as inf:
        w = IncrementalPdfFileWriter(inf, strict=False)
        style = None
        if box:
            from pyhanko.stamp import TextStampStyle
            fields.append_signature_field(
                w, fields.SigFieldSpec(sig_field_name=name, on_page=page, box=tuple(float(v) for v in box)))
            style = TextStampStyle(stamp_text="Digitally signed by %(signer)s\n%(ts)s")
        pdf_signer = signers.PdfSigner(meta, signer=signer, stamp_style=style)
        with open(dst, "wb") as out:
            pdf_signer.sign_pdf(w, output=out)


def verify_signatures(path) -> str:
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import validate_pdf_signature

    lines = []
    with open(path, "rb") as f:
        sigs = list(PdfFileReader(f).embedded_signatures)
        if not sigs:
            return "No digital signatures found."
        for s in sigs:
            try:
                st = validate_pdf_signature(s)
                who = s.signer_cert.subject.human_friendly
                lines.append(f"{s.field_name}\n    signer: {who}\n    document unchanged since signing: {st.intact}"
                             f"\n    signature cryptographically valid: {st.valid}"
                             f"\n    certificate trusted: {st.trusted}")
            except Exception as e:
                lines.append(f"{s.field_name}\n    could not be validated: {e}")
    lines.append("\n'Trusted' is normally False for self-signed certificates; 'unchanged' and 'valid' are the "
                 "integrity checks.")
    return "\n".join(lines)