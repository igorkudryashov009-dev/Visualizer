# PROMPT-29: Copyright protection, AI disclosure, DMCA monitoring
try:
    from ime.services.distribution.legal.copyright_registrar import CopyrightRegistrar
except ImportError:
    CopyrightRegistrar = None  # type: ignore
try:
    from ime.services.distribution.legal.fingerprint_catalog import AudioFingerprintCatalog
except ImportError:
    AudioFingerprintCatalog = None  # type: ignore
try:
    from ime.services.distribution.legal.dmca_monitor import DMCAMonitor
except ImportError:
    DMCAMonitor = None  # type: ignore
try:
    from ime.services.distribution.legal.pdf_generator import CreationCertificateGenerator
except ImportError:
    CreationCertificateGenerator = None  # type: ignore

__all__ = [
    "CopyrightRegistrar",
    "AudioFingerprintCatalog",
    "DMCAMonitor",
    "CreationCertificateGenerator",
]
